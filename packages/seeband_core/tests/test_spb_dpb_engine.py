"""Fit redesign, phase 2: SPB and explicit DPB on `fit-engine-v1`, with the physics unchanged."""

from dataclasses import replace

import numpy as np
import pytest
from seeband_core import math_module as mm
from seeband_core.band_composition import lone_band_starts
from seeband_core.carrier_type import carrier_type_from_seebeck
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.explicit_transport import fermi_energy_at_density, zero_temperature_density
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description, load_desktop_descriptions
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    FitStopped,
    Identifiability,
    Measurement,
    ParameterIdentifiability,
)
from seeband_core.model_scales import default_start
from seeband_core.spb_dpb_engine import _BandEngineFit
from seeband_core.spb_dpb_evaluation import evaluate

# One start and precise stated errors: a test of one refinement, not of the multistart.
ONE_START = {"starts": 0, "budget_s": 120.0, "algorithm": "fit-engine-v1"}
PRECISE = {"seebeck": 1e-3, "resistivity": 1e-3, "hall": 1e-3}
T = np.linspace(150.0, 600.0, 8)


def _explicit_data(mode_id, parameters, settings, scattering, n1, n2):
    model = registry.get("dpb")
    request = CurveRequest(
        mode_id,
        parameters,
        float(T[0]),
        float(T[-1]),
        len(T),
        scattering,
        band_1_degeneracy=n1,
        band_2_degeneracy=n2,
        explicit_bands=settings,
    )
    curves = model.calculate(request).curves
    mode = explicit_dpb_description(settings.uses_fermi_energy).fit_mode(mode_id)
    return request, {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in mode.quantities}


def _adapter(mode_id, parameters, settings, scattering, n1, n2, free):
    model = registry.get("dpb")
    fit_mode, _ = model.mode_and_scattering(mode_id, scattering, settings)
    _, data = _explicit_data(mode_id, parameters, settings, scattering, n1, n2)
    request = FitRequest(
        mode_id,
        data,
        parameters,
        {n: Bounds(-1e5, 1e5) for n in free},
        scattering,
        n1,
        n2,
        explicit_bands=settings,
        **ONE_START,
    )
    arrays = {q: (m.temperature_k, m.values) for q, m in data.items()}
    bounds = {n: Bounds(-1e5, 1e5) for n in free}
    return _BandEngineFit(request, fit_mode, scattering, dict(parameters), free, bounds, arrays)


def test_an_spb_engine_fit_recovers_synthetic_parameters_with_its_errors():
    model = registry.get("spb")
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s_rho_rh")
    truth = default_start(mode) | {"band_mass": -1.4, "fermi_energy": -900.0, "A": 6e4}
    found = evaluate("spb", "spb_s_rho_rh", truth, T, "acPh")
    data = {q: Measurement(T, values) for q, values in found.items()}
    start = truth | {"band_mass": -1.0, "fermi_energy": -600.0, "A": 3e4}
    bounds = {
        "band_mass": Bounds(-3.0, 3.0),
        "fermi_energy": Bounds(-3000.0, 3000.0),
        "A": Bounds(1.0, 1e7),
    }
    request = FitRequest(
        "spb_s_rho_rh", data, start, bounds, "acPh", relative_errors=PRECISE, **ONE_START
    )
    result = model.fit(request)
    assert result.algorithm == "fit-engine-v1"
    assert result.status == "converged", result.message
    for name in bounds:
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-8), name
        # Eight points per quantity: the mass and A may correlate above 0.99, which is weak.
        assert result.parameter_status[name] in ("estimated", "weakly_identified"), name
        assert result.parameter_errors[name] > 0
    engine = result.diagnostics.engine
    assert engine.chi2 < 1e-12 and engine.dof == 3 * len(T) - 3
    # The start's carrier branch: the mass stays negative, as in the verified fit.
    assert result.parameters["band_mass"] < 0


def test_an_spb_engine_fit_keeps_the_verified_refusal_of_a_start_against_r_h():
    model = registry.get("spb")
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s_rho_rh")
    truth = default_start(mode) | {"band_mass": -1.4, "fermi_energy": -900.0, "A": 6e4}
    found = evaluate("spb", "spb_s_rho_rh", truth, T, "acPh")
    data = {q: Measurement(T, values) for q, values in found.items()}
    bounds = {
        "band_mass": Bounds(-3.0, 3.0),
        "fermi_energy": Bounds(-3000.0, 3000.0),
        "A": Bounds(1.0, 1e7),
    }
    request = FitRequest(
        "spb_s_rho_rh", data, truth | {"band_mass": 1.0}, bounds, "acPh", **ONE_START
    )
    result = model.fit(request)
    assert result.status == "failed"
    assert result.message == "The sign of the start band mass does not match the sign of R_H."


def test_the_engine_refuses_legacy_dpb():
    model = registry.get("dpb")
    mode = load_desktop_descriptions()["dpb"].fit_mode("dpb_s")
    start = default_start(mode)
    found = evaluate("dpb", "dpb_s", start, T, "acPh")
    data = {"seebeck": Measurement(T, found["seebeck"])}
    request = FitRequest(
        "dpb_s",
        data,
        start,
        {"fermi_energy": Bounds(-3000.0, 3000.0)},
        "acPh",
        held=frozenset({"m_eff", "band_gap"}),
        **ONE_START,
    )
    with pytest.raises(ValueError, match="explicit parameterization only"):
        model.fit(request)


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
@pytest.mark.parametrize("configuration,valleys", [("vb_vb", (2, 2)), ("cb_cb", (1, 3))])
def test_two_bands_of_one_type_swap_to_the_same_curves(scattering, configuration, valleys):
    settings = ExplicitBands(configuration)
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho_rh")
    sign = -1 if configuration == "vb_vb" else 1
    point = default_start(mode) | {
        "m1": 1.1,
        "mass_ratio": 1.8,
        "band_offset_k": sign * 300.0,
        "fermi_energy": sign * 200.0,
        "A": 4e4,
        "F": 300.0,
        "B": 1.3,
        "G": 0.8,
        "C": 0.7,
        "D": 1.4,
    }
    free = ["mass_ratio", "band_offset_k", "fermi_energy", "m1"]
    free += ["F", "G"] if scattering == "dis" else ["A", "B"]
    if scattering == "acPhDis":
        free += ["C", "D"]
    fit = _adapter("dpb_s_rho_rh", point, settings, scattering, *valleys, free)
    twin = fit._swap(point)
    assert twin is not None
    assert twin["band_offset_k"] == -point["band_offset_k"]
    assert twin["fermi_energy"] == pytest.approx(point["fermi_energy"] - point["band_offset_k"])
    before, after = fit.predict(point), fit.predict(twin)
    for q in before:
        np.testing.assert_allclose(after[q], before[q], rtol=1e-11, err_msg=q)
    # Swapping back is the identity.
    again = fit._swap(twin)
    assert again is not None
    for name in free:
        assert again[name] == pytest.approx(point[name], rel=1e-12), name


def test_mixed_bands_have_no_twin_and_no_relabelling():
    settings = ExplicitBands("vb_cb")
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho_rh")
    point = default_start(mode) | {"band_offset_k": 400.0, "fermi_energy": -150.0}
    fit = _adapter("dpb_s_rho_rh", point, settings, "acPh", 1, 1, ["mass_ratio"])
    assert not fit.canonical_labelling()
    assert fit.exact_twins(point) == []


def _close(found, expected, name):
    # Explicit DPB fits run on the fast model (tabulated Fermi integrals, Newton μ(T)), which
    # agrees with the public curves to about 1e-10; the reported result uses the public curves.
    scale = np.max(np.abs(expected))
    assert np.max(np.abs(found - expected)) <= 1e-10 * scale, name


def test_engine_predictions_are_the_public_curves_to_the_fast_model_accuracy():
    settings = ExplicitBands("vb_cb")
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho_rh")
    point = default_start(mode) | {
        "m1": 0.9,
        "mass_ratio": 1.6,
        "band_offset_k": 900.0,
        "fermi_energy": -200.0,
        "A": 5e4,
    }
    fit = _adapter("dpb_s_rho_rh", point, settings, "acPh", 1, 2, ["mass_ratio"])
    found = evaluate(
        "dpb",
        "dpb_s_rho_rh",
        point,
        T,
        "acPh",
        2.0,
        band_1_degeneracy=1.0,
        band_2_degeneracy=2.0,
        explicit_bands=settings,
    )
    # The search holds μ(300 K) where the request holds E_F(0) (`REFERENCE_TEMPERATURE_K`).
    internal = fit.to_internal(point)
    assert fit.to_external(internal)["fermi_energy"] == pytest.approx(point["fermi_energy"])
    predicted = fit.predict(internal)
    for q, values in found.items():
        _close(predicted[q], values, q)
    subset = {q: np.array([1, 4, 6]) for q in predicted}
    part = fit.predict(internal, subset)
    for q in part:
        expected = evaluate(
            "dpb",
            "dpb_s_rho_rh",
            point,
            T[[1, 4, 6]],
            "acPh",
            2.0,
            band_1_degeneracy=1.0,
            band_2_degeneracy=2.0,
            explicit_bands=settings,
        )[q]
        _close(part[q], expected, q)


def _two_vb_fit(n2, start, mode_id="dpb_s", budget=120.0):
    settings = ExplicitBands("vb_vb")
    mode = explicit_dpb_description(True).fit_mode(mode_id)
    truth = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": 2.0,
        "band_offset_k": -250.0,
        "fermi_energy": -400.0,
        "A": 5e4,
        # S-only holds the weight at its default 1, where equal valleys swap as a relabelling.
        "B": 1.0 if mode_id == "dpb_s" else 1.2,
    }
    _, data = _explicit_data(mode_id, truth, settings, "acPh", 1, n2)
    bounds = {
        "mass_ratio": Bounds(0.01, 100.0),
        "band_offset_k": Bounds(-3000.0, 3000.0),
        "fermi_energy": Bounds(-3000.0, 3000.0),
    }
    if mode_id != "dpb_s":
        bounds |= {"A": Bounds(1e2, 1e7), "B": Bounds(0.01, 100.0)}
    names = set(default_start(mode))
    request = FitRequest(
        mode_id,
        data,
        {k: v for k, v in (truth | start).items() if k in names},
        bounds,
        "acPh",
        1,
        n2,
        explicit_bands=settings,
        relative_errors={q: 1e-3 for q in data},
        **(ONE_START | {"budget_s": budget}),
    )
    return truth, registry.get("dpb").fit(request)


def test_two_valence_bands_of_equal_valleys_come_back_in_canonical_order():
    # Started from the swapped labelling: the swapped truth is M 0.5, offset +250 K, E_F -150 K.
    truth, result = _two_vb_fit(
        1, {"mass_ratio": 0.53, "band_offset_k": 240.0, "fermi_energy": -160.0}
    )
    assert result.status in ("converged", "not_determined"), result.message
    assert result.parameters["band_offset_k"] <= 0
    for name in ("mass_ratio", "band_offset_k", "fermi_energy"):
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-6), name
    assert result.diagnostics.engine.relabelled


def test_a_held_weight_other_than_one_keeps_both_sides_of_the_offset_profile():
    # Equal valleys, but B = 3 held tells the bands apart: the truth lies on the side of 0 that
    # would be a relabelling at B = 1, and its offset profile must reach it.
    settings = ExplicitBands("vb_vb")
    mode = explicit_dpb_description(True).fit_mode("dpb_s")
    truth = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": 0.5,
        "band_offset_k": 250.0,
        "fermi_energy": -150.0,
        "B": 3.0,
    }
    _, data = _explicit_data("dpb_s", truth, settings, "acPh", 1, 1)
    request = FitRequest(
        "dpb_s",
        data,
        truth | {"mass_ratio": 1.0, "band_offset_k": -200.0, "fermi_energy": -300.0},
        {
            "mass_ratio": Bounds(0.01, 100.0),
            "band_offset_k": Bounds(-3000.0, 3000.0),
            "fermi_energy": Bounds(-3000.0, 3000.0),
        },
        "acPh",
        1,
        1,
        explicit_bands=settings,
        relative_errors={q: 1e-3 for q in data},
        algorithm="fit-engine-v1",
        budget_s=120.0,
    )
    result = registry.get("dpb").fit(request)
    assert result.parameters["band_offset_k"] == pytest.approx(250.0, rel=1e-6)
    profile = result.diagnostics.engine.profiles["band_offset_k"]
    assert profile.lower < 250.0 < profile.upper


def test_s_only_fixes_the_weight_so_different_valleys_have_no_twin():
    # In S-only the band-2 weight is N₂/(N₁M) with B = 1, which a swap of unequal valleys breaks.
    _, result = _two_vb_fit(2, {"mass_ratio": 1.8, "band_offset_k": -230.0, "fermi_energy": -380.0})
    twins = [a for a in result.diagnostics.engine.alternatives if a.status == "exact_twin"]
    assert twins == []


def test_two_valence_bands_of_different_valleys_report_their_twin():
    truth, result = _two_vb_fit(
        2,
        {"mass_ratio": 1.8, "band_offset_k": -230.0, "fermi_energy": -380.0, "A": 4e4, "B": 1.0},
        "dpb_s_rho",
    )
    engine = result.diagnostics.engine
    twins = [a for a in engine.alternatives if a.status == "exact_twin"]
    assert len(twins) == 1
    assert twins[0].chi2 == engine.chi2
    # Which band has the extra valley is open: the edge and the Fermi energy are not determined.
    assert result.status == "not_determined", result.message
    for name in ("band_offset_k", "fermi_energy"):
        assert result.parameter_status[name] == "not_determined", name
    # On 8 points per quantity the mass ratio's own standard error already spans its twin.
    assert result.parameter_status["mass_ratio"] in ("not_determined", "weakly_identified")
    request = CurveRequest(
        "dpb_s_rho",
        result.parameters,
        float(T[0]),
        float(T[-1]),
        len(T),
        "acPh",
        band_1_degeneracy=1,
        band_2_degeneracy=2,
        explicit_bands=ExplicitBands("vb_vb"),
    )
    curves = registry.get("dpb").calculate(request).curves
    _, data = _explicit_data("dpb_s_rho", truth, ExplicitBands("vb_vb"), "acPh", 1, 2)
    for q, measured in data.items():
        np.testing.assert_allclose(curves[CURVE_NAMES[q]], measured.values, rtol=1e-6)


@pytest.mark.parametrize(
    "error,message",
    [
        (ValueError("operands could not be broadcast together"), "internal error"),
        (
            mm.ChemicalPotentialError(300.0, "explicit density precision cannot be certified"),
            "chemical-potential balance could not be verified",
        ),
    ],
)
def test_an_error_inside_the_domain_fails_the_fit_instead_of_a_silent_penalty(
    monkeypatch, error, message
):
    import seeband_core.spb_dpb_engine as adapter

    calls = [0]
    real = adapter.evaluate_quantity

    def flaky(*args, **kwargs):
        calls[0] += 1
        if calls[0] > 3:
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(adapter, "evaluate_quantity", flaky)
    model = registry.get("spb")
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s_rho_rh")
    truth = default_start(mode) | {"band_mass": -1.4, "fermi_energy": -900.0, "A": 6e4}
    found = evaluate("spb", "spb_s_rho_rh", truth, T, "acPh")
    data = {q: Measurement(T, values) for q, values in found.items()}
    bounds = {
        "band_mass": Bounds(-3.0, 3.0),
        "fermi_energy": Bounds(-3000.0, 3000.0),
        "A": Bounds(1.0, 1e7),
    }
    result = model.fit(FitRequest("spb_s_rho_rh", data, truth, bounds, "acPh", **ONE_START))
    assert result.status == "failed"
    assert message in result.message


def test_a_twin_marks_what_it_moves_even_without_standard_errors():
    # The budget ends before any refinement, so there are no standard errors; the twin's Δ → -Δ
    # is still far below a tenth of the offset bounds, and must still count.
    _, result = _two_vb_fit(
        2,
        {"mass_ratio": 1.8, "band_offset_k": -230.0, "fermi_energy": -380.0, "A": 4e4, "B": 1.0},
        "dpb_s_rho",
        budget=0.05,
    )
    engine = result.diagnostics.engine
    assert result.status == "budget_reached"
    assert any(a.status == "exact_twin" for a in engine.alternatives)
    assert {"band_offset_k", "fermi_energy"} <= set(engine.varies_between_minima)


def _spb_request(**options):
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s_rho_rh")
    truth = default_start(mode) | {"band_mass": -1.4, "fermi_energy": -900.0, "A": 6e4}
    found = evaluate("spb", "spb_s_rho_rh", truth, T, "acPh")
    data = {q: Measurement(T, values) for q, values in found.items()}
    start = truth | {"band_mass": -1.0, "fermi_energy": -600.0, "A": 3e4}
    bounds = {
        "band_mass": Bounds(-3.0, 3.0),
        "fermi_energy": Bounds(-3000.0, 3000.0),
        "A": Bounds(1.0, 1e7),
    }
    return FitRequest(
        "spb_s_rho_rh", data, start, bounds, "acPh", **({"relative_errors": PRECISE} | options)
    )


@pytest.mark.parametrize("error", [ValueError("callback"), StopIteration(), FitStopped()])
def test_an_error_of_the_iteration_callback_reaches_the_caller_not_a_failed_fit(error):
    """A ValueError of the model's own fails the fit; the callback's is the caller's."""

    def callback(_update):
        raise error

    with pytest.raises(type(error)):
        registry.get("spb").fit(_spb_request(**ONE_START), callback)


def test_the_last_update_of_an_engine_fit_is_its_result():
    """Rescoring with errors from the curves, or a budget cut, can change it after the last step."""
    for options in (ONE_START, ONE_START | {"budget_s": 0.05}):
        seen = []
        result = registry.get("spb").fit(_spb_request(**options), seen.append)
        assert seen, options
        last = seen[-1]
        assert last.parameters == pytest.approx(dict(result.parameters), rel=1e-12)
        assert last.stage in ("final", "result")
        assert [u.stage for u in seen].count("result") <= 1
        assert all(u.start is not None for u in seen)


def _one_band_vb_cb(truth, start):
    settings = ExplicitBands("vb_cb")
    mode_id = "dpb_s_rho_rh"
    mode = explicit_dpb_description(True).fit_mode(mode_id)
    _, data = _explicit_data(mode_id, default_start(mode) | truth, settings, "acPh", 1, 1)
    bounds = {s.name: s.fit_bounds for s in mode.parameters if s.role == "fitted"}
    request = FitRequest(
        mode_id,
        data,
        default_start(mode) | truth | start,
        bounds,
        "acPh",
        1,
        1,
        explicit_bands=settings,
        relative_errors={q: 1e-3 for q in data},
        **ONE_START,
    )
    fit_mode, _ = registry.get("dpb").mode_and_scattering(mode_id, "acPh", settings)
    free = [s.name for s in fit_mode.parameters if s.role == "fitted"]
    arrays = {q: (m.temperature_k, m.values) for q, m in data.items()}
    adapter = _BandEngineFit(
        request, fit_mode, "acPh", dict(request.start), free, {n: bounds[n] for n in free}, arrays
    )
    return request, adapter


def test_each_band_alone_is_a_subset_with_the_other_band_out_of_reach():
    truth = {"m1": 0.8, "mass_ratio": 1.0, "band_offset_k": 3000.0, "fermi_energy": -500.0}
    start = {"band_offset_k": 2000.0, "fermi_energy": -100.0}
    _, fit = _one_band_vb_cb(truth, start)
    # The sign of S sets p-type (`test_the_sign_of_s_sets_the_carrier_type_of_vb_cb`), which
    # leaves band 1 alone only; without a carrier type both bands are tried alone.
    assert [s.label for s in fit.subsets()] == ["band 1 alone"]
    fit.carrier_type, fit.carrier_type_from_s = None, False
    alone_1, alone_2 = fit.subsets()
    assert (alone_1.label, alone_2.label) == ("band 1 alone", "band 2 alone")
    t_max = float(T.max())
    # The search holds μ(300 K) in place of E_F(0): the subsets are placed from it.
    mu = fit.start["fermi_energy"]
    assert fit.to_external(fit.start)["fermi_energy"] == pytest.approx(start["fermi_energy"])
    # Band 1 alone: the CB 30·T_max above μ, held with its mass ratio and weight.
    assert alone_1.start["band_offset_k"] - mu == pytest.approx(30 * t_max)
    assert not {"band_offset_k", "mass_ratio", "B"} & set(alone_1.free)
    # Band 2 alone: the VB edge (the zero) 30·T_max below E_F, and the CB filled as deeply as the
    # start filled its majority band (the VB, 100 K), so that it does not start intrinsic. E_F, m₁
    # and A held: only band 2's mass, prefactor and filling reach the curves.
    assert alone_2.start["fermi_energy"] == pytest.approx(30 * t_max)
    # In μ(300 K) a start μ in the gap still has carriers, so band 2 alone need not be filled at
    # T = 0; it only has to sit below μ on the CB side.
    assert alone_2.start["band_offset_k"] > alone_2.start["fermi_energy"] - 30 * t_max
    assert not {"fermi_energy", "m1", "A"} & set(alone_2.free)
    assert {"band_offset_k", "mass_ratio", "B"} <= set(alone_2.free)
    further = {
        "fermi_energy": 1e5,
        "band_offset_k": alone_2.start["band_offset_k"] + 1e5 - 30 * t_max,
    }
    for subset, push in ((alone_1, {"band_offset_k": 1e5}), (alone_2, further)):
        near, far = subset.predict(subset.start), subset.predict(subset.start | push)
        for q in near:
            scale = float(np.max(np.abs(near[q])))
            np.testing.assert_allclose(near[q], far[q], rtol=1e-8, atol=1e-8 * scale, err_msg=q)


def test_two_bands_of_one_type_have_band_1_alone_only():
    fit = _adapter(
        "dpb_s",
        {"m1": 1.0, "mass_ratio": 2.0, "band_offset_k": -250.0, "fermi_energy": -400.0},
        ExplicitBands("vb_vb"),
        "acPh",
        1,
        1,
        ["fermi_energy", "band_offset_k", "mass_ratio", "m1"],
    )
    assert [s.label for s in fit.subsets()] == ["band 1 alone"]


def test_one_band_data_from_a_start_in_band_overlap_come_back_through_the_band_1_subset():
    # One VB, the CB 30000 K above it. From a start with the CB 800 K below the VB edge (overlap),
    # the fit without subsets ends at χ² ≈ 3e5, m₂/m₁ at 100 and the CB at its lower bound (checked
    # by returning no subsets); band 1 alone starts it where the data are, at χ² ≈ 0.
    truth = {
        "m1": 0.8,
        "mass_ratio": 1.0,
        "band_offset_k": 30000.0,
        "fermi_energy": -500.0,
        "A": 5e4,
        "B": 1.0,
    }
    start = {"band_offset_k": -800.0, "fermi_energy": -100.0, "m1": 0.4, "mass_ratio": 3.0}
    request, _ = _one_band_vb_cb(truth, start | {"A": 2e4})
    result = registry.get("dpb").fit(request)
    assert result.diagnostics is not None and result.diagnostics.engine is not None
    assert result.diagnostics.engine.chi2 < 1e-6
    assert result.parameters["fermi_energy"] == pytest.approx(-500.0, rel=1e-4)
    assert result.parameters["m1"] == pytest.approx(0.8, rel=1e-4)


def test_the_band_kept_alone_takes_the_start_s_majority_filling():
    # An n-type VB + CB start: the CB holds the carriers, 500 K deep. Band 1 alone (the VB) is
    # filled as deeply, not left with E_F in the gap; band 2 alone keeps its 500 K.
    starts = lone_band_starts((-1.0, 1.0), 2500.0, 2000.0, (-38000, 38000), (-35000, 35000), 600.0)
    assert starts[1] == pytest.approx((-500.0, -500.0 + 30 * 600.0))
    assert starts[2] == pytest.approx((30 * 600.0, 30 * 600.0 - 500.0))
    # A held E_F: band 2 alone cannot move band 1 away, and band 1 alone at this E_F would hold
    # no carriers, so neither subset; with p-type carriers, band 1 alone keeps E_F.
    assert lone_band_starts((-1.0, 1.0), 2500.0, 2000.0, None, (-35000, 35000), 600.0) == {}
    held = lone_band_starts((-1.0, 1.0), -300.0, 2000.0, None, (-35000, 35000), 600.0)
    assert held == {1: (-300.0, pytest.approx(-300.0 + 30 * 600.0))}
    # E_F in the gap at the start: band 2 keeps its (empty) filling, which its free edge can
    # change; band 1 alone keeps E_F, which is free.
    gap = lone_band_starts((-1.0, 1.0), 500.0, 2000.0, (-5e4, 5e4), (-35000, 35000), 600.0)
    assert gap[2] == pytest.approx((18000.0, 19500.0))
    assert gap[1] == pytest.approx((500.0, 18500.0))
    # Bounds that keep the other band within reach give no subset.
    assert lone_band_starts((-1.0, 1.0), 2500.0, 2000.0, (-3000, 3000), (-3000, 3000), 600.0) == {}


def _lightly_doped_n_type(start, held=()):
    # n-Si-like: VB + 6 CB valleys 1.1 eV above, E_F(0) 0.3 K above the CB edge (n ≈ 1e21 m⁻³),
    # so S turns over where carriers across the gap set in.
    settings = ExplicitBands("vb_cb", carrier_type="n")
    mode_id = "dpb_s_rho_rh"
    mode = explicit_dpb_description(True).fit_mode(mode_id)
    truth = default_start(mode) | {
        "m1": 0.6,
        "mass_ratio": 0.8,
        "band_offset_k": 13000.0,
        "fermi_energy": 13000.3,
        "A": 5e4,
        "B": 1.0,
    }
    temperatures = np.linspace(300.0, 660.0, 10)
    request = CurveRequest(
        mode_id,
        truth,
        float(temperatures[0]),
        float(temperatures[-1]),
        len(temperatures),
        "acPh",
        band_1_degeneracy=1.0,
        band_2_degeneracy=6.0,
        explicit_bands=settings,
    )
    curves = registry.get("dpb").calculate(request).curves
    data = {q: Measurement(temperatures, curves[CURVE_NAMES[q]]) for q in mode.quantities}
    bounds = {
        s.name: s.fit_bounds for s in mode.parameters if s.role == "fitted" and s.name not in held
    }
    return truth, FitRequest(
        mode_id,
        data,
        truth | start,
        bounds,
        "acPh",
        1.0,
        6.0,
        explicit_bands=settings,
        held=frozenset(held),
        relative_errors={q: 1e-3 for q in data},
        **ONE_START,
    )


def test_a_lightly_doped_sample_is_found_from_a_start_in_the_gap():
    # E_F(0) in the gap is an exact plateau with no carriers, and the minimum a needle 0.3 K wide
    # at the CB edge; μ(300 K) has a smooth valley a few k_B·T below the edge, which one
    # refinement follows from the start.
    truth, request = _lightly_doped_n_type({"fermi_energy": 9000.0, "A": 2e4})
    result = registry.get("dpb").fit(request)
    assert result.status == "converged"
    assert result.diagnostics is not None and result.diagnostics.engine is not None
    assert result.diagnostics.engine.chi2 < 1e-6
    # Its error is that of E_F(0), carried over from μ(300 K): it moves with the CB edge, 0.3 K
    # above it, so it has the edge's error and is correlated with it.
    errors = result.parameter_errors
    assert errors["fermi_energy"] == pytest.approx(errors["band_offset_k"], rel=1e-2)
    assert result.parameter_status["fermi_energy"] == "weakly_identified"
    # E_F(0) is reported, not the μ(300 K) searched: 0.3 K above the edge to a hundredth of that.
    assert result.parameters["fermi_energy"] - result.parameters["band_offset_k"] == (
        pytest.approx(0.3, rel=1e-2)
    )


def test_an_e_f_0_held_past_its_bounds_is_kept():
    # The bounds bound μ(300 K), so a held E_F(0) past them (as a two-step fit's second step holds
    # the first step's result) is a valid start.
    _, request = _lightly_doped_n_type(
        {"fermi_energy": 36000.0, "band_offset_k": 30000.0}, held=("fermi_energy",)
    )
    result = registry.get("dpb").fit(request)
    assert result.status in ("converged", "not_determined")
    assert result.parameters["fermi_energy"] == 36000.0
    assert "fermi_energy" not in result.parameter_errors


def test_e_f_0_takes_its_error_from_every_parameter_it_depends_on():
    truth = {"m1": 0.8, "mass_ratio": 1.0, "band_offset_k": 3000.0, "fermi_energy": -500.0}
    _, fit = _one_band_vb_cb(truth, {})
    values = fit.start
    names = ("fermi_energy", "band_offset_k", "m1")
    errors = {"fermi_energy": 20.0, "band_offset_k": 50.0, "m1": 0.05}
    rho = 0.6
    correlations = ((1.0, rho, 0.0), (rho, 1.0, 0.0), (0.0, 0.0, 1.0))
    assessed = Identifiability(
        names,
        (1.0, 1.0, 1.0),
        False,
        "stated_errors_scaled_by_residuals",
        {},
        True,
        names,
        correlations,
        {n: ParameterIdentifiability("identified", (), e, 0.01) for n, e in errors.items()},
    )
    reported = fit.reported_identifiability(assessed, values)
    energy = fit.to_external(values)["fermi_energy"]

    def slope(name):
        h = 1e-3 * errors[name]
        up = fit.to_external(values | {name: values[name] + h})["fermi_energy"]
        down = fit.to_external(values | {name: values[name] - h})["fermi_energy"]
        return (up - down) / (2 * h) * errors[name]

    g = np.array([slope(n) for n in names])
    expected = float(np.sqrt(g @ np.asarray(correlations) @ g))
    found = reported.by_parameter["fermi_energy"]
    assert found.standard_error == pytest.approx(expected, rel=1e-4)
    # Judged on the distance to the nearest band edge, at least T_max.
    nearest = min(abs(energy), abs(energy - values["band_offset_k"]))
    assert found.relative_error == pytest.approx(expected / max(nearest, fit.energy_floor))
    # Its correlations are those of E_F(0), Σᵢ gᵢ Cᵢⱼ / σ, here with the offset.
    assert reported.correlations[0][1] == pytest.approx((g[0] * rho + g[1]) / expected, rel=1e-6)
    assert reported.correlations[1][2] == 0.0
    # The other parameters keep their assessment.
    assert reported.by_parameter["m1"] == assessed.by_parameter["m1"]


def test_e_f_0_is_not_determined_when_the_error_of_mu_spans_the_intrinsic_level():
    # VB + CB: E_F(0) jumps across the gap where the excess changes sign, so a μ(300 K) within 2σ
    # of the intrinsic level leaves n- or p-type open; with the type set by the sign of S, it
    # leaves open how small the excess is.
    truth = {"m1": 0.8, "mass_ratio": 1.0, "band_offset_k": 3000.0, "fermi_energy": -0.05}
    _, fit = _one_band_vb_cb(truth, {})
    values = fit.start
    names = ("fermi_energy",)

    def assessed(error):
        return Identifiability(
            names,
            (1.0,),
            False,
            "stated_errors_scaled_by_residuals",
            {},
            True,
            names,
            (),
            {"fermi_energy": ParameterIdentifiability("identified", (), error, 0.01)},
        )

    near = fit.reported_identifiability(assessed(5.0), values).by_parameter["fermi_energy"]
    assert near.identification == "not_determined"
    assert near.reasons == ("doping_level_undetermined",)
    assert near.standard_error is None
    fit.carrier_type, fit.carrier_type_from_s = None, False
    near = fit.reported_identifiability(assessed(5.0), values).by_parameter["fermi_energy"]
    assert near.reasons == ("doping_sign_undetermined",)
    tight = fit.reported_identifiability(assessed(1e-4), values).by_parameter["fermi_energy"]
    assert tight.identification != "not_determined"


def test_mu_300_keeps_its_error_where_it_spans_the_intrinsic_level():
    truth = {"m1": 0.8, "mass_ratio": 1.0, "band_offset_k": 3000.0, "fermi_energy": -0.05}
    _, fit = _one_band_vb_cb(truth, {})
    values = {**fit.start, "mu_300_k": 1500.0}
    fit.level = "mu_300_k"
    fit.carrier_type = "p"

    def reported(identification, error):
        found = ParameterIdentifiability(identification, (), error, error / 800.0)
        assessed = Identifiability(
            ("mu_300_k",),
            (1.0,),
            False,
            "stated_errors_scaled_by_residuals",
            {},
            True,
            ("mu_300_k",),
            (),
            {"mu_300_k": found},
        )
        return fit._potential_identifiability(assessed, values, found).by_parameter["mu_300_k"]

    open_level = reported("weakly_identified", 300.0)
    assert open_level.identification == "not_determined"
    assert open_level.reasons == ("doping_level_undetermined",)
    assert open_level.standard_error == 300.0
    assert open_level.relative_error == 300.0 / 800.0
    # An error the data do not bound is no size of anything.
    unbounded = reported("not_determined", 1e6)
    assert unbounded.identification == "not_determined"
    assert unbounded.standard_error is None


@pytest.mark.parametrize("configuration", ["cb_cb", "vb_cb", "vb_vb"])
def test_a_tiny_excess_comes_back_on_the_filled_side_of_its_band_edge(configuration):
    parameters = {"m1": 1.0, "mass_ratio": 1.0, "band_offset_k": 3000.0}
    sign = -1.0 if configuration == "vb_vb" else 1.0
    density = sign * 1e-12
    energy = fermi_energy_at_density(configuration, parameters, density, 1.0, 1.0)
    back = zero_temperature_density(
        configuration, parameters, energy, 1.0, 1.0, resolve_compensation=True
    )
    assert back == pytest.approx(density, rel=1e-9)


@pytest.mark.parametrize(
    ("seebeck", "carrier"),
    [
        ([120.0, 150.0, 170.0, 160.0], "p"),
        ([-80.0, -90.0, -60.0, -20.0], "n"),
        # Turns positive at the hot end, where carriers across the gap take over: the coolest
        # lobe is the extrinsic one, even where the later lobe is larger.
        ([-50.0, -60.0, -40.0, 20.0, 60.0, 90.0, 110.0, 120.0], "n"),
        # One noisy point of the other sign at T_min is no lobe.
        ([0.5, -40.0, -80.0, -120.0, -140.0, -150.0, -145.0, -130.0], "n"),
        # A coolest lobe of several points below the noise gives none, never the hotter lobe.
        ([-1.0, -2.0, 40.0, -30.0, 60.0, 10.0, 80.0, 30.0], None),
        ([0.0, 0.0, 0.0, 0.0], None),
        # Fewer than four points have no noise to judge a lobe by.
        ([1.0, -50.0, -80.0], None),
        ([], None),
    ],
)
def test_the_carrier_type_comes_from_the_coolest_lobe_of_s(seebeck, carrier):
    temperatures = np.linspace(300.0, 700.0, len(seebeck))[::-1]  # any order
    values = np.asarray(seebeck, dtype=float)[::-1]
    assert carrier_type_from_seebeck(temperatures, values) == carrier


def test_the_sign_of_s_sets_the_carrier_type_of_vb_cb():
    # n-type data (E_F(0) 500 K into the CB) from a p-type start: a μ(300 K) on the p side stands
    # for the same excess of electrons, so every trial is n-type and the fit ends n-type.
    truth = {"m1": 0.8, "mass_ratio": 1.0, "band_offset_k": 3000.0, "fermi_energy": 3500.0}
    request, fit = _one_band_vb_cb(truth, {"band_offset_k": 2000.0, "fermi_energy": -100.0})
    assert (fit.carrier_type, fit.carrier_type_from_s) == ("n", True)
    assert [s.label for s in fit.subsets()] == ["band 2 alone"]
    p_side = fit.to_internal(fit.start | {"fermi_energy": -100.0})
    excess = fit._excess(p_side)
    assert excess > 0
    folded = fit.to_external(p_side)["fermi_energy"]
    assert folded > fit.start["band_offset_k"] / 2
    # The fold is continuous: either side of the intrinsic μ(300 K) gives the same curves.
    near = fit.to_internal(fit.start | {"fermi_energy": folded})
    for q, curve in fit.predict(p_side).items():
        np.testing.assert_allclose(curve, fit.predict(near)[q], rtol=1e-6, err_msg=q)
    result = registry.get("dpb").fit(request)
    assert result.status in ("converged", "not_determined")
    assert result.parameters["fermi_energy"] > result.parameters["band_offset_k"] / 2


def test_a_weak_coolest_lobe_never_hands_the_type_to_a_hotter_one():
    # A three-point n lobe before a steep bipolar rise, unevenly spaced: the curvature of the
    # rise makes the noise as large as the lobe, so no type, never the hotter lobe's p.
    temperatures = [300.0, 320.0, 340.0, 500.0, 600.0, 700.0]
    assert (
        carrier_type_from_seebeck(temperatures, [-20.0, -25.0, -15.0, 60.0, 150.0, 200.0]) is None
    )
    # Uneven spacing alone is no noise: the same lobe before a straight rise sets n.
    assert carrier_type_from_seebeck(temperatures, [-20.0, -25.0, -15.0, 60.0, 100.0, 140.0]) == "n"


def test_interpolated_seebeck_sets_no_carrier_type():
    truth = {"m1": 0.8, "mass_ratio": 1.0, "band_offset_k": 3000.0, "fermi_energy": 3500.0}
    request, _ = _one_band_vb_cb(truth, {})
    request = replace(request, measured_points={q: 4 for q in request.measurements})
    fit_mode, _ = registry.get("dpb").mode_and_scattering(
        "dpb_s_rho_rh", "acPh", request.explicit_bands
    )
    free = [s.name for s in fit_mode.parameters if s.role == "fitted"]
    arrays = {q: (m.temperature_k, m.values) for q, m in request.measurements.items()}
    fit = _BandEngineFit(
        request,
        fit_mode,
        "acPh",
        dict(request.start),
        free,
        {n: request.bounds[n] for n in free},
        arrays,
    )
    assert (fit.carrier_type, fit.carrier_type_from_s) == (None, False)


def test_a_type_from_s_that_holds_the_fit_at_no_net_excess_is_dropped():
    # p-type (E_F(0) 200 K below the VB edge) with six times the electron weight: S is negative
    # from 400 K on, so the coolest lobe says n. With n the best fit sits at the fold, no net
    # excess, and the fit is done again without a carrier type, which finds the truth.
    mode_id = "dpb_s_rho"
    mode = explicit_dpb_description(True).fit_mode(mode_id)
    truth = default_start(mode) | {
        "band_offset_k": 1500.0,
        "fermi_energy": -200.0,
        "B": 6.0,
        "A": 4e4,
        "mass_ratio": 1.0,
    }
    temperatures = np.linspace(400.0, 700.0, 10)
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest(
                mode_id, truth, 400.0, 700.0, 10, "acPh", explicit_bands=ExplicitBands("vb_cb")
            )
        )
        .curves
    )
    data = {q: Measurement(temperatures, curves[CURVE_NAMES[q]]) for q in mode.quantities}
    assert carrier_type_from_seebeck(temperatures, data["seebeck"].values) == "n"
    bounds = {s.name: s.fit_bounds for s in mode.parameters if s.role == "fitted"}
    request = FitRequest(
        mode_id,
        data,
        default_start(mode),
        bounds,
        "acPh",
        1.0,
        1.0,
        explicit_bands=ExplicitBands("vb_cb"),
        relative_errors={q: 1e-3 for q in data},
        starts=4,
        budget_s=200.0,
        algorithm="fit-engine-v1",
    )
    result = registry.get("dpb").fit(request)
    assert result.parameters["fermi_energy"] == pytest.approx(-200.0, abs=1.0)
    assert result.parameters["band_offset_k"] == pytest.approx(1500.0, abs=1.0)
    assert result.diagnostics is not None
    assert "carrier type n from the sign of S dropped" in result.diagnostics.termination


def test_a_compensated_fit_reports_midgap_and_its_own_curves_at_low_t():
    # E_F(0) at midgap is exact compensation. The search holds μ(300 K); reported back, it must be
    # the same state: E_F(0) at midgap again, not on a band edge from a rounding residue of n − p,
    # with the same S where only that residue would show, at 50 K.
    settings = ExplicitBands("vb_cb")
    mode = explicit_dpb_description(True).fit_mode("dpb_s")
    low = np.array([50.0, 100.0, 300.0])
    for gap_k in np.round(np.arange(0.30, 0.61, 0.01), 2) / BOLTZMANN_EV_PER_K:
        point = default_start(mode) | {
            "m1": 1.0,
            "mass_ratio": 2.0,
            "band_offset_k": gap_k,
            "fermi_energy": gap_k / 2,
        }
        fit = _adapter("dpb_s", point, settings, "acPh", 1, 1, ["fermi_energy"])
        reported = fit.to_external(fit.to_internal(point))
        assert reported["fermi_energy"] == pytest.approx(gap_k / 2, rel=1e-12)
        before = evaluate(
            "dpb", "dpb_s", point, low, "acPh", band_2_degeneracy=1.0, explicit_bands=settings
        )
        after = evaluate(
            "dpb", "dpb_s", reported, low, "acPh", band_2_degeneracy=1.0, explicit_bands=settings
        )
        np.testing.assert_allclose(after["seebeck"], before["seebeck"], rtol=1e-9)

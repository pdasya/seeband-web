"""Fit redesign, phase 2: SPB and explicit DPB on `fit-engine-v1`, with the physics unchanged."""

import numpy as np
import pytest
from seeband_core import math_module as mm
from seeband_core.band_engine_fit import _BandEngineFit
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description, load_desktop_descriptions
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    FitStopped,
    Measurement,
)
from seeband_core.model_scales import default_start
from seeband_core.verified_fit import evaluate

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
    fit_mode, _ = model._mode_and_scattering(mode_id, scattering, settings)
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
    predicted = fit.predict(point)
    for q, values in found.items():
        _close(predicted[q], values, q)
    subset = {q: np.array([1, 4, 6]) for q in predicted}
    part = fit.predict(point, subset)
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
        "B": 1.2,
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
    import seeband_core.band_engine_fit as adapter

    calls = [0]
    real = adapter._evaluate_quantity

    def flaky(*args, **kwargs):
        calls[0] += 1
        if calls[0] > 3:
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(adapter, "_evaluate_quantity", flaky)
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

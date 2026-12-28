"""P36 (#282): three parabolic bands behind the model interface, and their fit on the engine."""

from dataclasses import replace

import numpy as np
import pytest
from seeband_core.band_composition import composition_curves
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.model_registry import _check
from seeband_core.parameter_status import parameter_statuses
from seeband_core.three_band_model import (
    FERMI_ENERGY_IN_GAP,
    NEAR_COINCIDENT_EDGES,
    ThreeBandModel,
    _EngineFit,
    composition_from,
)

MODEL = ThreeBandModel()
MIXED = BandStructure(("vb", "cb", "vb"), (2, 6, 3))
TRUE = {
    "fermi_energy": -200.0,
    "b2.edge_offset_k": 600.0,
    "b3.edge_offset_k": -400.0,
    "b1.mass_me": 1.2,
    "b2.mass_ratio": 0.7,
    "b3.mass_ratio": 1.5,
    "b2.weight": 1.0,
    "b3.weight": 1.0,
    "A": 5e4,
    "F": 200.0,
    "b1.crossover_ratio": 0.8,
    "b2.crossover_ratio": 1.2,
    "b3.crossover_ratio": 1.0,
}
QUANTITY_KEYS = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
T = np.linspace(100.0, 800.0, 15)
# One start and precise stated errors: a test of one refinement, not of the multistart.
ONE_START = {"starts": 0, "budget_s": 120.0}
PRECISE = {"seebeck": 1e-3, "resistivity": 1e-3, "hall": 1e-3}


def curves(fit_mode, kind="measured", scattering="acPh", parameters=TRUE, structure=MIXED):
    request = CurveRequest(
        fit_mode, parameters, 100.0, 800.0, 15, scattering, kind, band_structure=structure
    )
    return MODEL.calculate(request)


def measurements(fit_mode, parameters=TRUE, structure=MIXED, noise=0.0):
    found = curves(fit_mode, parameters=parameters, structure=structure).curves
    rng = np.random.default_rng(3)
    return {
        q: Measurement(T, found[k] * (1 + noise * rng.standard_normal(len(T))))
        for q, k in QUANTITY_KEYS.items()
        if k in found
    }


def test_the_description_passes_the_registry_checks_and_offers_ionized():
    description = MODEL.describe()
    _check(description)
    assert [m.id for m in description.fit_modes] == ["tpb_s", "tpb_s_rho", "tpb_s_rho_rh"]
    for mode in description.fit_modes:
        assert "ionized" in mode.scattering
    roles = {m.id: {p.name: p.role for p in m.parameters} for m in description.fit_modes}
    assert roles["tpb_s"]["b2.weight"] == "fixed"
    assert roles["tpb_s_rho"]["b2.weight"] == "fitted"
    assert roles["tpb_s_rho"]["b1.mass_me"] == "fixed"
    assert roles["tpb_s_rho_rh"]["b1.mass_me"] == "fitted"
    # S-only holds bᵢ and, with acPh + dis, rᵢ: one forward model in every mode.
    s_only = {p.name: p for p in description.fit_mode("tpb_s").parameters_for("acPhDis")}
    for name in ("b2.weight", "b3.weight", "b1.crossover_ratio", "b3.crossover_ratio"):
        assert s_only[name].role == "fixed", name
    with_rho = {p.name: p for p in description.fit_mode("tpb_s_rho").parameters_for("acPhDis")}
    assert with_rho["b2.weight"].fit_bounds == Bounds(0.1, 10)
    assert with_rho["b1.crossover_ratio"].fit_bounds == Bounds(0, 10)
    # Ionized impurities take the project owner's 0.1–10 too (2026-12-09), not 10⁻⁴–10⁴.
    for mode_id in ("tpb_s_rho", "tpb_s_rho_rh"):
        ionized = {p.name: p for p in description.fit_mode(mode_id).parameters_for("ionized")}
        for name in ("b2.weight", "b3.weight"):
            assert ionized[name].role == "fitted"
            assert ionized[name].fit_bounds == Bounds(0.1, 10)
            assert ionized[name].value_range.default == 1
        assert "A" in ionized and "F" not in ionized
    s_ionized = {p.name: p for p in description.fit_mode("tpb_s").parameters_for("ionized")}
    assert s_ionized["b2.weight"].role == "fixed"


def test_ionized_three_band_curves_are_finite_and_s_only_matches():
    with_rho = curves("tpb_s_rho", scattering="ionized").curves
    s_only = curves("tpb_s", scattering="ionized").curves
    assert np.isfinite(with_rho["resistivity_ohm_m"]).all()
    np.testing.assert_array_equal(s_only["seebeck_v_per_k"], with_rho["seebeck_v_per_k"])


def test_a_band_structure_with_three_bands_is_required():
    with pytest.raises(ValueError, match="three bands"):
        curves("tpb_s", structure=None)
    with pytest.raises(ValueError, match="three bands"):
        curves("tpb_s", structure=BandStructure(("vb", "cb"), (1, 1)))


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis"])
def test_every_curve_kind_comes_from_one_forward_calculation(scattering):
    fit_mode = MODEL.describe().fit_mode("tpb_s_rho_rh")
    composition = composition_from(MIXED, TRUE)
    amplitude = TRUE["F"] if scattering == "dis" else TRUE["A"]
    direct = composition_curves(composition, T, scattering, "s_rho_hall", amplitude)
    measured = curves("tpb_s_rho_rh", scattering=scattering).curves
    for q, key in QUANTITY_KEYS.items():
        np.testing.assert_array_equal(measured[key], direct[key], err_msg=q)
    by_band = curves("tpb_s_rho_rh", "seebeck_by_band", scattering).curves
    np.testing.assert_allclose(sum(by_band.values()), direct["seebeck_v_per_k"], rtol=1e-14)
    sigma = curves("tpb_s_rho_rh", "electrical_conductivity_by_band", scattering).curves
    np.testing.assert_allclose(
        sum(sigma.values()), direct["electrical_conductivity_s_per_m"], rtol=1e-14
    )
    carriers = curves("tpb_s_rho_rh", "carrier_concentration_by_band", scattering).curves
    signs = np.sign([np.mean(v) for v in carriers.values()])
    np.testing.assert_array_equal(signs, [-1, 1, -1])
    kappa = curves("tpb_s_rho_rh", "thermal_conductivity", scattering).curves
    lorenz = curves("tpb_s_rho_rh", "lorenz_number", scattering).curves
    np.testing.assert_allclose(
        kappa["thermal_conductivity_w_per_m_k"],
        direct["electrical_conductivity_s_per_m"] * lorenz["lorenz_number_w_ohm_per_k2"] * T,
        rtol=1e-14,
    )
    for kind in fit_mode.curve_kinds:
        assert all(
            np.isfinite(v).all() for v in curves("tpb_s_rho_rh", kind, scattering).curves.values()
        )


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
def test_the_bipolar_curves_are_the_spread_of_band_seebeck(scattering):
    """#312: κ_bip = (ΣwᵢSᵢ² − S²)σT, from the public by-band curves; L_bip is not reported.

    `seebeck_by_band` gives wᵢSᵢ and `electrical_conductivity_by_band` σᵢ, so ΣwᵢSᵢ² =
    Σ(wᵢSᵢ)²/wᵢ. For two bands this is Price's w₁w₂(S₁ − S₂)².
    """
    weighted = np.array(list(curves("tpb_s_rho", "seebeck_by_band", scattering).curves.values()))
    sigma = np.array(
        list(curves("tpb_s_rho", "electrical_conductivity_by_band", scattering).curves.values())
    )
    w = sigma / sigma.sum(axis=0)
    s = weighted.sum(axis=0)
    expected = (np.sum(weighted**2 / w, axis=0) - s**2) * sigma.sum(axis=0) * T
    assert (
        "lorenz_number_bipolar_w_ohm_per_k2"
        not in curves("tpb_s_rho", "lorenz_number", scattering).curves
    )
    kappa = curves("tpb_s_rho", "thermal_conductivity", scattering).curves
    np.testing.assert_allclose(
        kappa["thermal_conductivity_bipolar_w_per_m_k"], expected, rtol=1e-8, atol=1e-12
    )


def test_s_only_offers_its_curves_and_refuses_the_others():
    measured = curves("tpb_s").curves
    assert list(measured) == ["seebeck_v_per_k"]
    with pytest.raises(ValueError, match="has no curve"):
        curves("tpb_s", "electrical_conductivity")


def test_the_band_diagram_draws_three_bands_and_the_fermi_energy():
    result = MODEL.band_diagram(BandDiagramRequest("tpb_s", TRUE, band_structure=MIXED))
    assert set(result.curves) == {
        "band_1_energy_k",
        "band_2_energy_k",
        "band_3_energy_k",
        "fermi_energy_k",
    }
    middle = len(result.wavevector_nm_inv) // 2
    assert result.curves["band_2_energy_k"][middle] == pytest.approx(600.0)
    assert result.curves["band_3_energy_k"][middle] == pytest.approx(-400.0)
    # VB curves down, CB up.
    assert result.curves["band_1_energy_k"][0] < 0 < result.curves["band_2_energy_k"][0] - 600
    assert result.reference_mass_assumed


FREE_BOUNDS = {
    "fermi_energy": Bounds(-1000, 1000),
    "b2.edge_offset_k": Bounds(-3000, 3000),
    "b3.edge_offset_k": Bounds(-3000, 3000),
    "b1.mass_me": Bounds(0.1, 10),
    "b2.mass_ratio": Bounds(0.05, 20),
    "b3.mass_ratio": Bounds(0.05, 20),
    "A": Bounds(1e3, 1e6),
}


def test_the_joint_fit_recovers_synthetic_parameters_with_hall():
    start = TRUE | {
        "fermi_energy": -150.0,
        "b2.edge_offset_k": 500.0,
        "b3.edge_offset_k": -300.0,
        "b1.mass_me": 1.0,
        "b2.mass_ratio": 1.0,
        "b3.mass_ratio": 1.0,
        "A": 3e4,
    }
    request = FitRequest(
        "tpb_s_rho_rh",
        measurements("tpb_s_rho_rh"),
        {k: v for k, v in start.items() if not k.endswith("crossover_ratio") and k != "F"},
        FREE_BOUNDS,
        "acPh",
        held=frozenset({"b2.weight", "b3.weight"}),
        band_structure=MIXED,
        relative_errors=PRECISE,
        **ONE_START,
    )
    result = MODEL.fit(request)
    assert result.status == "converged"
    assert result.algorithm == "fit-engine-v1"
    for name in FREE_BOUNDS:
        assert result.parameters[name] == pytest.approx(TRUE[name], rel=1e-8, abs=1e-6), name
        assert result.parameter_status[name] == "estimated"
        assert result.parameter_errors[name] > 0
    engine = result.diagnostics.engine
    assert engine.error_model == "relative" and engine.errors == PRECISE
    assert engine.chi2 < 1e-12 and engine.dof == 45 - len(FREE_BOUNDS)
    assert result.parameter_status["b2.weight"] == "held"
    assert result.diagnostics is not None
    assert result.diagnostics.identifiability is not None
    assert not result.diagnostics.identifiability.rank_deficient


def test_an_ionized_joint_fit_recovers_synthetic_parameters_with_wide_weights():
    # Equal impurities: bᵢ = Mᵢ². The weights are free within the ionized default bounds.
    truth = TRUE | {"b2.weight": 0.7**2, "b3.weight": 1.5**2}
    found = MODEL.calculate(
        CurveRequest("tpb_s_rho_rh", truth, 100.0, 800.0, 15, "ionized", band_structure=MIXED)
    ).curves
    data = {q: Measurement(T, found[k]) for q, k in QUANTITY_KEYS.items()}
    bounds = FREE_BOUNDS | {"b2.weight": Bounds(1e-4, 1e4), "b3.weight": Bounds(1e-4, 1e4)}
    start = {k: v for k, v in truth.items() if not k.endswith("crossover_ratio") and k != "F"}
    start |= {"fermi_energy": -180.0, "b2.mass_ratio": 0.8, "b2.weight": 1.0, "b3.weight": 1.0}
    request = FitRequest("tpb_s_rho_rh", data, start, bounds, "ionized", band_structure=MIXED)
    result = MODEL.fit(request)
    assert result.status in ("converged", "not_determined"), result.message
    predicted = MODEL.calculate(
        CurveRequest(
            "tpb_s_rho_rh", result.parameters, 100.0, 800.0, 15, "ionized", band_structure=MIXED
        )
    ).curves
    for q, k in QUANTITY_KEYS.items():
        np.testing.assert_allclose(predicted[k], found[k], rtol=1e-6, err_msg=q)
    assert result.at_bounds == ()
    # MIXED's valence bands have 2 and 3 valleys, so the truth has an exact valley twin, which the
    # data cannot tell from it; which one wins depends on which starts the budget refines.
    mode = MODEL.describe().fit_mode("tpb_s_rho_rh")
    fit = _EngineFit(
        request,
        mode,
        "ionized",
        dict(start),
        list(bounds),
        bounds,
        {q: (m.temperature_k, m.values) for q, m in data.items()},
    )
    point = dict(start) | {k: v for k, v in truth.items() if k in start}
    labellings = [point, *fit.valley_twins(point)]
    nearest = min(
        labellings, key=lambda p: abs(p["fermi_energy"] - result.parameters["fermi_energy"])
    )
    for name in bounds:
        assert result.parameters[name] == pytest.approx(nearest[name], rel=1e-6), name


def test_a_fit_on_an_exact_flat_direction_is_not_reported_as_converged():
    """CB×3 at one edge, Hall, with m₁, M₂ and b₂ free: the direction of TDD §6.1 is exact."""
    structure = BandStructure(("cb", "cb", "cb"), (2, 3, 1))
    truth = TRUE | {
        "fermi_energy": 700.0,
        "b2.edge_offset_k": 0.0,
        "b3.edge_offset_k": 0.0,
        "b1.mass_me": 1.0,
        "b2.mass_ratio": 1.4,
        "b3.mass_ratio": 2.0,
        "A": 1e5,
    }
    truth = {k: v for k, v in truth.items() if not k.endswith("crossover_ratio") and k != "F"}
    data = measurements("tpb_s_rho_rh", truth, structure, noise=1e-3)
    free = {
        "b1.mass_me": Bounds(0.1, 10),
        "b2.mass_ratio": Bounds(0.05, 20),
        "b2.weight": Bounds(0.5, 2),
    }
    request = FitRequest(
        "tpb_s_rho_rh",
        data,
        truth | {"b1.mass_me": 0.9, "b2.mass_ratio": 1.2, "b2.weight": 1.05},
        free,
        "acPh",
        held=frozenset(set(truth) - set(free)),
        band_structure=structure,
        relative_errors=PRECISE,
        **ONE_START,
    )
    result = MODEL.fit(request)
    assert result.status == "not_determined"
    assert result.message == "Parameters not uniquely determined"
    assert "not_determined" in {result.parameter_status[n] for n in free}
    assert NEAR_COINCIDENT_EDGES in result.known_issues


@pytest.mark.parametrize(
    "change, message",
    [
        ({"bounds": {}}, "Choose fit bounds"),
        ({"held": frozenset({"b1.mass_me"})}, "does not fit"),
        ({"measurements": {}}, "needs seebeck"),
        ({"start": TRUE | {"b2.mass_ratio": 50.0}}, "within its bounds"),
    ],
)
def test_invalid_fit_requests_are_refused(change, message):
    base = dict(
        fit_mode="tpb_s_rho",
        measurements=measurements("tpb_s_rho"),
        start={k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"},
        bounds={
            "fermi_energy": Bounds(-1000, 1000),
            "b2.edge_offset_k": Bounds(-3000, 3000),
            "b3.edge_offset_k": Bounds(-3000, 3000),
            "b2.mass_ratio": Bounds(0.05, 20),
            "b3.mass_ratio": Bounds(0.05, 20),
            "b2.weight": Bounds(0.5, 2),
            "b3.weight": Bounds(0.5, 2),
            "A": Bounds(1e3, 1e6),
        },
        scattering="acPh",
        band_structure=MIXED,
    )
    base |= change
    with pytest.raises(ValueError, match=message):
        MODEL.fit(FitRequest(**base))


def test_a_start_outside_the_model_fails_without_values_from_the_fit():
    structure = BandStructure(("cb", "cb", "cb"), (1, 1, 1))
    start = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    start |= {"fermi_energy": -900.0, "b2.edge_offset_k": 100.0, "b3.edge_offset_k": 200.0}
    del start["A"]
    data = measurements("tpb_s", TRUE | {"fermi_energy": 300.0}, structure)
    request = FitRequest(
        "tpb_s",
        data,
        start,
        {"fermi_energy": Bounds(-1000, 1000), "b2.mass_ratio": Bounds(0.05, 20)},
        "acPh",
        held=frozenset({"b2.edge_offset_k", "b3.edge_offset_k", "b3.mass_ratio"}),
        band_structure=structure,
        **ONE_START,
    )
    result = MODEL.fit(request)
    assert result.status == "failed"
    assert result.parameters == start


def test_a_trial_outside_the_model_never_wins_over_large_residuals():
    """Numerics review of #330: with R_H residuals far above 1e6, a fixed penalty was cheaper than
    the start, so the solver stepped out of the model and the fit failed from a valid start."""
    structure = BandStructure(("cb", "cb", "cb"), (1, 1, 1))
    truth = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    truth |= {"fermi_energy": 3.0, "b2.edge_offset_k": 400.0, "b3.edge_offset_k": 900.0}
    free = {
        "fermi_energy": Bounds(-1000, 1000),
        "A": Bounds(1e3, 1e6),
        "b2.mass_ratio": Bounds(0.05, 20),
    }
    request = FitRequest(
        "tpb_s_rho_rh",
        measurements("tpb_s_rho_rh", truth, structure, noise=1e-3),
        truth | {"fermi_energy": 200.0, "A": 2e4},
        free,
        "acPh",
        held=frozenset(set(truth) - set(free)),
        band_structure=structure,
        **ONE_START,
    )
    result = MODEL.fit(request)
    assert result.status != "failed"
    assert result.parameters["fermi_energy"] == pytest.approx(3.0, abs=5.0)


def test_a_parameter_at_a_bound_of_zero_is_reported_at_its_bound():
    start = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    # b₃ = 0 in truth, and its lower bound is 0: the fit ends on that bound.
    truth = start | {"b3.weight": 0.0}
    request = FitRequest(
        "tpb_s_rho",
        measurements("tpb_s_rho", truth),
        start,
        {"b3.weight": Bounds(0.0, 2.0)},
        "acPh",
        held=frozenset(
            {
                "fermi_energy",
                "b2.edge_offset_k",
                "b3.edge_offset_k",
                "b2.mass_ratio",
                "b3.mass_ratio",
                "b2.weight",
                "A",
            }
        ),
        band_structure=MIXED,
        **ONE_START,
    )
    result = MODEL.fit(request)
    assert result.status == "converged"
    assert result.at_bounds == ("b3.weight",)
    # The data are fitted exactly on the bound, so it holds the fit from nothing better (#325).
    assert result.diagnostics.bound_limited == ()
    assert result.parameter_status["b3.weight"] == "at_bound"


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis"])
def test_s_only_gives_the_seebeck_of_the_modes_with_rho(scattering):
    """One set of parameters gives one S(T), whatever the mode (review of #330)."""
    parameters = TRUE | {"b2.weight": 1.7, "b3.weight": 0.4}
    parameters |= {"b1.crossover_ratio": 0.0, "b2.crossover_ratio": 0.1}
    s_only = curves("tpb_s", scattering=scattering, parameters=parameters).curves
    with_rho = curves("tpb_s_rho", scattering=scattering, parameters=parameters).curves
    np.testing.assert_allclose(
        s_only["seebeck_v_per_k"], with_rho["seebeck_v_per_k"], rtol=1e-13, atol=0
    )


def test_a_crossover_ratio_of_zero_is_pure_acoustic_scattering():
    pure = curves("tpb_s_rho", scattering="acPh").curves
    zero = TRUE | {f"b{i}.crossover_ratio": 0.0 for i in (1, 2, 3)}
    mixed = curves("tpb_s_rho", scattering="acPhDis", parameters=zero).curves
    for key in ("seebeck_v_per_k", "resistivity_ohm_m"):
        np.testing.assert_allclose(mixed[key], pure[key], rtol=1e-13, atol=0)


def test_the_error_model_weighs_the_quantities_and_is_reported():
    data = measurements("tpb_s_rho", noise=1e-2)
    start = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    free = {"fermi_energy": Bounds(-1000, 1000), "A": Bounds(1e3, 1e6)}
    held = frozenset({"b2.edge_offset_k", "b3.edge_offset_k", "b2.mass_ratio", "b3.mass_ratio"})
    held |= {"b2.weight", "b3.weight"}

    def fit(**errors):
        request = FitRequest(
            "tpb_s_rho",
            data,
            start,
            free,
            "acPh",
            held=held,
            band_structure=MIXED,
            **ONE_START,
            **errors,
        )
        return MODEL.fit(request)

    default = fit()
    explicit = fit(relative_errors={"seebeck": 0.05, "resistivity": 0.05})
    assert default.parameters == explicit.parameters
    engine = default.diagnostics.engine
    assert engine.error_model == "relative"
    assert engine.errors == {"seebeck": 0.05, "resistivity": 0.05}
    objectives = default.diagnostics.objectives
    assert objectives["joint"] == pytest.approx(objectives["seebeck"] + objectives["resistivity"])
    assert engine.chi2 == pytest.approx(objectives["joint"])
    assert set(engine.adequacy) == {"seebeck", "resistivity"}
    # Trusting ρ 100 times less moves the fit towards S.
    loose = fit(relative_errors={"resistivity": 5.0})
    assert loose.parameters != default.parameters
    loose_s = loose.diagnostics.residuals["seebeck"].rmse
    assert loose_s <= default.diagnostics.residuals["seebeck"].rmse
    absolute = fit(error_scales={"seebeck": 1e-6, "resistivity": 1e-8})
    assert absolute.diagnostics.engine.error_model == "absolute"
    with pytest.raises(ValueError, match="finite and positive"):
        fit(relative_errors={"seebeck": 0.0})
    with pytest.raises(ValueError, match="absolute error for"):
        fit(error_scales={"seebeck": 1e-6})
    with pytest.raises(ValueError, match="not both"):
        fit(error_scales={"seebeck": 1e-6, "resistivity": 1e-8}, relative_errors={"seebeck": 0.1})


def _engine_fit(structure, fit_mode="tpb_s_rho_rh", scattering="acPh"):
    data = measurements(fit_mode, structure=structure)
    mode = MODEL.describe().fit_mode(fit_mode)
    start = {s.name: s.value_range.default for s in mode.parameters} | TRUE
    free = [s.name for s in mode.parameters_for(scattering) if s.role == "fitted"]
    request = FitRequest(fit_mode, data, start, {}, scattering, band_structure=structure)
    return _EngineFit(
        request,
        mode,
        scattering,
        start,
        free,
        {s.name: s.fit_bounds for s in mode.parameters_for(scattering) if s.role == "fitted"},
        {q: (m.temperature_k, m.values) for q, m in data.items()},
    )


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis"])
def test_bands_of_one_class_are_relabelled_exactly_with_the_one_nearest_the_gap_first(scattering):
    """D5: VB₁ and VB₃ of the same valley count are exact twins; the canonical order puts the
    higher valence edge first, so a fit that finds the twin reports one labelling."""
    structure = BandStructure(("vb", "cb", "vb"), (2, 6, 2))
    fit = _engine_fit(structure, scattering=scattering)
    twin = TRUE | {"b3.edge_offset_k": 350.0, "b3.mass_ratio": 1.8, "b3.weight": 0.6}
    mapped = fit.canonical(twin)
    assert mapped is not twin
    assert mapped["b3.edge_offset_k"] == pytest.approx(-350.0)
    assert mapped["fermi_energy"] == pytest.approx(TRUE["fermi_energy"] - 350.0)
    assert mapped["b1.mass_me"] == pytest.approx(TRUE["b1.mass_me"] * 1.8)
    assert mapped["b3.mass_ratio"] == pytest.approx(1 / 1.8)
    for q, y in fit.predict(twin).items():
        np.testing.assert_allclose(fit.predict(mapped)[q], y, rtol=1e-9, atol=0)
    # Already canonical: unchanged.
    assert fit.canonical(TRUE) is TRUE


def test_bands_of_different_valley_counts_are_never_relabelled():
    fit = _engine_fit(MIXED)
    twin = TRUE | {"b3.edge_offset_k": 350.0}
    assert fit.canonical(twin) is twin


def test_a_fit_that_runs_out_of_budget_returns_its_best_point_and_says_so():
    start = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    request = FitRequest(
        "tpb_s_rho_rh",
        measurements("tpb_s_rho_rh"),
        start | {"fermi_energy": -150.0, "A": 3e4},
        FREE_BOUNDS,
        "acPh",
        held=frozenset({"b2.weight", "b3.weight"}),
        band_structure=MIXED,
        # Short enough that the first refinement is cut even with the compiled μ(T).
        budget_s=0.01,
    )
    result = MODEL.fit(request)
    assert result.status == "budget_reached"
    assert result.message == "The time budget ran out; this is the best point reached"
    engine = result.diagnostics.engine
    assert engine.budget_s == 0.01 and engine.elapsed_s < 30
    assert engine.starts_requested == 9
    assert engine.starts_not_reached > 0
    assert {result.parameter_status[n] for n in FREE_BOUNDS} <= {"not_assessed", "at_bound"}


# MIXED's VB edges are 0 and −400 K and its CB edge +600 K: E_F in [0, 600] K fills no band.
IN_GAP = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
IN_GAP = IN_GAP | {"fermi_energy": 100.0}


@pytest.mark.parametrize(
    "energy, flagged", [(0.0, True), (300.0, True), (600.0, True), (-1.0, False), (601.0, False)]
)
def test_a_fermi_energy_that_fills_no_band_is_flagged(energy, flagged):
    result = curves("tpb_s_rho", parameters=TRUE | {"fermi_energy": energy})
    assert (FERMI_ENERGY_IN_GAP in result.known_issues) is flagged


def test_curves_do_not_depend_on_a_fermi_energy_in_the_gap():
    low = curves("tpb_s_rho_rh", parameters=TRUE | {"fermi_energy": 1.0}).curves
    high = curves("tpb_s_rho_rh", parameters=TRUE | {"fermi_energy": 599.0}).curves
    for key in QUANTITY_KEYS.values():
        np.testing.assert_allclose(low[key], high[key], rtol=1e-12, atol=0)


def test_one_type_of_band_never_has_a_fermi_energy_in_a_gap():
    structure = BandStructure(("vb", "vb", "vb"), (1, 1, 1))
    parameters = TRUE | {"fermi_energy": -100.0, "b2.edge_offset_k": -300.0}
    result = curves("tpb_s_rho", parameters=parameters, structure=structure)
    assert FERMI_ENERGY_IN_GAP not in result.known_issues


def test_a_fitted_fermi_energy_in_the_gap_is_not_determined():
    request = FitRequest(
        "tpb_s_rho",
        measurements("tpb_s_rho", IN_GAP),
        IN_GAP | {"fermi_energy": 250.0, "A": 4e4},
        {"fermi_energy": Bounds(50, 550), "A": Bounds(1e3, 1e6)},
        "acPh",
        held=frozenset(set(IN_GAP) - {"fermi_energy", "A", "b1.mass_me"}),
        band_structure=MIXED,
        **ONE_START,
    )
    result = MODEL.fit(request)
    assert result.status == "not_determined"
    assert result.parameter_status["fermi_energy"] == "not_determined"
    assert FERMI_ENERGY_IN_GAP in result.known_issues
    assert result.parameters["A"] == pytest.approx(IN_GAP["A"], rel=1e-6)


def test_a_joint_fit_with_no_spare_points_assesses_nothing():
    """The joint fit has no stages, so all its points are weighed against all its free ones."""
    mode = MODEL.describe().fit_mode("tpb_s")
    start = {s.name: s.value_range.default for s in mode.parameters}
    free = {"fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k"}
    held = {s.name for s in mode.parameters if s.role == "fitted"} - free

    def statuses(points):
        return parameter_statuses(
            mode,
            "acPh",
            start,
            start | {n: start[n] + 7.0 for n in free},
            status="converged",
            held=held,
            at_bounds=(),
            undetermined=(),
            reached=None,
            points={"seebeck": points},
        )

    assert {statuses(3)[n] for n in free} == {"not_assessed"}
    assert {statuses(4)[n] for n in free} == {"estimated"}


def test_an_in_gap_fermi_energy_is_not_determined_whatever_the_fit_status():
    """As DPB's: the plateau is exact, so even a stalled fit can say that E_F is not determined."""
    mode = MODEL.describe().fit_mode("tpb_s_rho")
    start = {s.name: s.value_range.default for s in mode.parameters}
    found = parameter_statuses(
        mode,
        "acPh",
        start,
        start | {"fermi_energy": 300.0, "A": 5e4},
        status="stalled",
        held=(),
        at_bounds=(),
        undetermined=(),
        reached=None,
        points={"seebeck": 20, "resistivity": 20},
        fermi_energy_in_gap_of_bands=True,
    )
    assert found["fermi_energy"] == "not_determined"
    assert found["A"] == "not_assessed"


def test_reusing_mu_for_a_change_of_weight_or_amplitude_gives_the_same_curves_to_the_bit():
    cached = _engine_fit(MIXED, scattering="acPhDis")
    point = TRUE | {"b1.crossover_ratio": 0.4, "b2.crossover_ratio": 1.1, "b3.crossover_ratio": 0.2}
    cached.predict(point)
    for change in (
        {"b2.weight": TRUE["b2.weight"] * 1.3},
        {"A": TRUE["A"] * 0.7},
        {"b3.crossover_ratio": 0.9},
    ):
        moved = point | change
        reused = cached.predict(moved)
        fresh = _engine_fit(MIXED, scattering="acPhDis").predict(moved)
        assert reused.keys() == fresh.keys()
        for q in fresh:
            np.testing.assert_array_equal(reused[q], fresh[q])
    assert len(cached._potentials) == 1


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis"])
def test_two_valence_bands_of_different_valley_counts_have_an_exact_twin(scattering):
    """MIXED's VBs have 2 and 3 valleys: only N^(2/3)·m and the prefactor enter, so swapping
    which edge carries the 3 valleys gives the same curves."""
    fit = _engine_fit(MIXED, scattering=scattering)
    point = {k: v for k, v in TRUE.items() if k in fit.start} | {
        k: v for k, v in TRUE.items() if k.endswith("crossover_ratio") and scattering == "acPhDis"
    }
    point = dict(fit.start) | point
    (twin,) = fit.valley_twins(point)
    assert twin["b3.edge_offset_k"] == pytest.approx(-point["b3.edge_offset_k"])
    assert twin["fermi_energy"] == pytest.approx(point["fermi_energy"] - point["b3.edge_offset_k"])
    assert twin["b1.mass_me"] == pytest.approx(
        point["b1.mass_me"] * point["b3.mass_ratio"] * (3 / 2) ** (2 / 3)
    )
    before, after = fit.predict(point), fit.predict(twin)
    for q in before:
        np.testing.assert_allclose(after[q], before[q], rtol=1e-12)


def test_three_valence_bands_of_three_valley_counts_have_every_permutation_as_a_twin():
    """With valleys (1, 2, 3) every one of the 5 non-identity orders, the two 3-cycles included,
    changes which edge carries which valley count, and each gives the same curves."""
    structure = BandStructure(("vb", "vb", "vb"), (1, 2, 3))
    fit = _engine_fit(structure, fit_mode="tpb_s_rho", scattering="dis")
    point = dict(fit.start) | {"b2.edge_offset_k": -250.0, "b3.edge_offset_k": -500.0}
    twins = fit.valley_twins(point)
    assert len(twins) == 5
    before = fit.predict(point)
    for twin in twins:
        after = fit.predict(twin)
        for q in before:
            np.testing.assert_allclose(after[q], before[q], rtol=1e-12)


def test_the_fermi_energy_reaches_every_band_like_explicit_dpb():
    # E_F is measured from band 1, so it must reach any band in the offset range; ±3000 K clipped
    # degenerate samples such as SnTe, about 0.5 eV into the valence band. Both span ±3 eV (D36).
    from seeband_core.constants import BOLTZMANN_EV_PER_K
    from seeband_core.model_descriptions import EXPLICIT_FERMI_ENERGY_LIMIT_K

    limit = EXPLICIT_FERMI_ENERGY_LIMIT_K
    assert limit * BOLTZMANN_EV_PER_K == pytest.approx(3.0)
    for mode in MODEL.describe().fit_modes:
        spec = next(p for p in mode.parameters if p.name == "fermi_energy")
        assert (spec.fit_bounds.lower, spec.fit_bounds.upper) == (-limit, limit)
        for name in ("b2.edge_offset_k", "b3.edge_offset_k"):
            edge = next(p for p in mode.parameters if p.name == name)
            assert (edge.fit_bounds.lower, edge.fit_bounds.upper) == (-limit, limit)


def _engine_fit_of(request):
    mode = MODEL.describe().fit_mode(request.fit_mode)
    free = [n for n in request.bounds if n not in request.held]
    return _EngineFit(
        request,
        mode,
        request.scattering,
        dict(request.start),
        free,
        {n: request.bounds[n] for n in free},
        {q: (m.temperature_k, m.values) for q, m in request.measurements.items()},
    )


def test_the_two_band_subsets_move_one_band_out_of_reach_and_hold_it():
    start = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    request = FitRequest(
        "tpb_s_rho_rh",
        measurements("tpb_s_rho_rh"),
        start,
        FREE_BOUNDS
        | {
            "fermi_energy": Bounds(-38000, 38000),
            "b2.edge_offset_k": Bounds(-35000, 35000),
            "b3.edge_offset_k": Bounds(-35000, 35000),
        },
        "acPh",
        held=frozenset({"b2.weight", "b3.weight"}),
        band_structure=MIXED,
    )
    fit = _engine_fit_of(request)
    subsets = fit.subsets()
    assert [s.label for s in subsets] == ["without band 2", "without band 3", "band 1 alone"]
    t_max = float(T.max())
    alone = subsets[2]
    assert not {"b2.edge_offset_k", "b3.edge_offset_k", "b2.mass_ratio", "b3.mass_ratio"} & set(
        alone.free
    )
    assert alone.start["b2.edge_offset_k"] == subsets[0].start["b2.edge_offset_k"]
    assert alone.start["b3.edge_offset_k"] == subsets[1].start["b3.edge_offset_k"]
    for j, subset in zip((2, 3), subsets[:2], strict=True):
        band = {f"b{j}.edge_offset_k", f"b{j}.mass_ratio", f"b{j}.weight"}
        assert not band & set(subset.free)
        sign = 1 if MIXED.types[j - 1] == "cb" else -1
        far = subset.start[f"b{j}.edge_offset_k"] - start["fermi_energy"]
        assert sign * far == pytest.approx(30 * t_max)
        # Out of reach: the band's share is below e^-30; what differs is the fast forward model's
        # own accuracy (about 1e-9, `_EngineFit.fine_tolerance`).
        with_band = fit.predict(subset.start | {f"b{j}.edge_offset_k": sign * 2e5})
        without = fit.predict(subset.start)
        for q in without:
            np.testing.assert_allclose(without[q], with_band[q], rtol=1e-8)
    # Band 1 alone: both bands out of reach leave band 1's own curves.
    further = fit.predict(alone.start | {"b2.edge_offset_k": 2e5, "b3.edge_offset_k": -2e5})
    alone_curves = fit.predict(alone.start)
    for q in alone_curves:
        np.testing.assert_allclose(alone_curves[q], further[q], rtol=1e-8)
    # A held offset, or one whose bounds cannot reach far enough, gives no subset.
    held = _engine_fit_of(replace(request, held=request.held | {"b2.edge_offset_k"}))
    assert len(held.subsets()) == 1
    near = _engine_fit_of(
        replace(request, bounds=request.bounds | {"b3.edge_offset_k": Bounds(-3000, 3000)})
    )
    assert [s.start["b3.edge_offset_k"] for s in near.subsets()] == [start["b3.edge_offset_k"]]


def test_a_three_band_fit_is_never_worse_than_its_two_band_subset():
    # VB + VB data with a declared CB: the subset that moves the CB away fits them exactly, and its
    # solution starts the three-band fit, which therefore ends no worse. From this start alone,
    # with band 3 above band 1, the refinement ends at χ² ≈ 800 (checked with no subsets).
    structure = BandStructure(("vb", "cb", "vb"), (4, 4, 12))
    truth = {
        "fermi_energy": -400.0,
        "b2.edge_offset_k": 30 * 800.0 - 400.0,
        "b3.edge_offset_k": -1500.0,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 1.0,
        "b3.mass_ratio": 5.0,
        "b2.weight": 1.0,
        "b3.weight": 1.0,
        "A": 4e4,
    }
    data = measurements("tpb_s_rho_rh", truth, structure)
    start = truth | {
        "fermi_energy": -100.0,
        "b2.edge_offset_k": 2000.0,
        "b3.edge_offset_k": 1500.0,
        "b1.mass_me": 1.0,
        "b3.mass_ratio": 1.0,
        "A": 1e4,
    }
    bounds = {
        "fermi_energy": Bounds(-38000, 38000),
        "b2.edge_offset_k": Bounds(-35000, 35000),
        "b3.edge_offset_k": Bounds(-35000, 35000),
        "b1.mass_me": Bounds(0.01, 100),
        "b2.mass_ratio": Bounds(0.01, 100),
        "b3.mass_ratio": Bounds(0.01, 100),
        "A": Bounds(1e2, 1e6),
    }
    request = FitRequest(
        "tpb_s_rho_rh",
        data,
        start,
        bounds,
        "acPh",
        held=frozenset({"b2.weight", "b3.weight"}),
        band_structure=structure,
        relative_errors=PRECISE,
        starts=0,
        budget_s=120.0,
    )
    result = MODEL.fit(request)
    assert result.diagnostics is not None and result.diagnostics.engine is not None
    assert result.diagnostics.engine.chi2 < 1e-6


def test_a_band_1_the_curves_do_not_see_leaves_what_is_measured_from_it_not_determined():
    # Only CB3 carries anything, 27000 K above both VBs: m₁ × 2, M₃ / 2, b₃ / 2 leave every curve
    # unchanged, so the masses, weights and energies measured from band 1 are not determined.
    structure = BandStructure(("vb", "vb", "cb"), (1, 1, 1))
    truth = {
        "fermi_energy": 27000.0,
        "b2.edge_offset_k": -1000.0,
        "b3.edge_offset_k": 26500.0,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 1.0,
        "b3.mass_ratio": 1.0,
        "b2.weight": 1.0,
        "b3.weight": 1.0,
        "A": 4e4,
    }
    bounds = {
        "fermi_energy": Bounds(-38000, 38000),
        "b2.edge_offset_k": Bounds(-35000, 35000),
        "b3.edge_offset_k": Bounds(-35000, 35000),
        "b1.mass_me": Bounds(0.01, 100),
        "b2.mass_ratio": Bounds(0.01, 100),
        "b3.mass_ratio": Bounds(0.01, 100),
        "b2.weight": Bounds(0.1, 10),
        "b3.weight": Bounds(0.1, 10),
        "A": Bounds(1e2, 1e7),
    }
    data = measurements("tpb_s_rho_rh", truth, structure)
    start = truth | {"A": 2e4, "b3.weight": 2.0, "b1.mass_me": 0.5}
    request = FitRequest(
        "tpb_s_rho_rh",
        data,
        start,
        bounds,
        "acPh",
        band_structure=structure,
        starts=0,
        budget_s=60.0,
    )
    result = MODEL.fit(request)
    for name in ("fermi_energy", "b1.mass_me", "b3.mass_ratio", "b3.weight", "A"):
        assert result.parameter_status[name] == "not_determined", name


def test_the_iteration_feed_keeps_each_run_apart_and_counts_on():
    start = {k: v for k, v in TRUE.items() if not k.endswith("crossover_ratio") and k != "F"}
    bounds = FREE_BOUNDS | {
        "fermi_energy": Bounds(-38000, 38000),
        "b2.edge_offset_k": Bounds(-35000, 35000),
        "b3.edge_offset_k": Bounds(-35000, 35000),
    }
    request = FitRequest(
        "tpb_s_rho_rh",
        measurements("tpb_s_rho_rh", noise=0.01),
        start | {"A": 2e4},
        bounds,
        "acPh",
        held=frozenset({"b2.weight", "b3.weight"}),
        band_structure=MIXED,
        starts=2,
        budget_s=60.0,
    )
    updates = []
    MODEL.fit(request, updates.append)
    labels = ("without band 2", "without band 3", "band 1 alone")
    subset = [u for u in updates if u.start and u.start.startswith(labels)]
    assert subset and all(u.stage == "quick" for u in subset)
    assert {u.start.split(":")[0] for u in subset} == set(labels)
    # A subset's refinements on every point are sent too, as the quick pass of their own line.
    assert any(u.start.split(":")[1] in ("all", "final") for u in subset)
    iterations = [u.iteration for u in updates if u.stage != "result"]
    assert iterations == sorted(iterations)
    elapsed = [u.elapsed_s for u in updates]
    assert elapsed == sorted(elapsed)

    class Stop(Exception):
        pass

    def stop(update):
        raise Stop

    with pytest.raises(Stop):
        MODEL.fit(request, stop)

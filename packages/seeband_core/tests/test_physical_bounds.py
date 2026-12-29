"""D33: default bounds and branch floors from each parameter's physical range.

The ranges come from the physical limits report of 2026-12-07; the reach of a distant band from
`limits-study/physical-ranges/offset_reach.py`.
"""

import numpy as np
import pytest
from seeband_core.band_composition import DISTANT_BAND_REACH, distant_bands
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description, load_desktop_descriptions
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.model_scales import AMPLITUDE_BOUNDS, IONIZED_WEIGHT_BOUNDS, default_start
from seeband_core.spb_dpb_evaluation import SPB_FERMI_ENERGY_FLOOR_K, SPB_MASS_FLOOR_ME
from seeband_core.three_band_model import describe_three_bands
from seeband_core.verified_fit import fitted_bounds

T = np.linspace(150.0, 600.0, 8)


def _spb_request(mode_id: str, mass: float, bounds: dict[str, Bounds]) -> FitRequest:
    mode = load_desktop_descriptions()["spb"].fit_mode(mode_id)
    start = default_start(mode) | {"band_mass": mass, "fermi_energy": 100.0 * np.sign(mass)}
    # Positive values, except R_H, whose sign matches the carrier type of the mass.
    data = {
        q: Measurement(T, (-np.sign(mass) if q == "hall" else 1.0) * np.ones_like(T))
        for q in mode.quantities
    }
    return FitRequest(mode_id, data, start, bounds, "acPh")


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_the_spb_fermi_energy_keeps_the_sign_of_the_mass(sign):
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s")
    request = _spb_request("spb_s", sign, {"fermi_energy": Bounds(-3000.0, 3000.0)})
    bound = fitted_bounds(request, mode)["fermi_energy"]
    if sign > 0:
        assert bound == Bounds(SPB_FERMI_ENERGY_FLOOR_K, 3000.0)
    else:
        assert bound == Bounds(-3000.0, -SPB_FERMI_ENERGY_FLOOR_K)


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_a_one_branch_spb_mass_keeps_its_physical_floor(sign):
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s_rho_rh")
    bounds = {
        "band_mass": Bounds(-3.0, 3.0),
        "fermi_energy": Bounds(-3000.0, 3000.0),
        "A": AMPLITUDE_BOUNDS["A"],
    }
    found = fitted_bounds(_spb_request("spb_s_rho_rh", 1.4 * sign, bounds), mode)
    expected = Bounds(SPB_MASS_FLOOR_ME, 3.0) if sign > 0 else Bounds(-3.0, -SPB_MASS_FLOOR_ME)
    assert found["band_mass"] == expected


@pytest.mark.parametrize(("start", "lower"), [(1.0, 0.01), (0.007, 0.007)])
def test_the_default_spb_mass_bounds_are_the_owners_window_on_the_start_branch(start, lower):
    # D35: ±100 mₑ by default, floored at 0.01 mₑ; a start below the floor keeps its branch from it.
    mode = load_desktop_descriptions()["spb"].fit_mode("spb_s_rho_rh")
    assert SPB_MASS_FLOOR_ME == 0.01
    defaults = {p.name: p.fit_bounds for p in mode.parameters if p.fit_bounds is not None}
    assert defaults["band_mass"] == Bounds(-100, 100)
    found = fitted_bounds(_spb_request("spb_s_rho_rh", start, defaults), mode)
    assert found["band_mass"] == Bounds(lower, 100)


def test_every_model_takes_the_same_amplitude_envelope():
    specs = [
        p
        for description in (
            *load_desktop_descriptions().values(),
            explicit_dpb_description(),
            describe_three_bands(),
        )
        for mode in description.fit_modes
        for p in mode.parameters
        if p.name in AMPLITUDE_BOUNDS
    ]
    assert specs
    for spec in specs:
        assert spec.fit_bounds == AMPLITUDE_BOUNDS[spec.name], spec.name


def test_explicit_ionized_weight_starts_above_zero():
    for mode in explicit_dpb_description().fit_modes:
        for scattering, overrides in mode.parameter_overrides:
            if scattering != "ionized":
                continue
            weight = next(p for p in overrides if p.name == "B")
            if mode.id != "dpb_s":
                assert weight.fit_bounds == IONIZED_WEIGHT_BOUNDS


def test_a_band_is_distant_only_on_its_empty_side():
    signs, edges = (-1.0, 1.0, -1.0), (0.0, 9500.0, -9500.0)
    # E_F = 0 in VB 1, T_max = 600 K: 15 k_B·T_max = 9000 K.
    assert distant_bands(signs, edges, 0.0, 600.0).tolist() == [False, True, True]
    assert distant_bands(signs, edges, 0.0, 700.0).tolist() == [False, False, False]
    # A band E_F fills, however deeply, is never distant.
    assert distant_bands((1.0,), (-20000.0,), 0.0, 100.0).tolist() == [False]
    assert DISTANT_BAND_REACH == 15.0


def _far_band_fit(
    offset_k: float,
    relative_error: float = 0.05,
    fermi_energy_k: float = -200.0,
    mass_ratio: float = 1.0,
):
    model = registry.get("dpb")
    bands = ExplicitBands("vb_cb", carrier_type="p")
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho")
    truth = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": mass_ratio,
        "band_offset_k": offset_k,
        "fermi_energy": fermi_energy_k,
        "A": 4e4,
        "B": 1.0,
    }
    curve = model.calculate(
        CurveRequest(
            "dpb_s_rho", truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=bands
        )
    )
    data = {q: Measurement(T, curve.curves[CURVE_NAMES[q]]) for q in mode.quantities}
    fitted = [p.name for p in mode.parameters_for("acPh") if p.role == "fitted"]
    held = tuple(n for n in fitted if n not in ("band_offset_k", "A"))
    request = FitRequest(
        "dpb_s_rho",
        data,
        truth | {"band_offset_k": offset_k * 0.8},
        {"band_offset_k": Bounds(-35000.0, 35000.0), "A": AMPLITUDE_BOUNDS["A"]},
        "acPh",
        held=frozenset(held),
        explicit_bands=bands,
        algorithm="fit-engine-v1",
        relative_errors={"seebeck": relative_error, "resistivity": relative_error},
        starts=0,
        budget_s=120.0,
    )
    return model.fit(request)


def test_a_far_band_the_curves_do_not_see_leaves_its_offset_undetermined():
    # 9500 K is 15.8 k_B·T_max; moved 100 k_B·T_max further out, χ² under 5 % errors changes by
    # far less than 1.
    result = _far_band_fit(9500.0)
    assert result.status == "not_determined"
    assert "band_offset_k" in result.diagnostics.unidentified
    assert "band_offset_k" not in result.parameter_errors
    assert result.parameter_status["band_offset_k"] == "not_determined"


def test_a_far_band_precise_data_still_see_stays_determined():
    # The same band under errors of 1e-6: its tail, about 1e-4 of the curves, raises χ² by far more
    # than 1 when moved out, so the data do place it.
    result = _far_band_fit(9500.0, relative_error=1e-6)
    assert "band_offset_k" not in result.diagnostics.unidentified
    assert "band_offset_k" in result.parameter_errors


def test_a_heavy_band_past_the_reach_of_a_shallow_fermi_energy_stays_determined():
    # E_F 50 K into band 1: μ(T) moves several k_B·T into the gap, and a band 2 ten times heavier
    # at 15.1 k_B·T_max still changes the curves by percent (physics review, D33).
    result = _far_band_fit(15.1 * float(T[-1]), 0.02, fermi_energy_k=-50.0, mass_ratio=10.0)
    assert "band_offset_k" not in result.diagnostics.unidentified


def test_a_band_within_reach_is_not_flagged_as_distant():
    result = _far_band_fit(2000.0)
    assert "band_offset_k" not in result.diagnostics.unidentified


def _far_valence_band_fit(relative_error: float):
    # n-type vb_cb: E_F 50 K into the CB at 12000 K, so band 1, the VB at 0, lies 12050 K below
    # E_F, past 15 k_B·T_max (9000 K). Only a joint move of E_F and the offset pushes it further.
    model = registry.get("dpb")
    bands = ExplicitBands("vb_cb", carrier_type="n")
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho")
    truth = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": 1.3,
        "band_offset_k": 12000.0,
        "fermi_energy": 12050.0,
        "A": 2e5,
        "B": 0.5,
    }
    curve = model.calculate(
        CurveRequest(
            "dpb_s_rho", truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=bands
        )
    )
    data = {q: Measurement(T, curve.curves[CURVE_NAMES[q]]) for q in mode.quantities}
    fitted = [p.name for p in mode.parameters_for("acPh") if p.role == "fitted"]
    free = ("band_offset_k", "fermi_energy", "B")
    request = FitRequest(
        "dpb_s_rho",
        data,
        truth | {"band_offset_k": 11800.0, "fermi_energy": 11840.0},
        {
            "band_offset_k": Bounds(-35000.0, 35000.0),
            "fermi_energy": Bounds(-38000.0, 38000.0),
            "B": Bounds(0.1, 10.0),
        },
        "acPh",
        held=frozenset(n for n in fitted if n not in free),
        explicit_bands=bands,
        algorithm="fit-engine-v1",
        relative_errors={"seebeck": relative_error, "resistivity": relative_error},
        starts=0,
        budget_s=120.0,
    )
    return model.fit(request)


def test_a_far_valence_band_leaves_the_absolute_energies_undetermined():
    # Under 5 % errors the few minority holes do not place band 1: moving it 100 k_B·T_max
    # further out with E_F − offset kept changes χ² by less than 1. E_F − offset stays fitted.
    result = _far_valence_band_fit(0.05)
    for name in ("band_offset_k", "fermi_energy"):
        assert name in result.diagnostics.unidentified
        assert name not in result.parameter_errors
        assert result.parameter_status[name] == "not_determined"
    depth = result.parameters["fermi_energy"] - result.parameters["band_offset_k"]
    assert depth == pytest.approx(50.0, abs=1.0)


def test_a_far_valence_band_precise_data_still_see_stays_determined():
    result = _far_valence_band_fit(1e-6)
    for name in ("band_offset_k", "fermi_energy"):
        assert name not in result.diagnostics.unidentified


def test_three_bands_flag_only_their_free_distant_offsets():
    from types import SimpleNamespace

    from seeband_core.model_interface import BandStructure
    from seeband_core.three_band_model import _EngineFit

    values = {
        "fermi_energy": -100.0,
        "b1.mass_me": 1.0,
        "b2.edge_offset_k": -20000.0,
        "b3.edge_offset_k": 20000.0,
        "b2.mass_ratio": 1.0,
        "b3.mass_ratio": 1.0,
    }
    fit = SimpleNamespace(
        structure=BandStructure(("vb", "vb", "cb"), (1, 1, 1)),
        energy_floor=600.0,
        free=["b2.edge_offset_k", "fermi_energy"],
    )
    fit.distant = lambda composition: _EngineFit.distant(fit, composition)
    # Band 2, a VB 20000 K below a filled VB 1, is distant and free; band 3 is distant but held.
    # Each moved 100 k_B·T_max further out on its empty side, for the χ² check.
    assert _EngineFit.distant_offsets(fit, values) == {"b2.edge_offset_k": -80000.0}
    fit.free = ["b2.edge_offset_k", "b3.edge_offset_k"]
    near = values | {"b2.edge_offset_k": -500.0}
    assert _EngineFit.distant_offsets(fit, near) == {"b3.edge_offset_k": 80000.0}


def _crossover_fit(
    crossover: float,
    start: float,
    free: tuple[str, ...] = ("A", "C"),
    band_2_crossover: float = 1.0,
    upper: float | None = None,
):
    model = registry.get("dpb")
    bands = ExplicitBands("vb_cb", carrier_type="p")
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho")
    truth = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": 2.0,
        "band_offset_k": 2000.0,
        "fermi_energy": -200.0,
        "A": 2e5,
        "B": 0.5,
        "C": crossover,
        "D": band_2_crossover,
    }
    curve = model.calculate(
        CurveRequest(
            "dpb_s_rho", truth, float(T[0]), float(T[-1]), len(T), "acPhDis", explicit_bands=bands
        )
    )
    data = {q: Measurement(T, curve.curves[CURVE_NAMES[q]]) for q in mode.quantities}
    fitted = [p.name for p in mode.parameters_for("acPhDis") if p.role == "fitted"]
    described = {p.name: p for p in mode.parameters}
    request = FitRequest(
        "dpb_s_rho",
        data,
        truth | {"C": start, "A": 1e5} | ({"B": 0.8} if "B" in free else {}),
        {n: described[n].fit_bounds for n in free}
        | ({"C": Bounds(1e-3, upper)} if upper is not None else {}),
        "acPhDis",
        held=frozenset(n for n in fitted if n not in free),
        explicit_bands=bands,
        algorithm="fit-engine-v1",
        starts=0,
        budget_s=120.0,
    )
    return model.fit(request)


def test_an_amplitude_band_2_still_pins_beside_a_crossover_at_its_bound_stays_determined():
    # C = 10³: Θ₁ = 3e5 K ≫ T_max, so band 1's σ fixes only A/C. With B held, band 2's σ ∝ A·B
    # still pins A, and moving (A, C) inward together changes the curves: A keeps its estimate
    # (review of #364).
    result = _crossover_fit(1e3, 300.0)
    assert result.parameter_status["C"] == "at_bound"
    assert result.parameter_status["A"] == "estimated"
    assert result.parameters["A"] == pytest.approx(2e5, rel=1e-3)


def test_an_amplitude_beside_an_interior_crossover_stays_determined():
    result = _crossover_fit(1.0, 1.5)
    assert result.parameter_status["A"] == "estimated"


def test_band_2_weight_set_only_through_a_crossover_at_its_bound_is_not_determined():
    # σ₂ = σ₁·B·(T+Θ₁)/(T+Θ₂) goes with A·B, so (A, C, B) → (kA, kC, B/k) is flat at C = 10³.
    result = _crossover_fit(1e3, 300.0, ("A", "B", "C"))
    assert result.parameter_status["C"] == "at_bound"
    for name in ("A", "B"):
        assert result.parameter_status[name] == "not_determined"
        assert name not in result.parameter_errors


def test_spb_amplitude_beside_a_crossover_at_its_bound_is_not_determined():
    model = registry.get("spb")
    mode = next(m for m in model.describe().fit_modes if m.id == "spb_s_rho")
    truth = default_start(mode) | {"fermi_energy": -400.0, "A": 2e5, "C": 1e3}
    curve = model.calculate(
        CurveRequest("spb_s_rho", truth, float(T[0]), float(T[-1]), len(T), "acPhDis")
    )
    data = {q: Measurement(T, curve.curves[CURVE_NAMES[q]]) for q in mode.quantities}
    fitted = [p.name for p in mode.parameters_for("acPhDis") if p.role == "fitted"]
    described = {p.name: p for p in mode.parameters}
    request = FitRequest(
        "spb_s_rho",
        data,
        truth | {"C": 300.0, "A": 1e5},
        {n: described[n].fit_bounds for n in ("A", "C")},
        "acPhDis",
        held=frozenset(n for n in fitted if n not in ("A", "C")),
        algorithm="fit-engine-v1",
        starts=0,
        budget_s=120.0,
    )
    result = model.fit(request)
    assert result.parameter_status["C"] == "at_bound"
    assert result.parameter_status["A"] == "not_determined"


def test_both_crossovers_at_their_bounds_with_b_held_leave_a_not_determined():
    # σ₁ ∝ A/C and σ₂ ∝ A·B/D: with B held, (A, C, D) × k is flat (review of #369).
    result = _crossover_fit(1e3, 300.0, ("A", "C", "D"), band_2_crossover=1e3)
    assert result.parameter_status["A"] == "not_determined"
    assert "A" not in result.parameter_errors


def test_a_partner_of_a_crossover_at_a_user_bound_gets_no_bound_conditional_error():
    # C ≤ 100 with the truth there and B free: Δχ² along (A, C, B) is about 1.6 at k = 1/2 and
    # 0.02 at 0.9 under 5 % errors, so the data leave A and B loose by tens of percent; an error
    # of 2 % conditional on the bound would overstate them (review of #369).
    result = _crossover_fit(100.0, 50.0, ("A", "B", "C"), upper=100.0)
    assert result.parameter_status["C"] == "at_bound"
    for name in ("A", "B"):
        assert result.parameter_status[name] in ("weakly_identified", "not_determined")
        assert name not in result.parameter_errors


def test_a_crossover_at_its_upper_bound_offers_a_move_along_its_trade_off():
    from types import SimpleNamespace

    from seeband_core.engine_search import from_unit_coordinate
    from seeband_core.spb_dpb_engine import _BandEngineFit

    bounds = {"C": Bounds(1e-3, 1e3), "D": Bounds(1e-3, 1e3)}
    fit = SimpleNamespace(scattering="acPhDis", bounds=bounds, free=["A", "B", "C"])
    # Just inside the engine's at-bound tolerance still counts as the upper bound.
    near = from_unit_coordinate(bounds["C"], 1 - 5e-7, True)
    values = {"A": 2.0, "B": 3.0, "C": near, "D": 1.0}
    moves = _BandEngineFit.bound_partner_moves
    assert moves(fit, values, ("C",)) == [(("A", "B"), {"C": 1.0, "A": 1.0, "B": -1.0})]
    # B held: (A, C) alone, or with D when D is at its upper bound too.
    fit.free = ["A", "C", "D"]
    assert moves(fit, values, ("C",)) == [(("A",), {"C": 1.0, "A": 1.0})]
    both = values | {"D": 1e3}
    assert moves(fit, both, ("C", "D")) == [(("A",), {"C": 1.0, "A": 1.0, "D": 1.0})]
    # D at its upper bound trades with B; nothing at a lower bound or outside acPhDis.
    fit.free = ["B", "D"]
    assert moves(fit, both, ("D",)) == [(("B",), {"D": 1.0, "B": 1.0})]
    assert moves(fit, values | {"D": 1e-3}, ("D",)) == []
    fit.scattering = "acPh"
    assert moves(fit, both, ("D",)) == []

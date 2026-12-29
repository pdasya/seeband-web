"""SPB, TPB, SKB and Kane + parabolic S + ρ (+ R_H) in two steps, as explicit DPB
(`test_two_step_fit.py`): S alone sets the band parameters at equal scattering, as the S-only mode
fits them, and ρ (and R_H) only the others."""

import dataclasses

import numpy as np
import pytest
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.two_step_fit import band_parameters

T = np.linspace(300.0, 700.0, 10)
TPB_BANDS = BandStructure(("vb", "cb", "vb"), (4, 4, 12))
KPB_BANDS = BandStructure(("vb", "vb"), (1, 4), ("kane", "parabolic"))


# model, mode, scattering, truth (weights not equal), start, bounds, held, band structure
CASES = {
    "spb": (
        "spb",
        "spb_s_rho_rh",
        "acPhDis",
        {"band_mass": -1.2, "fermi_energy": -800.0, "A": 3e4, "C": 0.5, "F": 1000.0},
        {"band_mass": -1.0, "fermi_energy": -500.0, "A": 2e4, "C": 1.0, "F": 1000.0},
        {
            "band_mass": Bounds(-100.0, -0.01),
            "fermi_energy": Bounds(-38000.0, -1.0),
            "A": Bounds(100.0, 1e7),
            "C": Bounds(0.01, 100.0),
        },
        frozenset(),
        None,
    ),
    "skb": (
        "skb",
        "skb_s_rho_rh",
        "acPh",
        {"band_mass": -0.5, "fermi_energy": -800.0, "A": 3e4, "kane_gap_ev": 0.3},
        {"band_mass": -0.4, "fermi_energy": -500.0, "A": 2e4, "kane_gap_ev": 0.5},
        {
            "band_mass": Bounds(-100.0, -0.01),
            "fermi_energy": Bounds(-38000.0, -1.0),
            "A": Bounds(100.0, 1e7),
            "kane_gap_ev": Bounds(0.02, 5.0),
        },
        frozenset(),
        None,
    ),
    "kpb": (
        "kpb",
        "kpb_s_rho",
        "acPh",
        {
            "fermi_energy": -1200.0,
            "b2.edge_offset_k": -1500.0,
            "b1.mass_me": 0.25,
            "b2.mass_ratio": 4.0,
            "b2.weight": 0.8,
            "kane_gap_ev": 0.3,
            "A": 5e4,
        },
        {
            "fermi_energy": -900.0,
            "b2.edge_offset_k": -1200.0,
            "b1.mass_me": 0.25,
            "b2.mass_ratio": 2.5,
            "b2.weight": 0.7,
            "kane_gap_ev": 0.3,
            "A": 4e4,
        },
        {
            "fermi_energy": Bounds(-38000.0, 38000.0),
            "b2.edge_offset_k": Bounds(-35000.0, 35000.0),
            "b2.mass_ratio": Bounds(0.01, 100.0),
            "b2.weight": Bounds(0.1, 10.0),
            "A": Bounds(100.0, 1e7),
        },
        frozenset({"kane_gap_ev"}),
        KPB_BANDS,
    ),
    "tpb": (
        "tpb",
        "tpb_s_rho",
        "acPhDis",
        {
            "fermi_energy": -600.0,
            "b2.edge_offset_k": 3500.0,
            "b3.edge_offset_k": -1500.0,
            "b1.mass_me": 0.3,
            "b2.mass_ratio": 1.0,
            "b3.mass_ratio": 4.0,
            "b2.weight": 1.0,
            "b3.weight": 0.5,
            "A": 3e4,
            "b1.crossover_ratio": 1.0,
            "b2.crossover_ratio": 2.0,
            "b3.crossover_ratio": 0.5,
        },
        {
            "fermi_energy": -400.0,
            "b2.edge_offset_k": 3000.0,
            "b3.edge_offset_k": -1000.0,
            "b1.mass_me": 0.3,
            "b2.mass_ratio": 1.2,
            "b3.mass_ratio": 2.0,
            "b2.weight": 0.6,
            "b3.weight": 2.0,
            "A": 2e4,
            "b1.crossover_ratio": 3.0,
            "b2.crossover_ratio": 0.2,
            "b3.crossover_ratio": 1.0,
        },
        {
            "fermi_energy": Bounds(-38000.0, 38000.0),
            "b2.edge_offset_k": Bounds(-35000.0, 35000.0),
            "b3.edge_offset_k": Bounds(-35000.0, 35000.0),
            "b2.mass_ratio": Bounds(0.01, 100.0),
            "b3.mass_ratio": Bounds(0.01, 100.0),
            "b2.weight": Bounds(0.1, 10.0),
            "b3.weight": Bounds(0.1, 10.0),
            "A": Bounds(100.0, 1e7),
            "b1.crossover_ratio": Bounds(0.0, 10.0),
            "b2.crossover_ratio": Bounds(0.0, 10.0),
            "b3.crossover_ratio": Bounds(0.0, 10.0),
        },
        frozenset(),
        TPB_BANDS,
    ),
}
# The scattering parameters each S-only mode holds at the researcher's value; the two-step S step
# sets them alike in every band.
EQUAL = {
    "spb": {},
    "skb": {},
    "kpb": {"b2.weight": 1.0},
    "tpb": {
        "b2.weight": 1.0,
        "b3.weight": 1.0,
        "b1.crossover_ratio": 1.0,
        "b2.crossover_ratio": 1.0,
        "b3.crossover_ratio": 1.0,
    },
}


def _data(model: str, mode: str, truth: dict, scattering: str, structure) -> dict:
    quantities = ("seebeck", "resistivity") + (("hall",) if mode.endswith("rh") else ())
    found = registry.get(model)
    if structure is not None:
        values = found.measured_values(mode, truth, T, scattering, structure, quantities)
    else:
        curves = found.calculate(
            CurveRequest(mode, truth, float(T[0]), float(T[-1]), len(T), scattering)
        ).curves
        values = {q: np.asarray(curves[CURVE_NAMES[q]]) for q in quantities}
    return {q: Measurement(T, np.asarray(v, dtype=float)) for q, v in values.items()}


def _flatter(data: dict) -> dict:
    """ρ 10 % high with a flatter slope than the model gives: S and ρ disagree on the bands."""
    rho = data["resistivity"]
    return data | {"resistivity": Measurement(T, rho.values * (1.1 + 0.2 * (T[0] / T)))}


@pytest.fixture(scope="module", params=sorted(CASES))
def case(request):
    model, mode, scattering, truth, start, bounds, held, structure = CASES[request.param]
    data = _data(model, mode, truth, scattering, structure)

    def fit(measurements: dict, how: str = "seebeck"):
        return registry.get(model).fit(
            FitRequest(
                mode,
                measurements,
                start,
                {n: b for n, b in bounds.items() if n not in held},
                scattering,
                held=held,
                algorithm="fit-engine-v1",
                band_structure=structure,
                starts=2,
                budget_s=60.0,
                band_parameters_from=how,
                wall_clock_limits=False,
            )
        )

    return request.param, data, fit, fit(data), fit(_flatter(data))


def test_the_band_parameters_come_from_s_alone(case):
    name, data, _, clean, flatter = case
    model, mode, *_, held, _ = CASES[name]
    band = [n for n in band_parameters(mode) if n in clean.parameters and n not in held]
    assert band
    for result in (clean, flatter):
        assert result.status != "failed", result.message
        engine = result.diagnostics.engine
        assert engine.band_parameters_from == "seebeck"
        assert engine.conditional_on == tuple(band)
        assert engine.seebeck_step is not None
        assert result.held == tuple(sorted(held))
    # ρ does not move the band parameters, but it moves the conductivity amplitude. The S steps
    # are the same fit on the same S data, and with no wall-clock cut-off (`wall_clock_limits`)
    # nothing in them depends on the machine's speed, so they agree bitwise.
    for n in band:
        assert flatter.parameters[n] == clean.parameters[n], n
    assert flatter.parameters["A"] != pytest.approx(clean.parameters["A"], rel=1e-3)


def test_the_s_step_is_the_s_only_fit_at_equal_scattering(case):
    name, data, _, clean, _ = case
    model, mode, scattering, _, start, bounds, held, structure = CASES[name]
    s_mode = (
        registry.get(model).describe().fit_mode(mode.replace("_rho_rh", "").replace("_rho", ""))
    )
    declared = {spec.name for spec in s_mode.parameters}
    band = [n for n in band_parameters(mode) if n in declared and n not in held]
    alone = registry.get(model).fit(
        FitRequest(
            s_mode.id,
            {"seebeck": data["seebeck"]},
            {n: v for n, v in (start | EQUAL[name]).items() if n in declared},
            {n: bounds[n] for n in band},
            scattering,
            held=frozenset(n for n in held if n in declared),
            algorithm="fit-engine-v1",
            band_structure=structure,
            starts=2,
            budget_s=18.0,
        )
    )
    for n in band:
        assert clean.parameters[n] == pytest.approx(alone.parameters[n], rel=1e-6, abs=1e-3), n


def test_the_joint_fit_lets_rho_move_the_bands(case):
    name, data, fit, _, flatter = case
    joint = fit(_flatter(data), "joint")
    assert joint.diagnostics.engine.band_parameters_from == "joint"
    # Fitting more parameters to the same data, it ends at a χ² no higher.
    assert joint.diagnostics.engine.chi2 <= flatter.diagnostics.engine.chi2 * (1 + 1e-6)


@pytest.mark.parametrize("model", ["spb", "tpb", "skb", "kpb"])
def test_s_only_modes_refuse_bands_from_s(model):
    _, mode, scattering, truth, start, bounds, held, structure = CASES[model]
    s_mode = mode.replace("_rho_rh", "").replace("_rho", "")
    declared = {spec.name for spec in registry.get(model).describe().fit_mode(s_mode).parameters}
    data = _data(model, mode, truth, scattering, structure)
    with pytest.raises(ValueError, match="S alone"):
        registry.get(model).fit(
            FitRequest(
                s_mode,
                {"seebeck": data["seebeck"]},
                {n: v for n, v in start.items() if n in declared},
                {n: bounds[n] for n in ("fermi_energy",)},
                scattering,
                held=frozenset(n for n in held if n in declared),
                algorithm="fit-engine-v1",
                band_structure=structure,
                band_parameters_from="seebeck",
            )
        )


def test_a_held_weight_keeps_its_value_in_both_steps():
    model, mode, scattering, truth, start, bounds, _, structure = CASES["kpb"]
    held = frozenset({"kane_gap_ev", "b2.weight"})
    request = FitRequest(
        mode,
        _data(model, mode, truth, scattering, structure),
        start,
        {n: b for n, b in bounds.items() if n not in held},
        scattering,
        held=held,
        algorithm="fit-engine-v1",
        band_structure=structure,
        starts=2,
        budget_s=60.0,
        band_parameters_from="seebeck",
    )
    result = registry.get(model).fit(request)
    assert result.parameters["b2.weight"] == start["b2.weight"]
    assert result.parameter_status["b2.weight"] == "held"
    alone = registry.get(model).fit(
        dataclasses.replace(
            request,
            fit_mode="kpb_s",
            measurements={"seebeck": request.measurements["seebeck"]},
            start={n: v for n, v in start.items() if n != "A"},
            bounds={n: bounds[n] for n in ("fermi_energy", "b2.edge_offset_k", "b2.mass_ratio")},
            held=frozenset({"kane_gap_ev"}),
            budget_s=18.0,
            band_parameters_from="joint",
        )
    )
    for n in ("fermi_energy", "b2.edge_offset_k", "b2.mass_ratio"):
        assert result.parameters[n] == pytest.approx(alone.parameters[n], rel=1e-6), n


def test_tpb_recovers_bands_that_scatter_alike():
    # Data from bands that do scatter alike (bᵢ = 1, equal rᵢ): the S step returns them.
    model, mode, scattering, truth, start, bounds, held, structure = CASES["tpb"]
    alike = truth | {"b3.weight": 1.0, "b2.crossover_ratio": 1.0, "b3.crossover_ratio": 1.0}
    result = registry.get(model).fit(
        FitRequest(
            mode,
            _data(model, mode, alike, scattering, structure),
            start,
            bounds,
            scattering,
            algorithm="fit-engine-v1",
            band_structure=structure,
            starts=2,
            budget_s=60.0,
            band_parameters_from="seebeck",
        )
    )
    for n in [n for n in band_parameters(mode) if n in start]:
        assert result.parameters[n] == pytest.approx(alike[n], rel=1e-5, abs=0.05), n


def test_with_every_other_parameter_held_the_fit_is_joint():
    # Nothing for ρ and R_H to set: the fit must not leave them out, so it is one joint fit.
    model, mode, scattering, truth, start, bounds, _, structure = CASES["spb"]
    data = _flatter(_data(model, mode, truth, scattering, structure))
    held = frozenset({"band_mass", "A", "C"})
    request = FitRequest(
        mode,
        data,
        start,
        {"fermi_energy": bounds["fermi_energy"]},
        scattering,
        held=held,
        algorithm="fit-engine-v1",
        starts=2,
        budget_s=30.0,
        band_parameters_from="seebeck",
    )
    result = registry.get(model).fit(request)
    joint = registry.get(model).fit(dataclasses.replace(request, band_parameters_from="joint"))
    engine = result.diagnostics.engine
    assert engine.band_parameters_from == "joint"
    assert set(engine.adequacy) == {"seebeck", "resistivity", "hall"}
    assert engine.chi2 == pytest.approx(joint.diagnostics.engine.chi2)


def test_a_held_crossover_sets_the_others_in_the_s_step():
    # One held rᵢ: the free ones take its value in the S step, so the bands still scatter alike;
    # the S step is then the S-only fit with every rᵢ at that value.
    model, mode, scattering, truth, start, bounds, _, structure = CASES["tpb"]
    data = _data(model, mode, truth, scattering, structure)
    held = frozenset({"b2.crossover_ratio"})
    start = start | {"b2.crossover_ratio": 4.0}
    result = registry.get(model).fit(
        FitRequest(
            mode,
            data,
            start,
            {n: b for n, b in bounds.items() if n not in held},
            scattering,
            held=held,
            algorithm="fit-engine-v1",
            band_structure=structure,
            starts=2,
            budget_s=60.0,
            band_parameters_from="seebeck",
        )
    )
    s_mode = registry.get(model).describe().fit_mode("tpb_s")
    declared = {spec.name for spec in s_mode.parameters}
    band = [n for n in band_parameters(mode) if n in bounds]
    same = {f"b{i}.crossover_ratio": 4.0 for i in (1, 2, 3)} | {"b2.weight": 1.0, "b3.weight": 1.0}
    alone = registry.get(model).fit(
        FitRequest(
            "tpb_s",
            {"seebeck": data["seebeck"]},
            {n: v for n, v in (start | same).items() if n in declared},
            {n: bounds[n] for n in band},
            scattering,
            algorithm="fit-engine-v1",
            band_structure=structure,
            starts=2,
            budget_s=18.0,
        )
    )
    assert result.parameters["b2.crossover_ratio"] == 4.0
    for n in band:
        assert result.parameters[n] == pytest.approx(alone.parameters[n], rel=1e-6, abs=1e-3), n


def test_the_offset_ranges_take_in_the_s_steps_other_minima(case):
    name, _, _, clean, _ = case
    engine = clean.diagnostics.engine
    s_step = engine.seebeck_step
    for n, profile in engine.profiles.items():
        assert profile.lower <= clean.parameters[n] <= profile.upper, n
        span = s_step.span_between_minima.get(n)
        if span is not None:
            assert profile.lower <= span[0] + 1e-6 * abs(span[0]) + 1e-6, n
            assert span[1] - 1e-6 * abs(span[1]) - 1e-6 <= profile.upper, n


def test_bands_past_the_default_bounds_keep_the_bounds_the_researcher_set():
    """A degenerate metal-like SPB band with E_F past the default ±3000 K: with wider E_F bounds
    typed by the researcher, the second step must check the held E_F against those bounds, not
    against the mode's defaults (it failed with "The start values do not fit the bounds")."""
    truth = {"band_mass": 1.0, "fermi_energy": 4500.0, "A": 3e4, "C": 100.0, "F": 4000.0}
    data = _data("spb", "spb_s_rho", truth, "acPh", None)
    result = registry.get("spb").fit(
        FitRequest(
            "spb_s_rho",
            data,
            truth | {"fermi_energy": 2000.0, "A": 2e4},
            {"fermi_energy": Bounds(-38000.0, 38000.0), "A": Bounds(100.0, 1e7)},
            "acPh",
            algorithm="fit-engine-v1",
            starts=2,
            budget_s=60.0,
            band_parameters_from="seebeck",
        )
    )
    assert result.status != "failed", result.message
    assert result.parameters["fermi_energy"] == pytest.approx(4500.0, rel=1e-3)


def test_a_held_start_inside_wider_bounds_does_not_fail_the_s_step():
    """The S step holds A at its start; a start past A's default upper bound (1e7 S/m, metals
    reach it) but inside the bounds the researcher set is checked against those bounds."""
    truth = {"band_mass": 1.0, "fermi_energy": 1500.0, "A": 3e9, "C": 100.0, "F": 4000.0}
    data = _data("spb", "spb_s_rho", truth, "acPh", None)
    result = registry.get("spb").fit(
        FitRequest(
            "spb_s_rho",
            data,
            truth | {"A": 2e9},
            {"fermi_energy": Bounds(-3000.0, 3000.0), "A": Bounds(100.0, 1e11)},
            "acPh",
            algorithm="fit-engine-v1",
            starts=2,
            budget_s=60.0,
            band_parameters_from="seebeck",
        )
    )
    assert result.status != "failed", result.message
    assert result.parameters["A"] == pytest.approx(3e9, rel=1e-3)
    assert result.parameters["fermi_energy"] == pytest.approx(1500.0, rel=1e-3)


def test_the_curve_chi2_is_that_of_the_returned_curves_with_errors_of_the_same_curves(case):
    name, _, _, _, flatter = case
    model, mode, scattering, *_, structure = CASES[name]
    engine = flatter.diagnostics.engine
    curves = _data(model, mode, flatter.parameters, scattering, structure)
    data = _flatter(_data(model, mode, CASES[name][3], scattering, structure))
    expected = {}
    for q, curve in curves.items():
        sigma = np.hypot(engine.errors[q] * curve.values, engine.error_floors[q])
        expected[q] = float(np.sum(((curve.values - data[q].values) / sigma) ** 2))
    found = engine.curve_chi2
    assert found.by_quantity == pytest.approx(expected, rel=1e-8, abs=1e-10)
    assert found.chi2 == pytest.approx(sum(expected.values()), rel=1e-8, abs=1e-10)
    assert found.reduced_chi2 == pytest.approx(found.chi2 / engine.dof, rel=1e-12)
    # The χ² the fit minimised, which its choices read, stays what it was.
    objectives = flatter.diagnostics.objectives
    assert objectives["joint"] == engine.chi2 != found.chi2

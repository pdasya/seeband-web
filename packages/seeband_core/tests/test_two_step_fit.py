"""Explicit DPB S + ρ (+ R_H) in two steps, as desktop SeeBand: bands from S, the rest after.
The other models: `test_two_step_all_models.py`."""

import dataclasses

import numpy as np
import pytest
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.two_step_fit import StepOptions

T = np.linspace(300.0, 700.0, 9)
VB_CB = ExplicitBands("vb_cb")
TRUTH = {
    "mass_ratio": 2.0,
    "band_offset_k": 3000.0,
    "fermi_energy": -300.0,
    "A": 3e4,
    "B": 1.0,
    "m1": 1.0,
    "F": 1000.0,
    "G": 1.0,
}
BOUNDS = {
    "mass_ratio": Bounds(0.01, 100.0),
    "band_offset_k": Bounds(-35000.0, 35000.0),
    "fermi_energy": Bounds(-38000.0, 38000.0),
    "A": Bounds(0.1, 1e7),
    "B": Bounds(0.1, 10.0),
}
BAND = ("mass_ratio", "band_offset_k", "fermi_energy")


def _data(mode: str) -> dict:
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest(
                mode, TRUTH, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
            )
        )
        .curves
    )
    quantities = ("seebeck", "resistivity") + (("hall",) if mode.endswith("rh") else ())
    # ρ 10 % high with a flatter slope than the model gives: S and ρ disagree on the bands.
    found = {q: curves[CURVE_NAMES[q]] for q in quantities}
    found["resistivity"] = found["resistivity"] * (1.1 + 0.2 * (T[0] / T))
    return {q: Measurement(T, v) for q, v in found.items()}


def _request(mode: str = "dpb_s_rho", **changes) -> FitRequest:
    start = TRUTH | {"mass_ratio": 1.5, "band_offset_k": 2500.0, "fermi_energy": -250.0}
    request = FitRequest(
        mode,
        _data(mode),
        start,
        dict(BOUNDS),
        "acPh",
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        starts=2,
        budget_s=60.0,
        held=frozenset({"m1"}) if mode.endswith("rh") else frozenset(),
        band_parameters_from="seebeck",
    )
    return dataclasses.replace(request, **changes)


def test_the_bands_are_the_s_fit_at_the_start_values_of_the_others():
    model = registry.get("dpb")
    request = _request()
    result = model.fit(request)
    engine = result.diagnostics.engine
    assert engine.band_parameters_from == "seebeck"
    assert engine.conditional_on == BAND
    assert engine.seebeck_step is not None
    from seeband_core.band_engine_fit import fit_on_engine

    fit_mode, _ = model._mode_and_scattering("dpb_s_rho", "acPh", VB_CB)
    s_alone = fit_on_engine(
        dataclasses.replace(
            request,
            held=frozenset({"A", "B"}),
            bounds={n: BOUNDS[n] for n in BAND},
            band_parameters_from="joint",
            budget_s=18.0,
        ),
        fit_mode,
        step=StepOptions(quantities=("seebeck",)),
    )
    for name in BAND:
        assert result.parameters[name] == pytest.approx(s_alone.parameters[name], rel=1e-6), name
        assert result.parameter_status[name] == s_alone.parameter_status[name], name
    # Nothing is reported held but what the user held.
    assert result.held == ()
    assert result.parameter_status["A"] not in ("held", "did_not_move")
    joint = model.fit(_request(band_parameters_from="joint"))
    # The joint fit lets ρ move the bands, so it ends elsewhere with a lower χ².
    assert joint.diagnostics.engine.chi2 < engine.chi2
    assert joint.parameters["band_offset_k"] != pytest.approx(result.parameters["band_offset_k"])


def test_absolute_errors_and_degrees_of_freedom():
    data = _data("dpb_s_rho")
    scales = {q: float(np.mean(np.abs(m.values))) * 0.05 for q, m in data.items()}
    result = registry.get("dpb").fit(_request(error_scales=scales, relative_errors=None))
    assert result.status != "failed", result.message
    engine = result.diagnostics.engine
    # Free in the second step: A and B; the three band parameters were fitted to S.
    assert engine.dof == 2 * len(T) - 2 - len(BAND)
    assert engine.reduced_chi2 == pytest.approx(engine.chi2 / engine.dof)


def test_a_held_weight_keeps_its_value_in_the_s_step():
    model = registry.get("dpb")
    request = _request(held=frozenset({"B"}), start=_request().start | {"B": 0.5})
    result = model.fit(request)
    assert result.parameters["B"] == 0.5
    from seeband_core.band_engine_fit import fit_on_engine

    fit_mode, _ = model._mode_and_scattering("dpb_s_rho", "acPh", VB_CB)
    s_alone = fit_on_engine(
        dataclasses.replace(
            request,
            held=frozenset({"A", "B"}),
            bounds={n: BOUNDS[n] for n in BAND},
            band_parameters_from="joint",
            budget_s=18.0,
        ),
        fit_mode,
        step=StepOptions(quantities=("seebeck",)),
    )
    for name in BAND:
        assert result.parameters[name] == pytest.approx(s_alone.parameters[name], rel=1e-6), name


def test_the_s_step_is_the_s_only_fit_at_equal_band_weights():
    # Whatever B and C, D the user starts from, the S step assumes equal scattering in both
    # bands, as the S-only mode does, so it gives the S-only fit's bands.
    model = registry.get("dpb")
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest(
                "dpb_s_rho",
                TRUTH | {"B": 0.3, "C": 0.2, "D": 20.0},
                float(T[0]),
                float(T[-1]),
                len(T),
                "acPhDis",
                explicit_bands=VB_CB,
            )
        )
        .curves
    )
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity")}
    start = TRUTH | {"mass_ratio": 1.6, "band_offset_k": 2600.0, "fermi_energy": -260.0}
    result = model.fit(
        FitRequest(
            "dpb_s_rho",
            data,
            start | {"B": 0.5, "C": 3.0, "D": 0.1},
            BOUNDS | {"C": Bounds(1e-3, 1e3), "D": Bounds(1e-3, 1e3)},
            "acPhDis",
            explicit_bands=VB_CB,
            algorithm="fit-engine-v1",
            starts=2,
            budget_s=60.0,
            band_parameters_from="seebeck",
        )
    )
    alone = model.fit(
        FitRequest(
            "dpb_s",
            {"seebeck": data["seebeck"]},
            {n: start[n] for n in (*BAND, "m1")},
            {n: BOUNDS[n] for n in BAND},
            "acPhDis",
            explicit_bands=VB_CB,
            algorithm="fit-engine-v1",
            starts=2,
            budget_s=18.0,
        )
    )
    for name in BAND:
        assert result.parameters[name] == pytest.approx(alone.parameters[name], rel=1e-5), name


def test_ionized_s_step_keeps_the_start_weight():
    truth = TRUTH | {"B": 0.2}
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest(
                "dpb_s_rho",
                truth,
                float(T[0]),
                float(T[-1]),
                len(T),
                "ionized",
                explicit_bands=VB_CB,
            )
        )
        .curves
    )
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity")}
    start = truth | {"mass_ratio": 1.6, "band_offset_k": 2600.0, "fermi_energy": -260.0}
    result = registry.get("dpb").fit(
        FitRequest(
            "dpb_s_rho",
            data,
            start,
            BOUNDS | {"B": Bounds(1e-4, 1e4)},
            "ionized",
            explicit_bands=VB_CB,
            algorithm="fit-engine-v1",
            starts=4,
            budget_s=60.0,
            band_parameters_from="seebeck",
        )
    )
    for name in BAND:
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-3, abs=0.5), name


def test_s_rho_r_h_also_holds_only_the_band_parameters():
    result = registry.get("dpb").fit(_request("dpb_s_rho_rh"))
    assert result.status in ("converged", "not_determined"), result.message
    assert result.diagnostics.engine.band_parameters_from == "seebeck"
    assert result.parameter_status["m1"] == "held"


def test_with_every_band_parameter_held_the_fit_is_one_step():
    request = _request(held=frozenset(BAND), start=TRUTH)
    request = dataclasses.replace(
        request, bounds={n: b for n, b in BOUNDS.items() if n not in BAND}
    )
    result = registry.get("dpb").fit(request)
    assert result.diagnostics.engine.band_parameters_from == "joint"


@pytest.mark.parametrize(
    "changes",
    [
        {"algorithm": "verified-sequential-v2"},
        {"fit_mode": "dpb_s", "measurements": {}},
    ],
)
def test_other_dpb_fits_refuse_bands_from_s(changes):
    request = _request(**changes)
    if request.fit_mode == "dpb_s":
        request = dataclasses.replace(
            request,
            measurements={"seebeck": _request().measurements["seebeck"]},
            start={n: v for n, v in request.start.items() if n in (*BAND, "m1")},
            bounds={n: BOUNDS[n] for n in BAND},
        )
    with pytest.raises(ValueError, match="S alone"):
        registry.get("dpb").fit(request)


def test_spb_on_the_verified_fit_refuses_bands_from_s():
    request = FitRequest(
        "spb_s_rho",
        {k: v for k, v in _data("dpb_s_rho").items()},
        {"band_mass": -1.0, "fermi_energy": -300.0, "A": 3e4, "F": 1000.0},
        {"fermi_energy": Bounds(-3000.0, 3000.0), "A": Bounds(1.0, 1e7)},
        "acPh",
        band_parameters_from="seebeck",
    )
    with pytest.raises(ValueError, match="S alone"):
        registry.get("spb").fit(request)


def _engine_result(parameters, chi2, alternatives=()):
    from seeband_core.model_interface import EngineReport, FitAlternative, FitDiagnostics, FitResult

    engine = EngineReport(
        error_model="relative",
        errors={},
        relative_floor_fraction=None,
        chi2=chi2,
        dof=10,
        reduced_chi2=chi2 / 10,
        adequacy={},
        seed=0,
        budget_s=1.0,
        elapsed_s=0.0,
        starts_requested=0,
        starts_outside_domain=0,
        starts_refined=1,
        starts_not_reached=0,
        refinements_not_reached=0,
        best_start="start",
        relabelled=False,
        delta_chi2=4.0,
        alternatives=tuple(FitAlternative(dict(a), c, "converged", "lhs") for a, c in alternatives),
        varies_between_minima=(),
    )
    diagnostics = FitDiagnostics(
        termination="done",
        stage_consistent=True,
        objectives={},
        optimality={},
        evaluations=1,
        recoveries=0,
        residuals={},
        unidentified=(),
        engine=engine,
    )
    return FitResult(
        dict(parameters), "converged", algorithm="fit-engine-v1", diagnostics=diagnostics
    )


def test_where_s_cannot_choose_between_band_solutions_rho_chooses():
    # The S step finds an overlap minimum and, within its Δχ², a one-band one; ρ fits the second
    # far better. The fit keeps the second, says so, and reports its band values.
    from seeband_core import two_step_fit

    overlap = {"mass_ratio": 100.0, "band_offset_k": -800.0, "fermi_energy": 100.0}
    one_band = {"mass_ratio": 1.0, "band_offset_k": 18000.0, "fermi_energy": -300.0}
    second = []

    def step_fit(step, callback, options):
        if options.quantities == ("seebeck",):
            if step.starts == 0:  # the refit at a chosen minimum, or the profiles' refit
                return _engine_result(step.start, 3.1)
            return _engine_result(step.start | overlap, 3.0, [(step.start | one_band, 3.1)])
        second.append(step.start["band_offset_k"])
        on_data = 500.0 if step.start["band_offset_k"] == overlap["band_offset_k"] else 20.0
        options.score_sink.append(on_data)
        # The engine's own χ², σ from each fit's curves, would rank them the other way: the
        # choice goes by σ from the data.
        return _engine_result(step.start | {"A": 2e4}, 1000.0 / on_data)

    request = _request()
    result = two_step_fit.fit_in_two_steps(
        request, "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    assert second == [overlap["band_offset_k"], one_band["band_offset_k"]]
    for name, value in one_band.items():
        assert result.parameters[name] == value, name
    assert result.diagnostics.engine.chi2 == 50.0
    assert "ρ and R_H chose" in (result.message or "")
    assert "S χ² 3.1 against 3" in result.message
    # The profiles' refit, at the chosen minimum, finds no lower S χ²: no "better minimum" note.
    assert "lower χ²" not in result.message


def test_where_s_has_one_band_solution_the_second_step_runs_once():
    from seeband_core import two_step_fit

    calls = []

    def step_fit(step, callback, options):
        if options.quantities == ("seebeck",):
            return _engine_result(step.start, 3.0)
        calls.append(step.start)
        return _engine_result(step.start, 20.0)

    result = two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    assert len(calls) == 1
    assert "chose" not in (result.message or "")


def test_the_tie_note_stays_when_the_profiles_are_cut_short():
    from seeband_core import two_step_fit

    overlap = {"mass_ratio": 100.0, "band_offset_k": -800.0, "fermi_energy": 100.0}
    one_band = {"mass_ratio": 1.0, "band_offset_k": 18000.0, "fermi_energy": -300.0}

    def step_fit(step, callback, options):
        if options.quantities == ("seebeck",):
            if step.starts == 0 and options.profiles:  # the profiles' refit, cut by the budget
                return dataclasses.replace(_engine_result(step.start, 2.0), status="budget_reached")
            if step.starts == 0:
                return _engine_result(step.start, 3.1)
            return _engine_result(step.start | overlap, 3.0, [(step.start | one_band, 3.1)])
        on_data = 500.0 if step.start["band_offset_k"] == overlap["band_offset_k"] else 20.0
        options.score_sink.append(on_data)
        return _engine_result(step.start, on_data)

    result = two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    assert "ρ and R_H chose" in result.message
    assert "cut the scan" in result.message
    assert "lower χ²" not in result.message


def _tie_fake(second_status="converged", refit_status="converged", extra=()):
    overlap = {"mass_ratio": 100.0, "band_offset_k": -800.0, "fermi_energy": 100.0}
    one_band = {"mass_ratio": 1.0, "band_offset_k": 18000.0, "fermi_energy": -300.0}
    seconds = []

    def step_fit(step, callback, options):
        if options.quantities == ("seebeck",):
            if step.starts == 0 and not options.profiles:
                return dataclasses.replace(_engine_result(step.start, 3.1), status=refit_status)
            if step.starts == 0:
                return _engine_result(step.start, 3.1)
            alternatives = [(step.start | one_band, 3.1), *((step.start | e, 3.2) for e in extra)]
            return _engine_result(step.start | overlap, 3.0, alternatives)
        seconds.append(step.start["band_offset_k"])
        if options.score_sink is not None:
            options.score_sink.append(500.0 if len(seconds) == 1 else 20.0)
        status = second_status if len(seconds) == 1 else "converged"
        return dataclasses.replace(_engine_result(step.start, 20.0), status=status)

    return step_fit, seconds, one_band


def test_a_stopped_second_step_ends_the_tie_break():
    from seeband_core import two_step_fit

    step_fit, seconds, _ = _tie_fake(second_status="stopped")
    result = two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    assert len(seconds) == 1
    assert result.status == "stopped"


def test_a_failed_refit_keeps_the_chosen_bands_not_determined():
    from seeband_core import two_step_fit

    step_fit, _, one_band = _tie_fake(refit_status="failed")
    result = two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    for name, value in one_band.items():
        assert result.parameters[name] == value
        assert result.parameter_status[name] == "not_determined"


def test_at_most_three_distinct_band_solutions_are_tried():
    from seeband_core import two_step_fit

    near_one_band = {"mass_ratio": 1.02, "band_offset_k": 18100.0, "fermi_energy": -301.0}
    others = [
        {"mass_ratio": 5.0, "band_offset_k": 9000.0, "fermi_energy": -200.0},
        {"mass_ratio": 0.2, "band_offset_k": 30000.0, "fermi_energy": -100.0},
    ]
    step_fit, seconds, _ = _tie_fake(extra=[near_one_band, *others])
    two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    # The best, the one-band solution and the first other one; the near twin is the same solution.
    assert seconds == [-800.0, 18000.0, 9000.0]


def test_with_r_h_the_s_step_fits_s_and_r_h_with_band_1_mass_free():
    # Mass and gap come from S and R_H, never from ρ: with Hall data the S step fits both, and
    # frees m1, which sets R_H but not S; the second step starts m1 there and refits it.
    from seeband_core import two_step_fit

    steps = []

    def step_fit(step, callback, options):
        steps.append((options.quantities, step))
        if options.quantities is not None:
            return _engine_result(step.start | {"m1": 0.7}, 3.0)
        return _engine_result(step.start | {"m1": 0.75}, 20.0)

    request = _request("dpb_s_rho_rh", held=frozenset())
    result = two_step_fit.fit_in_two_steps(
        request, "dpb_s_rho_rh", [*BAND, "A", "B", "m1"], step_fit, lambda: None
    )
    quantities, s_step = steps[0]
    assert quantities == ("seebeck", "hall")
    assert "m1" not in s_step.held and {"A", "B"} <= s_step.held
    assert set(s_step.measurements) >= {"seebeck", "hall"}
    second = next(step for q, step in steps if q is None)
    assert second.start["m1"] == 0.7
    assert "m1" not in second.held
    assert result.parameters["m1"] == 0.75
    assert result.diagnostics.engine.conditional_on == BAND


def test_without_r_h_the_s_step_fits_s_alone():
    from seeband_core import two_step_fit

    assert two_step_fit.structure_quantities("dpb_s_rho", _request()) == ("seebeck",)
    # A mode with R_H but no Hall data loaded: S alone.
    request = _request("dpb_s_rho_rh")
    no_hall = dataclasses.replace(
        request, measurements={q: m for q, m in request.measurements.items() if q != "hall"}
    )
    assert two_step_fit.structure_quantities("dpb_s_rho_rh", no_hall) == ("seebeck",)
    assert two_step_fit.structure_quantities("dpb_s_rho_rh", request) == ("seebeck", "hall")


def test_a_band_parameter_the_s_step_leaves_on_a_bound_is_not_determined():
    # S alone drives a heavy band to the mass-ratio bound: that is where the search stopped, not a
    # value the data choose, so neither the ratio nor the fit is reported converged.
    from seeband_core import two_step_fit

    def step_fit(step, callback, options):
        if options.quantities is not None:
            found = _engine_result(step.start | {"mass_ratio": 100.0}, 3.0)
            return dataclasses.replace(
                found,
                at_bounds=("mass_ratio",),
                parameter_status={"mass_ratio": "at_bound", "band_offset_k": "estimated"},
                parameter_errors={"band_offset_k": 10.0},
            )
        return dataclasses.replace(
            _engine_result(step.start, 20.0), parameter_status={"A": "estimated"}
        )

    result = two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    assert result.status == "not_determined"
    assert result.parameter_status["mass_ratio"] == "not_determined"
    assert result.parameter_status["band_offset_k"] == "estimated"
    assert "mass_ratio" in result.at_bounds
    assert "mass_ratio" in result.diagnostics.unidentified
    assert (
        "Band parameters on a bound, not determined by S: flat at the bound: mass_ratio"
        in result.message
    )


def test_band_1_mass_freed_for_r_h_on_a_bound_is_not_determined():
    from seeband_core import two_step_fit

    def step_fit(step, callback, options):
        if options.quantities is not None:
            return _engine_result(step.start, 3.0)
        return dataclasses.replace(
            _engine_result(step.start | {"m1": 100.0}, 20.0),
            at_bounds=("m1",),
            parameter_status={"m1": "at_bound", "A": "estimated"},
        )

    result = two_step_fit.fit_in_two_steps(
        _request("dpb_s_rho_rh", held=frozenset()),
        "dpb_s_rho_rh",
        [*BAND, "A", "B", "m1"],
        step_fit,
        lambda: None,
    )
    assert result.status == "not_determined"
    assert result.parameter_status["m1"] == "not_determined"
    assert "not determined by S and R_H: flat at the bound: m1" in result.message


def test_s_and_r_h_set_the_bands_and_m1_where_rho_disagrees():
    # S and R_H come from the model; ρ does not (`_data`). With m1 free, the S step recovers the
    # bands and band 1's mass from S and R_H, whatever m1 starts at.
    request = _request(
        "dpb_s_rho_rh", held=frozenset(), start=_request().start | {"m1": 2.0}, starts=4
    )
    request = dataclasses.replace(request, bounds=request.bounds | {"m1": Bounds(0.05, 20.0)})
    result = registry.get("dpb").fit(request)
    assert result.status != "failed", result.message
    s_step = result.diagnostics.engine.seebeck_step
    assert set(s_step.adequacy) == {"seebeck", "hall"}
    for name in (*BAND, "m1"):
        assert s_step is not None
        assert result.parameters[name] == pytest.approx(TRUTH[name], rel=1e-3, abs=1.0), name


def test_a_bound_that_holds_the_fit_back_is_said_and_an_offset_may_be_unneeded():
    from seeband_core import two_step_fit

    def step_fit(step, callback, options):
        if options.quantities is not None:
            found = _engine_result(step.start | {"band_offset_k": 35000.0}, 3.0)
            return dataclasses.replace(
                found,
                at_bounds=("band_offset_k",),
                diagnostics=dataclasses.replace(
                    found.diagnostics, bound_limited=("band_offset_k",)
                ),
            )
        return _engine_result(step.start, 20.0)

    result = two_step_fit.fit_in_two_steps(
        _request(), "dpb_s_rho", [*BAND, "A", "B"], step_fit, lambda: None
    )
    assert result.parameter_status["band_offset_k"] == "not_determined"
    assert "held back by the bound: band_offset_k" in result.message
    assert "the band is not needed" in result.message


def test_at_a_fixed_density_band_1_mass_is_a_band_parameter():
    # Explicit DPB at a fixed net density has no E_F: m1 sets the Fermi level and so S. The S step
    # fits it with the band parameters, and the second step holds it.
    from seeband_core import two_step_fit

    steps = []

    def step_fit(step, callback, options):
        steps.append((options.quantities, step))
        return _engine_result(step.start, 3.0)

    request = _request(held=frozenset())
    two_step_fit.fit_in_two_steps(
        request,
        "dpb_s_rho",
        ["mass_ratio", "band_offset_k", "m1", "A", "B"],
        step_fit,
        lambda: None,
    )
    s_step = steps[0][1]
    second = next(step for q, step in steps if q is None)
    assert "m1" not in s_step.held
    assert "m1" in second.held


def test_band_1_mass_on_a_bound_in_the_s_step_stays_listed_at_its_bound():
    from seeband_core import two_step_fit

    def step_fit(step, callback, options):
        if options.quantities is not None:
            found = _engine_result(step.start | {"m1": 20.0}, 3.0)
            return dataclasses.replace(found, at_bounds=("m1",))
        return _engine_result(step.start | {"m1": 5.0}, 20.0)

    result = two_step_fit.fit_in_two_steps(
        _request("dpb_s_rho_rh", held=frozenset()),
        "dpb_s_rho_rh",
        [*BAND, "A", "B", "m1"],
        step_fit,
        lambda: None,
    )
    assert result.parameter_status["m1"] == "not_determined"
    assert "m1" in result.at_bounds


def test_a_nested_grid_fit_keeps_the_s_only_step_and_its_cell_bounds():
    # The grid chooses the layout by S and R_H and judges its bracketing itself.
    from seeband_core import two_step_fit

    steps = []

    def step_fit(step, callback, options):
        steps.append((options.quantities, step))
        if options.quantities is not None:
            found = _engine_result(step.start, 3.0)
            return dataclasses.replace(found, at_bounds=("fermi_energy",))
        return _engine_result(step.start, 20.0)

    result = two_step_fit.fit_in_two_steps(
        _request("dpb_s_rho_rh", held=frozenset(), nested_step=True),
        "dpb_s_rho_rh",
        [*BAND, "A", "B", "m1"],
        step_fit,
        lambda: None,
    )
    quantities, s_step = steps[0]
    assert quantities == ("seebeck",)
    assert "m1" in s_step.held
    assert result.status == "converged"
    assert "on a bound" not in (result.message or "")


def test_the_tie_break_starts_each_solution_from_its_own_band_1_mass():
    from seeband_core import two_step_fit

    overlap = {"mass_ratio": 100.0, "band_offset_k": -800.0, "fermi_energy": 100.0, "m1": 3.0}
    one_band = {"mass_ratio": 1.0, "band_offset_k": 18000.0, "fermi_energy": -300.0, "m1": 0.4}
    seconds = []

    def step_fit(step, callback, options):
        if options.quantities is not None:
            if step.starts == 0:
                return _engine_result(step.start, 3.1)
            return _engine_result(step.start | overlap, 3.0, [(step.start | one_band, 3.1)])
        seconds.append(step.start["m1"])
        options.score_sink.append(500.0 if step.start["m1"] == 3.0 else 20.0)
        return _engine_result(step.start, 20.0)

    result = two_step_fit.fit_in_two_steps(
        _request("dpb_s_rho_rh", held=frozenset()),
        "dpb_s_rho_rh",
        [*BAND, "A", "B", "m1"],
        step_fit,
        lambda: None,
    )
    assert seconds == [3.0, 0.4]
    assert result.parameters["band_offset_k"] == one_band["band_offset_k"]

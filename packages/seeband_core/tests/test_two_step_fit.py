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


def _empty_band_fit(empty_band, *, held=frozenset(), ratio_status="estimated", at_bounds=()):
    from seeband_core import two_step_fit
    from seeband_core.model_interface import Identifiability, ParameterIdentifiability

    seconds = []

    def step_fit(step, callback, options):
        if options.quantities == ("seebeck",):
            return _engine_result(step.start | {"mass_ratio": 40.0}, 3.0)
        seconds.append(step)
        result = _engine_result(step.start | {"mass_ratio": 0.4, "A": 2e4, "B": 0.8}, 20.0)
        identified = ParameterIdentifiability("identified", (), 0.01, 0.025)
        identifiability = Identifiability(
            ("mass_ratio", "A", "B"),
            (1.0,),
            False,
            "residual_rms_per_quantity",
            {},
            True,
            ("mass_ratio", "A", "B"),
            (),
            {"mass_ratio": identified, "A": identified, "B": identified},
        )
        return dataclasses.replace(
            result,
            parameter_status={"mass_ratio": ratio_status, "A": "estimated", "B": "estimated"},
            parameter_errors={"mass_ratio": 0.01, "A": 10.0, "B": 0.1},
            at_bounds=tuple(at_bounds),
            diagnostics=dataclasses.replace(result.diagnostics, identifiability=identifiability),
        )

    request = _request("dpb_s_rho_rh", held=held, bounds=BOUNDS | {"m1": Bounds(0.01, 10)})
    fitted = [n for n in [*BAND, "A", "B", "m1"]]
    result = two_step_fit.fit_in_two_steps(
        request, "dpb_s_rho_rh", fitted, step_fit, lambda: None, None, empty_band
    )
    return seconds, result


def _move(*names):
    from seeband_core.two_step_fit import EmptyBandMove

    return EmptyBandMove(("mass_ratio",), ("m1",), ("B",)) if not names else EmptyBandMove()


def test_an_empty_band_moves_its_mass_ratio_to_the_second_step():
    # Band 1 empty at the S solution and at the result: S leaves m₂/m₁ anywhere, so the second step
    # fits it with m₁ held at its start. The data fix only m₁·m₂/m₁ and A·B/(m₂/m₁): m₂/m₁, m₁ and
    # B are not determined, without errors, and so is the fit. The ratio is not conditional on the
    # bands, and the degrees of freedom count it in place of m₁.
    asked = []

    def empty_band(values):
        asked.append(values["mass_ratio"])
        return _move()

    (second,), result = _empty_band_fit(empty_band)
    assert asked == [40.0, 0.4]  # at the S solution, then at the result
    assert "mass_ratio" not in second.held
    assert {"band_offset_k", "fermi_energy", "m1"} <= second.held
    assert "m1" not in second.bounds
    assert second.bounds["mass_ratio"] == BOUNDS["mass_ratio"]
    assert second.start["mass_ratio"] == 40.0
    assert result.parameters["mass_ratio"] == 0.4
    assert result.parameters["m1"] == TRUTH["m1"]
    for name in ("mass_ratio", "m1", "B"):
        assert result.parameter_status[name] == "not_determined"
        assert name not in result.parameter_errors
        assert name in result.diagnostics.unidentified
    by_parameter = result.diagnostics.identifiability.by_parameter
    assert by_parameter["mass_ratio"].reasons == ("band_unseen",)
    assert by_parameter["A"].identification == "identified"
    assert result.parameter_status["A"] == "estimated"
    assert result.parameter_errors["A"] == 10.0
    assert result.status == "not_determined"
    engine = result.diagnostics.engine
    assert engine.conditional_on == ("band_offset_k", "fermi_energy")
    assert engine.dof == 10 - 2


def test_a_mass_ratio_at_its_bound_stays_at_bound():
    # m₂ is then limited by the m₁ start times the bound: the status says so.
    _, result = _empty_band_fit(
        lambda values: _move(), ratio_status="at_bound", at_bounds=("mass_ratio",)
    )
    assert result.parameter_status["mass_ratio"] == "at_bound"
    assert result.parameter_status["m1"] == "not_determined"


def test_where_the_second_step_makes_band_1_visible_the_held_start_is_a_condition():
    # Band 1 empty at the S solution, not at the result: m₁ matters, so the ratio keeps the second
    # step's status, conditional on the m₁ start, which is not determined.
    _, result = _empty_band_fit(
        lambda values: _move() if values["mass_ratio"] == 40.0 else _move("none")
    )
    assert result.parameter_status["mass_ratio"] == "estimated"
    assert result.parameter_status["B"] == "estimated"
    assert result.parameter_status["m1"] == "not_determined"
    assert result.diagnostics.engine.conditional_on == ("band_offset_k", "fermi_energy", "m1")
    assert result.status == "converged"


def test_a_mass_ratio_against_a_held_m1_is_conditional_on_it():
    # The user holds m₁: m₂/m₁ = m₂/m₁(held) is determined given that value.
    (second,), result = _empty_band_fit(lambda values: _move(), held=frozenset({"m1"}))
    assert "mass_ratio" not in second.held
    assert result.parameter_status["mass_ratio"] == "estimated"
    assert result.parameter_errors["mass_ratio"] == 0.01
    assert result.diagnostics.engine.conditional_on == ("band_offset_k", "fermi_energy", "m1")


def test_without_an_empty_band_the_second_step_holds_every_band_parameter():
    from seeband_core.two_step_fit import EmptyBandMove

    # Nothing freed: m₁ is not held either.
    (second,), result = _empty_band_fit(lambda values: EmptyBandMove((), ("m1",), ("B",)))
    assert set(BAND) <= second.held
    assert "m1" not in second.held
    assert result.parameters["mass_ratio"] == 40.0
    assert result.diagnostics.engine.conditional_on == BAND


# 300–700 K. Edges and Fermi energies in K: a gap of 20000 K is 1.7 eV.
@pytest.mark.parametrize(
    ("mode", "configuration", "changes", "moved"),
    [
        # n-type, E_F in the conduction band 1.7 eV above the valence band: band 1 empty.
        ("dpb_s_rho_rh", "vb_cb", {"fermi_energy": 20200.0, "band_offset_k": 20000.0}, True),
        # E_F in the gap at 0 K: no net carriers, so band 1 holds as many as band 2 (the 0 K
        # Fermi energy alone calls band 1 out of reach here: the rejected rule).
        ("dpb_s_rho_rh", "vb_cb", {"fermi_energy": 19800.0, "band_offset_k": 20000.0}, False),
        # The same with a light band 2, which moves μ(T) toward it and band 1's η below −15.
        (
            "dpb_s_rho_rh",
            "vb_cb",
            {"fermi_energy": 19800.0, "band_offset_k": 20000.0, "mass_ratio": 0.01},
            False,
        ),
        # Barely doped near the bipolar onset: band 1 carries a fifth of σ at 700 K.
        ("dpb_s_rho_rh", "vb_cb", {"fermi_energy": 21000.05, "band_offset_k": 21000.0}, False),
        # Band 1 empty but band 2's weight tiny (B/(m₂/m₁) = 1e-6): band 1 still conducts.
        (
            "dpb_s_rho_rh",
            "vb_cb",
            {"fermi_energy": 11000.0, "band_offset_k": 10800.0, "B": 1e-4, "mass_ratio": 100.0},
            False,
        ),
        # A small gap: band 1 is reached at high T although E_F lies in band 2.
        ("dpb_s_rho_rh", "vb_cb", {"fermi_energy": 3200.0, "band_offset_k": 3000.0}, False),
        # Band 2 empty, band 1 carries: S sets band 1, and m₂/m₁ stays with S.
        ("dpb_s_rho_rh", "vb_cb", {"fermi_energy": -300.0, "band_offset_k": 30000.0}, False),
        # Two valence bands, band 2 above band 1 and E_F in band 2 only: band 1 empty.
        ("dpb_s_rho_rh", "vb_vb", {"fermi_energy": 19800.0, "band_offset_k": 20000.0}, True),
        # Without R_H, ρ sees band 2's mass only with its weight: nothing moves.
        ("dpb_s_rho", "vb_cb", {"fermi_energy": 20200.0, "band_offset_k": 20000.0}, False),
    ],
)
def test_dpb_moves_the_mass_ratio_only_where_band_1_is_unseen_at_every_temperature(
    monkeypatch, mode, configuration, changes, moved
):
    from seeband_core import band_composition, band_engine_fit, two_step_fit

    seen = {}

    def capture(request, mode_id, band, step_fit, joint_fit, on_iteration=None, empty_band=None):
        seen["empty_band"] = empty_band

    monkeypatch.setattr(two_step_fit, "fit_in_two_steps", capture)
    band_engine_fit.fit_in_two_steps(
        registry.get("dpb"), _request(mode, explicit_bands=ExplicitBands(configuration))
    )
    move = seen["empty_band"](TRUTH | {"mass_ratio": 40.0} | changes)
    if moved:
        assert move == two_step_fit.EmptyBandMove(("mass_ratio",), ("m1",), ("B",))
    else:
        assert move == two_step_fit.EmptyBandMove()
    if configuration == "vb_cb" and changes["fermi_energy"] == 19800.0:
        far = band_composition.distant_bands((-1, 1), (0.0, 20000.0), 19800.0, 700.0)
        assert far.tolist() == [True, False]


def test_with_band_1_unseen_the_split_of_band_2_mass_changes_no_curve():
    # The invariance the rule rests on, at the curves: (m₁·k, m₂/m₁ / k, B / k) and (A·k, B / k),
    # to the μ(T) root tolerance.
    from seeband_core.explicit_transport import explicit_curves

    values = TRUTH | {"fermi_energy": 20200.0, "band_offset_k": 20000.0, "mass_ratio": 0.5}
    base = explicit_curves(VB_CB, "dpb_s_rho_rh", values, T, "acPh", 1.0, 1.0)
    for k in (0.1, 7.0):
        moved = values | {"m1": k, "mass_ratio": 0.5 / k, "B": 1.0 / k}
        rescaled = values | {"A": values["A"] * k, "B": 1.0 / k}
        for twin in (moved, rescaled):
            curves = explicit_curves(VB_CB, "dpb_s_rho_rh", twin, T, "acPh", 1.0, 1.0)
            for name, expected in base.items():
                np.testing.assert_allclose(curves[name], expected, rtol=1e-8)

"""The shared fit engine (`fit-engine-v1`): error model, starts, budget and alternatives."""

from dataclasses import replace

import numpy as np
import pytest
from seeband_core import engine_search
from seeband_core.engine_search import (
    FLOOR_FRACTIONS,
    RELATIVE_FLOOR_FRACTION,
    EngineOptions,
    FitProblem,
    OutsideDomain,
    Progress,
    error_model,
    run,
    runs_test,
)
from seeband_core.model_interface import Bounds

T = np.linspace(100.0, 800.0, 30)


def test_relative_errors_add_an_absolute_floor_in_quadrature():
    model = error_model(("hall", "seebeck", "resistivity"))
    y = np.array([-2.0, -1e-9, 0.0, 1.0])
    # R_H: 2 % of its largest value, a Hall misalignment of that order.
    np.testing.assert_allclose(
        model.sigma("hall", y), np.sqrt((0.1 * y) ** 2 + (FLOOR_FRACTIONS["hall"] * 2.0) ** 2)
    )
    # S: 1 µV/K, unless ε·f·max|S| is larger.
    s = np.array([2e-4, 1e-8, -5e-5])
    np.testing.assert_allclose(model.sigma("seebeck", s), np.sqrt((0.05 * s) ** 2 + 1e-12))
    # ρ never changes sign: only the small relative floor.
    rho = np.array([1e-5, 2e-5])
    floor = 0.05 * RELATIVE_FLOOR_FRACTION * 2e-5
    np.testing.assert_allclose(
        model.sigma("resistivity", rho), np.sqrt((0.05 * rho) ** 2 + floor**2)
    )


def test_sigma_follows_the_model_with_the_floor_from_the_data():
    model = error_model(("seebeck",))
    data = np.array([1e-4, 2e-4])
    curve = np.array([1.5e-4, 1.5e-4])
    np.testing.assert_allclose(
        model.sigma("seebeck", curve, data), np.sqrt((0.05 * curve) ** 2 + 1e-12)
    )


def test_the_default_relative_errors_are_the_round_robin_ranges():
    model = error_model(("seebeck", "resistivity", "hall"))
    assert model.kind == "relative"
    assert model.values == {"seebeck": 0.05, "resistivity": 0.05, "hall": 0.10}


def test_runs_count_sign_changes():
    assert runs_test(np.array([1.0, 1.0, -1.0, -1.0]))[0] == 2
    runs, expected, z = runs_test(np.array([1.0, -1.0] * 10))
    assert runs == 20 and expected == pytest.approx(11.0) and z > 3


def _problem(predict, start, bounds, y):
    return FitProblem(
        free=tuple(bounds),
        bounds=bounds,
        start=start,
        data={"seebeck": y},
        temperatures={"seebeck": T},
        predict=lambda v, subset=None: {
            "seebeck": predict(v)[subset["seebeck"]] if subset else predict(v)
        },
    )


def test_two_equal_minima_are_both_reported():
    """S = a²·T: a and −a fit equally; the engine keeps one as best and the other as alternative."""

    def predict(v):
        return v["a"] ** 2 * T * 1e-6

    y = predict({"a": 1.5})
    problem = _problem(predict, {"a": 0.5}, {"a": Bounds(-3.0, 3.0)}, y)
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=8))
    assert outcome.best is not None and abs(outcome.best.values["a"]) == pytest.approx(1.5)
    assert len(outcome.alternatives) == 1
    assert outcome.alternatives[0].values["a"] == pytest.approx(-outcome.best.values["a"])


@pytest.mark.parametrize("width", [5.0, 500.0])
def test_one_minimum_that_moves_with_its_errors_is_reported_once(width):
    """S = a·T on data that curve: σ from the model moves the minimum by far more than the starts
    that end in it differ, and it is one minimum however wide the bounds are. With so few points
    every start is refined on all of them, so all end in it."""
    few = np.linspace(100.0, 800.0, 6)
    y = 2e-6 * few * (few / 400.0) ** 0.2
    problem = FitProblem(
        free=("a",),
        bounds={"a": Bounds(-width, width)},
        start={"a": 1.0},
        data={"seebeck": y},
        temperatures={"seebeck": few},
        predict=lambda v, subset=None: {
            "seebeck": v["a"] * 1e-6 * (few[subset["seebeck"]] if subset else few)
        },
    )
    options = EngineOptions(error_model(("seebeck",)), budget_s=60, starts=8)
    outcome = run(problem, options)
    assert outcome.best is not None and outcome.best.status == "converged"
    assert outcome.alternatives == ()
    one_start = run(problem, replace(options, starts=0))
    assert one_start.best is not None
    assert outcome.best.evaluations > one_start.best.evaluations, "merged starts still count"


def test_starts_outside_the_domain_are_counted_and_skipped():
    def predict(v):
        if v["a"] < 0:
            raise OutsideDomain
        return v["a"] * T * 1e-6

    problem = _problem(predict, {"a": 0.5}, {"a": Bounds(-3.0, 3.0)}, predict({"a": 2.0}))
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=8, seed=1))
    assert outcome.best.values["a"] == pytest.approx(2.0)
    assert outcome.starts.requested == 9
    assert 0 < outcome.starts.outside_domain < 9
    assert outcome.starts.refined + outcome.starts.outside_domain == 9


def test_a_budget_spent_before_any_refinement_returns_the_best_screened_start():
    def predict(v):
        return v["a"] * T * 1e-6

    problem = _problem(predict, {"a": 0.5}, {"a": Bounds(-3.0, 3.0)}, predict({"a": 2.0}))
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=1e-9, starts=8))
    assert outcome.budget_reached
    assert outcome.best is not None and outcome.best.status == "budget_reached"
    assert outcome.starts.not_reached == 9


def test_a_bound_that_holds_the_fit_is_limiting_and_one_that_does_not_is_not():
    """S = (a + b)·T with a ≤ 1 and b ≤ 1, data from a + b = 3: both bounds hold the fit."""

    def predict(v):
        return (v["a"] + v["b"]) * T * 1e-6

    bounds = {"a": Bounds(0.0, 1.0), "b": Bounds(0.0, 1.0)}
    problem = _problem(predict, {"a": 0.5, "b": 0.5}, bounds, predict({"a": 1.5, "b": 1.5}))
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=2))
    assert outcome.best is not None and outcome.best.status == "converged"
    assert set(outcome.best.active) == {"a", "b"}
    assert set(outcome.bound_limited) == {"a", "b"}

    # The same box around data at a + b = 1: an exact fit at the upper corner binds nothing.
    problem = _problem(predict, {"a": 0.5, "b": 0.6}, bounds, predict({"a": 1.0, "b": 0.0}))
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=2))
    assert outcome.best is not None and outcome.best.chi2 < 1e-12
    assert outcome.bound_limited == ()


def test_start_counts_add_up():
    def predict(v):
        return v["a"] * T * 1e-6

    problem = _problem(predict, {"a": 0.5}, {"a": Bounds(-3.0, 3.0)}, predict({"a": 2.0}))
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=8))
    count = outcome.starts
    assert count.requested == count.outside_domain + count.refined + count.not_reached
    assert count.refinements_not_reached == 0 and not outcome.budget_reached


def test_the_latin_hypercube_starts_for_seed_1_are_pinned():
    """A change of the SciPy sampler API (`seed=` or `rng=`) must not move the starts."""
    calls: list[tuple[float, float]] = []

    def predict(v):
        calls.append((v["a"], v["b"]))
        return (v["a"] + v["b"]) * T * 1e-6

    bounds = {"a": Bounds(0.0, 1.0), "b": Bounds(0.0, 1.0)}
    problem = _problem(predict, {"a": 0.5, "b": 0.5}, bounds, predict({"a": 0.3, "b": 0.3}))
    calls.clear()
    run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=3, seed=1))
    np.testing.assert_allclose(
        calls[1:4],
        [[0.82939279, 0.34984543], [0.61861346, 0.01711685], [0.22938952, 0.85889118]],
        rtol=1e-7,
    )


def test_many_equal_minima_are_all_witnessed_even_beyond_the_fine_refinements():
    """S = sin²(a)·T has a minimum every π: more than the fine slots, all within Δχ²."""

    def predict(v):
        return np.sin(v["a"]) ** 2 * T * 1e-6 + 1e-7 * T

    y = predict({"a": 1.0})
    problem = _problem(predict, {"a": 0.2}, {"a": Bounds(-12.0, 12.0)}, y)
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=24))
    assert outcome.best is not None and outcome.best.chi2 < 1e-10
    found = {round(float(s.values["a"]), 3) for s in (outcome.best, *outcome.alternatives)}
    assert len(found) > 3
    assert any(s.status == "not_refined" for s in outcome.alternatives)


def test_a_model_without_results_on_every_point_fails_instead_of_claiming_the_budget():
    def predict(v, subset=None):
        if subset is None:
            raise OutsideDomain  # only the full grid has no result
        return {"seebeck": (v["a"] * T * 1e-6)[subset["seebeck"]]}

    problem = FitProblem(
        free=("a",),
        bounds={"a": Bounds(0.1, 3.0)},
        start={"a": 0.5},
        data={"seebeck": np.full(T.size, 1e-4)},
        temperatures={"seebeck": T},
        predict=predict,
    )
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=2))
    assert outcome.best is None and not outcome.budget_reached
    assert outcome.starts.refinements_outside_domain > 0


def test_a_solution_held_by_a_bound_is_not_relabelled():
    from seeband_core.engine_search import Solution, _canonical, _Coordinates

    bounds = {"a": Bounds(0.0, 1.0), "b": Bounds(0.0, 2.0)}
    problem = FitProblem(
        free=("a", "b"),
        bounds=bounds,
        start={"a": 0.5, "b": 0.5},
        data={"seebeck": T},
        temperatures={"seebeck": T},
        predict=lambda v, subset=None: {"seebeck": T},
        canonical=lambda v: {"a": v["b"], "b": v["a"]},
    )
    held = Solution({"a": 1.0, "b": 0.5}, 0.0, "converged", 0.0, ("a",), 1, "start")
    coordinates = _Coordinates(problem.free, bounds)
    assert _canonical(held, problem, coordinates, lambda v: np.zeros(1)) is held


def test_interpolated_points_count_as_the_measured_ones():
    def predict(v):
        return v["a"] * T * 1e-6

    y = predict({"a": 2.0}) * (1 + 0.03 * np.sin(np.arange(T.size)))
    plain = _problem(predict, {"a": 1.0}, {"a": Bounds(0.1, 5.0)}, y)
    options = EngineOptions(error_model(("seebeck",)), budget_s=60, starts=2)
    full = run(plain, options)
    counted = run(replace(plain, measured={"seebeck": 6}), options)
    assert counted.points == 6 and full.points == T.size
    assert counted.point_weight["seebeck"] == pytest.approx(np.sqrt(6 / T.size))
    assert counted.best.values["a"] == pytest.approx(full.best.values["a"], rel=1e-6)
    assert counted.best.chi2 == pytest.approx(full.best.chi2 * 6 / T.size, rel=1e-6)


def test_a_best_the_budget_leaves_unrefined_after_reweighting_is_not_converged(monkeypatch):
    import seeband_core.engine_search as engine

    def predict(v):
        return (v["a"] + v["b"] * T / 800.0) * 1e-4

    y = predict({"a": 1.0, "b": 0.5}) * (1 + 0.05 * np.sin(np.arange(T.size)))
    problem = _problem(predict, {"a": 0.5, "b": 0.2}, {"a": Bounds(0.1, 5), "b": Bounds(0, 2)}, y)
    original = engine._reweight
    clock = engine.time.monotonic

    def late(*args, **kwargs):
        monkeypatch.setattr(engine.time, "monotonic", lambda: clock() + 1e6)
        return original(*args, **kwargs)

    monkeypatch.setattr(engine, "_reweight", late)
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=2))
    assert outcome.best is not None and outcome.best.status == "budget_reached"
    assert outcome.best.stationarity is None and outcome.budget_reached


def test_residuals_that_would_overflow_the_jacobian_are_outside_the_domain():
    """S = e^a·T: near a = 690 the whitened residuals are finite but their differences overflow.

    The finite-difference Jacobian of such a point holds inf, which the solver refuses; the engine
    must treat the point as outside the domain instead of failing the whole fit.
    """

    def predict(v):
        return 1e-6 * T * np.exp(v["a"])

    problem = _problem(predict, {"a": 0.5}, {"a": Bounds(0.0, 690.0)}, predict({"a": 1.0}))
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=8, seed=1))
    assert outcome.best is not None and outcome.best.values["a"] == pytest.approx(1.0)
    assert outcome.starts.outside_domain > 0


def test_progress_reports_each_iteration_that_lowers_its_stages_chi2(monkeypatch):
    """S = a·exp(b·T/1000): the quick pass, then all points, then the reweighted best. With no
    other iteration due, only those that lower χ² are sent."""
    monkeypatch.setattr(engine_search, "REPORT_INTERVAL_S", np.inf)

    def predict(v):
        return v["a"] * np.exp(v["b"] * T / 1000.0) * 1e-6

    noise = 1.0 + 0.01 * np.sin(np.arange(T.size) * 1.7)
    y = predict({"a": 20.0, "b": 1.3}) * noise
    bounds = {"a": Bounds(1.0, 100.0), "b": Bounds(-3.0, 3.0)}
    problem = _problem(predict, {"a": 2.0, "b": -2.0}, bounds, y)
    seen: list[Progress] = []
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), starts=3), seen.append)
    assert outcome.best is not None and outcome.best.status == "converged"
    stages = [p.stage for p in seen]
    assert stages[0] == "quick" and "all" in stages
    # In order: no stage comes back once the next has begun.
    order = [s for i, s in enumerate(stages) if i == 0 or s != stages[i - 1]]
    assert order == [s for s in ("quick", "all", "final") if s in stages]
    for stage in set(stages):
        chi2 = [p.chi2 for p in seen if p.stage == stage]
        assert all(b < a for a, b in zip(chi2, chi2[1:], strict=False)), stage
    assert all(b.iteration > a.iteration for a, b in zip(seen, seen[1:], strict=False))
    assert all(b.elapsed_s >= a.elapsed_s for a, b in zip(seen, seen[1:], strict=False))
    for p in seen:
        assert set(p.values) == {"a", "b"}
        assert all(bounds[n].lower <= p.values[n] <= bounds[n].upper for n in bounds)
    # The last report of the last stage is the result.
    last = seen[-1]
    assert last.chi2 == pytest.approx(outcome.best.chi2, rel=1e-9)
    assert last.values["a"] == pytest.approx(outcome.best.values["a"], rel=1e-6)


def test_progress_sends_the_other_iterations_too(monkeypatch):
    """Two minima, a = ±2: the starts refined into the worse one are sent as they move, so a fit
    never sits still while it refines a start that does not lower χ²."""
    monkeypatch.setattr(engine_search, "REPORT_INTERVAL_S", 0.0)

    def predict(v):
        return (v["a"] ** 2 - 4.0) ** 2 * 1e-6 + 1e-6 * T / 100.0 + 1e-7 * v["a"]

    problem = _problem(predict, {"a": -1.5}, {"a": Bounds(-3.0, 3.0)}, predict({"a": 2.0}))
    seen: list[Progress] = []
    outcome = run(problem, EngineOptions(error_model(("seebeck",)), starts=6), seen.append)
    assert outcome.best is not None
    # Every solver iteration is sent, in order, none skipped.
    assert [p.iteration for p in seen] == list(range(1, len(seen) + 1))
    # Some start is sent although it does not lower its stage's best χ² so far.
    best: dict[str, float] = {}
    above = 0
    for p in seen:
        above += p.chi2 >= best.get(p.stage, np.inf)
        best[p.stage] = min(best.get(p.stage, np.inf), p.chi2)
    assert above > 0
    # Within one refinement χ² never rises: a step is the solver's accepted step.
    for a, b in zip(seen, seen[1:], strict=False):
        if (a.stage, a.start) == (b.stage, b.start):
            assert b.chi2 <= a.chi2 * (1 + 1e-12)


def test_reporter_sends_others_at_most_every_interval(monkeypatch):
    """Each iteration that lowers its stage's best χ² is sent; any other only once
    `REPORT_INTERVAL_S` has passed since the last one sent."""
    clock = [0.0]
    monkeypatch.setattr(engine_search.time, "monotonic", lambda: clock[0])
    sent: list[Progress] = []
    reporter = engine_search._Reporter(sent.append, 0.0)
    step = reporter.stepper("all", "lhs[0]", lambda x: {"a": float(x[0])})
    x = np.array([0.5])
    for t, chi2 in [(0.0, 5.0), (0.01, 6.0), (0.02, 4.0), (0.03, 7.0), (0.08, 7.0), (0.09, 3.0)]:
        clock[0] = t
        step(chi2, x)
    # 6 at 0.01 s and 7 at 0.03 s come too soon after a sent one; 7 at 0.08 s is due.
    assert [(p.iteration, p.chi2) for p in sent] == [(1, 5.0), (3, 4.0), (5, 7.0), (6, 3.0)]


def test_progress_that_raises_ends_the_fit():
    def predict(v):
        return v["a"] * T * 1e-6

    problem = _problem(predict, {"a": 0.5}, {"a": Bounds(-3.0, 3.0)}, predict({"a": 2.0}))

    class Stop(Exception):
        pass

    def stop(_progress: Progress) -> None:
        raise Stop

    with pytest.raises(Stop):
        run(problem, EngineOptions(error_model(("seebeck",)), starts=2), stop)

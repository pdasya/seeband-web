"""The shared fit engine (`fit-engine-v1`): error model, starts, budget and alternatives."""

from dataclasses import replace

import numpy as np
import pytest
from seeband_core.fit_engine import (
    FLOOR_FRACTIONS,
    RELATIVE_FLOOR_FRACTION,
    ZERO_END_DECADES,
    EngineOptions,
    FitProblem,
    OutsideDomain,
    error_model,
    from_unit_coordinate,
    run,
    runs_test,
    unit_coordinate,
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

    # Linear coordinates: each start is 1 + its unit point.
    bounds = {"a": Bounds(1.0, 2.0), "b": Bounds(1.0, 2.0)}
    problem = _problem(predict, {"a": 1.5, "b": 1.5}, bounds, predict({"a": 1.3, "b": 1.3}))
    calls.clear()
    run(problem, EngineOptions(error_model(("seebeck",)), budget_s=60, starts=3, seed=1))
    np.testing.assert_allclose(
        np.asarray(calls[1:4]) - 1.0,
        [[0.82939279, 0.34984543], [0.61861346, 0.01711685], [0.22938952, 0.85889118]],
        rtol=1e-7,
    )


def test_an_interval_with_one_end_at_zero_spreads_over_decades_and_keeps_zero():
    """A scale parameter on [0, x] or [−x, 0]: about logarithmic over the top decades, linear down
    to 0, and the same interval, both ends included."""
    for bound in (Bounds(0.0, 1e5), Bounds(-20.0, 0.0)):
        end = bound.upper if bound.lower == 0 else bound.lower
        zero_unit = 0.0 if bound.lower == 0 else 1.0
        assert unit_coordinate(bound, 0.0) == zero_unit
        assert from_unit_coordinate(bound, zero_unit) == 0.0
        assert from_unit_coordinate(bound, 1.0 - zero_unit) == end
        for fraction in (1e-9, 1e-6, 1e-3, 0.37, 1.0):
            value = fraction * end
            back = from_unit_coordinate(bound, unit_coordinate(bound, value))
            assert back == pytest.approx(value, rel=1e-12, abs=1e-300)
        # Each decade below the far end takes about a sixth of the interval.
        decade = abs(unit_coordinate(bound, end / 10) - unit_coordinate(bound, end / 100))
        assert decade == pytest.approx(1 / ZERO_END_DECADES, rel=1e-3)
    # A positive interval over a decade stays logarithmic, a straddling one linear.
    assert unit_coordinate(Bounds(0.1, 10.0), 1.0) == pytest.approx(0.5)
    assert unit_coordinate(Bounds(-1.0, 3.0), 0.0) == pytest.approx(0.25)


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
    from seeband_core.fit_engine import Solution, _canonical, _Coordinates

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
    import seeband_core.fit_engine as engine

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

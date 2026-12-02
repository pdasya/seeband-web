"""The shared fit engine (`fit-engine-v1`): error model, starts, budget and alternatives."""

import numpy as np
import pytest
from seeband_core.fit_engine import (
    RELATIVE_FLOOR_FRACTION,
    EngineOptions,
    FitProblem,
    OutsideDomain,
    error_model,
    run,
    runs_test,
)
from seeband_core.model_interface import Bounds

T = np.linspace(100.0, 800.0, 30)


def test_relative_errors_have_a_floor_near_zero():
    model = error_model(("hall",), relative={"hall": 0.1})
    y = np.array([-2.0, -1e-9, 0.0, 1.0])
    sigma = model.sigma("hall", y)
    np.testing.assert_allclose(sigma, 0.1 * np.maximum(np.abs(y), RELATIVE_FLOOR_FRACTION * 2.0))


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

"""The check every fit of the site passes: held values stay, fitted ones end inside their bounds."""

from types import SimpleNamespace

import pytest
from seeband_core.bounded_fit import (
    FERMI_OUTSIDE_BOUNDS,
    OUTSIDE_BOUNDS,
    broken_limits,
    fit_within_bounds,
)
from seeband_core.model_interface import Bounds, FitRequest, FitResult, IterationUpdate

START = {"gap": 1.0, "mass": 2.0, "A": 5.0}
REQUEST = FitRequest(
    "mode", {}, START, {"gap": Bounds(0.0, 3.0), "A": Bounds(1.0, 1e7)}, held=frozenset({"mass"})
)


def _model(result, updates=()):
    def fit(request, on_iteration=None):
        for update in updates:
            on_iteration(update)
        return result

    return SimpleNamespace(fit=fit)


def _result(status="converged", **changes):
    statuses = {"gap": "estimated", "mass": "held", "A": "at_bound"}
    return FitResult(START | changes, status, parameter_status=statuses, at_bounds=("A",))


@pytest.mark.parametrize("gap", [0.0, 3.0, 3.0 + 1e-12, 1.7])
def test_a_result_within_the_limits_is_returned_as_it_is(gap):
    result = _result(gap=gap)
    assert fit_within_bounds(_model(result), REQUEST) is result


@pytest.mark.parametrize(
    "changes", [{"gap": 3.001}, {"gap": -1e-6}, {"gap": float("nan")}, {"mass": 2.0 + 1e-12}]
)
def test_a_result_that_breaks_a_limit_fails_with_the_start_values(changes):
    result = fit_within_bounds(_model(_result(**changes)), REQUEST)
    assert result.status == "failed" and result.message == OUTSIDE_BOUNDS
    assert result.parameters == START
    assert result.parameter_status == {"gap": "not_assessed", "mass": "held", "A": "not_assessed"}
    assert result.at_bounds == () and result.diagnostics is None


def test_a_fermi_energy_past_its_bounds_says_what_they_limit():
    request = FitRequest("mode", {}, {"fermi_energy": 0.0}, {"fermi_energy": Bounds(-1.0, 1.0)})
    result = fit_within_bounds(_model(FitResult({"fermi_energy": 2.0}, "converged")), request)
    assert result.status == "failed" and result.message == FERMI_OUTSIDE_BOUNDS


def test_a_failed_fit_keeps_its_own_message():
    failed = FitResult(START | {"gap": 9.0}, "failed", message="why")
    result = fit_within_bounds(_model(failed), REQUEST)
    assert result.message == "why" and result.parameters == START


def test_updates_never_show_values_outside_the_limits():
    tried = [START | {"gap": 9.0}, START | {"gap": 2.0}, START | {"gap": -4.0}]
    updates = [IterationUpdate(i, p, chi2=float(i), start="far") for i, p in enumerate(tried)]
    seen = []
    fit_within_bounds(_model(_result(), updates), REQUEST, seen.append)
    # The feed goes on, with the last values inside and no χ², which belongs to the others.
    assert [u.iteration for u in seen] == [0, 1, 2]
    assert [u.parameters["gap"] for u in seen] == [1.0, 2.0, 2.0]
    assert [u.chi2 for u in seen] == [None, 1.0, None]
    assert not any(broken_limits(REQUEST, u.parameters) for u in seen)

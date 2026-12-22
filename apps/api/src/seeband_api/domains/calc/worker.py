"""What runs in a worker process. It imports the models once, and holds no state between calls."""

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from seeband_core.fit_quality import Rmse
from seeband_core.math_module import NoFiniteChemicalPotentialError
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest, CurveResult, Measurement, Quantity
from seeband_core.partial_calculation import (
    CalculationIssue,
    partial_curve,
    partial_rmse,
    reusing_potentials,
)

from seeband_api.shared.worker_process import CalculationFailed


@dataclass(frozen=True, eq=False)
class CalcOutcome:
    curve: CurveResult
    rmse: Mapping[Quantity, Rmse]
    issues: tuple[CalculationIssue, ...] = ()


def calculate(
    model_id: str,
    request: CurveRequest,
    measurements: Mapping[Quantity, Measurement],
    rmse_points: int,
) -> CalcOutcome:
    """Returns the curves, and the RMSE against any measurements. The route validates the request.

    So a `ValueError` here comes from the numbers.
    """
    model = registry.get(model_id)
    try:
        curve, curve_issues = partial_curve(model, request)
        rmse, rmse_issues = partial_rmse(model, request, measurements, rmse_points)
    except NoFiniteChemicalPotentialError as error:
        raise CalculationFailed(type(error).__name__, error.code) from error
    except (ArithmeticError, ValueError) as error:
        raise CalculationFailed(type(error).__name__) from error
    return CalcOutcome(curve, rmse, (*curve_issues, *rmse_issues))


class KindCrashed(Exception):
    """A kind raised what a calculation never should: a bug, which `/api/calc` would answer 500.

    Carries the exception's type only, as its message can quote the input.
    """


class KindOutOfTime(Exception):
    """The batch's time ran out before this kind started."""


KindAnswer = CalcOutcome | CalculationFailed | KindCrashed | KindOutOfTime


def _answer(
    model_id: str,
    request: CurveRequest,
    measurements: Mapping[Quantity, Measurement],
    rmse_points: int,
) -> KindAnswer:
    try:
        return calculate(model_id, request, measurements, rmse_points)
    except CalculationFailed as failure:
        return failure
    # Any other kind still has its answer, where one request each would have had it.
    except Exception as error:
        return KindCrashed(type(error).__name__)


def calculate_each(
    model_id: str,
    requests: Sequence[CurveRequest],
    measurements: Mapping[Quantity, Measurement],
    rmse_points: int,
    budget_s: float,
) -> tuple[KindAnswer, ...]:
    """`calculate` for each request, which differ only in their kind, as one job.

    One μ(T) scope holds them all, so the kinds solve it once between them. Each scope keys its
    roots on everything a solve reads and gives those of a fresh solve to the last bit, so every
    curve is that of its own `calculate`. A kind that fails returns its failure, and leaves the
    others standing.

    The first kind always starts. A kind not started within `budget_s` of the job's start is not
    started at all, so the job ends at most one kind's time past it, with the finished kinds kept.
    """
    deadline = time.monotonic() + budget_s
    answers: list[KindAnswer] = []
    with reusing_potentials():
        for request in requests:
            if answers and time.monotonic() >= deadline:
                answers.append(KindOutOfTime())
            else:
                answers.append(_answer(model_id, request, measurements, rmse_points))
    return tuple(answers)

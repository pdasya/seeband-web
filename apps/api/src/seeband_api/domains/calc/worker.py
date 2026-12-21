"""What runs in a worker process. It imports the models once, and holds no state between calls."""

from collections.abc import Mapping
from dataclasses import dataclass

from seeband_core.fit_quality import Rmse
from seeband_core.math_module import NoFiniteChemicalPotentialError
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest, CurveResult, Measurement, Quantity
from seeband_core.partial_calculation import CalculationIssue, partial_curve, partial_rmse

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

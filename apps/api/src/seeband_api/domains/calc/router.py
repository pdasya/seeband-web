"""`POST /api/calc`: curves for given parameters, and optionally their RMSE. It keeps no state.

`POST /api/calc/batch` gives several kinds of curve for the same inputs from one calculation.
"""

from typing import Any

from seeband_api.domains.calc.schemas import (
    CalcBatchRequest,
    CalcBatchResponse,
    CalcRequest,
    CalcResponse,
)
from seeband_api.domains.calc.service import calculate_batch, calculate_curves
from seeband_api.shared.calc_pool import CalcPoolDep
from seeband_api.shared.errors import CALCULATION_ERROR_EXAMPLES, ErrorResponse
from seeband_api.shared.request_checks import MaxPointsDep
from seeband_api.shared.routing import api_router, service_busy, too_many_requests

router = api_router("calc")


def _responses(invalid: str) -> dict[int | str, dict[str, Any]]:
    return {
        422: {
            "model": ErrorResponse,
            "description": invalid,
            "content": {
                "application/json": {
                    "examples": {
                        name: {"value": value} for name, value in CALCULATION_ERROR_EXAMPLES.items()
                    }
                }
            },
        },
        429: too_many_requests(("rate_limited", "client_calc_limit")),
        503: service_busy(),
    }


@router.post("/calc", responses=_responses("Invalid request or calculation has no result"))
async def post_calc(body: CalcRequest, pool: CalcPoolDep, max_points: MaxPointsDep) -> CalcResponse:
    return await calculate_curves(body, pool, max_points)


@router.post(
    "/calc/batch",
    responses=_responses(
        "Invalid request for every kind. A kind that is refused or has no result answers in its "
        "own item, and the batch with 200."
    ),
)
async def post_calc_batch(
    body: CalcBatchRequest, pool: CalcPoolDep, max_points: MaxPointsDep
) -> CalcBatchResponse:
    return await calculate_batch(body, pool, max_points)

"""`POST /api/calc`: curves for given parameters, and optionally their RMSE. It keeps no state."""

from seeband_api.domains.calc.schemas import CalcRequest, CalcResponse
from seeband_api.domains.calc.service import calculate_curves
from seeband_api.shared.calc_pool import CalcPoolDep
from seeband_api.shared.errors import CALCULATION_ERROR_EXAMPLES, ErrorResponse
from seeband_api.shared.request_checks import MaxPointsDep
from seeband_api.shared.routing import api_router, service_busy, too_many_requests

router = api_router("calc")


@router.post(
    "/calc",
    responses={
        422: {
            "model": ErrorResponse,
            "description": "Invalid request or calculation has no result",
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
    },
)
async def post_calc(body: CalcRequest, pool: CalcPoolDep, max_points: MaxPointsDep) -> CalcResponse:
    return await calculate_curves(body, pool, max_points)

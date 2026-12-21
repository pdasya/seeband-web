"""`POST /api/doping-sweep`: Pisarenko and Jonker curves at one temperature. It keeps no state."""

from seeband_api.domains.doping_sweep.schemas import DopingSweepRequest, DopingSweepResponse
from seeband_api.domains.doping_sweep.service import sweep_doping
from seeband_api.shared.calc_pool import CalcPoolDep
from seeband_api.shared.errors import ErrorResponse
from seeband_api.shared.request_checks import MaxPointsDep
from seeband_api.shared.routing import api_router, service_busy, too_many_requests

router = api_router("doping-sweep")


@router.post(
    "/doping-sweep",
    responses={
        422: {
            "model": ErrorResponse,
            "description": "Invalid request or no result",
            "content": {
                "application/json": {
                    "examples": {
                        "calculation_failed": {
                            "value": {
                                "code": "calculation_failed",
                                "message": (
                                    "The calculation has no result for these parameters and "
                                    "temperatures"
                                ),
                                "details": [
                                    {
                                        "location": ["parameters"],
                                        "code": "no_sweep",
                                        "message": "No point of the sweep has a result",
                                    }
                                ],
                            }
                        }
                    }
                }
            },
        },
        429: too_many_requests(("rate_limited", "client_calc_limit")),
        503: service_busy(),
    },
)
async def post_doping_sweep(
    body: DopingSweepRequest, pool: CalcPoolDep, max_points: MaxPointsDep
) -> DopingSweepResponse:
    return await sweep_doping(body, pool, max_points)

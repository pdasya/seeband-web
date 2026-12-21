"""Liveness and readiness checks."""

from fastapi import Request

from seeband_api.domains.health.schemas import HealthResponse, ReadyResponse
from seeband_api.shared.calc_pool import CalcPool
from seeband_api.shared.errors import ApiError
from seeband_api.shared.routing import api_router
from seeband_api.shared.version import API_COMMIT, API_VERSION

router = api_router("health")


@router.get("/health")
async def get_health() -> HealthResponse:
    return HealthResponse(status="ok", version=API_VERSION, commit=API_COMMIT)


@router.get(
    "/ready",
    responses={503: {"description": "The calculation workers are not ready yet."}},
)
async def get_ready(request: Request) -> ReadyResponse:
    """Whether the API can calculate: its worker processes have started and answered.

    `/api/health` says the server answers; this says it can also take calculations, so that a proxy
    or an orchestrator sends traffic only once it can.
    """
    pool: CalcPool = request.app.state.calc_pool
    if not pool.ready:
        raise ApiError(
            503,
            "not_ready",
            "The calculation workers are starting. Try again shortly.",
            headers={"Retry-After": "1"},
        )
    return ReadyResponse(status="ready")

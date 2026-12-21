"""`POST /api/band-diagram`: the local parabolic bands for given parameters."""

from seeband_api.domains.band_diagram.schemas import BandDiagramRequest, BandDiagramResponse
from seeband_api.domains.band_diagram.service import draw_band_diagram
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("band-diagram")


@router.post(
    "/band-diagram", responses={429: too_many_requests()}, response_model_exclude_none=True
)
def post_band_diagram(body: BandDiagramRequest) -> BandDiagramResponse:
    return draw_band_diagram(body)

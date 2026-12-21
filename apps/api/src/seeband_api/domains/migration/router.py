"""Convert a historical DPB point with a researcher-supplied absolute DOS scale."""

from seeband_api.domains.migration.schemas import ConvertedDpbPoint, LegacyDpbPoint
from seeband_api.domains.migration.service import convert_legacy_point
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("dpb")


@router.post("/dpb/migrate", responses={429: too_many_requests()})
def migrate_dpb(body: LegacyDpbPoint) -> ConvertedDpbPoint:
    return convert_legacy_point(body)

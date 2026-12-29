"""The conversions that opening an old session needs."""

from seeband_api.domains.migration.schemas import (
    ConvertedDpbPoint,
    ConvertedFermiEnergy,
    FermiEnergyPoint,
    LegacyDpbPoint,
)
from seeband_api.domains.migration.service import convert_fermi_energy, convert_legacy_point
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("dpb")
level_router = api_router("fermi-energy")


@router.post("/dpb/migrate", responses={429: too_many_requests()})
def migrate_dpb(body: LegacyDpbPoint) -> ConvertedDpbPoint:
    return convert_legacy_point(body)


@level_router.post(
    "/fermi-energy/convert",
    response_model_exclude_none=True,
    responses={429: too_many_requests()},
)
def convert_level(body: FermiEnergyPoint) -> ConvertedFermiEnergy:
    return convert_fermi_energy(body)

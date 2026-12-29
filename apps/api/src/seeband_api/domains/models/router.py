"""`GET /api/models`: what clients build their forms from, generated from the model registry.

Fields that do not apply are left out of the response, rather than sent as null. FastAPI drops null
from examples in the contract, so this way the mock's example equals the real response.
"""

from typing import Annotated

from fastapi import Header, Query, Response

from seeband_api.domains.models.schemas import ModelsResponse
from seeband_api.domains.models.service import registry_etag, registry_example, registry_response
from seeband_api.shared.request_checks import Filling, Parameterization
from seeband_api.shared.routing import api_router

# Clients revalidate, as a client holding old descriptions could offer a mode that is now disabled.
CACHE_CONTROL = "no-cache"

router = api_router("models")


@router.get(
    "/models",
    response_model=ModelsResponse,
    response_model_exclude_none=True,
    responses={
        200: {
            "headers": {
                "Cache-Control": {"schema": {"type": "string"}, "example": CACHE_CONTROL},
                "ETag": {"schema": {"type": "string"}, "example": registry_etag()},
            },
            "content": {
                "application/json": {
                    "examples": {
                        "registry": {"value": registry_example()},
                        # The first stays the default; three bands come with their own list.
                        "band_composition": {
                            "summary": "parameterization=band_composition_v1",
                            "value": registry_example("band_composition_v1"),
                        },
                    }
                }
            },
        },
        304: {"description": "The descriptions have not changed since the given `If-None-Match`"},
    },
)
async def get_models(
    response: Response,
    parameterization: Parameterization = "legacy_fermi",
    filling: Annotated[
        Filling,
        Query(
            description="The parameter that fills the bands of every model but DPB, whose "
            "`parameterization` says it: `fermi_energy`, or `mu_300_k` for `chemical_potential`."
        ),
    ] = "fermi_energy",
    if_none_match: Annotated[str | None, Header()] = None,
) -> ModelsResponse | Response:
    etag = registry_etag(parameterization, filling)
    headers = {"Cache-Control": CACHE_CONTROL, "ETag": etag}
    if if_none_match is not None and (if_none_match.strip() == "*" or etag in if_none_match):
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return registry_response(parameterization, filling)

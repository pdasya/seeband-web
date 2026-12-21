"""`POST /api/parse`: read measured data from text, and optionally interpolate it.

The body is JSON holding the text, not a file upload. A multipart parser writes a large upload to a
temporary file, and measurements must not reach the disk. So nothing outlives the request.

`GET /api/demo`: the synthetic dataset, for visitors without data.

It goes through the parser, so that it has the form and meaning of a user's parsed file, and a
client needs no second path for it.
"""

from typing import Any

from seeband_api.domains.parse.schemas import (
    PARSE_EXAMPLE_RESPONSES,
    DemoResponse,
    ParseRequest,
    ParseResponse,
)
from seeband_api.domains.parse.service import demo_response, parse_text
from seeband_api.shared.calc_pool import CalcPoolDep
from seeband_api.shared.request_checks import MaxPointsDep
from seeband_api.shared.routing import api_router, service_busy, too_many_requests

router = api_router("parse")


def _example(body: dict[str, Any]) -> dict[str, Any]:
    return {"value": body}


@router.post(
    "/parse",
    response_model_exclude_none=True,
    responses={
        200: {
            "content": {
                "application/json": {
                    "examples": {
                        name: _example(body) for name, body in PARSE_EXAMPLE_RESPONSES.items()
                    }
                }
            }
        },
        429: too_many_requests(("rate_limited", "client_calc_limit")),
        503: service_busy(),
    },
)
async def post_parse(
    body: ParseRequest, pool: CalcPoolDep, max_points: MaxPointsDep
) -> ParseResponse:
    return await parse_text(body, pool, max_points)


demo_router = api_router("demo")


@demo_router.get(
    "/demo",
    response_model_exclude_none=True,
    responses={
        200: {
            "content": {
                "application/json": {
                    "examples": {
                        "demo": {"value": demo_response().model_dump(exclude_none=True)},
                    }
                }
            }
        }
    },
)
async def get_demo() -> DemoResponse:
    return demo_response()

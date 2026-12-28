"""`POST /api/fit`: fit a model to measurements, in a process of its own, as a stream of events.

A request that cannot run is refused with a plain error, before the stream starts. Closing the
connection is how a client stops a fit, so a fit needs no id, and the API keeps no state.

`POST /api/start`: start values from the data, for the selected model and fit mode.

It takes the body of `POST /api/fit` and answers at once, without a stream. The carrier type comes
from the sign of S (or the one chosen). Explicit DPB then takes the neural net's best layout; the
other models refine the start with a short pre-fit on a few points of each quantity in the fit
range. The answer is never worse on the points in the fit range than the
start it was sent (`seeband_core.smart_start`).
"""

from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.sse import EventSourceResponse

from seeband_api.domains.fit.runner import FitRunnerDep
from seeband_api.domains.fit.schemas import STREAM_EXAMPLES, FitEvent, StartRequest, StartResponse
from seeband_api.domains.fit.service import AcceptedFit, accept_fit, find_start, last_event
from seeband_api.shared.request_checks import MaxPointsDep
from seeband_api.shared.request_limits import client_key
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("fit")


class _FitEventStream(EventSourceResponse):
    """Keeps errors as JSON in the contract, as they are, with the 200 still as a stream.

    FastAPI writes the 200 as `text/event-stream` itself, and lists every other response of a route
    under this media type.
    """

    media_type = "application/json"


@router.post(
    "/fit",
    response_class=_FitEventStream,
    response_model_exclude_none=True,
    responses={
        200: {
            "description": "Events of the fit. The last is `done` or `error`",
            "content": {"text/event-stream": {"examples": STREAM_EXAMPLES}},
        },
        429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited")),
    },
)
async def post_fit(fit: Annotated[AcceptedFit, Depends(accept_fit)]) -> AsyncIterable[FitEvent]:
    while (event := await fit.events.get()) is not None:
        yield event
    yield last_event(fit.task, fit.accepted, fit.band_1_valleys)


start_router = api_router("start")


@start_router.post(
    "/start",
    response_model=StartResponse,
    responses={429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited"))},
)
async def post_start(
    body: StartRequest, request: Request, runner: FitRunnerDep, max_points: MaxPointsDep
) -> StartResponse:
    return await find_start(
        body, runner, max_points, client_key(request.scope), request.is_disconnected
    )

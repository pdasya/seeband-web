"""`POST /api/start`: start values from the data, for the selected model and fit mode.

It takes the body of `POST /api/fit` and answers at once, without a stream. The carrier type comes
from the sign of S (or the one chosen), and a short pre-fit on a few points of each quantity in the
fit range refines the start. The answer is never worse on the points in the fit range than the
start it was sent (`seeband_core.smart_start`).
"""

from typing import Literal

from pydantic import BaseModel
from seeband_core.model_interface import CarrierType

from seeband_api.fit import FitApiRequest, _to_core_request
from seeband_api.fit_runner import FitRunnerDep
from seeband_api.fit_worker import run_start
from seeband_api.request_checks import MaxPointsDep
from seeband_api.routing import api_router, too_many_requests

router = api_router("start")


class StartResponse(BaseModel):
    """Start values in core units, by the parameter names of the fit mode, every parameter of the
    start included. `source` says which candidate has the lowest χ² on the points in the fit range,
    with the engine's default errors: `given` the start sent, `carrier_type` that start with its
    bands set for the carrier type, `prefit` a short fit on a few points of each quantity.
    `carrier_type` is the one used, None where neither S nor the request gives one, and
    `carrier_type_from_s` says whether S gave it. `chi2` and `chi2_given` are the χ² of the answer
    and of the start sent, None where it has no curve."""

    values: dict[str, float]
    source: Literal["prefit", "carrier_type", "given"]
    carrier_type: CarrierType | None
    carrier_type_from_s: bool
    chi2: float | None
    chi2_given: float | None


@router.post(
    "/start",
    response_model=StartResponse,
    responses={429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited"))},
)
async def post_start(
    body: FitApiRequest, runner: FitRunnerDep, max_points: MaxPointsDep
) -> StartResponse:
    model_id, request = _to_core_request(body, max_points)
    found = await runner.run(run_start, model_id, request)
    return StartResponse(
        values=found.values,
        source=found.source,
        carrier_type=found.carrier_type,
        carrier_type_from_s=found.carrier_type_from_s,
        chi2=found.chi2,
        chi2_given=found.chi2_given,
    )

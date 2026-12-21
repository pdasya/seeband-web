"""`POST /api/start`: start values from the data, for the selected model and fit mode.

It takes the body of `POST /api/fit` and answers at once, without a stream. The carrier type comes
from the sign of S (or the one chosen), and a short pre-fit on a few points of each quantity in the
fit range refines the start. The answer is never worse on the points in the fit range than the
start it was sent (`seeband_core.smart_start`).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict
from seeband_core.interpolation import in_fit_range
from seeband_core.model_interface import CarrierType

from seeband_api.fit import FitApiRequest, refuse, to_core_request
from seeband_api.fit_runner import FitRunnerDep
from seeband_api.fit_worker import run_start
from seeband_api.shared.request_checks import (
    MaxPointsDep,
    MeasurementInput,
    to_measurements,
    too_many_points,
)
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("start")


class StartRequest(FitApiRequest):
    """The body of `POST /api/fit`, and `hall_check`: R_H in m³/C where the fit mode does not fit
    it, for the sign check only. Its points in the fit range count; it holds at most as many points
    as a measurement."""

    hall_check: MeasurementInput | None = None


class StartResponse(BaseModel):
    """Start values in core units, by the parameter names of the fit mode, every parameter of the
    start included. `source` says which candidate has the lowest χ² on the points in the fit range,
    with the engine's default errors: `given` the start sent, `carrier_type` that start with its
    bands set for the carrier type, `prefit` a short fit on a few points of each quantity.
    `carrier_type` is the one used, None where neither S nor the request gives one, and
    `carrier_type_from_s` says whether S gave it. `chi2` and `chi2_given` are the χ² of the answer
    and of the start sent, None where it has no curve. `hall_sign_conflict` says that R_H (of the
    mode, or `hall_check`) has the other sign than the carrier type S gives, in its coolest lobe,
    where the bands are all of one type: they cannot fit that, and often the file holds |R_H| or
    another sign convention. Bands of both types can give S and R_H opposite signs, so it is
    never set for them, nor for a carrier type the user chose. The data stay as sent."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "values": {"band_mass": -1.01, "fermi_energy": -420.0},
                    "source": "prefit",
                    "carrier_type": "p",
                    "carrier_type_from_s": True,
                    "chi2": 3.2,
                    "chi2_given": 2900.0,
                    "hall_sign_conflict": False,
                }
            ]
        }
    )

    values: dict[str, float]
    source: Literal["prefit", "carrier_type", "given"]
    carrier_type: CarrierType | None
    carrier_type_from_s: bool
    chi2: float | None
    chi2_given: float | None
    hall_sign_conflict: bool


@router.post(
    "/start",
    response_model=StartResponse,
    responses={429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited"))},
)
async def post_start(
    body: StartRequest, runner: FitRunnerDep, max_points: MaxPointsDep
) -> StartResponse:
    if body.hall_check is not None and len(body.hall_check.temperature_k) > max_points:
        raise refuse([too_many_points(max_points, ["hall_check"])])
    model_id, request = to_core_request(body, max_points)
    hall_check = None
    if body.hall_check is not None:
        hall = to_measurements({"hall": body.hall_check})["hall"]
        inside = in_fit_range(hall, body.min_temperature_k, body.max_temperature_k)
        hall_check = inside if inside.temperature_k.size else None
    found = await runner.run(run_start, model_id, request, hall_check)
    return StartResponse(
        values=found.values,
        source=found.source,
        carrier_type=found.carrier_type,
        carrier_type_from_s=found.carrier_type_from_s,
        chi2=found.chi2,
        chi2_given=found.chi2_given,
        hall_sign_conflict=found.hall_sign_conflict,
    )

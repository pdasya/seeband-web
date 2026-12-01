"""`POST /api/fit/stability`: profiles and fit-range stability of a converged fit (P23, #180).

The client sends the request of a converged verified fit with the values it returned. The work
runs in a fit's own process, in the same queue and under the same time limit as a fit, and stops a
little before that limit so that what it found still arrives. The API keeps no state, so nothing
ties the values to an earlier fit: the first step refits from them, and every number is measured
from that refit.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request
from pydantic import BaseModel, Field
from seeband_core.fit_stability import FitStability, StabilityProgress, StabilityStep
from seeband_core.model_interface import FitRequest

from seeband_api.errors import INTERNAL_ERROR_CODE, ApiError, ErrorResponse, capped
from seeband_api.fit import (
    FitApiRequest,
    FitStarted,
    _FitEventStream,
    _refuse,
    _to_core_request,
)
from seeband_api.fit_runner import FitRunnerDep
from seeband_api.fit_worker import run_stability
from seeband_api.request_checks import (
    MaxPointsDep,
    ParameterValues,
    check_parameter_names,
    find_mode,
    invalid,
)
from seeband_api.request_limits import client_key
from seeband_api.request_logging import log_unhandled_exception
from seeband_api.routing import api_router, too_many_requests

router = api_router("fit")

# Kept back from the fit time limit, so that the result is sent before the process is ended.
BUDGET_MARGIN_FRACTION = 0.15
MIN_BUDGET_MARGIN_S = 5.0


class FitStabilityRequest(FitApiRequest):
    """A converged verified fit's request, as it was sent, and `values`, every parameter of the mode
    as that fit returned them, in core units."""

    values: ParameterValues


class FitStabilityProgress(BaseModel):
    """Sent before each refit or profile solve. `done` counts those that have ended."""

    type: Literal["progress"] = "progress"
    step: StabilityStep
    parameter: str | None = None
    done: int


class FitStabilityDone(BaseModel):
    """The last event of a run that ended. `result.complete` is false when time ran out first."""

    type: Literal["done"] = "done"
    result: FitStability


class FitStabilityError(BaseModel):
    """The last event of a run with no result: `fit_timeout`, `fit_process_died` or `fit_failed`."""

    type: Literal["error"] = "error"
    error: ErrorResponse


FitStabilityEvent = Annotated[
    FitStarted | FitStabilityProgress | FitStabilityDone | FitStabilityError,
    Field(discriminator="type"),
]


def time_budget_s(timeout_s: float) -> float:
    return max(0.0, timeout_s - max(MIN_BUDGET_MARGIN_S, BUDGET_MARGIN_FRACTION * timeout_s))


def _to_core(body: FitStabilityRequest, max_points: int) -> tuple[str, FitRequest]:
    model_id, request = _to_core_request(body, max_points)
    _, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_fit", "Invalid fit", body.explicit_settings()
    )
    details = check_parameter_names(list(body.values), "values", fit_mode, body.scattering)
    if request.algorithm != "verified-sequential-v2":
        details.append(
            invalid(
                "unsupported_algorithm",
                "Stability diagnostics need verified-sequential-v2",
                ["algorithm"],
            )
        )
    if details:
        raise _refuse(details)
    return model_id, request


@dataclass(eq=False)
class _AcceptedRun:
    task: asyncio.Task[FitStability]
    events: asyncio.Queue[FitStabilityEvent | None]


async def _accept(
    body: FitStabilityRequest, request: Request, runner: FitRunnerDep, max_points: MaxPointsDep
) -> AsyncIterator[_AcceptedRun]:
    """Refuses a request or takes a fit's place in the queue, as `POST /api/fit` does."""
    model_id, core_request = _to_core(body, max_points)
    events: asyncio.Queue[FitStabilityEvent | None] = asyncio.Queue()

    def on_progress(update: StabilityProgress) -> None:
        events.put_nowait(
            FitStabilityProgress(step=update.step, parameter=update.parameter, done=update.done)
        )

    task = runner.submit(
        run_stability,
        model_id,
        core_request,
        dict(body.values),
        time_budget_s(runner.timeout_s),
        client=client_key(request.scope),
        on_started=lambda: events.put_nowait(FitStarted()),
        on_iteration=on_progress,
    )
    task.add_done_callback(lambda _: events.put_nowait(None))
    try:
        yield _AcceptedRun(task, events)
    finally:
        task.cancel()
        await asyncio.wait([task])


def _last_event(task: asyncio.Task[FitStability]) -> FitStabilityEvent:
    try:
        return FitStabilityDone(result=task.result())
    except ApiError as error:
        return FitStabilityError(error=capped(error.code, error.message, error.details or []))
    except Exception as error:
        log_unhandled_exception(error)
        return FitStabilityError(
            error=ErrorResponse(
                code=INTERNAL_ERROR_CODE, message="Internal server error", details=[]
            )
        )


@router.post(
    "/fit/stability",
    response_class=_FitEventStream,
    response_model_exclude_none=True,
    responses={
        200: {"description": "Events of the run. The last is `done` or `error`"},
        429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited")),
    },
)
async def post_fit_stability(
    run: Annotated[_AcceptedRun, Depends(_accept)],
) -> AsyncIterable[FitStabilityEvent]:
    """Profiles of weakly determined parameters and refits on sub-ranges, around a converged fit.

    See `seeband_core.fit_stability`. The ranges are not confidence intervals, and a consistent
    result does not show that the model describes the sample. The values of the fit do not change.
    """
    while (event := await run.events.get()) is not None:
        yield event
    yield _last_event(run.task)

"""`POST /api/fit`: fit a model to measurements, in a process of its own, as a stream of events.

A request that cannot run is refused with a plain error, before the stream starts. Closing the
connection is how a client stops a fit, so a fit needs no id, and the API keeps no state.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Any, Literal, Self, get_args

import numpy as np
from fastapi import Depends, Request
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from seeband_core import __version__ as CORE_VERSION
from seeband_core.interpolation import in_fit_range
from seeband_core.model_interface import (
    Bounds,
    FitAlgorithm,
    FitDiagnostics,
    FitMode,
    FitRequest,
    FitResult,
    FitStatus,
    IterationUpdate,
    ParameterStatus,
    Quantity,
)
from seeband_core.three_band_model import DEFAULT_ERROR_SCALES

from seeband_api.errors import (
    INTERNAL_ERROR_CODE,
    ApiError,
    ErrorDetail,
    ErrorResponse,
    capped,
)
from seeband_api.fit_runner import (
    FIT_FAILED_MESSAGE,
    FIT_PROCESS_DIED_MESSAGE,
    FIT_TIMEOUT_MESSAGE,
    FitRunnerDep,
)
from seeband_api.fit_worker import run_fit
from seeband_api.models import BoundsResponse
from seeband_api.request_checks import (
    MAX_PARAMETERS,
    THREE_BAND_MODEL,
    BandInputs,
    FiniteFloat,
    MaxPointsDep,
    Measurements,
    ParameterValues,
    PositiveFloat,
    bounded,
    check_degeneracy,
    check_parameter_names,
    check_point_counts,
    check_scattering,
    find_mode,
    invalid,
    to_measurements,
)
from seeband_api.request_limits import client_key
from seeband_api.request_logging import log_unhandled_exception
from seeband_api.routing import api_router, too_many_requests

router = api_router("fit")


# More names than any mode has parameters.
MAX_HELD = 20
_THREE_BAND_ENERGIES = frozenset({"fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k"})


class BoundsInput(BaseModel):
    lower: FiniteFloat
    upper: FiniteFloat

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.lower >= self.upper:
            raise ValueError("lower must be below upper")
        return self


class FitApiRequest(BandInputs):
    """What to fit.

    `start` holds every parameter of the mode in core units, including those of other scattering
    types. C and D are required only for mixed transport.
    `bounds` holds the bounds the researcher accepted for every fitted parameter that is not held,
    in core units. A request must name them all, even where they equal the description's
    `fit_bounds`, so that no fit runs on bounds nobody chose; a bound the description does not let
    change must be sent as it stands there. `band_1_degeneracy` and `band_2_degeneracy`, the valley
    multiplicities N1 and N2, are required by a mode with `degeneracy` for the same reason, and a
    mode without one takes only 1 or none. Accepting them says what the fit assumes, not that the
    model describes the sample.
    `measurements` holds each quantity of the mode, and only points from `min_temperature_k` to
    `max_temperature_k`, inclusive, enter the fit. `extrapolated` says that interpolation made up
    some of these points, so that the result says so too.

    `held` names fitted parameters to keep at their start values: the fit finds only the others.
    A name the mode does not fit, for the scattering type, or every fitted parameter, is refused.

    Three bands, `model` `tpb` with `band_composition_v1`, fit with `joint-least-squares-v1` only:
    one bounded least-squares problem over every quantity of the mode, each residual divided by
    the absolute error of one point of its quantity, in SI units, from `error_scales`. A quantity
    it leaves out takes the default: S 1e-6 V/K, rho 1e-8 ohm m, R_H 1e-10 m^3/C. The scales
    weigh the quantities against each other, and `accepted.error_scales` records those used;
    `diagnostics.objectives` holds the joint chi-squared and each quantity's share. Other
    algorithms take no `error_scales`. Three bands have no ionized scattering, refused with
    `three_band_ionized_unavailable`, and no stability diagnostics.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "dpb",
                    "fit_mode": "dpb_s",
                    "start": {"m_eff": 1.01, "band_gap": 1000.0, "fermi_energy": -100.0},
                    "bounds": {
                        "m_eff": {"lower": -3.0, "upper": 3.0},
                        "band_gap": {"lower": 0.0, "upper": 4000.0},
                        "fermi_energy": {"lower": -3000.0, "upper": 3000.0},
                    },
                    "min_temperature_k": 100.0,
                    "max_temperature_k": 500.0,
                    "band_1_degeneracy": 1.0,
                    "band_2_degeneracy": 1.0,
                    "measurements": {
                        "seebeck": {
                            "temperature_k": [100.0, 200.0, 300.0, 400.0, 500.0],
                            "values": [2.0e-4, 2.3e-4, 8.9e-5, 3.8e-5, 2.1e-5],
                        }
                    },
                }
            ]
        }
    )

    fit_mode: str
    scattering: str | None = None
    start: ParameterValues
    bounds: Annotated[dict[str, BoundsInput], *bounded(MAX_PARAMETERS)] = Field(
        default_factory=dict
    )
    min_temperature_k: PositiveFloat
    max_temperature_k: PositiveFloat
    band_1_degeneracy: PositiveFloat | None = None
    band_2_degeneracy: PositiveFloat | None = None
    extrapolated: Annotated[bool, Field(strict=True)] = False
    held: list[str] = Field(default_factory=list, max_length=MAX_HELD)
    measurements: Measurements
    algorithm: FitAlgorithm = "verified-sequential-v2"
    error_scales: (
        Annotated[dict[Quantity, PositiveFloat], *bounded(len(get_args(Quantity)))] | None
    ) = None

    @model_validator(mode="after")
    def _range_is_ordered(self) -> Self:
        if self.min_temperature_k >= self.max_temperature_k:
            raise ValueError("min_temperature_k must be below max_temperature_k")
        return self


class AcceptedAssumptions(BaseModel):
    """The assumptions a fit ran on, as its request accepted them, in core units.

    `bounds` holds those of every parameter the fit found, and `band_1_degeneracy` and
    `band_2_degeneracy`, N1 and N2, are left out for a mode without valley multiplicities.
    `error_scales`, for `joint-least-squares-v1` only, holds the absolute error of one point of each
    fitted quantity in its SI unit, as the fit used it, defaults included. They
    record what the result rests on. Neither they nor a converged fit show that the model
    describes the sample.
    """

    bounds: dict[str, BoundsResponse]
    band_1_degeneracy: float | None = None
    band_2_degeneracy: float | None = None
    error_scales: dict[Quantity, float] | None = None


class FitResponse(BaseModel):
    """The outcome of a fit, in core units.

    `converged` means numerical termination, not physical adequacy or identification.
    `stalled` is a usable endpoint that did not converge. `iteration_limit`
    is not a converged result. `not_determined` comes only from the three-band joint fit,
    `joint-least-squares-v1`: the solver ended, but the identifiability assessment found a
    parameter the data do not determine: the data fit about as well along some direction near
    this result, with message "Parameters not uniquely determined". `failed` returns the start
    values, with fixed text in `message`.
    `iterations` is left out for a single-pass mode. A value that is not finite is null.

    In the legacy method, `parameter_errors` holds standard errors from the last solver run of
    each stage, holding other stages fixed. They can be far too small in a staged fit. The verified
    method leaves errors empty and reports uncertainty as `not_assessed`; it does not manufacture
    zero errors for profiled or unidentified parameters.
    `at_bounds` names fitted parameters that ended at a bound, which may be what set them.
    `known_issues` names known errors that apply, as in `GET /api/models`. `held` names the
    parameters the request held, which come back as sent, with no error and no at-bound mark; the
    errors of the others hold the held values exact. A held value outside its bounds fails as a
    start would. Holding m1, or the SPB Hall mass, skips the R_H stage.

    `parameter_status` says how the fit found each parameter in `parameters`, the first that
    applies of: `held`; `fixed`, not fitted in this mode or scattering; `not_assessed`, a failed
    fit or a stage it never reached; `at_bound`; `not_assessed`, a stage with no more points than
    parameters, or a legacy error that is not finite; `not_determined`, the data do not depend on
    it, or a converged fit's identifiability assessment found a rank-deficient direction or a
    relative standard error above 100 %; `not_assessed`, any other of a fit that did not converge;
    `did_not_move`, within 1e-9 relative of its start; `weakly_identified`, a relative standard
    error above 10 %, one above half the bound width, or |correlation| above 0.99; and
    `estimated`, which means only that no signal said otherwise. None says that a value is right.
    `diagnostics.identifiability` holds that assessment for a converged verified fit: the joint
    Jacobian's singular values, local Gauss–Newton standard errors under a noise level estimated
    from each quantity's residuals, and correlations, conditional on parameters at a bound or
    held. These are not confidence intervals.
    `uncertainty` is `not_assessed` for every fit until confidence intervals exist (#182).

    `last_changes` holds, for an iterative legacy fit, the relative change of each parameter of
    its loop in the last iteration, as its stop rule compared it with the mode's `threshold`; the
    first iteration compares with the start values, and null is a change that is not finite. The
    loop stops by its rule only when every one is at most the threshold. With N2/N1 other than 1,
    the first change of m_eff compares with its start divided by N2/N1, so it reads too large
    (#85). At `iteration_limit` the loop fits S once more after these changes, so m_eff, E_g and
    E_F are from that stage. Otherwise it is empty.

    `accepted` holds the bounds and valley multiplicities the request accepted.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "parameters": {"m_eff": 0.57, "band_gap": 910.0, "fermi_energy": -35.0},
                    "core_version": CORE_VERSION,
                    "status": "converged",
                    "parameter_errors": {"m_eff": 0.02, "band_gap": 12.0, "fermi_energy": 4.0},
                    "at_bounds": [],
                    "known_issues": [],
                    "held": [],
                    "parameter_status": {
                        "m_eff": "estimated",
                        "band_gap": "estimated",
                        "fermi_energy": "estimated",
                    },
                    "uncertainty": "not_assessed",
                }
            ]
        }
    )

    parameters: dict[str, float | None]
    core_version: str = Field(
        default=CORE_VERSION, description="Core software version for provenance, not certification."
    )
    status: FitStatus
    iterations: int | None = None
    message: str | None = None
    parameter_errors: dict[str, float]
    at_bounds: list[str]
    known_issues: list[str]
    held: list[str]
    algorithm: FitAlgorithm = "legacy-sequential-v1"
    diagnostics: FitDiagnostics | None = None
    parameter_status: dict[str, ParameterStatus]
    uncertainty: Literal["not_assessed"] = "not_assessed"
    last_changes: dict[str, float | None] = Field(default_factory=dict)
    accepted: AcceptedAssumptions | None = None


class FitStarted(BaseModel):
    """The fit has left the queue, and its process is starting."""

    type: Literal["started"] = "started"


class FitIteration(BaseModel):
    """Progress of an iterative fit, in core units. A single-pass mode sends none.

    `parameters` holds every parameter of the mode, in the form of a final result. One fitted after
    the loop, such as m1, keeps its start value here. A value that is not finite is null.
    """

    type: Literal["iteration"] = "iteration"
    iteration: int
    parameters: dict[str, float | None]


class FitDone(BaseModel):
    """The last event of a fit that ended, whatever its `status`."""

    type: Literal["done"] = "done"
    result: FitResponse


class FitError(BaseModel):
    """The last event of a fit with no result: `fit_timeout`, `fit_process_died` or `fit_failed`."""

    type: Literal["error"] = "error"
    error: ErrorResponse


FitEvent = Annotated[FitStarted | FitIteration | FitDone | FitError, Field(discriminator="type")]


def _stream_example(*events: BaseModel) -> str:
    return "".join(f"data: {event.model_dump_json(exclude_none=True)}\n\n" for event in events)


def _failure_example(code: str, message: str) -> dict[str, Any]:
    error = ErrorResponse(code=code, message=message, details=[])
    return {"value": _stream_example(FitStarted(), FitError(error=error))}


_EXAMPLE_RESULT = FitResponse(
    parameters={"m_eff": 0.57, "band_gap": 910.0, "fermi_energy": -35.0},
    status="converged",
    parameter_errors={"m_eff": 0.02, "band_gap": 12.0, "fermi_energy": 4.0},
    at_bounds=[],
    known_issues=[],
    held=[],
    parameter_status={"m_eff": "estimated", "band_gap": "estimated", "fermi_energy": "estimated"},
)
# The mock serves these as they stand, all at once.
_STREAM_EXAMPLES: dict[str, dict[str, Any]] = {
    "single_pass": {
        "value": _stream_example(FitStarted(), FitDone(result=_EXAMPLE_RESULT)),
    },
    "iterative": {
        "value": _stream_example(
            FitStarted(),
            FitIteration(
                iteration=1,
                parameters={"m_eff": 0.8, "band_gap": 950.0, "fermi_energy": -60.0},
            ),
            FitIteration(
                iteration=2,
                parameters={"m_eff": 0.6, "band_gap": 915.0, "fermi_energy": -38.0},
            ),
            FitDone(result=_EXAMPLE_RESULT.model_copy(update={"iterations": 2})),
        ),
    },
    "fit_timeout": _failure_example("fit_timeout", FIT_TIMEOUT_MESSAGE),
    "fit_process_died": _failure_example("fit_process_died", FIT_PROCESS_DIED_MESSAGE),
    "fit_failed": _failure_example("fit_failed", FIT_FAILED_MESSAGE),
}


def _refuse(details: list[ErrorDetail]) -> ApiError:
    return ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, "invalid_fit", "Invalid fit", details)


def _check_bounds(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    # check_scattering has passed, so these are the parameters of the chosen scattering.
    specs = {spec.name: spec for spec in fit_mode.parameters_for(body.scattering)}
    details = []
    for name in body.bounds:
        spec = specs.get(name)
        if spec is None or spec.fit_bounds is None:
            details.append(
                invalid("parameter_not_fitted", "This fit does not fit it", ["bounds", name])
            )
        elif body.scattering == "acPhDis" and name in ("C", "D") and body.bounds[name].lower < 0:
            details.append(
                invalid(
                    "negative_bound",
                    "Use a nonnegative scattering ratio",
                    ["bounds", name, "lower"],
                )
            )
        elif not spec.bounds_editable and (
            body.bounds[name].lower != spec.fit_bounds.lower
            or body.bounds[name].upper != spec.fit_bounds.upper
        ):
            details.append(
                invalid("bounds_not_editable", "These bounds are fixed", ["bounds", name])
            )
    # A fit runs only on bounds a researcher accepted, so the server supplies none of its own.
    for spec in fit_mode.parameters_for(body.scattering):
        if (
            spec.role == "fitted"
            and spec.fit_bounds is not None
            and spec.name not in body.held
            and spec.name not in body.bounds
        ):
            details.append(
                invalid(
                    "missing_bounds",
                    "Choose or accept fit bounds for this parameter",
                    ["bounds", spec.name],
                )
            )
    # An amplitude is never negative, in any model; SPB A and F take bounds since #261.
    magnitudes: tuple[str, ...] = ("A", "F")
    if body.explicit_settings() is not None:
        magnitudes = ("mass_ratio", "m1", "A", "F", "B", "G")
    elif body.model == THREE_BAND_MODEL:
        # Every three-band parameter but the energies is a magnitude. Masses and amplitudes must
        # be positive, as the model has no result at 0; weights and crossover ratios may be 0.
        magnitudes = tuple(name for name in body.bounds if name not in _THREE_BAND_ENERGIES)
        for name in magnitudes:
            if (name in ("A", "F") or "mass" in name) and body.bounds[name].lower == 0:
                details.append(
                    invalid(
                        "nonpositive_bound",
                        "Use positive bounds for masses and amplitudes",
                        ["bounds", name, "lower"],
                    )
                )
    for name in magnitudes:
        if name in body.bounds and body.bounds[name].lower < 0:
            details.append(
                invalid(
                    "negative_bound",
                    "Use nonnegative bounds for magnitudes",
                    ["bounds", name, "lower"],
                )
            )
    return details


def _degeneracies(body: FitApiRequest, fit_mode: FitMode) -> tuple[float, float]:
    """N1 and N2 as the core takes them: 1 for a mode without valley multiplicities."""
    if fit_mode.degeneracy is None:
        return 1.0, 1.0
    assert body.band_1_degeneracy is not None and body.band_2_degeneracy is not None
    return body.band_1_degeneracy, body.band_2_degeneracy


def _check_degeneracy(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    if fit_mode.degeneracy is None:
        return check_degeneracy(
            1.0 if body.band_1_degeneracy is None else body.band_1_degeneracy,
            1.0 if body.band_2_degeneracy is None else body.band_2_degeneracy,
            fit_mode,
        )
    # As with bounds, a fit does not run on multiplicities that nobody chose.
    return [
        invalid("missing_degeneracy", "Choose or accept the valley multiplicity", [field])
        for field, value in (
            ("band_1_degeneracy", body.band_1_degeneracy),
            ("band_2_degeneracy", body.band_2_degeneracy),
        )
        if value is None
    ]


def _check_held(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    fitted = {
        spec.name
        for spec in fit_mode.parameters_for(body.scattering if fit_mode.scattering else None)
        if spec.role == "fitted"
    }
    details = [
        invalid("parameter_not_fitted", "This fit does not fit it", ["held", name])
        for name in body.held
        if name not in fitted
    ]
    if not details and fitted and fitted <= set(body.held):
        details.append(invalid("nothing_to_fit", "A fit needs a parameter not held", ["held"]))
    return details


def _check_measurements(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    details = [
        invalid("missing_measurement", "This mode needs it", ["measurements", quantity])
        for quantity in fit_mode.quantities
        if quantity not in body.measurements
    ]
    details += [
        invalid("quantity_not_in_mode", "This mode does not use it", ["measurements", quantity])
        for quantity in body.measurements
        if quantity not in fit_mode.quantities
    ]
    details += [
        invalid("quantity_not_in_mode", "This mode does not use it", ["error_scales", quantity])
        for quantity in body.error_scales or {}
        if quantity not in fit_mode.quantities
    ]
    return details


def _finite(parameters: Mapping[str, float]) -> dict[str, float | None]:
    return {
        name: float(value) if np.isfinite(value) else None for name, value in parameters.items()
    }


def _accepted(request: FitRequest, multiplicities: bool) -> AcceptedAssumptions:
    return AcceptedAssumptions(
        bounds={
            name: BoundsResponse(lower=bounds.lower, upper=bounds.upper)
            for name, bounds in request.bounds.items()
            if name not in request.held
        },
        band_1_degeneracy=request.band_1_degeneracy if multiplicities else None,
        band_2_degeneracy=request.band_2_degeneracy if multiplicities else None,
        error_scales=(
            {
                q: (request.error_scales or {}).get(q, DEFAULT_ERROR_SCALES[q])
                for q in request.measurements
            }
            if request.algorithm == "joint-least-squares-v1"
            else None
        ),
    )


def _to_response(result: FitResult, accepted: AcceptedAssumptions | None = None) -> FitResponse:
    return FitResponse(
        accepted=accepted,
        parameters=_finite(result.parameters),
        status=result.status,
        iterations=result.iterations,
        message=result.message,
        parameter_errors=dict(result.parameter_errors),
        at_bounds=list(result.at_bounds),
        known_issues=list(result.known_issues),
        held=list(result.held),
        algorithm=result.algorithm,
        diagnostics=result.diagnostics,
        parameter_status=dict(result.parameter_status),
        last_changes=_finite(result.last_changes),
    )


def _to_core_request(body: FitApiRequest, max_points: int) -> tuple[str, FitRequest]:
    description, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_fit", "Invalid fit", body.explicit_settings()
    )
    scattering_details = check_scattering(body.scattering, fit_mode)
    details = [
        *scattering_details,
        *_check_degeneracy(body, fit_mode),
        *check_parameter_names(list(body.start), "start", fit_mode, body.scattering),
        *_check_measurements(body, fit_mode),
        *check_point_counts(body.measurements, max_points),
    ]
    if (body.model == THREE_BAND_MODEL) != (body.algorithm == "joint-least-squares-v1"):
        details.append(
            invalid(
                "unsupported_algorithm",
                "Three bands, and only they, use joint-least-squares-v1",
                ["algorithm"],
            )
        )
    elif body.error_scales is not None and body.algorithm != "joint-least-squares-v1":
        details.append(
            invalid(
                "error_scales_not_in_algorithm",
                "Only joint-least-squares-v1 takes error scales",
                ["error_scales"],
            )
        )
    elif body.explicit_settings() is not None and body.algorithm != "verified-sequential-v2":
        details.append(
            invalid(
                "unsupported_algorithm",
                "Explicit bands require verified-sequential-v2",
                ["algorithm"],
            )
        )
    elif body.scattering == "ionized" and body.algorithm != "verified-sequential-v2":
        details.append(
            invalid(
                "unsupported_algorithm",
                "Ionized impurities require verified-sequential-v2",
                ["algorithm"],
            )
        )
    # The bounds depend on the scattering type, so this needs a valid one.
    if not scattering_details:
        details += _check_bounds(body, fit_mode)
        details += _check_held(body, fit_mode)
    if details:
        raise _refuse(details)

    measurements = {}
    for quantity, measurement in to_measurements(body.measurements).items():
        inside = in_fit_range(measurement, body.min_temperature_k, body.max_temperature_k)
        if inside.temperature_k.size == 0:
            raise _refuse(
                [
                    invalid(
                        "no_points_in_range",
                        "The fit range holds none of these points",
                        ["measurements", quantity],
                    )
                ]
            )
        measurements[quantity] = inside

    band_1, band_2 = _degeneracies(body, fit_mode)
    return description.id, FitRequest(
        fit_mode=fit_mode.id,
        measurements=measurements,
        start=body.start,
        bounds={name: Bounds(b.lower, b.upper) for name, b in body.bounds.items()},
        scattering=body.scattering,
        explicit_bands=body.explicit_settings(),
        band_structure=body.band_structure(),
        band_1_degeneracy=band_1,
        band_2_degeneracy=band_2,
        extrapolated=body.extrapolated,
        held=frozenset(body.held),
        algorithm=body.algorithm,
        error_scales=body.error_scales,
    )


class _FitEventStream(EventSourceResponse):
    """Keeps errors as JSON in the contract, as they are, with the 200 still as a stream.

    FastAPI writes the 200 as `text/event-stream` itself, and lists every other response of a route
    under this media type.
    """

    media_type = "application/json"


@dataclass(eq=False)
class _AcceptedFit:
    task: asyncio.Task[FitResult]
    events: asyncio.Queue[FitEvent | None]
    accepted: AcceptedAssumptions


async def _accept_fit(
    body: FitApiRequest, request: Request, runner: FitRunnerDep, max_points: MaxPointsDep
) -> AsyncIterator[_AcceptedFit]:
    """Refuses a request or takes its place in the queue, before the response starts.

    The fit belongs to the request rather than to the stream, whose generator a disconnect can stop
    before its first step. So the fit always ends here, however the request ends. If this is itself
    cancelled, at a stop of the server, the task still ends its process.
    """
    model_id, core_request = _to_core_request(body, max_points)
    _, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_fit", "Invalid fit", body.explicit_settings()
    )
    accepted = _accepted(core_request, fit_mode.degeneracy is not None)
    events: asyncio.Queue[FitEvent | None] = asyncio.Queue()

    def on_iteration(update: IterationUpdate) -> None:
        events.put_nowait(
            FitIteration(iteration=update.iteration, parameters=_finite(update.parameters))
        )

    task = runner.submit(
        run_fit,
        model_id,
        core_request,
        client=client_key(request.scope),
        on_started=lambda: events.put_nowait(FitStarted()),
        on_iteration=on_iteration,
    )
    task.add_done_callback(lambda _: events.put_nowait(None))
    try:
        yield _AcceptedFit(task, events, accepted)
    finally:
        task.cancel()
        await asyncio.wait([task])


def _last_event(
    task: asyncio.Task[FitResult], accepted: AcceptedAssumptions | None = None
) -> FitEvent:
    try:
        return FitDone(result=_to_response(task.result(), accepted))
    except ApiError as error:
        return FitError(error=capped(error.code, error.message, error.details or []))
    except Exception as error:
        # The response has started, so a client learns of this only from an event.
        log_unhandled_exception(error)
        return FitError(
            error=ErrorResponse(
                code=INTERNAL_ERROR_CODE, message="Internal server error", details=[]
            )
        )


@router.post(
    "/fit",
    response_class=_FitEventStream,
    response_model_exclude_none=True,
    responses={
        200: {
            "description": "Events of the fit. The last is `done` or `error`",
            "content": {"text/event-stream": {"examples": _STREAM_EXAMPLES}},
        },
        429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited")),
    },
)
async def post_fit(fit: Annotated[_AcceptedFit, Depends(_accept_fit)]) -> AsyncIterable[FitEvent]:
    while (event := await fit.events.get()) is not None:
        yield event
    yield _last_event(fit.task, fit.accepted)

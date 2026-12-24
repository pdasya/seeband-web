"""Checks a fit request, converts it to the core's, and runs it in its own process."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

import numpy as np
from fastapi import Request
from seeband_core.dos_mass import derived_masses
from seeband_core.engine_search import DEFAULT_BUDGET_S, DEFAULT_SEED, DEFAULT_STARTS, error_model
from seeband_core.grain_boundary import has_grain_boundary
from seeband_core.interpolation import in_fit_range
from seeband_core.model_interface import (
    Bounds,
    FitMode,
    FitRequest,
    FitResult,
    IterationUpdate,
    Measurement,
    ParameterSpec,
    Quantity,
)
from seeband_core.nested_band_fit import NESTED_MODES, NESTED_REFUSAL
from seeband_core.nested_three_band_fit import (
    NESTED_KANE_PARABOLIC_MODES,
    NESTED_KANE_PARABOLIC_REFUSAL,
    NESTED_THREE_BAND_MODES,
    NESTED_THREE_BAND_REFUSAL,
)
from seeband_core.two_step_fit import TWO_STEP_REFUSAL, two_step_mode

from seeband_api.domains.fit.runner import FitRunner, FitRunnerDep
from seeband_api.domains.fit.schemas import (
    AcceptedAssumptions,
    FitApiRequest,
    FitDone,
    FitError,
    FitEvent,
    FitIteration,
    FitResponse,
    FitStarted,
    StartRequest,
    StartResponse,
)
from seeband_api.domains.fit.worker import run_fit, run_start
from seeband_api.shared.errors import (
    INTERNAL_ERROR_CODE,
    ApiError,
    ErrorDetail,
    ErrorResponse,
    capped,
)
from seeband_api.shared.request_checks import (
    KANE_MODEL,
    KANE_PARABOLIC_MODEL,
    THREE_BAND_MODEL,
    MaxPointsDep,
    check_degeneracy,
    check_parameter_names,
    check_point_counts,
    check_scattering,
    find_mode,
    invalid,
    to_measurements,
    too_many_points,
)
from seeband_api.shared.request_limits import client_key
from seeband_api.shared.request_logging import log_unhandled_exception
from seeband_api.shared.schemas import BoundsResponse

_DISCONNECT_POLL_S = 0.1
# Nobody reads it; it keeps a start whose client left apart from a failure in the log.
_CLIENT_CLOSED_REQUEST = 499
_THREE_BAND_ENERGIES = frozenset({"fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k"})


def refuse(details: list[ErrorDetail]) -> ApiError:
    return ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, "invalid_fit", "Invalid fit", details)


def _check_bounds(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    # check_scattering has passed, so these are the parameters of the chosen scattering.
    specs = {spec.name: spec for spec in fit_mode.parameters_for(body.scattering)}
    details = [
        detail
        for name in body.bounds
        if (detail := _bound_detail(body, name, specs.get(name))) is not None
    ]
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
    return details + _magnitude_details(body)


def _bound_detail(body: FitApiRequest, name: str, spec: ParameterSpec | None) -> ErrorDetail | None:
    if spec is None or spec.fit_bounds is None:
        return invalid("parameter_not_fitted", "This fit does not fit it", ["bounds", name])
    if (
        body.scattering in ("acPhDis", "acPhDisGB")
        and name in ("C", "D")
        and body.bounds[name].lower < 0
    ):
        return invalid(
            "negative_bound",
            "Use a nonnegative scattering ratio",
            ["bounds", name, "lower"],
        )
    if not spec.bounds_editable and (
        body.bounds[name].lower != spec.fit_bounds.lower
        or body.bounds[name].upper != spec.fit_bounds.upper
    ):
        return invalid("bounds_not_editable", "These bounds are fixed", ["bounds", name])
    return None


def _magnitude_details(body: FitApiRequest) -> list[ErrorDetail]:
    """Refuse a magnitude's bound below 0, and below or at 0 where the model has no result there."""
    details = []
    # An amplitude is never negative, in any model; SPB A and F take bounds since #261.
    magnitudes: tuple[str, ...] = ("A", "F")
    if body.explicit_settings() is not None:
        magnitudes = ("mass_ratio", "m1", "A", "F", "B", "G")
    elif body.model in (THREE_BAND_MODEL, KANE_PARABOLIC_MODEL):
        # Every three-band parameter but the energies is a magnitude. Masses and amplitudes must
        # be positive, as the model has no result at 0; weights and crossover ratios may be 0.
        magnitudes = tuple(name for name in body.bounds if name not in _THREE_BAND_ENERGIES)
        for name in magnitudes:
            if (name in ("A", "F", "kane_gap_ev") or "mass" in name) and body.bounds[
                name
            ].lower == 0:
                details.append(
                    invalid(
                        "nonpositive_bound",
                        "Use positive bounds for masses and amplitudes",
                        ["bounds", name, "lower"],
                    )
                )
    elif body.model == KANE_MODEL:
        # The model has no result at A = 0 or E_K = 0; the mass and E_F keep their branch.
        magnitudes = ("A", "kane_gap_ev")
        for name in magnitudes:
            if name in body.bounds and body.bounds[name].lower == 0:
                details.append(
                    invalid(
                        "nonpositive_bound",
                        "Use positive bounds for the amplitude and the Kane gap",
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
        invalid("quantity_not_in_mode", "This mode does not use it", [field, quantity])
        for field in ("error_scales", "relative_errors", "measured_points")
        for quantity in getattr(body, field) or {}
        if quantity not in fit_mode.quantities
    ]
    return details


def _finite(parameters: Mapping[str, float]) -> dict[str, float | None]:
    return {
        name: float(value) if np.isfinite(value) else None for name, value in parameters.items()
    }


def _accepted(request: FitRequest, multiplicities: bool) -> AcceptedAssumptions:
    bands = request.explicit_bands
    return AcceptedAssumptions(
        band_offset_slope_ev_per_k=(
            None if bands is None or bands.uses_fermi_energy else bands.band_offset_slope_ev_per_k
        ),
        bounds={
            name: BoundsResponse(lower=bounds.lower, upper=bounds.upper)
            for name, bounds in request.bounds.items()
            if name not in request.held
        },
        band_1_degeneracy=request.band_1_degeneracy if multiplicities else None,
        band_2_degeneracy=request.band_2_degeneracy if multiplicities else None,
        **_engine_assumptions(request),
    )


def _engine_assumptions(request: FitRequest) -> dict[str, Any]:
    if request.algorithm != "fit-engine-v1":
        return {}
    model = error_model(tuple(request.measurements), request.relative_errors, request.error_scales)
    return {
        "error_model": model.kind,
        "errors": dict(model.values),
        "error_scales": dict(model.values) if model.kind == "absolute" else None,
        "budget_s": DEFAULT_BUDGET_S if request.budget_s is None else request.budget_s,
        "starts": DEFAULT_STARTS if request.starts is None else request.starts,
        "seed": DEFAULT_SEED if request.seed is None else request.seed,
    }


def _to_response(
    result: FitResult,
    accepted: AcceptedAssumptions | None = None,
    band_1_valleys: float | None = None,
) -> FitResponse:
    return FitResponse(
        derived=derived_masses(_finite(result.parameters), band_1_valleys),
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
    )


def _algorithm_details(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    if body.algorithm == "joint-least-squares-v1":
        return [
            invalid(
                "unsupported_algorithm",
                "joint-least-squares-v1 is retired: three bands use fit-engine-v1",
                ["algorithm"],
            )
        ]
    if body.model == THREE_BAND_MODEL and body.algorithm != "fit-engine-v1":
        return [invalid("unsupported_algorithm", "Three bands use fit-engine-v1", ["algorithm"])]
    if body.model == KANE_PARABOLIC_MODEL and body.algorithm != "fit-engine-v1":
        return [
            invalid(
                "unsupported_algorithm",
                "Kane + parabolic bands use fit-engine-v1",
                ["algorithm"],
            )
        ]
    if body.model == KANE_MODEL and body.algorithm != "fit-engine-v1":
        return [
            invalid(
                "unsupported_algorithm", "The single Kane band uses fit-engine-v1", ["algorithm"]
            )
        ]
    if body.algorithm != "fit-engine-v1" and has_grain_boundary(body.scattering):
        # The staged algorithm's stages hold no grain-boundary parameter: it would leave them.
        return [
            invalid("unsupported_algorithm", "Grain boundaries use fit-engine-v1", ["algorithm"])
        ]
    if body.algorithm != "fit-engine-v1" and body.parameterization == "explicit_potential_v1":
        return [
            invalid(
                "unsupported_algorithm",
                "The chemical potential at 300 K is fitted by fit-engine-v1",
                ["algorithm"],
            )
        ]
    if (
        body.algorithm == "fit-engine-v1"
        and body.model == "dpb"
        and body.explicit_settings() is None
    ):
        return [
            invalid(
                "unsupported_algorithm",
                "fit-engine-v1 fits DPB in the explicit parameterization only",
                ["algorithm"],
            )
        ]
    if body.algorithm != "fit-engine-v1":
        return [
            invalid(
                "error_scales_not_in_algorithm"
                if name == "error_scales"
                else "engine_option_not_in_algorithm",
                "Only fit-engine-v1 takes it",
                [name],
            )
            for name in (
                "error_scales",
                "relative_errors",
                "budget_s",
                "starts",
                "seed",
            )
            if getattr(body, name) is not None
        ]
    return _error_model_details(body, fit_mode)


def _error_model_details(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    if body.error_scales is not None and body.relative_errors is not None:
        return [
            invalid(
                "error_model_conflict",
                "Give relative or absolute errors, not both",
                ["error_scales"],
            )
        ]
    if body.error_scales is not None:
        return [
            invalid(
                "missing_error_scale",
                "Absolute errors need every quantity",
                ["error_scales", q],
            )
            for q in fit_mode.quantities
            if q not in body.error_scales
        ]
    return []


def _band_parameters_from_details(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    details = []
    if body.band_parameters_from == "seebeck" and not (
        body.algorithm == "fit-engine-v1"
        and (body.model != "dpb" or body.explicit_settings() is not None)
        and two_step_mode(fit_mode.id)
    ):
        details.append(
            invalid(
                "unsupported_band_parameters_from",
                TWO_STEP_REFUSAL,
                ["band_parameters_from"],
            )
        )
    nested_dpb = (
        body.model == "dpb" and body.explicit_settings() is not None and fit_mode.id in NESTED_MODES
    )
    nested_tpb = body.model == "tpb" and fit_mode.id in NESTED_THREE_BAND_MODES
    nested_kpb = body.model == "kpb" and fit_mode.id in NESTED_KANE_PARABOLIC_MODES
    if body.band_parameters_from == "nested" and not (
        body.algorithm == "fit-engine-v1" and (nested_dpb or nested_tpb or nested_kpb)
    ):
        details.append(
            invalid(
                "unsupported_band_parameters_from",
                {"tpb": NESTED_THREE_BAND_REFUSAL, "kpb": NESTED_KANE_PARABOLIC_REFUSAL}.get(
                    body.model, NESTED_REFUSAL
                ),
                ["band_parameters_from"],
            )
        )
    return details


def _measurements_in_range(body: FitApiRequest) -> dict[Quantity, Measurement]:
    measurements = {}
    for quantity, measurement in to_measurements(body.measurements).items():
        inside = in_fit_range(measurement, body.min_temperature_k, body.max_temperature_k)
        if inside.temperature_k.size == 0:
            raise refuse(
                [
                    invalid(
                        "no_points_in_range",
                        "The fit range holds none of these points",
                        ["measurements", quantity],
                    )
                ]
            )
        measurements[quantity] = inside
    return measurements


def to_core_request(body: FitApiRequest, max_points: int) -> tuple[str, FitRequest]:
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
    details += _algorithm_details(body, fit_mode)
    details += _band_parameters_from_details(body, fit_mode)
    # The bounds depend on the scattering type, so this needs a valid one.
    if not scattering_details:
        details += _check_bounds(body, fit_mode)
        details += _check_held(body, fit_mode)
    if details:
        raise refuse(details)

    measurements = _measurements_in_range(body)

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
        relative_errors=body.relative_errors,
        budget_s=body.budget_s,
        starts=body.starts,
        seed=body.seed,
        measured_points=body.measured_points,
        band_parameters_from=body.band_parameters_from,
    )


@dataclass(eq=False)
class AcceptedFit:
    task: asyncio.Task[FitResult]
    events: asyncio.Queue[FitEvent | None]
    accepted: AcceptedAssumptions
    # N₁ of the request, for the derived DOS mass: of three bands' first, or of explicit DPB.
    band_1_valleys: float | None = None


async def accept_fit(
    body: FitApiRequest, request: Request, runner: FitRunnerDep, max_points: MaxPointsDep
) -> AsyncIterator[AcceptedFit]:
    """Refuses a request or takes its place in the queue, before the response starts.

    The fit belongs to the request rather than to the stream, whose generator a disconnect can stop
    before its first step. So the fit always ends here, however the request ends. If this is itself
    cancelled, at a stop of the server, the task still ends its process.
    """
    model_id, core_request = to_core_request(body, max_points)
    _, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_fit", "Invalid fit", body.explicit_settings()
    )
    accepted = _accepted(core_request, fit_mode.degeneracy is not None)
    events: asyncio.Queue[FitEvent | None] = asyncio.Queue()

    def on_iteration(update: IterationUpdate) -> None:
        events.put_nowait(
            FitIteration(
                iteration=update.iteration,
                parameters=_finite(update.parameters),
                chi2=update.chi2,
                stage=update.stage,  # type: ignore[arg-type]
                elapsed_s=update.elapsed_s,
                start=update.start,
            )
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
        band_structure = core_request.band_structure
        band_1_valleys = (
            float(band_structure.valleys[0])
            if band_structure is not None
            else core_request.band_1_degeneracy
            if fit_mode.degeneracy is not None
            else None
        )
        yield AcceptedFit(task, events, accepted, band_1_valleys)
    finally:
        task.cancel()
        await asyncio.wait([task])


def last_event(
    task: asyncio.Task[FitResult],
    accepted: AcceptedAssumptions | None = None,
    band_1_valleys: float | None = None,
) -> FitEvent:
    try:
        return FitDone(result=_to_response(task.result(), accepted, band_1_valleys))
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


async def find_start(
    body: StartRequest,
    runner: FitRunner,
    max_points: int,
    client: str,
    is_disconnected: Callable[[], Awaitable[bool]],
) -> StartResponse:
    if body.hall_check is not None and len(body.hall_check.temperature_k) > max_points:
        raise refuse([too_many_points(max_points, ["hall_check"])])
    model_id, request = to_core_request(body, max_points)
    hall_check = None
    if body.hall_check is not None:
        hall = to_measurements({"hall": body.hall_check})["hall"]
        inside = in_fit_range(hall, body.min_temperature_k, body.max_temperature_k)
        hall_check = inside if inside.temperature_k.size else None
    # A place counted with the client's fits, though not behind them, as it takes seconds. A
    # browser drops a start it no longer needs, so one whose client has gone ends at once.
    task = runner.submit(run_start, model_id, request, hall_check, client=client, takes_turn=False)
    try:
        while not task.done():
            await asyncio.wait([task], timeout=_DISCONNECT_POLL_S)
            if not task.done() and await is_disconnected():
                raise ApiError(_CLIENT_CLOSED_REQUEST, "start_abandoned", "The client went away")
        found = task.result()
    finally:
        task.cancel()
        await asyncio.wait([task])
    return StartResponse(
        values=found.values,
        source=found.source,
        carrier_type=found.carrier_type,
        carrier_type_from_s=found.carrier_type_from_s,
        chi2=found.chi2,
        chi2_given=found.chi2_given,
        hall_sign_conflict=found.hall_sign_conflict,
    )

"""Checks a curve request, runs it in the calculation pool and converts the outcome."""

from http import HTTPStatus

from fastapi.concurrency import run_in_threadpool
from seeband_core.measured_points import CONDUCTIVITY_COLUMN, conductivity_points, paired_points
from seeband_core.model_interface import CurveKind, CurveRequest, FitMode, ModelDescription

from seeband_api.domains.calc.schemas import (
    CalcBatchErrorItem,
    CalcBatchItem,
    CalcBatchRequest,
    CalcBatchResponse,
    CalcBatchResultItem,
    CalcInputs,
    CalcRequest,
    CalcResponse,
    CalculationIssueResponse,
    MeasuredPointsResponse,
    RmseResponse,
)
from seeband_api.domains.calc.worker import (
    CalcOutcome,
    KindAnswer,
    KindCrashed,
    KindOutOfTime,
    calculate,
    calculate_each,
)
from seeband_api.shared.calc_pool import ClientPool
from seeband_api.shared.errors import (
    CALCULATION_TIMEOUT_MESSAGE,
    CHEMICAL_POTENTIAL_ERROR_MESSAGES,
    INTERNAL_ERROR_CODE,
    INTERNAL_ERROR_MESSAGE,
    ApiError,
    ErrorDetail,
    capped,
)
from seeband_api.shared.json_values import finite_or_none
from seeband_api.shared.request_checks import (
    check_degeneracy,
    check_parameter_names,
    check_point_counts,
    check_scattering,
    find_mode,
    invalid,
    to_measurements,
)
from seeband_api.shared.request_logging import log_batch_failures, log_calculation_failure
from seeband_api.shared.worker_process import CalculationFailed


def _measured_points(body: CalcInputs) -> dict[str, MeasuredPointsResponse]:
    resistivity = body.measurements.get("resistivity")
    if resistivity is None:
        return {}
    temperatures = list(resistivity.temperature_k)
    seebeck = body.measurements.get("seebeck")
    hall = body.measurements.get("hall")
    paired = paired_points(
        None if seebeck is None else (seebeck.temperature_k, seebeck.values),
        (resistivity.temperature_k, resistivity.values),
        None if hall is None else (hall.temperature_k, hall.values),
    )
    return {
        CONDUCTIVITY_COLUMN: MeasuredPointsResponse(
            temperature_k=temperatures, values=conductivity_points(resistivity.values)
        ),
        **{
            name: MeasuredPointsResponse(temperature_k=temperatures, values=values)
            for name, values in paired.items()
        },
    }


def _refuse(details: list[ErrorDetail]) -> ApiError:
    return ApiError(
        HTTPStatus.UNPROCESSABLE_CONTENT, "invalid_calculation", "Invalid calculation", details
    )


def _check_measurements(body: CalcInputs, fit_mode: FitMode) -> list[ErrorDetail]:
    details = []
    for quantity in body.measurements:
        if quantity not in fit_mode.quantities:
            details.append(
                invalid(
                    "quantity_not_in_mode",
                    "This mode has no such curve",
                    ["measurements", quantity],
                )
            )
    return details


def _to_response(
    outcome: CalcOutcome, points: dict[str, MeasuredPointsResponse] | None = None
) -> CalcResponse:
    return CalcResponse(
        temperature_k=finite_or_none(outcome.curve.temperature_k),  # type: ignore[arg-type]
        curves={name: finite_or_none(values) for name, values in outcome.curve.curves.items()},
        known_issues=list(outcome.curve.known_issues),
        rmse={
            quantity: RmseResponse(value=rmse.value, unit=rmse.unit)
            for quantity, rmse in outcome.rmse.items()
        },
        measured_points=points or {},
        issues=[
            CalculationIssueResponse(
                scope=issue.scope,
                quantity=issue.quantity,
                temperature_k=list(issue.temperature_k),
                code=issue.code,
            )
            for issue in outcome.issues
        ],
    )


def _checked_mode(body: CalcInputs, max_points: int) -> tuple[ModelDescription, FitMode]:
    """The model and fit mode, once every check that holds for any kind has passed."""
    description, fit_mode = find_mode(
        body.model,
        body.fit_mode,
        "invalid_calculation",
        "Invalid calculation",
        body.explicit_settings(),
    )
    details = [
        *check_scattering(body.scattering, fit_mode),
        *check_degeneracy(body.band_1_degeneracy, body.band_2_degeneracy, fit_mode),
        *check_parameter_names(list(body.parameters), "parameters", fit_mode, body.scattering),
        *_check_measurements(body, fit_mode),
        *check_point_counts(body.measurements, max_points),
    ]
    if details:
        raise _refuse(details)
    return description, fit_mode


def _kind_refused(
    body: CalcInputs, kind: CurveKind, fit_mode: FitMode, location: list[str | int]
) -> ApiError | None:
    """Why one kind cannot be calculated from these inputs, if it cannot."""
    if body.measurements and kind != "measured":
        detail = invalid(
            "measurements_need_measured_kind", "RMSE compares the measured curves", location
        )
        return _refuse([detail])
    reason = fit_mode.unavailable_reason(kind)
    if reason is not None:
        return ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "curve_unavailable",
            "This fit mode does not offer this curve",
            [invalid(reason, "See curve_unavailable in the API's README", location)],
        )
    return None


def _curve_request(
    body: CalcInputs, kind: CurveKind, description: ModelDescription, fit_mode: FitMode
) -> CurveRequest:
    return CurveRequest(
        fit_mode=fit_mode.id,
        parameters=body.parameters,
        min_temperature_k=body.min_temperature_k,
        max_temperature_k=body.max_temperature_k,
        points=body.points or description.default_curve_points,
        scattering=body.scattering,
        kind=kind,
        explicit_bands=body.explicit_settings(),
        band_structure=body.band_structure(),
        band_1_degeneracy=body.band_1_degeneracy,
        band_2_degeneracy=body.band_2_degeneracy,
        extrapolated=body.extrapolated,
    )


def _failed(error: CalculationFailed) -> ApiError:
    failure_details = []
    code = error.detail_code
    if code is not None and code in CHEMICAL_POTENTIAL_ERROR_MESSAGES:
        failure_details.append(
            invalid(code, CHEMICAL_POTENTIAL_ERROR_MESSAGES[code], ["parameters"])
        )
    return ApiError(
        HTTPStatus.UNPROCESSABLE_CONTENT,
        "calculation_failed",
        "The calculation has no result for these parameters and temperatures",
        failure_details,
    )


async def calculate_curves(body: CalcRequest, pool: ClientPool, max_points: int) -> CalcResponse:
    description, fit_mode = _checked_mode(body, max_points)
    refused = _kind_refused(body, body.kind, fit_mode, ["kind"])
    if refused is not None:
        raise refused
    request = _curve_request(body, body.kind, description, fit_mode)
    try:
        outcome = await pool.run(
            calculate, description.id, request, to_measurements(body.measurements), body.rmse_points
        )
    except CalculationFailed as error:
        log_calculation_failure(str(error))
        raise _failed(error) from None
    # A long list takes a moment to convert, so this leaves the event loop free too.
    return await run_in_threadpool(_to_response, outcome, _measured_points(body))


# Kinds after the first start only within one request's time, and the job may run one kind past
# it, so a batch holds its worker at most about twice as long as one request.
_BATCH_RUN_TIMES = 2


def _error_item(kind: CurveKind, error: ApiError) -> CalcBatchErrorItem:
    return CalcBatchErrorItem(
        kind=kind,
        # Pydantic checks that it is one of the statuses an item can have.
        status=error.status_code,  # type: ignore[arg-type]
        error=capped(error.code, error.message, error.details or []),
    )


def _answer_error(answer: CalculationFailed | KindCrashed | KindOutOfTime) -> ApiError:
    """What `calculate_curves` would answer for a kind with no result."""
    if isinstance(answer, CalculationFailed):
        return _failed(answer)
    if isinstance(answer, KindCrashed):
        return ApiError(
            HTTPStatus.INTERNAL_SERVER_ERROR, INTERNAL_ERROR_CODE, INTERNAL_ERROR_MESSAGE
        )
    return ApiError(HTTPStatus.GATEWAY_TIMEOUT, "calculation_timeout", CALCULATION_TIMEOUT_MESSAGE)


def _log_failures(answers: list[KindAnswer]) -> None:
    log_batch_failures(
        [str(answer) for answer in answers if isinstance(answer, CalculationFailed)],
        [str(answer) for answer in answers if isinstance(answer, KindCrashed)],
        sum(isinstance(answer, KindOutOfTime) for answer in answers),
    )


def _batch_response(
    body: CalcBatchRequest,
    refused: dict[CurveKind, ApiError],
    answers: dict[CurveKind, KindAnswer],
) -> CalcBatchResponse:
    points = _measured_points(body)
    items: list[CalcBatchItem] = []
    for kind in body.kinds:
        answer = answers.get(kind)
        if answer is None:
            items.append(_error_item(kind, refused[kind]))
        elif isinstance(answer, CalcOutcome):
            items.append(
                CalcBatchResultItem(kind=kind, status=200, result=_to_response(answer, points))
            )
        else:
            items.append(_error_item(kind, _answer_error(answer)))
    return CalcBatchResponse(results=items)


async def calculate_batch(
    body: CalcBatchRequest, pool: ClientPool, max_points: int
) -> CalcBatchResponse:
    """Each kind as `calculate_curves` would answer it, from one job in the pool.

    A check that holds for every kind refuses the whole batch, as it would each request. One that
    concerns a kind, and a calculation that fails, crashes or does not start in time, answer for
    that kind alone.
    """
    description, fit_mode = _checked_mode(body, max_points)
    refused: dict[CurveKind, ApiError] = {}
    for index, kind in enumerate(body.kinds):
        error = _kind_refused(body, kind, fit_mode, ["kinds", index])
        if error is not None:
            refused[kind] = error
    runnable = [kind for kind in body.kinds if kind not in refused]
    answers: dict[CurveKind, KindAnswer] = {}
    if runnable:
        timeout_s = pool.pool.timeout_s
        found = await pool.run_within(
            timeout_s * min(len(runnable), _BATCH_RUN_TIMES),
            calculate_each,
            description.id,
            [_curve_request(body, kind, description, fit_mode) for kind in runnable],
            to_measurements(body.measurements),
            body.rmse_points,
            timeout_s,
        )
        answers = dict(zip(runnable, found, strict=True))
        _log_failures(list(found))
    return await run_in_threadpool(_batch_response, body, refused, answers)

"""Checks a curve request, runs it in the calculation pool and converts the outcome."""

from http import HTTPStatus

from fastapi.concurrency import run_in_threadpool
from seeband_core.measured_points import CONDUCTIVITY_COLUMN, conductivity_points, paired_points
from seeband_core.model_interface import CurveRequest, FitMode

from seeband_api.domains.calc.schemas import (
    CalcRequest,
    CalcResponse,
    CalculationIssueResponse,
    MeasuredPointsResponse,
    RmseResponse,
)
from seeband_api.domains.calc.worker import CalcOutcome, calculate
from seeband_api.shared.calc_pool import ClientPool
from seeband_api.shared.errors import CHEMICAL_POTENTIAL_ERROR_MESSAGES, ApiError, ErrorDetail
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
from seeband_api.shared.request_logging import log_calculation_failure
from seeband_api.shared.worker_process import CalculationFailed


def _measured_points(body: CalcRequest) -> dict[str, MeasuredPointsResponse]:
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


def _check_measurements(body: CalcRequest, fit_mode: FitMode) -> list[ErrorDetail]:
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


async def calculate_curves(body: CalcRequest, pool: ClientPool, max_points: int) -> CalcResponse:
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
    if body.measurements and body.kind != "measured":
        detail = invalid(
            "measurements_need_measured_kind", "RMSE compares the measured curves", ["kind"]
        )
        raise _refuse([detail])
    reason = fit_mode.unavailable_reason(body.kind)
    if reason is not None:
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "curve_unavailable",
            "This fit mode does not offer this curve",
            [invalid(reason, "See curve_unavailable in the API's README", ["kind"])],
        )

    request = CurveRequest(
        fit_mode=fit_mode.id,
        parameters=body.parameters,
        min_temperature_k=body.min_temperature_k,
        max_temperature_k=body.max_temperature_k,
        points=body.points or description.default_curve_points,
        scattering=body.scattering,
        kind=body.kind,
        explicit_bands=body.explicit_settings(),
        band_structure=body.band_structure(),
        band_1_degeneracy=body.band_1_degeneracy,
        band_2_degeneracy=body.band_2_degeneracy,
        extrapolated=body.extrapolated,
    )
    try:
        outcome = await pool.run(
            calculate, description.id, request, to_measurements(body.measurements), body.rmse_points
        )
    except CalculationFailed as error:
        log_calculation_failure(str(error))
        failure_details = []
        code = error.detail_code
        if code is not None and code in CHEMICAL_POTENTIAL_ERROR_MESSAGES:
            failure_details.append(
                invalid(code, CHEMICAL_POTENTIAL_ERROR_MESSAGES[code], ["parameters"])
            )
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "calculation_failed",
            "The calculation has no result for these parameters and temperatures",
            failure_details,
        ) from None
    # A long list takes a moment to convert, so this leaves the event loop free too.
    return await run_in_threadpool(_to_response, outcome, _measured_points(body))

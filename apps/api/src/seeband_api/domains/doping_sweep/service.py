"""Checks a sweep request, runs it in the calculation pool and converts the outcome."""

import math
from http import HTTPStatus

import numpy as np
from fastapi.concurrency import run_in_threadpool
from seeband_core.measured_points import values_at
from seeband_core.model_interface import CurveRequest

from seeband_api.domains.doping_sweep.schemas import (
    DopingSweepRequest,
    DopingSweepResponse,
    SamplePoint,
)
from seeband_api.domains.doping_sweep.worker import SweepFailed, SweepOutcome, sweep
from seeband_api.shared.calc_pool import ClientPool
from seeband_api.shared.errors import ApiError, ErrorDetail
from seeband_api.shared.json_values import finite_or_none
from seeband_api.shared.request_checks import (
    check_degeneracy,
    check_parameter_names,
    check_point_counts,
    check_scattering,
    find_mode,
    invalid,
)


def _refuse(details: list[ErrorDetail]) -> ApiError:
    return ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, "invalid_sweep", "Invalid sweep", details)


def _point(body: DopingSweepRequest) -> SamplePoint | None:
    if not body.measurements:
        return None
    t = [body.temperature_k]

    def at(quantity: str) -> float | None:
        measurement = body.measurements.get(quantity)  # type: ignore[call-overload]
        if measurement is None:
            return None
        return values_at(t, measurement.temperature_k, measurement.values)[0]

    s, rho, r_h = at("seebeck"), at("resistivity"), at("hall")
    sigma = 1.0 / rho if rho is not None and rho > 0 else None
    n_h = (
        1e-6 / (1.602176634e-19 * abs(r_h))
        if r_h is not None and r_h != 0 and math.isfinite(r_h)
        else None
    )
    return SamplePoint(
        seebeck_v_per_k=s, electrical_conductivity_s_per_m=sigma, hall_concentration_per_cm3=n_h
    )


def _to_response(outcome: SweepOutcome, point: SamplePoint | None, t: float) -> DopingSweepResponse:
    return DopingSweepResponse(
        temperature_k=t,
        curves={k: finite_or_none(np.asarray(v)) for k, v in outcome.curves.items()},
        spb={k: finite_or_none(np.asarray(v)) for k, v in outcome.spb.items()},
        spb_band=outcome.spb_band,
        point=point,
    )


async def sweep_doping(
    body: DopingSweepRequest, pool: ClientPool, max_points: int
) -> DopingSweepResponse:
    description, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_sweep", "Invalid sweep", body.explicit_settings()
    )
    details = [
        *check_scattering(body.scattering, fit_mode),
        *check_degeneracy(body.band_1_degeneracy, body.band_2_degeneracy, fit_mode),
        *check_parameter_names(list(body.parameters), "parameters", fit_mode, body.scattering),
        *check_point_counts(body.measurements, max_points),
    ]
    if details:
        raise _refuse(details)
    request = CurveRequest(
        fit_mode=fit_mode.id,
        parameters=body.parameters,
        min_temperature_k=body.temperature_k,
        max_temperature_k=body.temperature_k,
        points=1,
        scattering=body.scattering,
        explicit_bands=body.explicit_settings(),
        band_structure=body.band_structure(),
        band_1_degeneracy=body.band_1_degeneracy,
        band_2_degeneracy=body.band_2_degeneracy,
    )
    try:
        outcome = await pool.run(sweep, description.id, request, body.temperature_k, body.points)
    except SweepFailed:
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "calculation_failed",
            "The calculation has no result for these parameters and temperatures",
            [invalid("no_sweep", "No point of the sweep has a result", ["parameters"])],
        ) from None
    return await run_in_threadpool(_to_response, outcome, _point(body), body.temperature_k)

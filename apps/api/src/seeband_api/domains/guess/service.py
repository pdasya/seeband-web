"""Checks a guess request, runs the net or the numerical estimate in the pool, converts it."""

from http import HTTPStatus

import numpy as np
from seeband_core.model_catalog import registry
from seeband_core.neural_nets import NET_RANGES_K, NoNeuralNet

from seeband_api.domains.guess.schemas import (
    GuessFound,
    GuessNoNet,
    GuessNotFinite,
    GuessRequest,
    GuessUnsupported,
    GuessWarning,
    NetRange,
    NumericalGuessFound,
    Prediction,
)
from seeband_api.domains.guess.worker import GuessOutcome, guess, numerical_guess
from seeband_api.shared.calc_pool import ClientPool
from seeband_api.shared.errors import ApiError, ErrorDetail
from seeband_api.shared.request_checks import too_many_points
from seeband_api.shared.request_logging import log_calculation_failure
from seeband_api.shared.worker_process import CalculationFailed


def _check_model(model_id: str) -> None:
    descriptions = {description.id: description for description in registry.descriptions()}
    description = descriptions.get(model_id)
    if description is None:
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "invalid_guess",
            "Invalid request",
            [
                ErrorDetail(
                    location=["body", "model"],
                    code="unknown_model",
                    message="This model does not exist",
                )
            ],
        )
    if not description.has_initial_guess:
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "guess_unavailable",
            "This model has no neural net guess",
            [
                ErrorDetail(
                    location=["body", "model"],
                    code="no_neural_net",
                    message="See has_initial_guess in GET /api/models",
                )
            ],
        )


def _net_range(range_k: tuple[int, int]) -> NetRange:
    return NetRange(min_temperature_k=range_k[0], max_temperature_k=range_k[1])


def _warnings(outcome: GuessOutcome) -> list[GuessWarning]:
    warnings: list[GuessWarning] = []
    if outcome.unsorted_temperature:
        warnings.append("unsorted_temperature")
    if outcome.underdetermined_fit:
        warnings.append("underdetermined_fit")
    if outcome.start_values is not None and outcome.start_values["m_eff"] == 0:
        warnings.append("m_eff_rounds_to_zero")
    return warnings


def _to_response(outcome: GuessOutcome) -> GuessFound | GuessNoNet | GuessNotFinite:
    result = outcome.result
    warnings = _warnings(outcome)
    if isinstance(result, NoNeuralNet):
        return GuessNoNet(
            status="no_net",
            reason="temperature_span",
            first_temperature_k=result.first_temperature_k,
            last_temperature_k=result.last_temperature_k,
            available_ranges=[_net_range(range_k) for range_k in NET_RANGES_K],
            warnings=warnings,
        )
    if outcome.start_values is None:
        return GuessNotFinite(
            status="not_finite", net_range=_net_range(result.range_k), warnings=warnings
        )
    return GuessFound(
        status="guess",
        net_range=_net_range(result.range_k),
        prediction=Prediction(
            m_eff=result.m_eff,
            band_gap_k=result.band_gap_k,
            fermi_energy_k=result.fermi_energy_k,
        ),
        start_values=dict(outcome.start_values),
        warnings=warnings,
    )


async def find_guess(
    body: GuessRequest, pool: ClientPool, max_points: int
) -> GuessFound | NumericalGuessFound | GuessUnsupported | GuessNoNet | GuessNotFinite:
    if body.parameterization != "legacy_fermi":
        raise ApiError(422, "guess_unavailable", "Use manual starts for explicit DPB")
    _check_model(body.model)
    numerical = registry.get(body.model).describe().initial_guess_method == "numerical"
    if body.filling == "chemical_potential" and not numerical:
        raise ApiError(422, "guess_unavailable", "The neural net guesses E_F, not μ(300 K)")
    if body.scattering is not None and not any(
        body.scattering in mode.scattering for mode in registry.get(body.model).describe().fit_modes
    ):
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "invalid_guess",
            "Invalid request",
            [
                ErrorDetail(
                    location=["body", "scattering"],
                    code="unknown_scattering",
                    message="This model has no such scattering mechanism",
                )
            ],
        )
    if len(body.temperature_k) > max_points:
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "invalid_guess",
            "Invalid request",
            [too_many_points(max_points, ["temperature_k"])],
        )
    if body.model == "dpb" and body.scattering == "ionized":
        return GuessUnsupported(
            status="unsupported", reason="scattering_not_supported", warnings=[]
        )
    try:
        if numerical:
            values = await pool.run(
                numerical_guess,
                body.model,
                np.array(body.temperature_k),
                np.array(body.seebeck_v_per_k),
                body.scattering,
                body.filling == "chemical_potential",
            )
            if values.reason is not None:
                return GuessUnsupported(
                    status="unsupported", reason=values.reason, warnings=[*values.warnings]
                )
            return NumericalGuessFound(
                status="numerical_guess",
                start_values=values.start_values,
                warnings=[*values.warnings],
                rmse_v_per_k=values.rmse_v_per_k or 0.0,
            )
        outcome = await pool.run(
            guess, body.model, np.array(body.temperature_k), np.array(body.seebeck_v_per_k)
        )
    except CalculationFailed as error:
        log_calculation_failure(str(error))
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            "calculation_failed",
            "The calculation has no result for these parameters and temperatures",
        ) from None
    return _to_response(outcome)

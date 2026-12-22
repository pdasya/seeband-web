"""Checks a band diagram request and draws it with the core."""

from seeband_core.model_catalog import registry
from seeband_core.model_interface import BandDiagramRequest as CoreRequest

from seeband_api.domains.band_diagram.schemas import BandDiagramRequest, BandDiagramResponse
from seeband_api.shared.errors import ApiError
from seeband_api.shared.json_values import finite_or_none
from seeband_api.shared.request_checks import check_degeneracy, check_parameter_names, find_mode
from seeband_api.shared.request_logging import log_calculation_failure

ERROR_CODE = "invalid_band_diagram"
ERROR_MESSAGE = "Invalid band diagram"
NO_DIAGRAM_MESSAGE = "The core cannot draw these bands"


def draw_band_diagram(body: BandDiagramRequest) -> BandDiagramResponse:
    description, fit_mode = find_mode(
        body.model, body.fit_mode, ERROR_CODE, ERROR_MESSAGE, body.explicit_settings()
    )
    details = [
        *check_degeneracy(body.band_1_degeneracy, body.band_2_degeneracy, fit_mode),
        *check_parameter_names(list(body.parameters), "parameters", fit_mode),
    ]
    if details:
        raise ApiError(422, ERROR_CODE, ERROR_MESSAGE, details)
    try:
        result = registry.get(description.id).band_diagram(
            CoreRequest(
                fit_mode=fit_mode.id,
                parameters=body.parameters,
                explicit_bands=body.explicit_settings(),
                band_structure=body.band_structure(),
                band_1_degeneracy=body.band_1_degeneracy,
                band_2_degeneracy=body.band_2_degeneracy,
            )
        )
    except (ValueError, ArithmeticError) as exc:
        # The core's text can quote the values sent, so only its type goes to the log.
        log_calculation_failure(type(exc).__name__)
        raise ApiError(422, ERROR_CODE, NO_DIAGRAM_MESSAGE) from exc
    if result.energy_window_k is None:
        raise RuntimeError(f"{description.id} drew a band diagram without its energy window")
    return BandDiagramResponse(
        wavevector_nm_inv=result.wavevector_nm_inv.tolist(),
        curves={name: finite_or_none(values) for name, values in result.curves.items()},
        known_issues=list(result.known_issues),
        reference_mass_assumed=result.reference_mass_assumed,
        energy_window_k=result.energy_window_k,
    )

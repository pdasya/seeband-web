"""`POST /api/band-diagram`: the local parabolic bands for given parameters."""

from pydantic import BaseModel, ConfigDict
from seeband_core.model_catalog import registry
from seeband_core.model_interface import BandDiagramRequest as CoreRequest

from seeband_api.shared.errors import ApiError
from seeband_api.shared.json_values import finite_or_none
from seeband_api.shared.request_checks import (
    BandInputs,
    ParameterValues,
    PositiveFloat,
    check_degeneracy,
    check_parameter_names,
    find_mode,
)
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("band-diagram")

ERROR_CODE = "invalid_band_diagram"
ERROR_MESSAGE = "Invalid band diagram"


class BandDiagramRequest(BandInputs):
    """What to draw. `parameters` holds every parameter of the mode in core units, as in a curve."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "spb",
                    "fit_mode": "spb_s",
                    "parameters": {"band_mass": 1.01, "fermi_energy": 100.0},
                }
            ]
        }
    )

    requires_transport_fermi = False

    fit_mode: str
    parameters: ParameterValues
    band_1_degeneracy: PositiveFloat = 1.0
    band_2_degeneracy: PositiveFloat = 1.0


class BandDiagramResponse(BaseModel):
    """Curves over `wavevector_nm_inv` (nm⁻¹), with energies divided by k_B (K).

    Null marks a non-finite energy. `reference_mass_assumed` marks diagrams of modes without
    Hall data, SPB or DPB, whose curvature scale assumes a band-1 mass magnitude of one electron
    mass, as no data in them set it. `energy_window_k` is the energy span (K) to draw: the band
    edges and Fermi levels with their spread, at least 0.1 eV, above and below; the margin stops
    at −5 and 10 eV, but every level stays inside. Curves run past it, to be cut by the chart. The
    wavevector extent is set so that a band of 1 mₑ (or of 4 × the lightest band's mass, if that is
    less; a Kane band in a model with one) rises by that margin at its end.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "wavevector_nm_inv": [-2.0, 0.0, 2.0],
                    "curves": {
                        "band_1_energy_k": [1751.01016, 0.0, 1751.01016],
                        "fermi_energy_k": [100.0, 100.0, 100.0],
                    },
                    "known_issues": [],
                    "reference_mass_assumed": False,
                    "energy_window_k": [-1160.45, 1260.45],
                }
            ]
        }
    )

    wavevector_nm_inv: list[float]
    curves: dict[str, list[float | None]]
    known_issues: list[str]
    reference_mass_assumed: bool
    energy_window_k: tuple[float, float]


@router.post(
    "/band-diagram", responses={429: too_many_requests()}, response_model_exclude_none=True
)
def post_band_diagram(body: BandDiagramRequest) -> BandDiagramResponse:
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
        raise ApiError(422, ERROR_CODE, str(exc)) from exc
    if result.energy_window_k is None:
        raise RuntimeError(f"{description.id} drew a band diagram without its energy window")
    return BandDiagramResponse(
        wavevector_nm_inv=result.wavevector_nm_inv.tolist(),
        curves={name: finite_or_none(values) for name, values in result.curves.items()},
        known_issues=list(result.known_issues),
        reference_mass_assumed=result.reference_mass_assumed,
        energy_window_k=result.energy_window_k,
    )

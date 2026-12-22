"""Request and response models of `POST /api/band-diagram`."""

from pydantic import BaseModel, ConfigDict

from seeband_api.shared.request_checks import BandInputs, ParameterValues, PositiveFloat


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

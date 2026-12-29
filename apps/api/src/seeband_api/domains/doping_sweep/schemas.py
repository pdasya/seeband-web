"""Request and response models of `POST /api/doping-sweep`."""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from seeband_core import __version__ as CORE_VERSION

from seeband_api.shared.request_checks import (
    BandInputs,
    Measurements,
    ParameterValues,
    PositiveFloat,
)

SweepPoints = Annotated[int, Field(ge=11, le=401, strict=True)]


class DopingSweepRequest(BandInputs):
    """The model at one temperature as in `POST /api/calc`, with the doping swept.

    `parameters` holds every parameter of the mode in core units. The doping coordinate is the 0 K
    Fermi energy, also for a request with `mu_300_k`, or for explicit DPB bands filled by a fixed
    density or by the chemical potential at 300 K their net electron density, on a grid the core
    chooses.
    `measurements`, when sent, give the sample's own point at `temperature_k`, interpolated between
    the nearest measured temperatures.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "dpb",
                    "parameterization": "explicit_fermi_v1",
                    "band_configuration": "vb_cb",
                    "carrier_type": "p",
                    "fit_mode": "dpb_s_rho_rh",
                    "scattering": "acPh",
                    "parameters": {
                        "mass_ratio": 4.0,
                        "band_offset_k": 1160.0,
                        "fermi_energy": -190.0,
                        "A": 44000.0,
                        "B": 10.0,
                        "F": 1000.0,
                        "G": 1.0,
                        "m1": 1.25,
                    },
                    "temperature_k": 300.0,
                }
            ]
        }
    )

    fit_mode: str
    scattering: str | None = None
    parameters: ParameterValues
    temperature_k: PositiveFloat
    points: SweepPoints = 161
    band_1_degeneracy: PositiveFloat = 1.0
    band_2_degeneracy: PositiveFloat = 1.0
    measurements: Measurements = Field(default_factory=dict)

    @model_validator(mode="after")
    def _temperature_is_bounded(self) -> Self:
        if self.temperature_k > 5000:
            raise ValueError("temperature_k must be at most 5000 K")
        return self


class SamplePoint(BaseModel):
    """The measurements at the sweep's temperature, in SI, with n_H = 1/(e|R_H|) in cm⁻³. Null
    where a quantity was not sent or that temperature is outside its measured range. n_H takes
    |R_H| whatever its sign, as a point to compare with, while the model's n_H is for its own
    carrier type only."""

    seebeck_v_per_k: float | None
    electrical_conductivity_s_per_m: float | None
    hall_concentration_per_cm3: float | None


class DopingSweepResponse(BaseModel):
    """Curves along the doping coordinate, by name with its unit; null marks no value.

    `curves` holds the coordinate (`fermi_energy_k` or `net_electron_density_per_m3`), ascending
    from holes to electrons, on a grid that is logarithmic in the 0 K density (about `points`
    points; repeats of one state and points with no result are left out),
    `seebeck_v_per_k`, with ρ `electrical_conductivity_s_per_m`, and with R_H
    `hall_concentration_per_cm3` = 1/(e|R_H|), null where R_H has the other sign than at the
    request's own doping or where n_H folds back towards the bipolar crossover. `spb` is one
    parabolic band for comparison (`spb_seebeck_v_per_k`,
    `spb_hall_concentration_per_cm3` and, in modes with ρ under acPh, dis or acPhDis,
    `spb_electrical_conductivity_s_per_m`): the density-of-states mass and σ_E0 of the first
    band whose carriers have the sign of the model's S, at the request's own doping; `spb_band`
    is that band's number from 1, null with no SPB curve.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "temperature_k": 300.0,
                    "core_version": "0.4.2",
                    "curves": {
                        "fermi_energy_k": [-1200.0, -300.0, -0.3],
                        "seebeck_v_per_k": [3.2e-5, 1.1e-4, 9.1e-4],
                        "electrical_conductivity_s_per_m": [2.1e5, 4.4e4, 1.7e2],
                        "hall_concentration_per_cm3": [2.0e20, 2.5e19, 2.6e16],
                    },
                    "spb": {
                        "spb_seebeck_v_per_k": [1.0e-3, 1.1e-4, 1.4e-5],
                        "spb_hall_concentration_per_cm3": [6.0e15, 2.5e19, 4.0e21],
                        "spb_electrical_conductivity_s_per_m": [4.0e1, 4.4e4, 2.0e6],
                    },
                    "spb_band": 1,
                    "point": {
                        "seebeck_v_per_k": 1.2e-4,
                        "electrical_conductivity_s_per_m": 4.0e4,
                        "hall_concentration_per_cm3": 2.2e19,
                    },
                }
            ]
        }
    )

    temperature_k: float
    core_version: str = Field(
        default=CORE_VERSION, description="Core software version for provenance, not certification."
    )
    curves: dict[str, list[float | None]]
    spb: dict[str, list[float | None]]
    spb_band: int | None
    point: SamplePoint | None

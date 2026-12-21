"""Request and response models of `POST /api/calc`."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from seeband_core import __version__ as CORE_VERSION
from seeband_core.model_interface import CurveKind, Quantity

from seeband_api.shared.request_checks import (
    BandInputs,
    Measurements,
    ParameterValues,
    PositiveFloat,
)

MAX_POINTS = 1000
# Live RMSE needs speed. A grid of 200 is about 3.6 times slower. On the demo dataset, 50 points
# changed an RMSE by about 0.3 % at default parameters, and up to about 4 % near a good fit, where
# the RMSE is small. Ask for 200 for a value to report.
DEFAULT_RMSE_POINTS = 50

GridPoints = Annotated[int, Field(ge=2, le=MAX_POINTS, strict=True)]


class CalcRequest(BandInputs):
    """What to calculate.

    `parameters` holds every parameter of the mode in core units, including those of other
    scattering types. C and D are required only for mixed transport.
    Values outside a control's range are allowed, as a fit can end there. `points`
    defaults to the model's. `measurements` gives an RMSE for each quantity, and should hold only
    points in the fit range. `extrapolated` says that interpolation made up some of these points.

    `kind` chooses the curves, and `GET /api/models` lists which a mode offers. `measurements` need
    the `measured` kind, because the known issues of a response are those of its curves, and an RMSE
    of other curves would not carry its own.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "dpb",
                    "fit_mode": "dpb_s_rho",
                    "scattering": "acPh",
                    "parameters": {
                        "m_eff": 1.01,
                        "band_gap": 1000.0,
                        "fermi_energy": -100.0,
                        "A": 40000.0,
                        "B": 1.0,
                        "F": 1000.0,
                        "G": 1.0,
                    },
                    "min_temperature_k": 100.0,
                    "max_temperature_k": 500.0,
                    "points": 5,
                    "measurements": {
                        "seebeck": {
                            "temperature_k": [100.0, 300.0, 500.0],
                            "values": [2.0e-4, 9.0e-5, 2.0e-5],
                        }
                    },
                }
            ]
        }
    )

    fit_mode: str
    scattering: str | None = None
    parameters: ParameterValues
    min_temperature_k: PositiveFloat
    max_temperature_k: PositiveFloat
    kind: CurveKind = "measured"
    points: GridPoints | None = None
    band_1_degeneracy: PositiveFloat = 1.0
    band_2_degeneracy: PositiveFloat = 1.0
    extrapolated: Annotated[bool, Field(strict=True)] = False
    measurements: Measurements = Field(default_factory=dict)
    rmse_points: GridPoints = DEFAULT_RMSE_POINTS

    @model_validator(mode="after")
    def _range_is_ordered(self) -> Self:
        if self.min_temperature_k >= self.max_temperature_k:
            raise ValueError("min_temperature_k must be below max_temperature_k")
        return self


class RmseResponse(BaseModel):
    """`value` is null where the result is not finite, as when the model has no finite value."""

    value: float | None
    unit: str


class MeasuredPointsResponse(BaseModel):
    """Points made from measurements alone, at their temperatures. Null marks one with no value."""

    temperature_k: list[float]
    values: list[float | None]


class CalculationIssueResponse(BaseModel):
    """A numerical failure isolated to one curve or one observable's RMSE."""

    scope: Literal["curve", "rmse"]
    quantity: str
    temperature_k: list[float]
    code: str


class CalcResponse(BaseModel):
    """Curves by name, where each name ends in its unit, and null marks a value that is not finite.

    `known_issues` names known errors that apply to this result, as in `GET /api/models`. `rmse` is
    empty without measurements. `measured_points` holds points made from the measurements sent,
    by name with its unit, at the rho temperatures: `electrical_conductivity_s_per_m` is 1/rho, with
    null for a rho of 0 or below; with R_H, `hall_mobility_cm2_per_v_s` is |R_H|/rho; with S,
    `power_factor_w_per_m_k2` is S²/rho and `weighted_mobility_snyder_cm2_per_v_s` is Snyder et
    al. 2020, eq 1. S and R_H measured at other temperatures are interpolated linearly onto the rho
    temperatures inside their own range, and null outside it. They use no model, so they go with
    the data the request sent, interpolated or not.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "temperature_k": [100.0, 200.0, 300.0, 400.0, 500.0],
                    "core_version": CORE_VERSION,
                    "curves": {
                        "seebeck_v_per_k": [2.0573e-4, 2.2818e-4, 8.8928e-5, 3.7589e-5, 2.0745e-5],
                        "resistivity_ohm_m": [
                            3.6627e-5,
                            8.4229e-5,
                            6.7638e-5,
                            4.9129e-5,
                            3.9895e-5,
                        ],
                    },
                    "known_issues": [],
                    "rmse": {"seebeck": {"value": 2.799, "unit": "%"}},
                    "measured_points": {
                        "electrical_conductivity_s_per_m": {
                            "temperature_k": [150.0, 300.0],
                            "values": [1.0e5, 2.5e4],
                        }
                    },
                }
            ]
        }
    )

    temperature_k: list[float]
    core_version: str = Field(
        default=CORE_VERSION, description="Core software version for provenance, not certification."
    )
    curves: dict[str, list[float | None]]
    known_issues: list[str]
    issues: list[CalculationIssueResponse] = Field(default_factory=list)
    rmse: dict[Quantity, RmseResponse]
    measured_points: dict[str, MeasuredPointsResponse] = Field(default_factory=dict)

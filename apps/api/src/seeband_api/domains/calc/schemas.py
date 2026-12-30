"""Request and response models of `POST /api/calc` and `POST /api/calc/batch`."""

from typing import Annotated, Literal, Self, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic.config import JsonDict
from pydantic_core import InitErrorDetails, PydanticCustomError
from seeband_core import __version__ as CORE_VERSION
from seeband_core.model_interface import CurveKind, Quantity

from seeband_api.shared.errors import ErrorResponse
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
# A batch asks for each kind once, so it holds at most every kind there is.
MAX_BATCH_KINDS = len(get_args(CurveKind))


_REQUEST_EXAMPLE: JsonDict = {
    "model": "dpb",
    "fit_mode": "dpb_s_rho",
    "scattering": "acPh",
    "parameterization": "explicit_potential_v1",
    "band_configuration": "vb_cb",
    "band_1_degeneracy": 1.0,
    "band_2_degeneracy": 1.0,
    "parameters": {
        "mass_ratio": 1.01,
        "band_offset_k": 1000.0,
        "mu_300_k": 372.6,
        "m1": 1.0,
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
_RESPONSE_EXAMPLE: JsonDict = {
    "temperature_k": [100.0, 200.0, 300.0, 400.0, 500.0],
    "core_version": CORE_VERSION,
    "curves": {
        "seebeck_v_per_k": [2.0670e-4, 2.2794e-4, 8.8044e-5, 3.7177e-5, 2.0525e-5],
        "resistivity_ohm_m": [
            3.7045e-5,
            8.4962e-5,
            6.7745e-5,
            4.9145e-5,
            3.9899e-5,
        ],
    },
    "known_issues": [],
    "rmse": {"seebeck": {"value": 2.757, "unit": "%"}},
    "measured_points": {
        "electrical_conductivity_s_per_m": {
            "temperature_k": [150.0, 300.0],
            "values": [1.0e5, 2.5e4],
        }
    },
}


class CalcInputs(BandInputs):
    """What every curve of a calculation shares: all of `CalcRequest` but its `kind`."""

    fit_mode: str
    scattering: str | None = None
    parameters: ParameterValues
    min_temperature_k: PositiveFloat
    max_temperature_k: PositiveFloat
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


class CalcRequest(CalcInputs):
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

    model_config = ConfigDict(json_schema_extra={"examples": [_REQUEST_EXAMPLE]})

    kind: CurveKind = "measured"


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

    model_config = ConfigDict(json_schema_extra={"examples": [_RESPONSE_EXAMPLE]})

    temperature_k: list[float]
    core_version: str = Field(
        default=CORE_VERSION, description="Core software version for provenance, not certification."
    )
    curves: dict[str, list[float | None]]
    known_issues: list[str]
    issues: list[CalculationIssueResponse] = Field(default_factory=list)
    rmse: dict[Quantity, RmseResponse]
    measured_points: dict[str, MeasuredPointsResponse] = Field(default_factory=dict)


class CalcBatchRequest(CalcInputs):
    """Several kinds of curve for the same inputs, in one calculation: as many `POST /api/calc`
    requests that differ only in `kind`.

    Each kind is asked for once. The batch takes one of the client's calculations, and its kinds
    share the solve of the chemical potential, as the parts of one curve do. `measurements` give an
    RMSE to the `measured` kind, and any other kind is refused with them, as `POST /api/calc` would.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    **_REQUEST_EXAMPLE,
                    "kinds": ["measured", "power_factor"],
                }
            ]
        }
    )

    kinds: Annotated[list[CurveKind], Field(min_length=1, max_length=MAX_BATCH_KINDS)]

    @field_validator("kinds")
    @classmethod
    def _kinds_are_distinct(cls, kinds: list[CurveKind]) -> list[CurveKind]:
        repeats = [
            InitErrorDetails(
                type=PydanticCustomError(
                    "duplicate_kind", "Kind {kind} is asked for more than once", {"kind": kind}
                ),
                loc=(index,),
                input=kind,
            )
            for index, kind in enumerate(kinds)
            if kind in kinds[:index]
        ]
        if repeats:
            raise ValidationError.from_exception_data("kinds", repeats)
        return kinds


class CalcBatchResultItem(BaseModel):
    """A kind with curves: what `POST /api/calc` answers for it with 200, in `result`."""

    kind: CurveKind
    status: Literal[200]
    result: CalcResponse


class CalcBatchErrorItem(BaseModel):
    """A kind with no curves: the status and body that `POST /api/calc` would answer for it.

    422 for a kind refused or whose calculation has no result, 500 `internal_error` for a bug, and
    504 `calculation_timeout` for a kind that the batch had no time left to start.
    """

    kind: CurveKind
    status: Literal[422, 500, 504]
    error: ErrorResponse


# One kind's answer, told apart by `status`, so a kind that fails leaves the others standing. Not an
# OpenAPI discriminator: openapi-typescript would type the statuses of its mapping as strings.
CalcBatchItem = CalcBatchResultItem | CalcBatchErrorItem


class CalcBatchResponse(BaseModel):
    """An answer for each kind, in the order asked for."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "results": [
                        {
                            "kind": "measured",
                            "status": 200,
                            "result": _RESPONSE_EXAMPLE,
                        },
                        {
                            "kind": "power_factor",
                            "status": 422,
                            "error": {
                                "code": "invalid_calculation",
                                "message": "Invalid calculation",
                                "details": [
                                    {
                                        "location": ["body", "kinds", 1],
                                        "code": "measurements_need_measured_kind",
                                        "message": "RMSE compares the measured curves",
                                    }
                                ],
                            },
                        },
                    ]
                }
            ]
        }
    )

    results: list[CalcBatchItem]

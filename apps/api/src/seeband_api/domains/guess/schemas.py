"""Request and response models of `POST /api/guess`, with the contract's examples."""

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from seeband_core.neural_nets import NET_RANGES_K

from seeband_api.shared.request_checks import BandInputs, Filling, PointList, ValueList

GuessWarning = Literal[
    "unsorted_temperature",
    "underdetermined_fit",
    "m_eff_rounds_to_zero",
    "estimate_at_bound",
    "large_estimate_residual",
]

_NET_RANGE_EXAMPLE = {"min_temperature_k": 400.0, "max_temperature_k": 700.0}
# Every third row of the example set 01_Fe2VAl09Si01, rounded to 4 digits.
REQUEST_EXAMPLE: dict[str, Any] = {
    "model": "dpb",
    "temperature_k": [25.0, 100.0, 175.0, 250.0, 325.0, 400.0, 475.0, 550.0, 625.0, 700.0],
    "seebeck_v_per_k": [
        -8.983e-6,
        -5.032e-5,
        -7.751e-5,
        -9.938e-5,
        -1.174e-4,
        -1.202e-4,
        -1.046e-4,
        -8.192e-5,
        -6.19e-5,
        -4.7e-5,
    ],
}
# `guess` is what REQUEST_EXAMPLE gets. `no_net` is what the example set 02_SiP gets.
RESPONSE_EXAMPLES: dict[str, dict[str, Any]] = {
    "guess": {
        "status": "guess",
        "net_range": _NET_RANGE_EXAMPLE,
        "prediction": {"m_eff": 1.425, "band_gap_k": 354.6, "fermi_energy_k": 939.8},
        "start_values": {"m_eff": 1.42, "band_gap": 355.0, "fermi_energy": 940.0},
        "warnings": [],
    },
    "no_net": {
        "status": "no_net",
        "reason": "temperature_span",
        "first_temperature_k": 308.5,
        "last_temperature_k": 650.0,
        "available_ranges": [
            {"min_temperature_k": float(low_k), "max_temperature_k": float(high_k)}
            for low_k, high_k in NET_RANGES_K
        ],
        "warnings": [],
    },
    "not_finite": {
        "status": "not_finite",
        "net_range": _NET_RANGE_EXAMPLE,
        "warnings": [],
    },
    "numerical_guess": {
        "status": "numerical_guess",
        "start_values": {"band_mass": -1.0, "fermi_energy": -700.0},
        "sign_only_parameters": ["band_mass"],
        "rmse_v_per_k": 0.0,
        "warnings": [],
    },
}


class GuessRequest(BandInputs):
    """Measured Seebeck data, in V/K, with all rows of the data.

    Unlike `POST /api/calc`, this takes every row and not only the fit range, as the desktop does.
    The net is chosen from actual Tmin/Tmax; paired rows are sorted before preparing its input.
    """

    model_config = ConfigDict(json_schema_extra={"examples": [REQUEST_EXAMPLE]})

    scattering: str | None = None
    filling: Filling = Field(
        default="fermi_energy",
        description="The filling to estimate for SPB: `fermi_energy`, or `mu_300_k` for "
        "`chemical_potential`. The neural net gives E_F only.",
    )
    temperature_k: PointList
    seebeck_v_per_k: ValueList

    @model_validator(mode="after")
    def _same_length(self) -> Self:
        if len(self.temperature_k) != len(self.seebeck_v_per_k):
            raise ValueError("temperature_k and seebeck_v_per_k must have the same length")
        return self


class NetRange(BaseModel):
    """The temperature span a net needs, and the range of its input."""

    min_temperature_k: float
    max_temperature_k: float


class Prediction(BaseModel):
    """The net's prediction as it is, in core units, before any rounding or limits."""

    m_eff: float
    band_gap_k: float
    fermi_energy_k: float


class GuessFound(BaseModel):
    """A guess.

    `start_values` holds what to use, by the parameter names of `GET /api/models`, in core units as
    in `core_range`: `m_eff` is dimensionless, `band_gap` and `fermi_energy` are in K. They are
    rounded and limited as the desktop's sliders do, so they lie in `core_range` of every mode of
    the model. Other parameters keep their values. Those of DPB are a historical point filled by
    E_F, which `POST /api/dpb/migrate` converts. With the warning `m_eff_rounds_to_zero`, `m_eff`
    is 0, which has no curve, and a fit from it fails, so a client should not use it as it is.
    """

    status: Literal["guess"]
    net_range: NetRange
    prediction: Prediction
    start_values: dict[str, float]
    warnings: list[GuessWarning]


class NumericalGuessFound(BaseModel):
    """Seebeck-only estimate; mass magnitude remains a reference value."""

    sign_only_parameters: list[str] = ["band_mass"]
    rmse_v_per_k: float
    status: Literal["numerical_guess"]
    start_values: dict[str, float]
    warnings: list[GuessWarning]


class GuessUnsupported(BaseModel):
    status: Literal["unsupported"]
    reason: Literal[
        "sign_change", "too_few_temperatures", "zero_seebeck", "scattering_not_supported"
    ]
    warnings: list[GuessWarning]


class GuessNoNet(BaseModel):
    """No net fits the actual minimum and maximum temperatures.

    Legacy first/last fields report the minimum/maximum. Keep the current values.
    """

    status: Literal["no_net"]
    reason: Literal["temperature_span"]
    first_temperature_k: float
    last_temperature_k: float
    available_ranges: list[NetRange]
    warnings: list[GuessWarning]


class GuessNotFinite(BaseModel):
    """The net ran, but a value of its prediction is not finite, so there is nothing to use.

    The prediction is left out, as JSON has no such numbers. A client should keep its values.
    """

    status: Literal["not_finite"]
    net_range: NetRange
    warnings: list[GuessWarning]


GuessResponse = Annotated[
    GuessFound | NumericalGuessFound | GuessUnsupported | GuessNoNet | GuessNotFinite,
    Field(discriminator="status"),
]

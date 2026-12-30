"""Checks that `POST /api/calc` and `POST /api/fit` share, against a model's description."""

from collections.abc import Callable, Mapping, Sized
from http import HTTPStatus
from typing import Annotated, Any, ClassVar, Literal, Self, get_args

import numpy as np
from fastapi import Depends, Request
from pydantic import BaseModel, BeforeValidator, Field, model_validator
from pydantic_core import PydanticCustomError
from seeband_core import band_filling
from seeband_core.grain_boundary import GB_BARRIER, GB_RATIO, GB_SCATTERING, has_grain_boundary
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_mode_description
from seeband_core.model_interface import (
    BandConfiguration,
    BandStructure,
    CarrierType,
    DpbParameterization,
    ExplicitBands,
    FitMode,
    Measurement,
    ModelDescription,
    Quantity,
)

from seeband_api.shared.errors import ApiError, ErrorDetail

# Strict, so that `true` or "1.5" are refused here as the contract and the mock refuse them.
FiniteFloat = Annotated[float, Field(allow_inf_nan=False, strict=True)]
PositiveFloat = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]

# The most values a request's list of points can hold, whatever `max_points` says.
MAX_LISTED_POINTS = 100_000

# Hard bounds on what a request can list, whatever the settings, so that a large invalid body costs
# little: `MAX_LISTED_POINTS` is 50 times the default `max_points`, which no setting can pass.
# A list also stops at its first wrong value, so it gives one error, not one for each value.
# More than any mode has parameters.
MAX_PARAMETERS = 64


def _at_most(count: int) -> Callable[[Any], Any]:
    """Refuses a list or dict longer than `count` before its items are read, which pydantic's own
    `max_length` does only after them, giving an error for each item first."""

    def check(value: Any) -> Any:
        if isinstance(value, Sized) and not isinstance(value, str) and len(value) > count:
            raise PydanticCustomError(
                "too_long", "At most {max_length} items", {"max_length": count}
            )
        return value

    return check


def bounded(count: int, *, min_length: int = 0, fail_fast: bool = False) -> tuple[Any, ...]:
    """Metadata for a list or dict of at most `count` items, checked before its items."""
    return (
        Field(min_length=min_length, max_length=count, fail_fast=fail_fast or None),
        BeforeValidator(_at_most(count)),
    )


PointList = Annotated[
    list[PositiveFloat], *bounded(MAX_LISTED_POINTS, min_length=1, fail_fast=True)
]
ValueList = Annotated[list[FiniteFloat], *bounded(MAX_LISTED_POINTS, min_length=1, fail_fast=True)]
ParameterValues = Annotated[dict[str, FiniteFloat], *bounded(MAX_PARAMETERS)]


class BoundsInput(BaseModel):
    lower: FiniteFloat
    upper: FiniteFloat

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.lower >= self.upper:
            raise ValueError("lower must be below upper")
        return self


# The parameterizations of a request: DPB's four, and explicit bands of a composition (#282).
Parameterization = Literal[
    "legacy_fermi",
    "explicit_density_v1",
    "explicit_fermi_v1",
    "explicit_potential_v1",
    "band_composition_v1",
]
# What fills the bands of the models that name it in their parameters: E_F at 0 K or μ at 300 K.
Filling = Literal["fermi_energy", "chemical_potential"]
assert set(get_args(DpbParameterization)) < set(get_args(Parameterization))
# The model that takes `band_composition_v1`, and how many bands it has.
THREE_BAND_MODEL = "tpb"
# The single Kane band (P37, #283): acoustic phonons, fit-engine-v1 only.
KANE_MODEL = "skb"
# One Kane and one parabolic band (P38, #284): band_composition_v1 with two bands, one of them Kane.
KANE_PARABOLIC_MODEL = "kpb"
COMPOSITION_BANDS = {THREE_BAND_MODEL: 3, KANE_PARABOLIC_MODEL: 2}
THREE_BANDS = 3


class BandInput(BaseModel):
    """One band of a composition: its type, `vb` or `cb`, its valley count without spin, and its
    shape. Only the Kane and parabolic model (`kpb`) takes a `kane` band, exactly one."""

    type: Literal["vb", "cb"]
    valleys: Annotated[int, Field(ge=1, le=64, strict=True)]
    shape: Literal["parabolic", "kane"] = "parabolic"


class BandInputs(BaseModel):
    """`bands` gives the type and valley count of each band of `band_composition_v1`, which only
    the three-band model takes, in the order of its parameters b1, b2 and b3. A fit never changes a
    type or a valley count.

    The filling of every model is the parameter `mu_300_k`, the chemical potential at 300 K in K
    from the edge of the band, or of band 1. DPB takes it as `explicit_potential_v1`, or a fixed
    n − p instead as `explicit_density_v1`. Both take `band_offset_slope_ev_per_k`, the change of
    the band offset E₂ − E₁ with temperature, at most 0.002 eV/K in size; `band_offset_k` is then
    the offset at 300 K. A fit never changes the slope.

    A filling by `fermi_energy`, E_F at 0 K, which `legacy_fermi` DPB and `explicit_fermi_v1` have,
    is refused with `fermi_energy_input`. `POST /api/fermi-energy/convert`, or
    `POST /api/dpb/migrate` for `legacy_fermi`, turns such a point into one with `mu_300_k`.
    Energies are on the electron axis, so μ < 0 lies inside a valence band 1; μ outside every band
    is allowed."""

    requires_carriers: ClassVar[bool] = True
    # Only the conversion to μ(300 K) takes points filled by E_F.
    takes_fermi_energy: ClassVar[bool] = False

    model: str
    parameterization: Parameterization = "legacy_fermi"
    band_configuration: BandConfiguration | None = None
    net_electron_density_per_m3: FiniteFloat | None = None
    carrier_type: CarrierType | None = None
    band_offset_slope_ev_per_k: FiniteFloat = 0.0
    bands: Annotated[list[BandInput], *bounded(THREE_BANDS)] | None = None

    def band_structure(self) -> BandStructure | None:
        if self.bands is None:
            return None
        return BandStructure(
            tuple(band.type for band in self.bands),
            tuple(band.valleys for band in self.bands),
            tuple(band.shape for band in self.bands),
        )

    def explicit_settings(self) -> ExplicitBands | None:
        if self.parameterization == "band_composition_v1" or self.model in COMPOSITION_BANDS:
            _check_composition_inputs(self)
            return None
        if self.bands is not None:
            raise ValueError("Bands require band_composition_v1")
        if self.parameterization == "legacy_fermi":
            if _has_dpb_inputs(self):
                raise ValueError("Band configuration and carrier inputs require explicit DPB")
            return None
        if self.model != "dpb" or self.band_configuration is None:
            raise ValueError("Explicit DPB needs a band configuration")
        slope = self.band_offset_slope_ev_per_k
        if self.parameterization == "explicit_density_v1":
            if self.net_electron_density_per_m3 is None or self.carrier_type is not None:
                raise ValueError("Density DPB needs signed density in m⁻³ and no carrier_type")
            return ExplicitBands(
                self.band_configuration,
                self.net_electron_density_per_m3,
                band_offset_slope_ev_per_k=slope,
            )
        if self.net_electron_density_per_m3 is not None:
            raise ValueError("Only density DPB takes a fixed density")
        return ExplicitBands(
            self.band_configuration,
            carrier_type=self.carrier_type,
            uses_chemical_potential=self.parameterization == "explicit_potential_v1",
            band_offset_slope_ev_per_k=slope,
        )

    @model_validator(mode="after")
    def _check_band_inputs(self) -> Self:
        settings = self.explicit_settings()
        if settings is not None:
            _check_explicit_degeneracies(self)
            _check_explicit_values(self, settings)
        return self


def _has_dpb_inputs(inputs: BandInputs) -> bool:
    return inputs.band_offset_slope_ev_per_k != 0 or any(
        value is not None
        for value in (
            inputs.band_configuration,
            inputs.net_electron_density_per_m3,
            inputs.carrier_type,
        )
    )


def _check_composition_inputs(inputs: BandInputs) -> None:
    if inputs.parameterization != "band_composition_v1" or inputs.model not in (COMPOSITION_BANDS):
        raise ValueError(
            "Three bands and Kane + parabolic bands, and only they, use band_composition_v1"
        )
    count = COMPOSITION_BANDS[inputs.model]
    if inputs.bands is None or len(inputs.bands) != count:
        raise ValueError(f"This model needs a type and valley count for each of {count} bands")
    kane = sum(band.shape == "kane" for band in inputs.bands)
    if inputs.model == THREE_BAND_MODEL and kane:
        raise ValueError("Three bands are parabolic only")
    if inputs.model == KANE_PARABOLIC_MODEL and kane != 1:
        raise ValueError("Kane + parabolic bands need exactly one Kane band")
    if _has_dpb_inputs(inputs):
        raise ValueError("Three bands take bands, not DPB band or carrier inputs")


def _check_explicit_degeneracies(inputs: BandInputs) -> None:
    for name in ("band_1_degeneracy", "band_2_degeneracy"):
        if name in type(inputs).model_fields and (
            name not in inputs.model_fields_set or getattr(inputs, name) is None
        ):
            raise ValueError(f"Supply {name} explicitly for the selected band configuration")
    for name in ("band_1_degeneracy", "band_2_degeneracy"):
        value = getattr(inputs, name, 1.0)
        if not float(value).is_integer():
            raise ValueError(f"{name} must be a positive integer for explicit bands")


def _check_explicit_values(inputs: BandInputs, settings: ExplicitBands) -> None:
    _, values = parameter_values(inputs)
    if getattr(inputs, "scattering", None) == "ionized" and values.get("B", 1) < 0:
        raise ValueError("The ionized relative weight B must be nonnegative")
    for name in ("m1", "mass_ratio"):
        if name in values and values[name] <= 0:
            raise ValueError(f"{name} must be positive in explicit DPB")
    if (
        inputs.requires_carriers
        and settings.uses_chemical_potential
        and {"m1", "mass_ratio", "band_offset_k", band_filling.POTENTIAL} <= values.keys()
    ):
        from seeband_core.explicit_transport import density_settings
        from seeband_core.math_module import NoCarriersError, NoFiniteChemicalPotentialError

        try:
            density_settings(
                settings,
                values,
                getattr(inputs, "band_1_degeneracy", 1.0),
                getattr(inputs, "band_2_degeneracy", 1.0),
            )
        except NoFiniteChemicalPotentialError as exc:
            if exc.code is None:
                raise
            raise PydanticCustomError(exc.code, exc.reason) from exc
        except NoCarriersError as exc:
            raise PydanticCustomError(
                "chemical_potential_unoccupied_bands",
                "The chemical potential at 300 K leaves the bands no usable number of carriers",
            ) from exc


class MeasurementInput(BaseModel):
    """Measured points, with values in V/K for S, ohm m for rho and m^3/C for R_H."""

    temperature_k: PointList
    values: ValueList

    @model_validator(mode="after")
    def _same_length(self) -> Self:
        if len(self.temperature_k) != len(self.values):
            raise ValueError("temperature_k and values must have the same length")
        return self


# One entry for each quantity at most, whichever they are.
Measurements = Annotated[dict[Quantity, MeasurementInput], *bounded(len(get_args(Quantity)))]


def _get_max_points(request: Request) -> int:
    max_points: int = request.app.state.settings.max_points
    return max_points


MaxPointsDep = Annotated[int, Depends(_get_max_points)]


def too_many_points(max_points: int, location: list[str | int]) -> ErrorDetail:
    return invalid("too_many_points", f"At most {max_points} points", location)


def check_point_counts(
    measurements: dict[Quantity, MeasurementInput], max_points: int
) -> list[ErrorDetail]:
    """Counts what a client sent, rather than what lies in its fit range, as all of it is parsed."""
    return [
        too_many_points(max_points, ["measurements", quantity])
        for quantity, measurement in measurements.items()
        if len(measurement.temperature_k) > max_points
    ]


def invalid(code: str, message: str, location: list[str | int]) -> ErrorDetail:
    return ErrorDetail(location=["body", *location], code=code, message=message)


def parameter_values(inputs: BandInputs) -> tuple[str, Mapping[str, float]]:
    """The field of the request that holds its parameters, and what it holds."""
    for field in ("parameters", "start"):
        if field in type(inputs).model_fields:
            return field, getattr(inputs, field)
    return "parameters", {}


def _filling_refusal(
    inputs: BandInputs, field: str, values: Mapping[str, float]
) -> ErrorDetail | None:
    """Why the request does not give the filling as μ(300 K) or n − p, and what gives it."""
    if inputs.takes_fermi_energy:
        return None
    historical = inputs.model == "dpb" and inputs.parameterization == "legacy_fermi"
    if historical and band_filling.POTENTIAL in values and band_filling.FERMI_ENERGY not in values:
        return invalid(
            "missing_band_types",
            "DPB takes mu_300_k with the parameterization explicit_potential_v1",
            ["parameterization"],
        )
    if (
        historical
        or band_filling.FERMI_ENERGY in values
        or inputs.parameterization == "explicit_fermi_v1"
    ):
        converter = "/api/dpb/migrate" if historical else "/api/fermi-energy/convert"
        return invalid(
            "fermi_energy_input",
            "Give the chemical potential at 300 K, mu_300_k. "
            f"POST {converter} turns a Fermi energy at 0 K into it",
            [field, band_filling.FERMI_ENERGY],
        )
    return None


def find_mode(
    inputs: BandInputs, fit_mode_id: str, error_code: str, error_message: str
) -> tuple[ModelDescription, FitMode]:
    """Finds a mode that can run, with the filling the request names, or refuses with this error or
    as disabled."""
    descriptions = {description.id: description for description in registry.descriptions()}
    description = descriptions.get(inputs.model)
    if description is None:
        detail = invalid("unknown_model", "This model does not exist", ["model"])
        raise ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, error_code, error_message, [detail])
    explicit = inputs.explicit_settings()
    field, values = parameter_values(inputs)
    refusal = _filling_refusal(inputs, field, values)
    if refusal is not None:
        raise ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, error_code, error_message, [refusal])
    if explicit is not None:
        description = explicit_mode_description(explicit)
    elif description.id in band_filling.FILLED_BY_NAME:
        if {band_filling.FERMI_ENERGY, band_filling.POTENTIAL} <= values.keys():
            detail = invalid(
                "two_fillings",
                "Give the Fermi energy or the chemical potential at 300 K, not both",
                [field, band_filling.POTENTIAL],
            )
            raise ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, error_code, error_message, [detail])
        description = band_filling.filling_description(description, values)
    try:
        fit_mode = description.fit_mode(fit_mode_id)
    except KeyError:
        detail = invalid("unknown_fit_mode", "This model has no such fit mode", ["fit_mode"])
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_CONTENT, error_code, error_message, [detail]
        ) from None
    if fit_mode.disabled:
        raise ApiError(
            HTTPStatus.CONFLICT,
            "fit_mode_disabled",
            "This fit mode is disabled until its known issue is fixed",
            [
                invalid(issue.id, "A known issue disables this mode", ["fit_mode"])
                for issue in fit_mode.known_issues
                if issue.severity == "disabled"
            ],
        )
    return description, fit_mode


def check_scattering(scattering: str | None, fit_mode: FitMode) -> list[ErrorDetail]:
    if scattering is None:
        if fit_mode.scattering and fit_mode.id not in ("spb_s", "dpb_s", "skb_s", "kpb_s"):
            return [invalid("missing_scattering", "This mode needs one", ["scattering"])]
    elif scattering not in fit_mode.scattering:
        return [invalid("unknown_scattering", "This mode has no such type", ["scattering"])]
    return []


def check_degeneracy(band_1: float, band_2: float, fit_mode: FitMode) -> list[ErrorDetail]:
    if fit_mode.degeneracy is not None:
        return []
    return [
        invalid("degeneracy_not_in_mode", "This mode has no band degeneracy", [field])
        for field, value in (("band_1_degeneracy", band_1), ("band_2_degeneracy", band_2))
        if value != 1
    ]


# Parameters of these laws only, such as the crossovers C/D and the grain-boundary G and E_b, are
# needed only when the request names one of them.
_OPTIONAL_LAWS = frozenset({"acPhDis", *GB_SCATTERING})


def check_parameter_names(
    names: list[str], field: str, fit_mode: FitMode, scattering: str | None = None
) -> list[ErrorDetail]:
    """Accept historical full vectors. Only mixed transport requires its C/D crossovers."""
    expected = {spec.name for spec in fit_mode.parameters}
    for law, overrides in fit_mode.parameter_overrides:
        if scattering is None or scattering == law:
            expected.update(spec.name for spec in overrides)
    missing = [
        invalid("missing_parameter", "This mode needs it", [field, spec.name])
        for spec in fit_mode.parameters
        if spec.name not in names
        and (
            not spec.scattering
            or scattering in spec.scattering
            or not set(spec.scattering) <= _OPTIONAL_LAWS
        )
    ]
    # A grain-boundary law brings G and E_b, which have no default: the law needs both.
    if has_grain_boundary(scattering):
        missing += [
            invalid("missing_parameter", "This mode needs it", [field, name])
            for name in (GB_RATIO, GB_BARRIER)
            if name not in names
        ]
    unknown = [
        invalid("unknown_parameter", "This mode has no such parameter", [field, name])
        for name in names
        if name not in expected
    ]
    return missing + unknown


def to_measurements(
    measurements: dict[Quantity, MeasurementInput],
) -> dict[Quantity, Measurement]:
    return {
        quantity: Measurement(np.array(measurement.temperature_k), np.array(measurement.values))
        for quantity, measurement in measurements.items()
    }

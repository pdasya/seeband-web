"""`GET /api/models`: what clients build their forms from, generated from the model registry.

Fields that do not apply are left out of the response, rather than sent as null. FastAPI drops null
from examples in the contract, so this way the mock's example equals the real response.
"""

from collections.abc import Iterable
from functools import cache
from hashlib import sha256
from typing import Annotated, Any

from fastapi import Header, Response
from pydantic import BaseModel, Field
from seeband_core.known_issues import disabled_issue_ids
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    ALL_CURVE_KINDS,
    Bounds,
    CurveKind,
    FitMode,
    IssueCondition,
    IssueSeverity,
    KnownIssue,
    ModelDescription,
    ParameterRole,
    ParameterSpec,
    Quantity,
    ValueRange,
)
from seeband_core.model_scales import (
    BOLTZMANN_EV_PER_K,
    ENERGY_DISPLAY_UNIT,
    core_range,
    display_range,
)

from seeband_api.request_checks import COMPOSITION_BANDS, Parameterization
from seeband_api.routing import api_router

# Clients revalidate, as a client holding old descriptions could offer a mode that is now disabled.
CACHE_CONTROL = "no-cache"

router = api_router("models")


class ValueRangeResponse(BaseModel):
    minimum: float
    maximum: float
    step: float
    default: float


class BoundsResponse(BaseModel):
    lower: float
    upper: float


class ParameterResponse(BaseModel):
    """One parameter of a fit mode.

    `display_range` is the control's range as a user sees it, and `core_range` is the same range in
    the core units of requests and results. Use these two, and do not calculate core values from the
    scales: `display_scale` and `fit_scale`, from control units in `value_range`, are there for
    information, as the desktop divides where a multiplication would change the last bit.

    In each range, `step` is the desktop's keyboard increment, not a grid: values between steps are
    valid, and the default or maximum need not lie on a step.

    `scattering` lists the types the parameter applies to, and empty means all of them. A mode with
    no choice of scattering uses all its parameters, whatever they list. A `fixed` parameter is set
    by the user, and a fit does not change it. Requests hold every parameter of a mode, including
    those of other scattering types. C and D are required only for mixed transport.

    `unit` is the unit of the scaled value, and can be `dimensionless` or `unknown`. `display_unit`
    is the one a user sees, and `display_factor` goes from the one to the other: an energy in K is
    shown in eV. `display_range` is already in `display_unit`. `fit_bounds` is in core units, and is
    left out for a parameter that a fit does not change. `meaning` is English text, for a client
    with no translation.

    `exploration_bounds` is the wide exploration preset in core units (#261): numerical allowances a
    user may choose as bounds, which say nothing of a sample, whether a parabolic band suits it, or
    its valley counts. With `exploration_by_branch`, it bounds the magnitude of a signed mass on the
    branch of its start value's sign, as a fit keeps that branch: [lower, upper] for a positive
    start and [-upper, -lower] for a negative one. For a `fixed` parameter, it is the range a typed
    value may take beyond `display_range`, of either sign with `exploration_by_branch`. Left out
    where there is no preset.

    `held_by_default` asks a client to start this fitted parameter held at its value, which the
    researcher may free: SKB's Kane gap, a known input of the material more often than a quantity
    transport determines.
    """

    name: str
    meaning: str
    unit: str
    role: ParameterRole
    scattering: list[str]
    value_range: ValueRangeResponse
    display_range: ValueRangeResponse
    core_range: ValueRangeResponse
    display_scale: float
    fit_scale: float
    display_unit: str
    display_factor: float
    fit_bounds: BoundsResponse | None = None
    bounds_editable: bool
    exploration_bounds: BoundsResponse | None = None
    exploration_by_branch: bool = False
    held_by_default: bool = False


class DegeneracyResponse(BaseModel):
    band_1_default: float
    band_2_default: float


class KnownIssueResponse(BaseModel):
    """A known error of the calculations in this mode. Clients show `message_key` through i18n.

    Empty `scattering` means every type. `curve_kinds` lists the curves it applies to, and empty
    means none. Empty `columns` means every curve of those kinds. `condition`, if present, limits it
    to some inputs. `fixed_by` is the issue in this repository that removes it.
    """

    id: str
    severity: IssueSeverity
    message_key: str
    fixed_by: str
    scattering: list[str]
    curve_kinds: list[CurveKind]
    columns: list[str]
    affects_fit: bool
    condition: IssueCondition | None = None


class CurveAvailabilityResponse(BaseModel):
    """Whether a mode offers a kind of curve for `POST /api/calc`.

    `reason` is a code for one it does not offer, and a client shows `curve_unavailable.<reason>`
    through i18n. `relative` means that the size of the curve rests on an assumed value, not on
    data: carrier concentrations with no Hall data use m1 = 1.
    """

    kind: CurveKind
    available: bool
    reason: str | None = None
    relative: bool


class FitStageResponse(BaseModel):
    """One solver run of a fit: the quantity it fits, and the parameters it finds.

    `repeats` marks a stage of the loop of an iterative mode, which runs once in each iteration.
    `parameters` names every parameter the stage can find; the scattering decides which of them
    a fit has.
    """

    quantity: Quantity
    parameters: list[str]
    repeats: bool


class FitModeResponse(BaseModel):
    """One way of fitting a model.

    A client must not offer a mode with `disabled`. `disabled_by` names the `known_issues` that say
    why. `iterative` tells whether an iteration count means anything. `max_iterations` is the most
    sweeps an iterative fit takes, and a request cannot change it.
    `scattering` is empty when a mode has no choice of scattering. `stages` are the solver runs of
    a fit, in their order. `band_2_edge` names the parameter whose core value is the edge of band 2
    above that of band 1, in K, and is left out for a mode with one band.
    `parameter_overrides` replaces or appends parameters by name for the selected scattering
    before filtering applicability. Missing overrides preserve the base parameter metadata.
    """

    id: str
    quantities: list[Quantity]
    parameters: list[ParameterResponse]
    parameter_overrides: dict[str, list[ParameterResponse]] = Field(default_factory=dict)
    scattering: list[str]
    default_scattering: str | None = None
    iterative: bool
    max_iterations: int | None = None
    degeneracy: DegeneracyResponse | None = None
    curve_kinds: list[CurveKind]
    curves: list[CurveAvailabilityResponse]
    disabled: bool
    disabled_by: list[str]
    known_issues: list[KnownIssueResponse]
    stages: list[FitStageResponse]
    band_2_edge: str | None = None


class ModelResponse(BaseModel):
    """A model. `name` is English text, for a client to fall back on.

    `has_initial_guess` says that `POST /api/guess` gives start values for this model.
    """

    id: str
    name: str
    default_min_temperature_k: float
    default_max_temperature_k: float
    default_curve_points: int
    has_initial_guess: bool
    fit_modes: list[FitModeResponse]


class EnergyDisplayResponse(BaseModel):
    """How a client shows an energy that comes in K, such as a curve of μ or E(k): in `unit`, at
    `per_kelvin` of it for each kelvin. Temperatures stay in K."""

    unit: str
    per_kelvin: float


class ModelsResponse(BaseModel):
    models: list[ModelResponse]
    energy_display: EnergyDisplayResponse


def _value_range(limits: ValueRange) -> ValueRangeResponse:
    return ValueRangeResponse(
        minimum=limits.minimum, maximum=limits.maximum, step=limits.step, default=limits.default
    )


def _parameter(spec: ParameterSpec) -> ParameterResponse:
    # `calc_scale` stays out: it only reproduces a desktop path, which clients must not use.
    bounds = spec.fit_bounds
    return ParameterResponse(
        name=spec.name,
        meaning=spec.meaning,
        unit=spec.unit,
        role=spec.role,
        scattering=list(spec.scattering),
        value_range=_value_range(spec.value_range),
        display_range=_value_range(display_range(spec)),
        core_range=_value_range(core_range(spec)),
        display_scale=spec.display_scale,
        fit_scale=spec.fit_scale,
        display_unit=spec.shown_unit,
        display_factor=spec.display_factor,
        fit_bounds=BoundsResponse(lower=bounds.lower, upper=bounds.upper) if bounds else None,
        bounds_editable=spec.bounds_editable,
        exploration_bounds=_bounds(spec.exploration_bounds),
        exploration_by_branch=spec.exploration_by_branch,
        held_by_default=spec.held_by_default,
    )


def _bounds(bounds: Bounds | None) -> BoundsResponse | None:
    return None if bounds is None else BoundsResponse(lower=bounds.lower, upper=bounds.upper)


def _known_issue(issue: KnownIssue) -> KnownIssueResponse:
    return KnownIssueResponse(
        id=issue.id,
        severity=issue.severity,
        message_key=issue.message_key,
        fixed_by=issue.fixed_by,
        scattering=list(issue.scattering),
        curve_kinds=list(issue.curve_kinds),
        columns=list(issue.columns),
        affects_fit=issue.affects_fit,
        condition=issue.condition,
    )


def _curve_availability(fit_mode: FitMode, kind: CurveKind) -> CurveAvailabilityResponse:
    reason = fit_mode.unavailable_reason(kind)
    return CurveAvailabilityResponse(
        kind=kind,
        available=reason is None,
        reason=reason,
        relative=kind in fit_mode.relative_curve_kinds,
    )


def _fit_mode(fit_mode: FitMode) -> FitModeResponse:
    degeneracy = fit_mode.degeneracy
    return FitModeResponse(
        id=fit_mode.id,
        quantities=list(fit_mode.quantities),
        parameters=[_parameter(spec) for spec in fit_mode.parameters],
        parameter_overrides={
            law: [_parameter(spec) for spec in specs] for law, specs in fit_mode.parameter_overrides
        },
        scattering=list(fit_mode.scattering),
        default_scattering=fit_mode.default_scattering,
        iterative=fit_mode.iterative,
        max_iterations=fit_mode.max_iterations,
        degeneracy=(
            DegeneracyResponse(
                band_1_default=degeneracy.band_1_default,
                band_2_default=degeneracy.band_2_default,
            )
            if degeneracy
            else None
        ),
        curve_kinds=list(fit_mode.curve_kinds),
        curves=[_curve_availability(fit_mode, kind) for kind in ALL_CURVE_KINDS],
        disabled=fit_mode.disabled,
        disabled_by=list(disabled_issue_ids(fit_mode)),
        known_issues=[_known_issue(issue) for issue in fit_mode.known_issues],
        stages=[
            FitStageResponse(
                quantity=stage.quantity,
                parameters=list(stage.parameters),
                repeats=stage.repeats,
            )
            for stage in fit_mode.stages
        ],
        band_2_edge=fit_mode.band_2_edge,
    )


def build_models_response(descriptions: Iterable[ModelDescription]) -> ModelsResponse:
    return ModelsResponse(
        models=[
            ModelResponse(
                id=description.id,
                name=description.name,
                default_min_temperature_k=description.default_min_temperature_k,
                default_max_temperature_k=description.default_max_temperature_k,
                default_curve_points=description.default_curve_points,
                has_initial_guess=description.has_initial_guess,
                fit_modes=[_fit_mode(fit_mode) for fit_mode in description.fit_modes],
            )
            for description in descriptions
        ],
        energy_display=EnergyDisplayResponse(
            unit=ENERGY_DISPLAY_UNIT, per_kelvin=BOLTZMANN_EV_PER_K
        ),
    )


@cache
def _registry_response(parameterization: Parameterization = "legacy_fermi") -> ModelsResponse:
    """The models that take `parameterization`: `band_composition_v1` lists only three bands and
    Kane + parabolic bands, and the others list the rest, with DPB in that parameterization."""
    if parameterization == "band_composition_v1":
        return build_models_response(
            d for d in registry.descriptions() if d.id in COMPOSITION_BANDS
        )
    return build_models_response(
        explicit_dpb_description(parameterization == "explicit_fermi_v1")
        if d.id == "dpb" and parameterization != "legacy_fermi"
        else d
        for d in registry.descriptions()
        if d.id not in COMPOSITION_BANDS
    )


def models_response(parameterization: Parameterization = "legacy_fermi") -> ModelsResponse:
    """What `GET /api/models` answers for `parameterization`, for tools that write from it."""
    return _registry_response(parameterization)


def _registry_etag(parameterization: Parameterization = "legacy_fermi") -> str:
    body = _registry_response(parameterization).model_dump_json(exclude_none=True)
    return f'"{sha256(body.encode()).hexdigest()[:32]}"'


def _registry_example(parameterization: Parameterization = "legacy_fermi") -> dict[str, Any]:
    """The real descriptions, so that the mock can drive a client's forms."""
    return _registry_response(parameterization).model_dump(mode="json", exclude_none=True)


@router.get(
    "/models",
    response_model=ModelsResponse,
    response_model_exclude_none=True,
    responses={
        200: {
            "headers": {
                "Cache-Control": {"schema": {"type": "string"}, "example": CACHE_CONTROL},
                "ETag": {"schema": {"type": "string"}, "example": _registry_etag()},
            },
            "content": {
                "application/json": {
                    "examples": {
                        "registry": {"value": _registry_example()},
                        # The first stays the default; three bands come with their own list.
                        "band_composition": {
                            "summary": "parameterization=band_composition_v1",
                            "value": _registry_example("band_composition_v1"),
                        },
                    }
                }
            },
        },
        304: {"description": "The descriptions have not changed since the given `If-None-Match`"},
    },
)
async def get_models(
    response: Response,
    parameterization: Parameterization = "legacy_fermi",
    if_none_match: Annotated[str | None, Header()] = None,
) -> ModelsResponse | Response:
    etag = _registry_etag(parameterization)
    headers = {"Cache-Control": CACHE_CONTROL, "ETag": etag}
    if if_none_match is not None and (if_none_match.strip() == "*" or etag in if_none_match):
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return _registry_response(parameterization)

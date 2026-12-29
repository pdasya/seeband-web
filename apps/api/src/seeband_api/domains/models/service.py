"""The registry's model descriptions as responses, with their ETag and examples."""

from collections.abc import Iterable
from functools import cache
from hashlib import sha256
from typing import Any

from seeband_core.band_filling import FILLED_BY_NAME, potential_description
from seeband_core.known_issues import disabled_issue_ids
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    ALL_CURVE_KINDS,
    Bounds,
    CurveKind,
    FitMode,
    KnownIssue,
    ModelDescription,
    ParameterSpec,
    ValueRange,
)
from seeband_core.model_scales import (
    BOLTZMANN_EV_PER_K,
    ENERGY_DISPLAY_UNIT,
    core_range,
    display_range,
)

from seeband_api.domains.models.schemas import (
    CurveAvailabilityResponse,
    DegeneracyResponse,
    EnergyDisplayResponse,
    FitModeResponse,
    FitStageResponse,
    KnownIssueResponse,
    ModelResponse,
    ModelsResponse,
    ParameterResponse,
    ValueRangeResponse,
)
from seeband_api.shared.request_checks import COMPOSITION_BANDS, Filling, Parameterization
from seeband_api.shared.schemas import BoundsResponse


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
def registry_response(
    parameterization: Parameterization = "legacy_fermi", filling: Filling = "fermi_energy"
) -> ModelsResponse:
    """The models that take `parameterization`: `band_composition_v1` lists only three bands and
    Kane + parabolic bands, and the others list the rest, with DPB in that parameterization. The
    other models come with `filling`."""
    descriptions = [
        potential_description(d)
        if filling == "chemical_potential" and d.id in FILLED_BY_NAME
        else d
        for d in registry.descriptions()
    ]
    if parameterization == "band_composition_v1":
        return build_models_response(d for d in descriptions if d.id in COMPOSITION_BANDS)
    return build_models_response(
        explicit_dpb_description(
            fermi_energy=parameterization == "explicit_fermi_v1",
            chemical_potential=parameterization == "explicit_potential_v1",
        )
        if d.id == "dpb" and parameterization != "legacy_fermi"
        else d
        for d in descriptions
        if d.id not in COMPOSITION_BANDS
    )


def registry_etag(
    parameterization: Parameterization = "legacy_fermi", filling: Filling = "fermi_energy"
) -> str:
    body = registry_response(parameterization, filling).model_dump_json(exclude_none=True)
    return f'"{sha256(body.encode()).hexdigest()[:32]}"'


def registry_example(parameterization: Parameterization = "legacy_fermi") -> dict[str, Any]:
    """The real descriptions, so that the mock can drive a client's forms."""
    return registry_response(parameterization).model_dump(mode="json", exclude_none=True)

"""Response models of `GET /api/models`, from the core's model descriptions."""

from pydantic import BaseModel, Field
from seeband_core.model_interface import (
    CurveKind,
    IssueCondition,
    IssueSeverity,
    ParameterRole,
    Quantity,
)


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

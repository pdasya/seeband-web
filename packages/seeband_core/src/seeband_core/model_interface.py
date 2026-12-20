"""The interface every model implements, and the descriptions clients build their forms from.

Values in requests and results are in core units: the values the calculations take and return.
`model_scales` converts them to and from what a user sees. Convert nowhere else.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from math import isfinite
from typing import Literal, Protocol, get_args, runtime_checkable

import numpy as np

Quantity = Literal["seebeck", "resistivity", "hall"]
# Where an S + ρ (+ R_H) fit on the engine takes its band parameters from (`FitRequest`).
BandParametersFrom = Literal["joint", "seebeck", "nested"]
ParameterRole = Literal["fitted", "fixed"]
CurveKind = Literal[
    "measured",
    "seebeck",
    "seebeck_by_band",
    "chemical_potential",
    "electrical_conductivity",
    "electrical_conductivity_by_band",
    "thermal_conductivity",
    "carrier_concentration_by_band",
    "lorenz_number",
    "power_factor",
    "hall_mobility",
    "weighted_mobility",
]
FitAlgorithm = Literal["verified-sequential-v2", "joint-least-squares-v1", "fit-engine-v1"]
# `not_determined`: the solver converged, but the identifiability assessment at the result
# found a parameter the data do not determine ("Parameters not uniquely determined"). Only
# `fit-engine-v1` returns it.
# `budget_reached` (`fit-engine-v1`): the shared time budget ran out; the result is the best point
# reached so far, not a converged one.
FitStatus = Literal[
    "converged",
    "iteration_limit",
    "stopped",
    "failed",
    "stalled",
    "not_determined",
    "budget_reached",
]
# How a fit found each parameter, see `parameter_status`. None of these says that a value is right.
ParameterStatus = Literal[
    "fixed",
    "held",
    "estimated",
    "at_bound",
    "not_determined",
    "weakly_identified",
    "did_not_move",
    "not_assessed",
]
IssueSeverity = Literal["disabled", "unreliable", "caution"]
IssueCondition = Literal[
    "collapsed_m_eff",
    "fermi_energy_in_gap",
    "fermi_energy_outside_band",
    "interpolation_extrapolated",
    "fit_result",
]

ALL_CURVE_KINDS: tuple[CurveKind, ...] = get_args(CurveKind)
NOT_PROVIDED = "not_provided"

QUANTITY_UNITS: Mapping[Quantity, str] = {
    "seebeck": "V/K",
    "resistivity": "ohm m",
    "hall": "m^3/C",
}


@dataclass(frozen=True)
class Bounds:
    lower: float
    upper: float


@dataclass(frozen=True)
class ValueRange:
    """The range of a parameter's control, which limits its input but not a fitted result."""

    minimum: float
    maximum: float
    step: float
    default: float


@dataclass(frozen=True)
class ParameterSpec:
    """One parameter of a fit mode.

    `value_range` is in control units; `display_scale` converts them to what a user sees and
    `fit_scale` to core units. `calc_scale` is what the desktop's slider passes to a curve, only to
    reproduce that path. `fit_bounds` is in core units, None for a parameter a fit does not change.
    `exploration_bounds` is a numerical allowance for a first look, not a range for any sample; with
    `exploration_by_branch` it bounds the magnitude on the branch of the start's sign.
    """

    name: str
    meaning: str
    unit: str
    role: ParameterRole
    scattering: tuple[str, ...]
    value_range: ValueRange
    display_scale: float
    fit_scale: float
    calc_scale: float
    fit_bounds: Bounds | None = None
    bounds_editable: bool = False
    exploration_bounds: Bounds | None = None
    exploration_by_branch: bool = False
    display_unit: str | None = None
    display_factor: float = 1.0
    display_step: float | None = None
    held_by_default: bool = False

    @property
    def shown_unit(self) -> str:
        return self.unit if self.display_unit is None else self.display_unit


@dataclass(frozen=True)
class Degeneracy:
    band_1_default: float
    band_2_default: float


@dataclass(frozen=True)
class KnownIssue:
    """A known error of the calculations, and where it applies.

    `fit_result` marks one only a fit sets, from its residuals and data (`fit_warnings`).
    `explanation` is for developers; a user sees `message_key` through i18n.
    """

    id: str
    severity: IssueSeverity
    fixed_by: str
    fit_modes: tuple[str, ...]
    explanation: str
    scattering: tuple[str, ...] = ()
    curve_kinds: tuple[CurveKind, ...] = ()
    columns: tuple[str, ...] = ()
    affects_fit: bool = False
    affects_band_diagram: bool = False
    condition: IssueCondition | None = None
    message_key: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "message_key", f"known_issue.{self.id}")


@dataclass(frozen=True)
class UnavailableCurve:
    kind: CurveKind
    reason: str


@dataclass(frozen=True)
class FitStage:
    """One solver run of a fit. `repeats` marks a stage of the loop of an iterative mode."""

    quantity: Quantity
    parameters: tuple[str, ...]
    repeats: bool = False


@dataclass(frozen=True)
class FitMode:
    """One way of fitting a model: which data it needs, its parameters, and the curves it offers.

    `relative_curve_kinds` names curves whose size rests on an assumed value rather than on data,
    such as carrier concentrations with no Hall data to set m1. `band_2_edge` names the parameter
    that is band 2's edge in K from band 1's.
    """

    id: str
    quantities: tuple[Quantity, ...]
    parameters: tuple[ParameterSpec, ...]
    scattering: tuple[str, ...] = ()
    default_scattering: str | None = None
    iterative: bool = False
    max_iterations: int | None = None
    degeneracy: Degeneracy | None = None
    curve_kinds: tuple[CurveKind, ...] = ("measured",)
    known_issues: tuple[KnownIssue, ...] = ()
    unavailable_curves: tuple[UnavailableCurve, ...] = ()
    relative_curve_kinds: tuple[CurveKind, ...] = ()
    stages: tuple[FitStage, ...] = ()
    band_2_edge: str | None = None
    parameter_overrides: tuple[tuple[str, tuple[ParameterSpec, ...]], ...] = ()

    def unavailable_reason(self, kind: CurveKind) -> str | None:
        if kind in self.curve_kinds:
            return None
        for unavailable in self.unavailable_curves:
            if unavailable.kind == kind:
                return unavailable.reason
        return NOT_PROVIDED

    @property
    def disabled(self) -> bool:
        """Whether a client must not offer this mode. The model does not enforce this itself."""
        return any(issue.severity == "disabled" for issue in self.known_issues)

    def parameters_for(self, scattering: str | None) -> tuple[ParameterSpec, ...]:
        """Apply mechanism overrides, then select parameters; None returns the base metadata."""
        if scattering is None:
            return self.parameters
        if scattering not in self.scattering:
            raise ValueError(f"Fit mode {self.id} has no scattering type {scattering}")
        specs = {spec.name: spec for spec in self.parameters}
        for law, overrides in self.parameter_overrides:
            if law == scattering:
                specs.update((spec.name, spec) for spec in overrides)
        return tuple(
            spec for spec in specs.values() if not spec.scattering or scattering in spec.scattering
        )


@dataclass(frozen=True)
class ModelDescription:
    id: str
    name: str
    fit_modes: tuple[FitMode, ...]
    default_min_temperature_k: float
    default_max_temperature_k: float
    default_curve_points: int
    # Whether initial estimates are available (DPB neural net or SPB numerical search).
    has_initial_guess: bool = False
    initial_guess_method: str | None = None

    def fit_mode(self, fit_mode_id: str) -> FitMode:
        for fit_mode in self.fit_modes:
            if fit_mode.id == fit_mode_id:
                return fit_mode
        raise KeyError(f"Model {self.id} has no fit mode {fit_mode_id}")


@dataclass(frozen=True, eq=False)
class Measurement:
    """Measured values in the unit of `QUANTITY_UNITS` for their quantity."""

    temperature_k: np.ndarray
    values: np.ndarray

    def check(self, quantity: str) -> None:
        """Raise `ValueError` unless this is usable data: arrays of finite numbers, T above 0."""
        for array in (self.temperature_k, self.values):
            if not isinstance(array, np.ndarray) or array.ndim != 1 or array.size == 0:
                raise ValueError(f"Measurement {quantity} needs non-empty one-dimensional arrays")
            if not np.issubdtype(array.dtype, np.number) or not np.all(np.isfinite(array)):
                raise ValueError(f"Measurement {quantity} needs finite numbers")
        if self.temperature_k.size != self.values.size:
            raise ValueError(f"Measurement {quantity} has arrays of different lengths")
        if np.min(self.temperature_k) <= 0:
            raise ValueError(f"Measurement {quantity} needs temperatures above 0 K")


BandConfiguration = Literal["vb_vb", "vb_cb", "cb_cb"]
DpbParameterization = Literal["legacy_fermi", "explicit_density_v1", "explicit_fermi_v1"]
CarrierType = Literal["p", "n"]


@dataclass(frozen=True)
class ExplicitBands:
    band_configuration: BandConfiguration
    net_electron_density_per_m3: float | None = None
    carrier_type: CarrierType | None = None

    @property
    def uses_fermi_energy(self) -> bool:
        return self.net_electron_density_per_m3 is None

    def __post_init__(self) -> None:
        d = self.net_electron_density_per_m3
        if self.carrier_type is not None:
            if (
                self.band_configuration not in get_args(BandConfiguration)
                or self.carrier_type not in get_args(CarrierType)
                or d is not None
            ):
                raise ValueError("Fermi-energy bands require a carrier type and no fixed density")
            if (self.band_configuration == "cb_cb" and self.carrier_type != "n") or (
                self.band_configuration == "vb_vb" and self.carrier_type != "p"
            ):
                raise ValueError("Carrier type is incompatible with the band configuration")
            return
        if self.uses_fermi_energy and self.band_configuration in get_args(BandConfiguration):
            return
        if (
            self.band_configuration not in get_args(BandConfiguration)
            or d is None
            or not isfinite(d)
        ):
            raise ValueError("The band configuration and finite carrier excess are required")
        if self.band_configuration == "cb_cb" and d <= 0:
            raise ValueError("Two conduction bands require n − p > 0")
        if self.band_configuration == "vb_vb" and d >= 0:
            raise ValueError("Two valence bands require n − p < 0")


@dataclass(frozen=True)
class BandStructure:
    """The fixed structure of an explicit multiband model; a fit changes none of it.

    Valley counts are positive integers excluding spin.
    """

    types: tuple[str, ...]
    valleys: tuple[int, ...]
    # Each band's shape, "parabolic" or "kane"; empty means every band is parabolic.
    shapes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.types) != len(self.valleys):
            raise ValueError("Band structure needs one type and one valley count per band")
        if self.shapes and len(self.shapes) != len(self.types):
            raise ValueError("Band structure needs one shape per band, or none")
        if any(shape not in ("parabolic", "kane") for shape in self.shapes):
            raise ValueError("Band shapes are parabolic or kane")
        if any(t not in ("vb", "cb") for t in self.types):
            raise ValueError("Band types are vb or cb")
        if any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.valleys):
            raise ValueError("Valley counts are positive integers")


@dataclass(frozen=True, eq=False)
class CurveRequest:
    """Ask for curves. `parameters` holds every parameter of the mode, in core units.

    `extrapolated` says that the data behind it were partly made up.
    """

    fit_mode: str
    parameters: Mapping[str, float]
    min_temperature_k: float
    max_temperature_k: float
    points: int
    scattering: str | None = None
    kind: CurveKind = "measured"
    band_1_degeneracy: float = 1.0
    band_2_degeneracy: float = 1.0
    extrapolated: bool = False
    explicit_bands: ExplicitBands | None = None
    band_structure: BandStructure | None = None


@dataclass(frozen=True)
class BandDiagramRequest:
    fit_mode: str
    parameters: Mapping[str, float]
    band_1_degeneracy: float = 1.0
    band_2_degeneracy: float = 1.0
    explicit_bands: ExplicitBands | None = None
    band_structure: BandStructure | None = None


@dataclass(frozen=True, eq=False)
class BandDiagramResult:
    """Energy curves in K over wavevector in nm^-1, and the energy span in K to draw them in
    (`diagram_window`); curves may run beyond that span, where the chart cuts them."""

    wavevector_nm_inv: np.ndarray
    curves: Mapping[str, np.ndarray]
    known_issues: tuple[str, ...] = ()
    reference_mass_assumed: bool = False
    energy_window_k: tuple[float, float] | None = None


@dataclass(frozen=True, eq=False)
class CurveResult:
    """Curves by name, where each name ends in its unit, such as `seebeck_v_per_k`."""

    temperature_k: np.ndarray
    curves: Mapping[str, np.ndarray]
    known_issues: tuple[str, ...] = ()


@dataclass(frozen=True, eq=False)
class FitRequest:
    """Ask for a fit. `start` holds every parameter of the mode, in core units.

    `bounds` overrides the description's bounds of the fitted parameters it names; naming any other
    is an error. `relative_errors`, `budget_s`, `starts` and `seed` are for `fit-engine-v1` only,
    and None takes the engine's defaults. `held` names fitted parameters that keep their start
    values; holding one the mode does not fit, or every one it fits, is an error. `error_scales` is
    the absolute error of one point in the SI unit of each quantity (V/K, Ω·m, m³/C); for
    `fit-engine-v1` it selects the absolute error model and must name every quantity.
    `band_parameters_from` "seebeck" fits S first, then the rest with the band parameters held
    (`two_step_fit`); "nested" is experimental (`nested_band_fit`); other fits take "joint" only.
    With interpolated data, `measured_points` makes each quantity count as its measured points, as
    interpolated ones are not independent measurements.
    """

    fit_mode: str
    measurements: Mapping[Quantity, Measurement]
    start: Mapping[str, float]
    bounds: Mapping[str, Bounds] = field(default_factory=dict)
    scattering: str | None = None
    band_1_degeneracy: float = 1.0
    band_2_degeneracy: float = 1.0
    extrapolated: bool = False
    held: frozenset[str] = frozenset()
    algorithm: FitAlgorithm = "verified-sequential-v2"
    explicit_bands: ExplicitBands | None = None
    band_structure: BandStructure | None = None
    error_scales: Mapping[Quantity, float] | None = None
    relative_errors: Mapping[Quantity, float] | None = None
    budget_s: float | None = None
    starts: int | None = None
    seed: int | None = None
    measured_points: Mapping[Quantity, int] | None = None
    band_parameters_from: BandParametersFrom = "joint"


@dataclass(frozen=True)
class ResidualDiagnostics:
    rmse: float
    relative_l2: float | None
    unit: str


Identification = Literal["identified", "weakly_identified", "not_determined", "not_assessed"]
IdentificationReason = Literal[
    "rank_deficient",
    "error_above_100_percent",
    "error_above_10_percent",
    "error_above_half_bound_width",
    "correlation_above_0_99",
    "no_derivative",
    "band_unseen",
    "band_probe_failed",
    "partner_at_bound",
    "partner_loose_at_bound",
    "doping_sign_undetermined",
    "doping_level_undetermined",
    "depends_on_undetermined",
]
NoiseModel = Literal["residual_rms_per_quantity", "stated_errors_scaled_by_residuals"]


@dataclass(frozen=True)
class ParameterIdentifiability:
    """`standard_error` is in the parameter's core unit; `relative_error` is that over its scale.

    Both are local Gauss–Newton estimates under the stated noise model, conditional on the
    parameters left out, and not confidence intervals (#182).
    """

    identification: Identification
    reasons: tuple[IdentificationReason, ...] = ()
    standard_error: float | None = None
    relative_error: float | None = None


@dataclass(frozen=True)
class TemperatureRange:
    """What the points of one temperature range contribute at a fit result.

    `error_growth` is each assessed parameter's standard error without the range's points over its
    standard error with them; None where leaving them out leaves the parameters undetermined. Like
    the standard errors, these are local and conditional.
    """

    lower_k: float
    upper_k: float
    points: int
    information_share: float
    error_growth: Mapping[str, float | None]


@dataclass(frozen=True)
class Identifiability:
    """Local identifiability at a fit result; see `seeband_core.identifiability`.

    `noise` is each quantity's standard deviation in its core unit under
    `residual_rms_per_quantity`, or the dimensionless factor (at least 1) on its stated errors under
    `stated_errors_scaled_by_residuals`.
    """

    parameters: tuple[str, ...]
    singular_values: tuple[float, ...]
    rank_deficient: bool
    noise_model: NoiseModel
    noise: Mapping[Quantity, float]
    errors_assessed: bool
    assessed: tuple[str, ...]
    correlations: tuple[tuple[float, ...], ...]
    by_parameter: Mapping[str, ParameterIdentifiability]
    # Which temperatures determine each assessed parameter, lowest range first; empty where no
    # temperatures were given or nothing was assessed.
    by_temperature: tuple[TemperatureRange, ...] = ()

    @property
    def weakly_identified(self) -> tuple[str, ...]:
        return self._with("weakly_identified")

    @property
    def not_determined(self) -> tuple[str, ...]:
        return self._with("not_determined")

    def _with(self, identification: Identification) -> tuple[str, ...]:
        return tuple(
            name
            for name, found in self.by_parameter.items()
            if found.identification == identification
        )


@dataclass(frozen=True)
class FitDiagnostics:
    """Numerical diagnostics, separate from physical adequacy and uncertainty.

    `optimality` is the normalized projected gradient in scaled stage coordinates.
    `bound_limited` names parameters of a converged fit whose stage objective still falls past the
    bound by more than the stationarity tolerance (#325): a conditional stage optimum, not
    necessarily the best fit inside the bounds, and with noisy data noise alone can do that.
    """

    termination: str
    stage_consistent: bool
    objectives: Mapping[str, float]
    optimality: Mapping[str, float]
    evaluations: int
    recoveries: int
    residuals: Mapping[Quantity, ResidualDiagnostics]
    unidentified: tuple[str, ...]
    uncertainty: Literal["not_assessed"] = "not_assessed"
    residual_adequacy: Literal["not_assessed"] = "not_assessed"
    identifiability: Identifiability | None = None
    bound_limited: tuple[str, ...] = ()
    engine: "EngineReport | None" = None
    stated_errors: "StatedErrorChi2 | None" = None


@dataclass(frozen=True)
class StatedErrorChi2:
    """χ² of a verified fit's returned curves under the documented default errors.

    The verified method does not minimise this χ²; it is reported to judge it on the engine's scale.
    σ is taken from the measured value, not the curve, as a curve far from the data would otherwise
    widen its own errors. A ρ or R_H measured as 0 at every point has no error scale and is left
    out. Interpolated points count as min(n, m) of the m measured ones, each weighing m/n.
    """

    errors: Mapping[Quantity, float]
    error_floors: Mapping[Quantity, float]
    chi2: float
    dof: int
    reduced_chi2: float | None
    chi2_by_quantity: Mapping[Quantity, float]
    left_out: tuple[Quantity, ...] = ()
    points_counted: Mapping[Quantity, int] = field(default_factory=dict)


@dataclass(frozen=True)
class QuantityAdequacy:
    """How one quantity's residuals compare with its stated errors at the result.

    A large negative `runs_z` means the residuals follow a trend the model misses.
    """

    chi2: float
    points: int
    runs: int
    expected_runs: float
    runs_z: float | None


@dataclass(frozen=True)
class FitAlternative:
    """Another distinct minimum, within the stated Δχ² of the best, in core units."""

    parameters: Mapping[str, float]
    chi2: float
    status: str
    start: str


ProfileLimit = Literal["chi2", "bound", "domain", "budget"]


@dataclass(frozen=True)
class ProfileRange:
    """The values of one parameter that the data allow, from its χ² profile.

    Each point holds the parameter and refits every other free one, under the best solution's error
    model. A side ends at `chi2`, `bound` (or at 0 for a relabelling of two like bands), `domain` or
    `budget`; the last two say nothing of what lies beyond. Stepping out from the previous point can
    miss a lower minimum elsewhere, so the range is the least the data allow, not the most, and the
    span between the best and an alternative is not scanned."""

    lower: float
    upper: float
    lower_limit: ProfileLimit
    upper_limit: ProfileLimit
    threshold: float
    points: tuple[tuple[float, float], ...]
    lower_chi2: float


@dataclass(frozen=True)
class EngineReport:
    """What `fit-engine-v1` did, so that a run can be repeated exactly and judged.

    `errors` holds ε (relative) or σ in SI units (absolute); σ² = (ε·ŷ)² + a² with ŷ the best
    solution's curve. Errors are treated as independent on every point, not as a systematic error
    between laboratories. When the budget left starts or refinements out, a better minimum may
    exist: `multistart_incomplete` is then true, and no parameter is better than weakly identified.
    `span_between_minima` replaces the standard error of a parameter that differs between minima.
    For "seebeck" and "nested", χ², alternatives and errors are the second step's, conditional on
    the band parameters in `conditional_on`, and the S step's profiles assume equal scattering.
    """

    error_model: Literal["relative", "absolute"]
    errors: Mapping[Quantity, float]
    relative_floor_fraction: float | None
    chi2: float
    dof: int
    reduced_chi2: float | None
    adequacy: Mapping[Quantity, QuantityAdequacy]
    seed: int
    budget_s: float
    elapsed_s: float
    starts_requested: int
    starts_outside_domain: int
    starts_refined: int
    starts_not_reached: int
    refinements_not_reached: int
    best_start: str
    relabelled: bool
    delta_chi2: float
    alternatives: tuple[FitAlternative, ...]
    varies_between_minima: tuple[str, ...]
    span_between_minima: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    error_floors: Mapping[Quantity, float] = field(default_factory=dict)
    sigma_from: Literal["model", "stated"] = "stated"
    multistart_incomplete: bool = False
    refinements_outside_domain: int = 0
    profiles: Mapping[str, ProfileRange] = field(default_factory=dict)
    band_parameters_from: BandParametersFrom = "joint"
    seebeck_step: "EngineReport | None" = None
    conditional_on: tuple[str, ...] = ()
    nested: "NestedGrid | None" = None


@dataclass(frozen=True)
class NestedGrid:
    """How a nested explicit DPB fit (`band_parameters_from` "nested") chose band 2.

    Band 2 is kept when it lowers the χ² of S (+ R_H) below `chi2_far` by more than `chi2_threshold`
    (3 ln N times max(1, χ²/ν)). `window` runs from the grid neighbour below to the one above the
    values within the χ² window, as the window can reach one grid step past them; `window_open` says
    it reached the end of the searched grid there.
    """

    points: int
    refined: int
    band_2_kept: bool
    chi2_far: float
    chi2_chosen: float
    chi2_threshold: float
    searched: Mapping[str, tuple[float, float]]
    window: Mapping[str, tuple[float, float]]
    window_open: Mapping[str, tuple[bool, bool]]
    elapsed_s: float
    # A nested TPB fit's kept bands, by band number (empty for DPB, which says `band_2_kept`).
    bands_kept: tuple[int, ...] = ()
    bands: int = 2
    # A nested TPB fit's two bands placed on the grids, by band number: 2 and 3 unless the band of
    # the majority carrier type is not band 1 (empty for DPB).
    bands_searched: tuple[int, ...] = ()
    # False when TPB's two searched bands moved each other between grid searches, so their places
    # are not settled and reported not determined.
    settled: bool = True


@dataclass(frozen=True)
class FitResult:
    """The outcome of a fit, in core units.

    A failed fit returns its start values, because partial values should not look usable; an invalid
    request raises. `converged` (verified-sequential-v2) requires conditional stage optimality at
    the returned vector, and no status is evidence of physical adequacy or identifiability.
    `message` holds fixed text with no measured values. `parameter_errors` is empty for
    verified-sequential-v2 (#182); for fit-engine-v1 it holds local standard errors, conditional on
    parameters at bounds or held. `estimated` in `parameter_status` means only that no signal said
    otherwise.
    """

    parameters: Mapping[str, float]
    status: FitStatus
    iterations: int | None = None
    message: str | None = None
    parameter_errors: Mapping[str, float] = field(default_factory=dict)
    at_bounds: tuple[str, ...] = ()
    known_issues: tuple[str, ...] = ()
    held: tuple[str, ...] = ()
    algorithm: FitAlgorithm = "verified-sequential-v2"
    diagnostics: FitDiagnostics | None = None
    parameter_status: Mapping[str, ParameterStatus] = field(default_factory=dict)


@dataclass(frozen=True)
class IterationUpdate:
    """Progress of an iterative fit, in core units. A parameter fitted after the loop, such as m1,
    keeps its start value here."""

    iteration: int
    parameters: Mapping[str, float]
    # From fit-engine-v1 only. The last update of a stage is its best so far, not the result: only
    # the "result" update and the fit's result are that.
    chi2: float | None = None
    stage: str | None = None
    elapsed_s: float | None = None
    start: str | None = None


class FitStopped(Exception):
    """Raised by an iteration callback to stop a fit."""


IterationCallback = Callable[[IterationUpdate], None]


@runtime_checkable
class Model(Protocol):
    def describe(self) -> ModelDescription: ...

    def calculate(self, request: CurveRequest) -> CurveResult: ...

    def band_diagram(self, request: BandDiagramRequest) -> BandDiagramResult: ...

    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        """Run a fit. The callback is apart from the request, which stays picklable for a worker."""
        ...

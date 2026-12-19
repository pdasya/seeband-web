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
# `not_determined`: the solver converged, but the identifiability assessment at the result (#180)
# found a parameter the data do not determine ("Parameters not uniquely determined"). Only
# `fit-engine-v1` returns it: TPB (#282), and SPB and explicit DPB when a request asks for it.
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

    `value_range` is in control units. `display_scale` converts these to the value a user sees,
    and `fit_scale` to core units. `calc_scale` records what the desktop's slider passes to a curve;
    use it only to reproduce that path, because results of a fit go to curves unchanged.

    `unit` is the unit of the scaled value. `display_unit` is the one a user sees, with
    `display_factor` from the one to the other, and `display_step` the step of a control in it: an
    energy in K is shown in eV. `fit_bounds` is in core units, before any factor or transform inside
    a fit, and is None for a parameter that a fit does not change.

    `exploration_bounds` is the wide exploration preset (P31, #261), in core units: a numerical
    allowance a user may choose for a first look, not a range for any sample. With
    `exploration_by_branch`, it bounds the magnitude, on the branch of the start value's sign, as a
    fit keeps a signed mass on that branch. For a fixed parameter it is the range a typed value may
    take beyond the control's.

    `held_by_default` asks a client to start a fitted parameter held at its value, which the
    researcher may free, such as SKB's Kane gap: a known input of the material more often than a
    quantity transport determines.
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
        """The unit a user sees."""
        return self.unit if self.display_unit is None else self.display_unit


@dataclass(frozen=True)
class Degeneracy:
    band_1_default: float
    band_2_default: float


@dataclass(frozen=True)
class KnownIssue:
    """A known error of the calculations, and where it applies.

    `scattering` is empty for every type. `condition` limits it to some inputs; `fit_result` marks
    one only a fit sets, from its residuals and data (`fit_warnings`). `columns` names the
    curves of a kind that it changes, and is empty for all of them. `fixed_by` is the issue that
    removes it. `affects_band_diagram` applies it only to the band diagram.
    `explanation` is for developers, and a user sees `message_key` through i18n.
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
    """A kind of curve a mode does not offer, and a code that says why."""

    kind: CurveKind
    reason: str


@dataclass(frozen=True)
class FitStage:
    """One solver run of a fit: the quantity it fits, and the parameters it finds.

    `repeats` marks a stage of the loop of an iterative mode, which runs once in each iteration.
    `parameters` names every parameter the stage can find; the scattering decides which of them
    a fit has.
    """

    quantity: Quantity
    parameters: tuple[str, ...]
    repeats: bool = False


@dataclass(frozen=True)
class FitMode:
    """One way of fitting a model: which data it needs, its parameters, and the curves it offers.

    `scattering` is empty when the mode has no choice of scattering. `iterative` tells a client
    whether an iteration count means anything for this mode.

    `unavailable_curves` says why a kind is missing from `curve_kinds`, and a kind in neither has
    the reason `not_provided`. `relative_curve_kinds` names curves whose size rests on an assumed
    value rather than on data, such as carrier concentrations with no Hall data to set m1.

    `stages` are the solver runs of a fit, in their order, as `fit_module` runs them.

    `band_2_edge` names the parameter whose value in core units is the edge of band 2, in K,
    measured from that of band 1, so that a client can draw it without knowing a model's names.
    A mode with one band has none.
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
        """Return why this mode does not offer a kind of curve, or None if it does."""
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
    """The fixed structure of an explicit multiband model: one type and valley count per band.

    Band i of the model's parameters is entry i here. Types are "vb" or "cb"; valley counts are
    positive integers excluding spin; shapes are "parabolic" or "kane". A fit changes none.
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

    That includes fixed parameters and those of other scattering types, which the calculations
    read and return unchanged. `extrapolated` says that the data behind it were partly made up.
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
    """Describe the model parameters in core units for the band diagram."""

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

    That includes fixed parameters and those of other scattering types. `bounds` overrides
    the bounds of the description for the fitted parameters it names, and naming any other is an
    error. `extrapolated` says that interpolation made up some of the data, so that the result says
    so too.

    `held` names fitted parameters that keep their start values: each solver run fits only the
    others, and a run with none left is skipped. Naming a parameter the mode does not fit, or every
    one it fits, is an error. The algorithm verifies conditional stage optima.

    `error_scales` is the absolute error of one point, in the SI unit of each quantity (V/K, Ω·m,
    m³/C), that a residual is divided by before squaring: for `joint-least-squares-v1` a quantity
    left out takes that fit's default; for `fit-engine-v1` it chooses the absolute error model
    and must name every quantity of the mode.

    `relative_errors`, `budget_s`, `starts` and `seed` are for `fit-engine-v1` only: the relative
    error ε of each quantity (a quantity left out takes its default, see `fit_engine`), the time
    budget shared by all starts in seconds, the number of Latin-hypercube starts and their seed.
    None takes the engine's defaults. `band_parameters_from` "seebeck" fits S + ρ or
    S + ρ + R_H on the engine in two steps, in desktop SeeBand's order: S, and R_H where it is
    fitted (with band 1's mass free), set the band parameters (`two_step_fit.band_parameters`: E_F,
    band offsets, mass ratios, the Kane gap) with every band scattering alike, then all quantities
    set the rest with those held (`two_step_fit.fit_in_two_steps`); "joint" fits every quantity
    at once. "nested" (explicit DPB S + ρ (+ R_H) only, experimental) fits band 2 far away
    first, then sets its offset and mass ratio on a grid of two-step fits and keeps it only where
    S (and R_H) need it (`nested_band_fit`). Other fits (S-only, legacy DPB, other algorithms)
    take "joint" only.
    `measured_points` gives, for interpolated data, how many
    measured points each quantity has in the fit range: the fit then counts that quantity as that
    many points, not as the interpolated ones, which are not independent measurements.
    `nested_step` marks the two-step fits a nested grid runs at its points and cells
    (`nested_band_fit`, `nested_three_band_fit`): the grid chooses the band layout by the χ² of S
    and R_H and says itself whether that choice is bracketed, so their S step fits S alone and
    leaves bound checks of band parameters to the grid. It is never sent by the API.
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
    nested_step: bool = False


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

    The scale is |value|, or for an energy with an arbitrary origin at least the highest measured
    temperature in K; see `seeband_core.identifiability`.

    Both are local Gauss–Newton estimates under the stated noise model, conditional on the
    parameters left out, None where not assessed. They are not confidence intervals (#182).
    """

    identification: Identification
    reasons: tuple[IdentificationReason, ...] = ()
    standard_error: float | None = None
    relative_error: float | None = None


@dataclass(frozen=True)
class TemperatureRange:
    """What the points of one temperature range contribute at a fit result.

    `lower_k` and `upper_k` bound the range, both included at the ends of the data, lower included
    otherwise. `points` counts every quantity's points in it. `information_share` is its share of
    the fit's information, the sum of its points' leverages over the number of parameters assessed.
    `error_growth` is, for each assessed parameter, its standard error with the range's points left
    out over its standard error with them, under the same noise levels; None where leaving them out
    leaves the parameters undetermined. Like the standard errors, these are local and conditional.
    """

    lower_k: float
    upper_k: float
    points: int
    information_share: float
    error_growth: Mapping[str, float | None]


@dataclass(frozen=True)
class Identifiability:
    """Local identifiability at a fit result; see `seeband_core.identifiability`.

    `parameters` names the columns of the Jacobian, in order, after leaving out parameters at a
    bound. `singular_values` are those of the full column-scaled, standardised Jacobian, largest
    first. `correlations` is over the parameters left after the rank test, in `assessed` order, and
    is empty when there are fewer than two. `noise` is the standard deviation of each quantity, in
    its core unit, under `residual_rms_per_quantity`; under `stated_errors_scaled_by_residuals` it
    is the dimensionless factor (at least 1) on that quantity's stated errors.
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

    `optimality` is the normalized projected gradient at the returned parameters,
    in scaled stage coordinates. Conditional objective-reduction audits also have
    to pass before `stage_consistent` can be true.

    `identifiability` is the local assessment of `seeband_core.identifiability` over every fitted
    quantity together, for a converged fit only; None otherwise.

    `bound_limited` names the parameters at a bound of a converged fit whose bound is active (#325):
    the objective of the stage that fits each still falls past the bound, with the other parameters
    held, by more than the stationarity tolerance. The fit stopped where the bound holds it, a
    conditional stage optimum, not necessarily the best fit inside the bounds. Other stages can
    get worse past the bound, and with noisy data noise alone can make a bound active.

    `stated_errors` is χ² under the documented default errors for a verified fit that ended at
    curves it could calculate (see `StatedErrorChi2`); None for the engine, which reports its own.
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

    The verified method minimises its own stage objectives, not this χ²; it is reported so that its
    results can be judged on the same scale as `fit-engine-v1`'s. `errors` holds ε of each quantity
    and `error_floors` the absolute floor a in SI units, with σ² = (ε·y)² + a² (`fit_engine.
    error_model`). σ is taken from the measured value y, not from the curve as the engine does
    after its fit: a curve far from the data would otherwise widen its own errors, capping each
    point near (1/ε)². The errors are treated as independent on every point. A ρ or R_H measured
    as 0 at every point has no error scale and is left out of every other field; `left_out` names
    it. `points_counted` holds each quantity's points as counted: with interpolated data and
    `FitRequest.measured_points`, min(n, m) of n interpolated points from m measured ones, each
    residual weighing m/n in χ² as in the engine. `dof` is the number of points counted less the
    number of fitted parameters, including any at a bound; `reduced_chi2` is None without degrees
    of freedom.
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

    `chi2` is Σ((model − data)/σ)² over its `points`. `runs` counts runs of one residual sign in
    temperature order, `expected_runs` the mean for independent signs, and `runs_z` the normal
    score of the difference; a large negative score means the residuals follow a trend the model
    misses. None where the test is not defined.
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
    """The values of one parameter that the data allow, from its χ² profile: the parameter held at
    each value of `points` and every other free parameter refitted there, χ² under the error model
    of the best solution. `lower` and `upper` are the furthest values on each side of the best
    whose χ² stays within `threshold` (the report's `delta_chi2`) of the best. Each side's limit
    says why it ends: `chi2` where χ² rises past the threshold; `bound` at the parameter's bound,
    or at 0 for two bands of one type with equal valleys, whose other side is the same fit
    relabelled, with χ² still within it, so the data allow more than the bound lets the fit reach;
    `domain` where the model has no result further out and `budget` where the time for the profile
    ran out, so the scan stopped there and says nothing of what lies beyond.
    `points` holds each value held and its χ², in core units, in increasing value. Each side
    steps out from the furthest of the best and the alternatives within the threshold, refitting
    from the previous point, so it can miss a lower minimum elsewhere: its range is the least the
    data allow, not the most. Between the best and such an alternative it is not scanned, so the
    range can include values there that are not within the threshold, as a span between minima
    does. `lower_chi2` is the lowest χ²
    the profile met, which is below the best's only where the search missed that point."""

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

    `errors` holds ε (relative) or σ in SI units (absolute) for each quantity. A relative model
    takes σ² = (ε·ŷ)² + a² with `error_floors` a in SI units and ŷ the best solution's curve
    (`sigma_from` "model"); the errors are treated as independent on every point, not as a
    systematic error between laboratories. `chi2`, `dof` and
    `reduced_chi2` (χ²/dof, None without degrees of freedom) are under that error model.
    `relabelled` says the best solution was mapped to the model's canonical labelling.
    `alternatives` lists other minima within `delta_chi2` of the best, and `varies_between_minima`
    the free parameters that differ between the best and an alternative by more than twice their
    standard error, or by more than 10 % where none is known.
    `starts_requested` = `starts_outside_domain` + `starts_refined` + `starts_not_reached`;
    `refinements_not_reached` counts the fine refinements of first-pass minima that the budget cut
    short or left out, so a better minimum may exist when it or `starts_not_reached` is above 0;
    `multistart_incomplete` is then true, and no parameter is better than weakly identified.
    `refinements_outside_domain` counts first-pass minima the model has no result for on every
    point. An alternative with status `not_refined` is a coarse minimum evaluated on every point but
    not refined there; refining could only lower its χ². `span_between_minima` gives, for each
    parameter in `varies_between_minima`, the range over the best and the alternatives, in place of
    its standard error, which `parameter_errors` then leaves out. `profiles` gives, for each band
    offset that is not fully identified, the range of values the data allow (`ProfileRange`).
    `band_parameters_from` "nested" says a nested DPB fit chose band 2 on a grid (`nested`); the
    rest of the report is the chosen two-step fit's, as for "seebeck", with the grid's parameters
    in `conditional_on`.
    `band_parameters_from` "seebeck" says the band parameters came from S, in a two-step fit: an
    S step (band parameters free, every band scattering alike) and then a step on all of the
    mode's quantities (the others free, the band parameters held). `seebeck_step` is the S step's
    report and `profiles` its band-offset profiles, conditional on equal scattering; χ²,
    alternatives and errors here are the second step's, conditional on the band parameters named
    in `conditional_on`.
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

    `points` grid layouts of band 2's offset and mass ratio were fitted in two steps, over
    `searched` (offset in K, ratio) per parameter, and `refined` of the best grid valleys were
    refined between their grid neighbours. `chi2_far` is the χ² of S (+ R_H) of the fit with band 2
    far away, and `chi2_chosen` that of the choice; band 2 is kept (`band_2_kept`) when it lowers
    that χ² by more than `chi2_threshold` (3 ln N times max(1, χ²/ν) of the choice). `window`
    gives, for each grid parameter of a kept band 2, the range from the grid neighbour below to the
    one above the values (grid and choice) whose χ² is within the window of the choice, since the
    window can reach up to one grid step past them; empty when band 2 is not kept. `window_open`
    says, per end, that the window reached the end of the searched grid, so the range is open
    there. `elapsed_s` is the whole fit's time.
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
    # The model's number of bands: 2 for DPB, 3 for TPB.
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

    A fit that fails returns `failed` with a `message`, and its start values, because partial values
    should not look usable. A request that is invalid raises instead. `stopped` holds the values of
    the last iteration, with m1 still at its start, and `iteration_limit` holds what the fit ended
    with, which is not a converged result.

    For verified-sequential-v2, `converged` requires conditional stage optimality at the same
    returned vector. `stalled` retains a usable endpoint without that certificate. Neither status is
    evidence of physical adequacy or identifiability; consult typed diagnostics.

    `iterations` counts completed iterations, and is None for a single-pass mode. A fitted value can
    lie outside the range of its control. `message` holds fixed text with no measured values.

    `parameter_errors` is empty for verified-sequential-v2 (#182). For fit-engine-v1 it holds local
    standard errors under the stated error model, conditional on the parameters at bounds or held,
    for the parameters assessed at a converged best solution.

    `at_bounds` names fitted parameters that ended at a bound, so the bound may be what set them. A
    parameter a fit never reached, such as m1 in a stopped fit, is not named.

    `held` names the parameters the request held at their start values, which are in `parameters`
    exactly as sent, and in neither `parameter_errors` nor `at_bounds`.

    `parameter_status` says, for each parameter in `parameters`, how the fit found it, from the
    signals the fit has. See `seeband_core.parameter_status`. `estimated` means only that no signal
    said otherwise, not that the data determine the value or that it is right. The uncertainty of
    the values is not assessed yet (#182).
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
    """Progress of an iterative fit, in core units, with the parameters a result would have.

    Raise `FitStopped` from a callback to stop a verified fit; on fit-engine-v1 it ends the fit and
    reaches the caller like any other error. A parameter fitted after the loop, such as m1, keeps
    its start value here.
    """

    iteration: int
    parameters: Mapping[str, float]
    # From fit-engine-v1 only: the χ² under the stage's error model, the stage ("quick" on a
    # subset of the points, "all" on every point, "final" on every point with the errors taken
    # from the best curves, "result" the fit's result where it differs from the last update), the
    # time since the fit began, and the start the iteration refines. The last update of a stage
    # is its best so far, not the result: only the "result" update and the fit's result are that.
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
        """Run a fit. The callback is apart from the request, which stays picklable for a worker.

        The callback runs once per iteration of an iterative mode (on fit-engine-v1, once per
        iteration that lowers its stage's χ², and for others at most about 20 times a second), and
        never for a single-pass mode. An error it raises
        other than `FitStopped` reaches the caller; on fit-engine-v1 that one does too.
        """
        ...

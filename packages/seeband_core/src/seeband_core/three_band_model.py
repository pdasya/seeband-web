"""Triple parabolic band (TPB): three parabolic bands behind the model interface (P36, #282).

The forward model is `band_composition`; this module gives it a description, curves, a band
diagram and a fit. The band structure (VB or CB and the valley count of each band) comes with each
request as `BandStructure`, and a fit never changes it. Band 1 is the reference: its edge is 0 K and
its mass ratio and weight are 1.

The fit is `fit-engine-v1` (`seeband_core.fit_engine`): one joint bounded least-squares problem
over every quantity the mode fits, under a stated error model (relative by default: 5 % S, 5 % ρ,
10 % R_H, of each value with a floor), from the researcher's start and a fixed-seed multistart,
within a shared time budget. There is no initial guess. S-only weighs the bands by the same
conductivity fractions as the modes with ρ, with bᵢ and rᵢ held, so one set of parameters gives
one S(T) in every mode.

Bands of the same type and valley count are exact twins under relabelling; each solution is
mapped to the canonical order (the band nearest the gap first within a class) before solutions
are compared, so a twin is one solution. Other minima within the stated Δχ² are reported as
alternatives, and parameters that differ between them are not determined.

At a converged result, the local identifiability assessment (#180) uses the same whitened
residuals, with errors at least the stated ones, scaled up by χ²/n of each quantity. A converged
fit in which a parameter is not determined (rank-deficient, a relative error above 100 %, a
different value at another minimum, or E_F in the gap of mixed bands) reports `not_determined`.
Ionized impurities use the same weight (Nᵢ/N₁)bᵢ/Mᵢ as DPB (#247): bᵢ is an empirical relative
channel factor, and equal impurities in isotropic valleys correspond to bᵢ = Mᵢ². With ρ its
default fit bounds are 10⁻⁴–10⁴ (log), which hold Mᵢ² over the whole mass-ratio range; S-only
holds it at the researcher's value, default 1. An independent three-channel Boltzmann check
(TDD §11) is in `tests/test_three_band_ionized.py`.
"""

from collections import OrderedDict
from collections.abc import Mapping
from itertools import permutations
from math import isfinite, sqrt

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_composition import (
    BandComposition,
    ChemicalPotentials,
    ParabolicBand,
    chemical_potentials,
    composition_curves,
    fermi_energy_in_gap,
    near_coincident_edges,
    potential_key,
)
from seeband_core.band_models import LORENZ_CURVE, lorenz_limit_curves
from seeband_core.fit_engine import (
    ALTERNATIVE_DELTA_CHI2,
    DEFAULT_BUDGET_S,
    DEFAULT_SEED,
    DEFAULT_STARTS,
    RELATIVE_FLOOR_FRACTION,
    EngineOptions,
    FitProblem,
    OutsideDomain,
    Solution,
    error_model,
    runs_test,
)
from seeband_core.fit_engine import run as run_engine
from seeband_core.identifiability import assess
from seeband_core.model_interface import (
    QUANTITY_UNITS,
    BandDiagramRequest,
    BandDiagramResult,
    BandStructure,
    Bounds,
    CurveKind,
    CurveRequest,
    CurveResult,
    EngineReport,
    FitAlgorithm,
    FitAlternative,
    FitDiagnostics,
    FitMode,
    FitRequest,
    FitResult,
    FitStatus,
    Identifiability,
    IterationCallback,
    KnownIssue,
    ModelDescription,
    ParameterSpec,
    Quantity,
    QuantityAdequacy,
    ResidualDiagnostics,
    UnavailableCurve,
    ValueRange,
)
from seeband_core.model_scales import BOLTZMANN_EV_PER_K, ENERGY_DISPLAY_UNIT
from seeband_core.parameter_status import parameter_statuses

MODEL_ID = "tpb"
ALGORITHM: FitAlgorithm = "fit-engine-v1"
BANDS = 3
SCATTERING = ("acPh", "dis", "acPhDis", "ionized")
_MODE_KEYS = {"tpb_s": "s", "tpb_s_rho": "s_rho", "tpb_s_rho_rh": "s_rho_hall"}
_QUANTITY_KEYS: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
# A relabelled solution must give the same curves to this relative tolerance.
_TWIN_RTOL = 1e-9
_MAX_STARTS = 64
# Without a standard error, a parameter differs between minima above this fraction of its scale.
_POTENTIALS_KEPT = 8
_VARIES_RELATIVE = 0.10
_VARIES_UNIT = 0.10
_EXACT_CHI2_PER_POINT = 1e-12
_ENERGIES = ("fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k")
_AMPLITUDE = {"acPh": "A", "acPhDis": "A", "dis": "F", "ionized": "A"}


NEAR_COINCIDENT_EDGES = "three_band_near_coincident_edges"
FERMI_ENERGY_IN_GAP = "three_band_fermi_energy_in_gap"
_ALL_KINDS: tuple[CurveKind, ...] = (
    "measured",
    "seebeck",
    "seebeck_by_band",
    "chemical_potential",
    "electrical_conductivity",
    "electrical_conductivity_by_band",
    "thermal_conductivity",
    "carrier_concentration_by_band",
    "lorenz_number",
)
_S_ONLY_KINDS: tuple[CurveKind, ...] = (
    "measured",
    "seebeck_by_band",
    "chemical_potential",
    "carrier_concentration_by_band",
)


def _energy(name: str, meaning: str, value_range: ValueRange) -> ParameterSpec:
    return ParameterSpec(
        name=name,
        meaning=meaning,
        unit="K",
        role="fitted",
        scattering=(),
        value_range=value_range,
        display_scale=1,
        fit_scale=1,
        calc_scale=1,
        fit_bounds=Bounds(value_range.minimum, value_range.maximum),
        bounds_editable=True,
        display_unit=ENERGY_DISPLAY_UNIT,
        display_factor=BOLTZMANN_EV_PER_K,
    )


def _plain(
    name: str,
    meaning: str,
    unit: str,
    value_range: ValueRange,
    bounds: Bounds | None,
    scattering: tuple[str, ...] = (),
) -> ParameterSpec:
    return ParameterSpec(
        name=name,
        meaning=meaning,
        unit=unit,
        role="fitted" if bounds is not None else "fixed",
        scattering=scattering,
        value_range=value_range,
        display_scale=1,
        fit_scale=1,
        calc_scale=1,
        fit_bounds=bounds,
        bounds_editable=bounds is not None,
    )


def _parameters(mode_id: str) -> tuple[ParameterSpec, ...]:
    with_rho = mode_id != "tpb_s"
    hall = mode_id == "tpb_s_rho_rh"
    specs = [
        _energy(
            "fermi_energy",
            "Zero-temperature Fermi energy relative to band 1",
            ValueRange(-3000, 3000, 1, 100),
        ),
        _energy("b2.edge_offset_k", "Band offset E₂ − E₁", ValueRange(-35000, 35000, 10, 500)),
        _energy("b3.edge_offset_k", "Band offset E₃ − E₁", ValueRange(-35000, 35000, 10, -500)),
        _plain(
            "b1.mass_me",
            "Single-valley mass m₁ of band 1",
            "m_e",
            ValueRange(0.1, 10, 0.01, 1),
            Bounds(0.1, 10) if hall else None,
        ),
    ]
    for band in (2, 3):
        specs.append(
            _plain(
                f"b{band}.mass_ratio",
                f"Single-valley mass ratio m{band}/m₁",
                "dimensionless",
                ValueRange(0.01, 100, 0.01, 1),
                Bounds(0.01, 100),
            )
        )
    for band in (2, 3):
        # Empirical relative channel factor bᵢ (TDD §4), of the acoustic prefactor in acPh + dis.
        # S-only holds it at the researcher's value, as the same forward model weighs S by it in
        # every mode. 0.1–10 is a numerical search preset in log space, not a sample's range.
        specs.append(
            _plain(
                f"b{band}.weight",
                f"Relative channel factor b{band} of band {band}",
                "dimensionless",
                ValueRange(0, 10000, 0.01, 1),
                Bounds(0.1, 10) if with_rho else None,
            )
        )
    if with_rho:
        specs += [
            _plain(
                "A",
                "Conductivity normalization",
                "S/m",
                ValueRange(1000, 1000000, 1000, 40000),
                Bounds(1e-6, 1e10),
                ("acPh", "acPhDis", "ionized"),
            ),
            _plain(
                "F",
                "Alloy-disorder conductivity normalization",
                "S/(m K)",
                ValueRange(1, 100000, 1, 100),
                Bounds(1e-9, 1e8),
                ("dis",),
            ),
        ]
    # rᵢ = τ_ac/τ_dis of band i at 300 K, so its crossover is at T×ᵢ = 300 K·rᵢ; 0 is pure acoustic
    # scattering. 0–10 (T× up to 3000 K) is a numerical search preset; S-only holds rᵢ.
    specs += [
        _plain(
            f"b{band}.crossover_ratio",
            f"τ_ac/τ_dis of band {band} at 300 K",
            "dimensionless",
            ValueRange(0, 100, 0.01, 1),
            Bounds(0, 10) if with_rho else None,
            ("acPhDis",),
        )
        for band in (1, 2, 3)
    ]
    return tuple(specs)


# With ρ, ionized impurities widen bᵢ's fit bounds so that they hold the equal-impurity benchmark
# bᵢ = Mᵢ² over the whole mass-ratio range 0.01–100 (TDD §11, #247). Log space, start 1.
IONIZED_WEIGHT_BOUNDS = Bounds(1e-4, 1e4)


def _ionized_overrides(mode_id: str) -> tuple[tuple[str, tuple[ParameterSpec, ...]], ...]:
    if mode_id == "tpb_s":
        return ()
    return (
        (
            "ionized",
            tuple(
                _plain(
                    f"b{band}.weight",
                    f"Relative channel factor b{band} of band {band}",
                    "dimensionless",
                    ValueRange(0, 10000, 0.0001, 1),
                    IONIZED_WEIGHT_BOUNDS,
                )
                for band in (2, 3)
            ),
        ),
    )


def _near_coincident_issue(mode_ids: tuple[str, ...]) -> KnownIssue:
    return KnownIssue(
        id=NEAR_COINCIDENT_EDGES,
        severity="caution",
        fixed_by="#282",
        fit_modes=mode_ids,
        curve_kinds=_ALL_KINDS,
        affects_fit=True,
        explanation="All three bands are of one type with edges closer than the highest "
        "temperature: masses, weights and the amplitude trade off almost freely (TDD §6.1).",
    )


def _in_gap_issue(mode_ids: tuple[str, ...]) -> KnownIssue:
    return KnownIssue(
        id=FERMI_ENERGY_IN_GAP,
        severity="caution",
        fixed_by="#282",
        fit_modes=mode_ids,
        curve_kinds=_ALL_KINDS,
        affects_fit=True,
        explanation="The bands are of both types and the 0 K Fermi energy fills none of them, "
        "edges included. The excess is then zero at every such Fermi energy, so with the other "
        "parameters fixed, transport cannot tell them apart.",
    )


def describe_three_bands() -> ModelDescription:
    modes = []
    quantities: dict[str, tuple[Quantity, ...]] = {
        "tpb_s": ("seebeck",),
        "tpb_s_rho": ("seebeck", "resistivity"),
        "tpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
    }
    issues = (_near_coincident_issue(tuple(quantities)), _in_gap_issue(tuple(quantities)))
    for mode_id, observed in quantities.items():
        only_s = mode_id == "tpb_s"
        kinds = _S_ONLY_KINDS if only_s else _ALL_KINDS
        unavailable = (
            (
                UnavailableCurve("seebeck", "same_as_measured"),
                UnavailableCurve("electrical_conductivity", "needs_resistivity"),
                UnavailableCurve("thermal_conductivity", "needs_resistivity"),
                UnavailableCurve("lorenz_number", "needs_resistivity"),
                UnavailableCurve("electrical_conductivity_by_band", "needs_resistivity"),
            )
            if only_s
            else ()
        )
        modes.append(
            FitMode(
                id=mode_id,
                quantities=observed,
                parameters=_parameters(mode_id),
                parameter_overrides=_ionized_overrides(mode_id),
                scattering=SCATTERING,
                default_scattering="acPh",
                curve_kinds=kinds,
                known_issues=issues,
                unavailable_curves=unavailable,
                # No Hall data, no absolute mass: carrier concentrations follow the assumed m₁.
                relative_curve_kinds=()
                if "hall" in observed
                else ("carrier_concentration_by_band",),
                band_2_edge="b2.edge_offset_k",
            )
        )
    return ModelDescription(
        id=MODEL_ID,
        name="Triple parabolic band",
        fit_modes=tuple(modes),
        default_min_temperature_k=50,
        default_max_temperature_k=800,
        default_curve_points=50,
    )


def composition_from(
    structure: BandStructure | None, parameters: Mapping[str, float]
) -> BandComposition:
    """The forward model's composition for a request's structure and core-unit parameters."""
    if structure is None or len(structure.types) != BANDS:
        raise ValueError("Three parabolic bands need a band structure with three bands")

    def value(name: str, default: float | None = None) -> float:
        if name in parameters:
            return float(parameters[name])
        if default is None:
            raise ValueError(f"Missing parameter {name}")
        return default

    bands = []
    for i in range(BANDS):
        prefix = f"b{i + 1}."
        bands.append(
            ParabolicBand(
                f"b{i + 1}",
                structure.types[i],  # type: ignore[arg-type]
                structure.valleys[i],
                0.0 if i == 0 else value(prefix + "edge_offset_k"),
                1.0 if i == 0 else value(prefix + "mass_ratio"),
                1.0 if i == 0 else value(prefix + "weight", 1.0),
                value(prefix + "crossover_ratio", 0.0),
            )
        )
    return BandComposition(tuple(bands), value("fermi_energy"), value("b1.mass_me"))


def _issues(
    composition: BandComposition, temperature_k: np.ndarray, extrapolated: bool = False
) -> tuple[str, ...]:
    """The near-coincident caution at the highest temperature's energy scale, the in-gap Fermi
    energy, and extrapolation."""
    issues = []
    if near_coincident_edges(composition, float(np.max(temperature_k))):
        issues.append(NEAR_COINCIDENT_EDGES)
    if fermi_energy_in_gap(composition):
        issues.append(FERMI_ENERGY_IN_GAP)
    if extrapolated:
        issues.append("interpolation_extrapolates")
    return tuple(issues)


def _unit(bound: Bounds, value: float) -> float:
    """`value` on [0, 1] over `bound`, logarithmic for a positive interval over a decade, as the
    engine's coordinates."""
    lo, hi = bound.lower, bound.upper
    if lo > 0 and hi / lo > 10:
        return float((np.log(value) - np.log(lo)) / (np.log(hi) - np.log(lo)))
    return float((value - lo) / (hi - lo))


def _amplitude(scattering: str, parameters: Mapping[str, float]) -> float:
    return float(parameters.get(_AMPLITUDE[scattering], 1.0))


class ThreeBandModel:
    def __init__(self) -> None:
        self._description = describe_three_bands()

    def describe(self) -> ModelDescription:
        return self._description

    def _mode(self, mode_id: str, scattering: str | None) -> tuple[FitMode, str]:
        fit_mode = self._description.fit_mode(mode_id)
        if scattering is None:
            scattering = fit_mode.default_scattering
        if scattering not in fit_mode.scattering:
            raise ValueError(f"Fit mode {mode_id} has no scattering type {scattering}")
        assert scattering is not None
        return fit_mode, scattering

    def calculate(self, request: CurveRequest) -> CurveResult:
        fit_mode, scattering = self._mode(request.fit_mode, request.scattering)
        if request.kind not in fit_mode.curve_kinds:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve {request.kind}")
        composition = composition_from(request.band_structure, request.parameters)
        t = np.linspace(request.min_temperature_k, request.max_temperature_k, request.points)
        curves = composition_curves(
            composition,
            t,
            scattering,
            _MODE_KEYS[fit_mode.id],
            _amplitude(scattering, request.parameters),
            structural_s_only=False,
        )
        return CurveResult(
            t,
            _select(request.kind, fit_mode, curves, composition, t, scattering),
            _issues(composition, t, request.extrapolated),
        )

    def measured_values(
        self,
        fit_mode_id: str,
        parameters: Mapping[str, float],
        temperatures_k: np.ndarray,
        scattering: str | None,
        band_structure: BandStructure | None,
        quantities: tuple[Quantity, ...],
    ) -> dict[Quantity, np.ndarray]:
        """The measured quantities at the given temperatures, from one forward calculation."""
        fit_mode, scattering = self._mode(fit_mode_id, scattering)
        unknown = [q for q in quantities if q not in fit_mode.quantities]
        if unknown:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve for {unknown}")
        composition = composition_from(band_structure, parameters)
        grid = np.unique(np.asarray(temperatures_k, dtype=float))
        curves = composition_curves(
            composition,
            grid,
            scattering,
            _MODE_KEYS[fit_mode.id],
            _amplitude(scattering, parameters),
            structural_s_only=False,
        )
        index = np.searchsorted(grid, temperatures_k)
        return {q: curves[_QUANTITY_KEYS[q]][index] for q in quantities}

    def band_diagram(self, request: BandDiagramRequest) -> BandDiagramResult:
        fit_mode = self._description.fit_mode(request.fit_mode)
        composition = composition_from(request.band_structure, request.parameters)
        edges, signs, masses = composition.edges_k, composition.signs, composition.masses_me
        ef = composition.fermi_energy_k
        energy_scale_k = max(300.0, float(np.max(np.abs(edges))), abs(ef))
        extent = sqrt(2 * float(max(masses)) * mm.me * mm.kB * energy_scale_k) / mm.hbar / 1e10
        k = extent * np.linspace(-1.0, 1.0, 101)
        with np.errstate(over="ignore", invalid="ignore"):
            curves = {
                f"band_{i + 1}_energy_k": edges[i]
                + signs[i] * mm.hbar**2 * (k * 1e10) ** 2 / (2 * masses[i] * mm.me * mm.kB)
                for i in range(BANDS)
            }
        if not np.isfinite(k).all() or any(not np.isfinite(v).all() for v in curves.values()):
            raise ValueError("Band diagram geometry is outside the finite numerical range")
        curves["fermi_energy_k"] = np.full_like(k, ef)
        return BandDiagramResult(
            k * 10.0, curves, reference_mass_assumed="hall" not in fit_mode.quantities
        )

    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        """One joint bounded least-squares fit; `on_iteration` never runs, as it is single-pass."""
        del on_iteration
        fit_mode, scattering = self._mode(request.fit_mode, request.scattering)
        active = {spec.name: spec for spec in fit_mode.parameters_for(scattering)}
        start = dict(request.start)
        missing = [name for name in active if name not in start]
        if missing:
            raise ValueError(f"Start values are missing for {missing}")
        unknown = [name for name in start if name not in {s.name for s in fit_mode.parameters}]
        if unknown:
            raise ValueError(f"Fit mode {fit_mode.id} has no parameters {unknown}")
        fitted = [name for name, spec in active.items() if spec.role == "fitted"]
        not_fitted = sorted(set(request.held) - set(fitted))
        if not_fitted:
            raise ValueError(f"Fit mode {fit_mode.id} does not fit parameters {not_fitted}")
        free = [name for name in fitted if name not in request.held]
        if not free:
            raise ValueError("Every fitted parameter is held")
        lacking = sorted(name for name in free if name not in request.bounds)
        if lacking:
            raise ValueError(f"Choose fit bounds for {lacking}")
        for name in request.bounds:
            if name not in fitted:
                raise ValueError(f"Fit mode {fit_mode.id} does not fit a parameter {name}")
        bounds = {name: request.bounds[name] for name in free}
        for name, limits in bounds.items():
            if not (isfinite(limits.lower) and isfinite(limits.upper)):
                raise ValueError(f"The bounds of {name} must be finite")
            if not limits.lower < limits.upper:
                raise ValueError(f"The lower bound of {name} must be below its upper bound")
            if not limits.lower <= start[name] <= limits.upper:
                raise ValueError(f"The start value of {name} must lie within its bounds")
        for quantity in fit_mode.quantities:
            if quantity not in request.measurements:
                raise ValueError(f"Fit mode {fit_mode.id} needs {quantity} measurements")
        # The error model checks its own values; this raises before any solve.
        error_model(fit_mode.quantities, request.relative_errors, request.error_scales)
        if request.budget_s is not None and not (
            isfinite(request.budget_s) and request.budget_s > 0
        ):
            raise ValueError("The time budget must be finite and positive")
        if request.starts is not None and not 0 <= request.starts <= _MAX_STARTS:
            raise ValueError(f"The number of starts must be between 0 and {_MAX_STARTS}")
        for quantity, count in (request.measured_points or {}).items():
            if (
                quantity not in fit_mode.quantities
                or not isinstance(count, int)
                or isinstance(count, bool)
                or count < 1
            ):
                raise ValueError(f"Measured points of {quantity} must be a positive count")
        data = {
            q: (
                np.asarray(request.measurements[q].temperature_k, dtype=float),
                np.asarray(request.measurements[q].values, dtype=float),
            )
            for q in fit_mode.quantities
        }
        composition_from(request.band_structure, start)  # Check the structure before solving.
        return _EngineFit(request, fit_mode, scattering, start, free, bounds, data).run()


def _select(
    kind: CurveKind,
    fit_mode: FitMode,
    curves: Mapping[str, np.ndarray],
    composition: BandComposition,
    t: np.ndarray,
    scattering: str,
) -> dict[str, np.ndarray]:
    ids = [band.id for band in composition.bands]
    if kind == "measured":
        return {_QUANTITY_KEYS[q]: curves[_QUANTITY_KEYS[q]] for q in fit_mode.quantities}
    if kind == "seebeck":
        return {"seebeck_v_per_k": curves["seebeck_v_per_k"]}
    if kind == "seebeck_by_band":
        weight = (
            "seebeck_weight" if f"{ids[0]}.seebeck_weight" in curves else "conductivity_fraction"
        )
        return {
            f"seebeck_band_{i + 1}_v_per_k": curves[f"{band}.{weight}"]
            * curves[f"{band}.seebeck_v_per_k"]
            for i, band in enumerate(ids)
        }
    if kind == "chemical_potential":
        return {"chemical_potential_k": curves["chemical_potential_k"]}
    if kind == "carrier_concentration_by_band":
        return {
            f"carrier_concentration_band_{i + 1}_per_cm3": composition.signs[i]
            * curves[f"{band}.carrier_concentration_per_m3"]
            * 1e-6
            for i, band in enumerate(ids)
        }
    if kind == "electrical_conductivity":
        return {"electrical_conductivity_s_per_m": curves["electrical_conductivity_s_per_m"]}
    if kind == "electrical_conductivity_by_band":
        return {
            f"electrical_conductivity_band_{i + 1}_s_per_m": curves[
                f"{band}.electrical_conductivity_s_per_m"
            ]
            for i, band in enumerate(ids)
        }
    if kind == "thermal_conductivity":
        # κ_e = LσT; L leaves out the bipolar part, as for two bands.
        return {
            "thermal_conductivity_w_per_m_k": curves["electrical_conductivity_s_per_m"]
            * curves["lorenz_number_w_ohm_per_k2"]
            * t
        }
    if kind == "lorenz_number":
        return (
            {LORENZ_CURVE: curves["lorenz_number_w_ohm_per_k2"]}
            | {
                f"lorenz_number_band_{i + 1}_w_ohm_per_k2": curves[
                    f"{band}.lorenz_number_w_ohm_per_k2"
                ]
                for i, band in enumerate(ids)
            }
            | lorenz_limit_curves(t, scattering)
        )
    raise ValueError(f"Unknown curve kind {kind}")


class _EngineFit:
    """The three-band model as a `fit_engine.FitProblem`, and the engine's outcome as a result."""

    def __init__(
        self,
        request: FitRequest,
        fit_mode: FitMode,
        scattering: str,
        start: dict[str, float],
        free: list[str],
        bounds: Mapping[str, Bounds],
        data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    ) -> None:
        self.request, self.mode, self.scattering = request, fit_mode, scattering
        self.start, self.free, self.bounds, self.data = start, free, bounds, data
        self.structure = request.band_structure
        self.grid = np.unique(np.concatenate([t for t, _ in data.values()]))
        self.index = {q: np.searchsorted(self.grid, t) for q, (t, _) in data.items()}
        self.errors = error_model(
            fit_mode.quantities, request.relative_errors, request.error_scales
        )
        self.options = EngineOptions(
            self.errors,
            DEFAULT_BUDGET_S if request.budget_s is None else float(request.budget_s),
            DEFAULT_STARTS if request.starts is None else int(request.starts),
            DEFAULT_SEED if request.seed is None else int(request.seed),
        )
        self.energy_floor = float(max(np.max(t) for t, _ in data.values()))
        # Recent μ(T) solves by `potential_key` and grid: a finite-difference step in a weight, a
        # crossover or A leaves μ(T) unchanged, so it reuses the solve, to the bit.
        self._potentials: OrderedDict[tuple[object, ...], ChemicalPotentials] = OrderedDict()

    def predict(
        self,
        values: Mapping[str, float],
        subset: Mapping[Quantity, np.ndarray] | None = None,
    ) -> dict[Quantity, np.ndarray]:
        if subset is None:
            grid, index = self.grid, self.index
        else:
            chosen = {q: self.data[q][0][subset[q]] for q in self.data}
            grid = np.unique(np.concatenate(list(chosen.values())))
            index = {q: np.searchsorted(grid, t) for q, t in chosen.items()}
        try:
            # The checks of the start and bounds have passed, so a ValueError here is the model's
            # domain at these values, such as a density overflow.
            composition = composition_from(self.structure, values)
            key = (potential_key(composition), grid.tobytes())
            potentials = self._potentials.get(key)
            if potentials is None:
                potentials = chemical_potentials(composition, grid)
                self._potentials[key] = potentials
                if len(self._potentials) > _POTENTIALS_KEPT:
                    self._potentials.popitem(last=False)
            else:
                self._potentials.move_to_end(key)
            curves = composition_curves(
                composition,
                grid,
                self.scattering,
                _MODE_KEYS[self.mode.id],
                _amplitude(self.scattering, values),
                structural_s_only=False,
                potentials=potentials,
            )
        except (mm.ChemicalPotentialError, ValueError) as error:
            raise OutsideDomain from error
        out: dict[Quantity, np.ndarray] = {}
        for q in self.data:
            prediction = np.asarray(curves[_QUANTITY_KEYS[q]], dtype=float)[index[q]]
            if not np.isfinite(prediction).all():
                raise OutsideDomain
            out[q] = prediction
        return out

    def canonical(self, values: Mapping[str, float]) -> Mapping[str, float]:
        """The same curves with the bands of each (type, valleys) class ordered by edge.

        Within a class, the band whose edge lies nearest the gap comes first: the highest valence
        edge, the lowest conduction edge. Reordering is an exact reparametrisation (`_relabel`). It
        is used only where the curves agree to `_TWIN_RTOL` with every parameter the fit holds
        unchanged.
        """
        assert self.structure is not None
        types, valleys = self.structure.types, self.structure.valleys
        edges = [0.0, float(values["b2.edge_offset_k"]), float(values["b3.edge_offset_k"])]
        order = list(range(BANDS))
        for kind in set(zip(types, valleys, strict=True)):
            positions = [i for i in range(BANDS) if (types[i], valleys[i]) == kind]
            sign = -1.0 if kind[0] == "vb" else 1.0
            ranked = sorted(positions, key=lambda i: sign * edges[i])
            for position, band in zip(positions, ranked, strict=True):
                order[position] = band
        if order == list(range(BANDS)):
            return values
        mapped = self._relabel(values, order)
        return values if mapped is None else mapped

    def valley_twins(self, values: Mapping[str, float]) -> list[dict[str, float]]:
        """Exact twins that swap two bands of one type and different valley counts.

        A band enters the curves only through N^(2/3)·m and its conductivity prefactor, so the data
        cannot tell which of two such bands has the extra valleys. Each twin has the same curves
        to `_TWIN_RTOL`; it may lie outside the bounds, which say nothing about which is right.
        """
        assert self.structure is not None
        types, valleys = self.structure.types, self.structure.valleys
        twins: list[dict[str, float]] = []
        seen: set[tuple[float, ...]] = set()
        for order in permutations(range(BANDS)):
            # Every band keeps its type, and at least one position changes its valley count; a
            # swap within one (type, valleys) class is the canonical relabel, not a twin.
            if any(types[p] != types[b] for p, b in enumerate(order)):
                continue
            if all(valleys[p] == valleys[b] for p, b in enumerate(order)):
                continue
            twin = self._relabel(values, list(order))
            if twin is None:
                continue
            twin = dict(self.canonical(twin))
            key = tuple(round(float(twin[n]), 12) for n in sorted(self.free))
            if key not in seen:
                seen.add(key)
                twins.append(twin)
        return twins

    def _relabel(self, values: Mapping[str, float], order: list[int]) -> dict[str, float] | None:
        """Position p takes band order[p]'s edge, N^(2/3)·m and conductivity prefactor.

        The Fermi energy and edges shift with the new band 1, the masses keep N^(2/3)·m of the band
        they take, and the amplitude and weights keep each band's prefactor A·(N/N₁)·b·m₁/m.
        None when the curves differ by more than `_TWIN_RTOL`, as when the fit holds a parameter
        the map would change, or when there are no curves there.
        """
        assert self.structure is not None
        n = [float(v) for v in self.structure.valleys]
        edges = [0.0, float(values["b2.edge_offset_k"]), float(values["b3.edge_offset_k"])]
        m1 = float(values["b1.mass_me"])
        masses = [m1, m1 * float(values["b2.mass_ratio"]), m1 * float(values["b3.mass_ratio"])]
        weights = [1.0, float(values.get("b2.weight", 1.0)), float(values.get("b3.weight", 1.0))]
        amplitude_name = _AMPLITUDE[self.scattering]
        amplitude = float(values.get(amplitude_name, 1.0))
        dos = [n[i] ** (2 / 3) * masses[i] for i in range(BANDS)]
        prefactor = [amplitude * n[i] / n[0] * weights[i] * m1 / masses[i] for i in range(BANDS)]
        new_masses = [dos[order[p]] / n[p] ** (2 / 3) for p in range(BANDS)]
        first = order[0]
        new_amplitude = prefactor[first]
        mapped = dict(values)
        mapped["fermi_energy"] = float(values["fermi_energy"]) - edges[first]
        mapped["b1.mass_me"] = new_masses[0]
        if amplitude_name in values:
            mapped[amplitude_name] = new_amplitude
        for position in (1, 2):
            band = order[position]
            prefix = f"b{position + 1}."
            mapped[prefix + "edge_offset_k"] = edges[band] - edges[first]
            mapped[prefix + "mass_ratio"] = new_masses[position] / new_masses[0]
            if prefix + "weight" in values:
                mapped[prefix + "weight"] = (
                    prefactor[band]
                    * new_masses[position]
                    / (new_amplitude * n[position] / n[0] * new_masses[0])
                )
        for position in range(BANDS):
            name = f"b{position + 1}.crossover_ratio"
            if name in values:
                mapped[name] = float(values[f"b{order[position] + 1}.crossover_ratio"])
        for name in values:
            if name not in self.free:
                mapped[name] = values[name]
        try:
            before, after = self.predict(values), self.predict(mapped)
        except OutsideDomain:
            return None
        for q in before:
            scale = float(np.max(np.abs(before[q]))) or 1.0
            if not float(np.max(np.abs(after[q] - before[q]))) <= _TWIN_RTOL * scale:
                return None
        return mapped

    def run(self) -> FitResult:
        problem = FitProblem(
            free=tuple(self.free),
            bounds=self.bounds,
            start=self.start,
            data={q: y for q, (_, y) in self.data.items()},
            temperatures={q: t for q, (t, _) in self.data.items()},
            predict=self.predict,
            canonical=self.canonical,
            measured=self.request.measured_points,
        )
        outcome = run_engine(problem, self.options)
        best = outcome.best
        if best is None:
            return self._failed()
        values = dict(best.values)
        # The best solution's own status: `budget_reached` only when the budget cut it. Starts the
        # budget left out are reported below, not as the fit's status.
        # The best is always a refined solution; a witness is never chosen as best.
        status: FitStatus = (
            "stalled"
            if best.status == "not_refined" or best.status == "exact_twin"
            else best.status
        )
        active = tuple(n for n in self.free if n in best.active)
        sigma = outcome.sigma
        weight = outcome.point_weight

        def whitened(parameters: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
            predicted = self.predict(parameters)
            return {
                q: (predicted[q] - self.data[q][1]) / sigma[q] * weight.get(q, 1.0)
                for q in self.data
            }

        identifiability: Identifiability | None = None
        undetermined: tuple[str, ...] = ()
        weak: tuple[str, ...] = ()
        errors: dict[str, float] = {}
        assessed = [n for n in self.free if n not in active]
        if best.status == "converged" and assessed:
            identifiability = assess(
                whitened,
                values,
                assessed,
                self.bounds,
                {q: y / sigma[q] * weight.get(q, 1.0) for q, (_, y) in self.data.items()},
                domain_errors=(OutsideDomain,),
                scale_floors={n: self.energy_floor for n in _ENERGIES if n in assessed},
                noise_floor=1.0,
                counts=self.request.measured_points,
            )
            undetermined = identifiability.not_determined
            weak = identifiability.weakly_identified
            errors = {
                n: p.standard_error
                for n, p in identifiability.by_parameter.items()
                if p.standard_error is not None
            }
        # Valley-count twins have the same curves exactly, so they are alternatives the search
        # need not find: the data cannot say which band has the extra valleys.
        twins = tuple(
            Solution(t, best.chi2, "exact_twin", None, (), 0, best.start)
            for t in self.valley_twins(values)
        )
        alternatives = (*outcome.alternatives, *twins)
        varies = self._varies(values, alternatives, errors)
        undetermined = tuple(dict.fromkeys((*undetermined, *varies)))
        # Where minima disagree, a local standard error understates what the data leave open: the
        # span between minima is reported instead.
        span = {
            n: (
                min(float(values[n]), *(float(a.values[n]) for a in alternatives)),
                max(float(values[n]), *(float(a.values[n]) for a in alternatives)),
            )
            for n in varies
        }
        errors = {n: e for n, e in errors.items() if n not in varies}
        incomplete = bool(outcome.starts.not_reached or outcome.starts.refinements_not_reached)
        if incomplete:
            # Starts the budget left out may hold another minimum: no parameter is fully identified.
            weak = tuple(
                dict.fromkeys(
                    (*weak, *(n for n in errors if n not in undetermined and n not in active))
                )
            )
        in_gap = fermi_energy_in_gap(composition_from(self.structure, values))
        if "fermi_energy" in self.free and in_gap:
            # A free E_F in the gap of mixed bands sits on an exact plateau of every curve, which a
            # local assessment at the plateau's noise floor need not see.
            undetermined = tuple(dict.fromkeys((*undetermined, "fermi_energy")))
        if status == "converged" and undetermined:
            status = "not_determined"
        final = self.residuals(values)
        residuals = {
            q: ResidualDiagnostics(
                float(np.linalg.norm(d) / np.sqrt(len(d))),
                float(np.linalg.norm(d) / np.linalg.norm(self.data[q][1]))
                if np.linalg.norm(self.data[q][1])
                else None,
                QUANTITY_UNITS[q],
            )
            for q, d in final.items()
        }
        points = {q: len(v) for q, (_, v) in self.data.items()}
        statuses = parameter_statuses(
            self.mode,
            self.scattering,
            self.start,
            values,
            status="converged" if status == "not_determined" else status,
            held=self.request.held,
            at_bounds=active,
            undetermined=undetermined,
            reached=None,
            points=points,
            weak=weak,
            fermi_energy_in_gap_of_bands=in_gap,
        )
        chi2_by_quantity = {
            q: float(np.sum((d / sigma[q] * weight.get(q, 1.0)) ** 2)) for q, d in final.items()
        }
        adequacy = {}
        for q, d in final.items():
            order = np.argsort(self.data[q][0], kind="stable")
            runs, expected, z = runs_test(np.asarray(d)[order])
            if (self.request.measured_points or {}).get(q, len(d)) < len(d):
                z = None  # interpolated residuals are not independent signs
            if chi2_by_quantity[q] <= _EXACT_CHI2_PER_POINT * len(d):
                z = None  # the signs of round-off carry no information
            counted = min(len(d), (self.request.measured_points or {}).get(q, len(d)))
            adequacy[q] = QuantityAdequacy(chi2_by_quantity[q], counted, runs, expected, z)
        dof = outcome.dof
        report = EngineReport(
            error_model=self.errors.kind,
            errors=dict(self.errors.values),
            relative_floor_fraction=RELATIVE_FLOOR_FRACTION
            if self.errors.kind == "relative"
            else None,
            error_floors={q: self.errors.floor(q, y) for q, (_, y) in self.data.items()},
            sigma_from="model" if self.errors.kind == "relative" else "stated",
            chi2=best.chi2,
            dof=dof,
            reduced_chi2=best.chi2 / dof if dof > 0 else None,
            adequacy=adequacy,
            seed=self.options.seed,
            budget_s=self.options.budget_s,
            elapsed_s=outcome.elapsed_s,
            starts_requested=outcome.starts.requested,
            starts_outside_domain=outcome.starts.outside_domain,
            starts_refined=outcome.starts.refined,
            starts_not_reached=outcome.starts.not_reached,
            refinements_not_reached=outcome.starts.refinements_not_reached,
            best_start=best.start,
            relabelled=best.relabelled,
            delta_chi2=ALTERNATIVE_DELTA_CHI2 * max(1.0, best.chi2 / max(dof, 1)),
            alternatives=tuple(
                FitAlternative(dict(s.values), s.chi2, s.status, s.start) for s in alternatives
            ),
            varies_between_minima=varies,
            span_between_minima=span,
            multistart_incomplete=incomplete,
            refinements_outside_domain=outcome.starts.refinements_outside_domain,
        )
        composition = composition_from(self.structure, values)
        temperatures = np.concatenate([t for t, _ in self.data.values()])
        issues = _issues(composition, temperatures, self.request.extrapolated)
        messages: dict[str, str] = {
            "not_determined": "Parameters not uniquely determined",
            "budget_reached": "The time budget ran out; this is the best point reached",
        }
        message = messages.get(status)
        if outcome.budget_reached and status != "budget_reached":
            cut = "Some starts were not refined within the time budget; a better minimum may exist"
            message = f"{message}. {cut}" if message else cut
        return FitResult(
            parameters=values,
            status=status,
            message=message,
            parameter_errors=errors,
            at_bounds=active,
            known_issues=issues,
            held=tuple(sorted(self.request.held)),
            algorithm=ALGORITHM,
            diagnostics=FitDiagnostics(
                termination=f"{best.status} from {best.start}",
                stage_consistent=status not in ("iteration_limit", "budget_reached", "stalled"),
                # χ² under the stated error model, and each quantity's own sum.
                objectives={"joint": best.chi2} | chi2_by_quantity,
                optimality={} if best.stationarity is None else {"joint": best.stationarity},
                evaluations=sum(s.evaluations for s in outcome.solutions),
                recoveries=outcome.starts.outside_domain,
                residuals=residuals,
                unidentified=undetermined,
                identifiability=identifiability,
                bound_limited=tuple(n for n in active if n in outcome.bound_limited),
                engine=report,
            ),
            parameter_status=statuses,
        )

    def residuals(self, values: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
        predicted = self.predict(values)
        return {q: predicted[q] - self.data[q][1] for q in self.data}

    def _varies(
        self,
        values: Mapping[str, float],
        alternatives: tuple[Solution, ...],
        errors: Mapping[str, float],
    ) -> tuple[str, ...]:
        """Free parameters another minimum within Δχ² puts elsewhere: twice the standard error,
        or 10 % of the value's scale where there is none."""
        found: list[str] = []
        for name in self.free:
            if name in errors:
                limit = 2 * errors[name]
                apart = any(
                    abs(float(a.values[name]) - float(values[name])) > limit for a in alternatives
                )
            else:
                # Without an error, the change must also be a tenth of the bound interval, in the
                # solver's coordinate, so that round-off at a bound of 0 is not a difference.
                scale = max(
                    abs(float(values[name])), self.energy_floor if name in _ENERGIES else 0.0
                )
                b = self.bounds[name]
                apart = any(
                    abs(float(a.values[name]) - float(values[name]))
                    > _VARIES_RELATIVE * (scale or 1.0)
                    and abs(_unit(b, float(a.values[name])) - _unit(b, float(values[name])))
                    > _VARIES_UNIT
                    for a in alternatives
                )
            if apart:
                found.append(name)
        return tuple(found)

    def _failed(self) -> FitResult:
        # The message holds fixed text only, with no measured values.
        statuses = parameter_statuses(
            self.mode,
            self.scattering,
            self.start,
            self.start,
            status="failed",
            held=self.request.held,
            at_bounds=(),
            undetermined=(),
            reached=None,
            points={q: len(v) for q, (_, v) in self.data.items()},
        )
        return FitResult(
            parameters=self.start,
            status="failed",
            message="The model has no result at any start",
            held=tuple(sorted(self.request.held)),
            algorithm=ALGORITHM,
            parameter_status=statuses,
        )


__all__ = [
    "ALGORITHM",
    "MODEL_ID",
    "FERMI_ENERGY_IN_GAP",
    "NEAR_COINCIDENT_EDGES",
    "ThreeBandModel",
    "composition_from",
    "describe_three_bands",
]

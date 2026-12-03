"""Triple parabolic band (TPB): three parabolic bands behind the model interface (P36, #282).

The forward model is `band_composition`; this module gives it a description, curves, a band
diagram and a fit. The band structure (VB or CB and the valley count of each band) comes with each
request as `BandStructure`, and a fit never changes it. Band 1 is the reference: its edge is 0 K and
its mass ratio and weight are 1.

The fit is `joint-least-squares-v1`: one bounded least-squares problem over every quantity the mode
fits, each residual divided by an absolute error scale in its SI unit before squaring, from the
researcher's start values and bounds. The scales are the request's, or by default 1 µV/K,
0.01 µΩ·m and 10⁻¹⁰ m³/C, the inverse of the verified fit's fixed scales; they weigh S, ρ and R_H
against each other, so a result rests on them. There is no initial guess. S-only weighs the bands
by the same conductivity fractions as the modes with ρ, with bᵢ and rᵢ held, so one set of
parameters gives one S(T) in every mode.

A solver exit counts as converged only when the scaled projected gradient at the result passes
the verified fit's stationarity check; otherwise the fit is `stalled`. At a converged result, the
local identifiability assessment (#180) looks at the same residuals, though it weighs each
quantity by the noise estimated from its own residuals, not by the error scales. A converged fit
in which that assessment finds any parameter not determined (a rank-deficient direction or a
relative error above 100 %) reports `not_determined` instead of `converged` ("Parameters not
uniquely determined"), and those parameters get the `not_determined` status.
Ionized impurities use the same weight (Nᵢ/N₁)bᵢ/Mᵢ as DPB (#247): bᵢ is an empirical relative
channel factor, and equal impurities in isotropic valleys correspond to bᵢ = Mᵢ². With ρ its
default fit bounds are 10⁻⁴–10⁴ (log), which hold Mᵢ² over the whole mass-ratio range; S-only
holds it at the researcher's value, default 1. An independent three-channel Boltzmann check
(TDD §11) is in `tests/test_three_band_ionized.py`.
"""

from collections.abc import Mapping
from math import isfinite, sqrt

import numpy as np
from scipy.optimize import least_squares

from seeband_core import math_module as mm
from seeband_core.band_composition import (
    BandComposition,
    ParabolicBand,
    composition_curves,
    fermi_energy_in_gap,
    near_coincident_edges,
)
from seeband_core.band_models import LORENZ_CURVE, lorenz_limit_curves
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
    FitAlgorithm,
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
    ResidualDiagnostics,
    UnavailableCurve,
    ValueRange,
)
from seeband_core.model_scales import BOLTZMANN_EV_PER_K, ENERGY_DISPLAY_UNIT
from seeband_core.parameter_status import parameter_statuses
from seeband_core.verified_fit import _STATIONARITY_TOL, _projected_optimality

MODEL_ID = "tpb"
ALGORITHM: FitAlgorithm = "joint-least-squares-v1"
BANDS = 3
SCATTERING = ("acPh", "dis", "acPhDis", "ionized")
_MODE_KEYS = {"tpb_s": "s", "tpb_s_rho": "s_rho", "tpb_s_rho_rh": "s_rho_hall"}
_QUANTITY_KEYS: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
# The default absolute error of one point, in SI: 1 µV/K, 0.01 µΩ·m and 1e-10 m³/C, the inverse
# of the verified fit's (P19) fixed residual scales. A request can set its own (`error_scales`).
DEFAULT_ERROR_SCALES: dict[Quantity, float] = {
    "seebeck": 1e-6,
    "resistivity": 1e-8,
    "hall": 1e-10,
}
# A trial outside the model's domain (no root, no carriers) gets a constant scaled residual per
# point, sized so that its cost is at least this many times the start's. TRF accepts only steps
# that lower the cost, so it never accepts such a trial. Its Jacobian there is not meaningful.
_OUTSIDE_DOMAIN_COST_FACTOR = 100.0
_OUTSIDE_DOMAIN_FLOOR = 1e6
# Solver evaluations, not counting the finite-difference Jacobian's p more for each: about
# 300 × (p + 1) forward solves, which keeps a 10-parameter fit well inside the 180 s fit timeout.
_MAX_EVALUATIONS = 300
# A coordinate this close to 0 or 1 on its unit interval is at its bound.
_AT_BOUND_UNIT = 1e-8
_ENERGIES = ("fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k")
_AMPLITUDE = {"acPh": "A", "acPhDis": "A", "dis": "F", "ionized": "A"}


class _OutsideDomain(Exception):
    """The forward model has no result at a trial: no μ, no carriers, or a non-finite value."""


_DOMAIN_ERRORS: tuple[type[Exception], ...] = (_OutsideDomain,)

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
        for quantity, scale in (request.error_scales or {}).items():
            if quantity not in fit_mode.quantities:
                raise ValueError(f"Fit mode {fit_mode.id} does not fit {quantity}")
            if not (isfinite(scale) and scale > 0):
                raise ValueError(f"The error scale of {quantity} must be finite and positive")
        data = {
            q: (
                np.asarray(request.measurements[q].temperature_k, dtype=float),
                np.asarray(request.measurements[q].values, dtype=float),
            )
            for q in fit_mode.quantities
        }
        composition_from(request.band_structure, start)  # Check the structure before solving.
        return _JointFit(request, fit_mode, scattering, start, free, bounds, data).run()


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


class _JointFit:
    """One bounded least-squares problem in transformed coordinates on [0, 1]."""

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
        # A positive interval over more than a decade is fitted in its logarithm.
        self.log = {n: bounds[n].lower > 0 and bounds[n].upper / bounds[n].lower > 10 for n in free}
        self.outside = 0
        self.error_scales = DEFAULT_ERROR_SCALES | dict(request.error_scales or {})
        self.penalty = _OUTSIDE_DOMAIN_FLOOR
        self.grid = np.unique(np.concatenate([t for t, _ in data.values()]))
        self.index = {q: np.searchsorted(self.grid, t) for q, (t, _) in data.items()}

    def _to_unit(self, name: str, value: float) -> float:
        lo, hi = self.bounds[name].lower, self.bounds[name].upper
        if self.log[name]:
            return float((np.log(value) - np.log(lo)) / (np.log(hi) - np.log(lo)))
        return (value - lo) / (hi - lo)

    def _from_unit(self, name: str, unit: float) -> float:
        lo, hi = self.bounds[name].lower, self.bounds[name].upper
        unit = min(max(unit, 0.0), 1.0)
        if self.log[name]:
            return float(min(max(np.exp(np.log(lo) + unit * (np.log(hi) - np.log(lo))), lo), hi))
        return float(min(max(lo + unit * (hi - lo), lo), hi))

    def values(self, x: np.ndarray) -> dict[str, float]:
        return self.start | {
            n: self._from_unit(n, float(u)) for n, u in zip(self.free, x, strict=True)
        }

    def predict(self, values: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
        key = _MODE_KEYS[self.mode.id]
        amplitude = _amplitude(self.scattering, values)
        try:
            # The checks of the start and bounds have passed, so a ValueError here is the model's
            # domain at these values, such as a density overflow.
            composition = composition_from(self.request.band_structure, values)
            # One solve on the union of every quantity's temperatures; each takes its own points.
            curves = composition_curves(
                composition, self.grid, self.scattering, key, amplitude, structural_s_only=False
            )
        except (mm.ChemicalPotentialError, ValueError) as error:
            raise _OutsideDomain from error
        out: dict[Quantity, np.ndarray] = {}
        for q in self.data:
            prediction = np.asarray(curves[_QUANTITY_KEYS[q]], dtype=float)[self.index[q]]
            if not np.isfinite(prediction).all():
                raise _OutsideDomain
            out[q] = prediction
        return out

    def residuals(self, values: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
        predicted = self.predict(values)
        return {q: predicted[q] - self.data[q][1] for q in self.data}

    def _scaled(self, x: np.ndarray) -> np.ndarray:
        try:
            found = self.residuals(self.values(x))
        except _DOMAIN_ERRORS:
            self.outside += 1
            return np.full(sum(len(v) for _, v in self.data.values()), self.penalty)
        return np.concatenate([found[q] / self.error_scales[q] for q in self.data])

    def run(self) -> FitResult:
        x0 = np.array([self._to_unit(n, self.start[n]) for n in self.free])
        try:
            first = self._scaled(x0)
        except _DOMAIN_ERRORS:
            return self._failed()
        if self.outside:
            return self._failed()
        # Cost n·p²/2 at least the factor times the start's ‖r₀‖²/2.
        self.penalty = max(
            _OUTSIDE_DOMAIN_FLOOR,
            float(np.sqrt(_OUTSIDE_DOMAIN_COST_FACTOR / first.size) * np.linalg.norm(first)),
        )
        try:
            solution = least_squares(
                self._scaled,
                x0,
                bounds=(0.0, 1.0),
                method="trf",
                x_scale=1.0,
                ftol=1e-12,
                xtol=1e-12,
                gtol=1e-12,
                max_nfev=_MAX_EVALUATIONS,
            )
        except _DOMAIN_ERRORS:
            return self._failed()
        values = self.values(solution.x)
        try:
            final = self.residuals(values)
        except _DOMAIN_ERRORS:
            return self._failed()
        status: FitStatus = "converged" if solution.status > 0 else "iteration_limit"
        # An xtol or ftol exit does not certify a stationary point; audit it as the verified fit
        # does, with the solver's own Jacobian at the result, in unit coordinates.
        zeros, ones = np.zeros_like(solution.x), np.ones_like(solution.x)
        stationarity = _projected_optimality(solution.jac, solution.fun, solution.x, zeros, ones)
        if status == "converged" and not stationarity <= _STATIONARITY_TOL:
            status = "stalled"
        at_bounds = tuple(
            n
            for n, u in zip(self.free, solution.x, strict=True)
            if u <= _AT_BOUND_UNIT or u >= 1.0 - _AT_BOUND_UNIT
        )
        # As DPB's: whatever the fit's status, every curve is the same throughout the gap.
        in_gap = fermi_energy_in_gap(composition_from(self.request.band_structure, values))
        identifiability: Identifiability | None = None
        undetermined: tuple[str, ...] = ()
        weak: tuple[str, ...] = ()
        if status == "converged":
            assessed = [n for n in self.free if n not in at_bounds]
            if assessed:
                floor = float(max(np.max(t) for t, _ in self.data.values()))
                identifiability = assess(
                    self.residuals,
                    values,
                    assessed,
                    self.bounds,
                    {q: v for q, (_, v) in self.data.items()},
                    domain_errors=_DOMAIN_ERRORS,
                    scale_floors={n: floor for n in _ENERGIES if n in assessed},
                )
                undetermined = identifiability.not_determined
                weak = identifiability.weakly_identified
                # A rank-deficient direction or a relative error above 100 %: both mean the data
                # do not determine a parameter. The rank ratio of an exact flat direction can sit
                # at the noise floor of the difference Jacobian, so the error rule backs it up.
            # A free E_F in the gap of mixed bands sits on an exact plateau of every curve, which a
            # local assessment at the plateau's noise floor need not see.
            if "fermi_energy" in self.free and in_gap:
                undetermined = tuple(dict.fromkeys((*undetermined, "fermi_energy")))
            if undetermined:
                status = "not_determined"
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
            at_bounds=at_bounds,
            undetermined=undetermined,
            reached=None,
            points=points,
            weak=weak,
            fermi_energy_in_gap_of_bands=in_gap,
        )
        composition = composition_from(self.request.band_structure, values)
        temperatures = np.concatenate([t for t, _ in self.data.values()])
        issues = _issues(composition, temperatures, self.request.extrapolated)
        return FitResult(
            parameters=values,
            status=status,
            message=None if status != "not_determined" else "Parameters not uniquely determined",
            at_bounds=at_bounds,
            known_issues=issues,
            held=tuple(sorted(self.request.held)),
            algorithm=ALGORITHM,
            diagnostics=FitDiagnostics(
                termination=str(solution.message),
                stage_consistent=status != "iteration_limit",
                # The joint χ² and each quantity's share of it, Σ (residual / error scale)².
                objectives={"joint": float(2 * solution.cost)}
                | {q: float(np.sum((d / self.error_scales[q]) ** 2)) for q, d in final.items()},
                optimality={"joint": stationarity},
                evaluations=int(solution.nfev),
                recoveries=self.outside,
                residuals=residuals,
                unidentified=undetermined,
                identifiability=identifiability,
            ),
            parameter_status=statuses,
        )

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
            message="The model has no result at the start values or along the fit",
            held=tuple(sorted(self.request.held)),
            algorithm=ALGORITHM,
            parameter_status=statuses,
        )


__all__ = [
    "ALGORITHM",
    "MODEL_ID",
    "FERMI_ENERGY_IN_GAP",
    "NEAR_COINCIDENT_EDGES",
    "DEFAULT_ERROR_SCALES",
    "ThreeBandModel",
    "composition_from",
    "describe_three_bands",
]

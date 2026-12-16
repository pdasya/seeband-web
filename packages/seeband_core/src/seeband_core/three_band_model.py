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
default fit bounds are 0.1–10 (log), as for the other scattering laws (the project owner's
window, 2026-12-09); they hold that benchmark only for mass ratios of about 0.32–3.2, and a
researcher can widen them. S-only holds it at the researcher's value, default 1. An independent
three-channel Boltzmann check (TDD §11) is in `tests/test_three_band_ionized.py`.
"""

import dataclasses
from collections import OrderedDict
from collections.abc import Mapping
from itertools import permutations
from math import isfinite

import numpy as np

from seeband_core import (
    derived_curves,
    diagram_window,
    fit_warnings,
    grain_boundary,
    parameter_meanings,
)
from seeband_core import math_module as mm
from seeband_core.band_composition import (
    DISTANT_BAND_PUSH,
    BandComposition,
    ChemicalPotentials,
    ParabolicBand,
    chemical_potentials,
    composition_curves,
    distant_bands,
    fermi_energy_in_gap,
    near_coincident_edges,
    potential_key,
    subset_edge,
)
from seeband_core.band_models import (
    LORENZ_BIPOLAR_CURVE,
    LORENZ_CURVE,
    THERMAL_BIPOLAR_CURVE,
    lorenz_limit_curves,
)
from seeband_core.derived_curves import DERIVED_KINDS
from seeband_core.engine_fit import ALGORITHM as ENGINE_ALGORITHM
from seeband_core.engine_fit import CallbackFailed, EngineFit, check_engine_options
from seeband_core.fit_engine import OutsideDomain
from seeband_core.model_descriptions import EXPLICIT_FERMI_ENERGY_LIMIT_K, EXPLICIT_OFFSET_LIMIT_K
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandDiagramResult,
    BandStructure,
    Bounds,
    CurveKind,
    CurveRequest,
    CurveResult,
    FitAlgorithm,
    FitMode,
    FitRequest,
    FitResult,
    IterationCallback,
    KnownIssue,
    ModelDescription,
    ParameterSpec,
    Quantity,
    UnavailableCurve,
    ValueRange,
)
from seeband_core.model_scales import (
    AMPLITUDE_BOUNDS,
    BOLTZMANN_EV_PER_K,
    ENERGY_DISPLAY_UNIT,
)
from seeband_core.two_step_fit import WHOLE_FIT, StepOptions

MODEL_ID = "tpb"
ALGORITHM: FitAlgorithm = ENGINE_ALGORITHM
BANDS = 3
SCATTERING = ("acPh", "dis", "acPhDis", "ionized", *grain_boundary.GB_SCATTERING)
_MODE_KEYS = {"tpb_s": "s", "tpb_s_rho": "s_rho", "tpb_s_rho_rh": "s_rho_hall"}
_QUANTITY_KEYS: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
# A relabelled solution must give the same curves to this relative tolerance.
_TWIN_RTOL = 1e-9
_POTENTIALS_KEPT = 8
_ENERGIES = ("fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k")
_AMPLITUDE = {
    "acPh": "A",
    "acPhDis": "A",
    "dis": "F",
    "ionized": "A",
    "acPhGB": "A",
    "disGB": "F",
    "acPhDisGB": "A",
}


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
    "power_factor",
    "weighted_mobility",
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
            # As for explicit DPB (D34, D36): E_F is measured from band 1, so it must reach any
            # other band within the ±3 eV offset range. ±3000 K (0.26 eV) clipped
            # degenerate samples such as SnTe, whose E_F lies about 0.5 eV into the valence band.
            ValueRange(-EXPLICIT_FERMI_ENERGY_LIMIT_K, EXPLICIT_FERMI_ENERGY_LIMIT_K, 1, 100),
        ),
        _energy(
            "b2.edge_offset_k",
            "Band offset E₂ − E₁",
            ValueRange(-EXPLICIT_OFFSET_LIMIT_K, EXPLICIT_OFFSET_LIMIT_K, 10, 500),
        ),
        _energy(
            "b3.edge_offset_k",
            "Band offset E₃ − E₁",
            ValueRange(-EXPLICIT_OFFSET_LIMIT_K, EXPLICIT_OFFSET_LIMIT_K, 10, -500),
        ),
        _plain(
            "b1.mass_me",
            "Single-valley mass m₁ of band 1",
            "m_e",
            # 0.01–100 mₑ, the project owner's mass window (2026-12-09), like mᵢ/m₁.
            ValueRange(0.01, 100, 0.01, 1),
            Bounds(0.01, 100) if hall else None,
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
                AMPLITUDE_BOUNDS["A"],
                ("acPh", "acPhDis", "ionized", "acPhGB", "acPhDisGB"),
            ),
            _plain(
                "F",
                "Alloy-disorder conductivity normalization",
                "S/(m K)",
                ValueRange(1, 100000, 1, 100),
                AMPLITUDE_BOUNDS["F"],
                ("dis", "disGB"),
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
            # S-only offers no grain boundaries.
            ("acPhDis", "acPhDisGB") if with_rho else ("acPhDis",),
        )
        for band in (1, 2, 3)
    ]
    return tuple(specs)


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
                    Bounds(0.1, 10),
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
        kinds = (_S_ONLY_KINDS if only_s else _ALL_KINDS) + (
            ("hall_mobility",) if "hall" in observed else ()
        )
        unavailable = (
            (
                UnavailableCurve("seebeck", "same_as_measured"),
                UnavailableCurve("electrical_conductivity", "needs_resistivity"),
                UnavailableCurve("thermal_conductivity", "needs_resistivity"),
                UnavailableCurve("lorenz_number", "needs_resistivity"),
                UnavailableCurve("electrical_conductivity_by_band", "needs_resistivity"),
                UnavailableCurve("power_factor", "needs_resistivity"),
                UnavailableCurve("weighted_mobility", "needs_resistivity"),
            )
            if only_s
            else ()
        ) + (() if "hall" in observed else (UnavailableCurve("hall_mobility", "needs_hall"),))
        mode = FitMode(
            id=mode_id,
            quantities=observed,
            parameters=_parameters(mode_id),
            parameter_overrides=_ionized_overrides(mode_id)
            + (() if only_s else grain_boundary.parameter_overrides()),
            # Grain boundaries act on ρ alone, which S-only does not see.
            scattering=tuple(
                law for law in SCATTERING if not (only_s and grain_boundary.has_grain_boundary(law))
            ),
            default_scattering="acPh",
            curve_kinds=kinds,
            known_issues=issues + fit_warnings.declared((mode_id,), observed, False),
            unavailable_curves=unavailable,
            # No Hall data, no absolute mass: carrier concentrations follow the assumed m₁.
            relative_curve_kinds=() if "hall" in observed else ("carrier_concentration_by_band",),
            band_2_edge="b2.edge_offset_k",
        )
        modes.append(parameter_meanings.with_meanings(mode, "tpb"))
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
    if "kane" in structure.shapes:
        raise ValueError("Three bands are parabolic only")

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
    return BandComposition(
        tuple(bands),
        value("fermi_energy"),
        value("b1.mass_me"),
        value(grain_boundary.GB_RATIO, 0.0),
        value(grain_boundary.GB_BARRIER, 0.0),
    )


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
        if request.kind in DERIVED_KINDS:
            return derived_curves.calculate(self, request)
        fit_mode, scattering = self._mode(request.fit_mode, request.scattering)
        if request.kind not in fit_mode.curve_kinds:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve {request.kind}")
        grain_boundary.require(request.parameters, scattering)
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
        levels = [*map(float, edges), float(ef)]
        extent = diagram_window.wavevector_extent_per_m(levels, masses) / 1e10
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
            k * 10.0,
            curves,
            reference_mass_assumed="hall" not in fit_mode.quantities,
            energy_window_k=diagram_window.energy_window_k(levels),
        )

    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        """One fit on fit-engine-v1; `on_iteration` hears of iterations as `EngineFit.run` says.
        `band_parameters_from` "seebeck" fits S + ρ (+ R_H) in two steps
        (`two_step_fit.fit_in_two_steps`), and "nested" places bands 2 and 3 on grids
        (`nested_three_band_fit`)."""
        if request.band_parameters_from == "nested":
            from seeband_core.nested_three_band_fit import fit_nested_three_bands

            fit_mode, _ = self._mode(request.fit_mode, request.scattering)
            return fit_nested_three_bands(
                request, fit_mode.id, lambda step: self.fit(step), on_iteration
            )
        if request.band_parameters_from == "seebeck":
            from seeband_core import two_step_fit

            fit_mode, scattering = self._mode(request.fit_mode, request.scattering)
            if request.algorithm != ENGINE_ALGORITHM or not two_step_fit.two_step_mode(fit_mode.id):
                raise ValueError(two_step_fit.TWO_STEP_REFUSAL)
            joint = dataclasses.replace(request, band_parameters_from="joint")
            return two_step_fit.fit_in_two_steps(
                request,
                fit_mode.id,
                [
                    spec.name
                    for spec in fit_mode.parameters_for(scattering)
                    if spec.role == "fitted"
                ],
                self._fit_once,
                lambda: self._fit_once(joint, on_iteration),
                on_iteration,
            )
        return self._fit_once(request, on_iteration)

    def _fit_once(
        self,
        request: FitRequest,
        on_iteration: IterationCallback | None = None,
        step: StepOptions = WHOLE_FIT,
    ) -> FitResult:
        """One fit, or one step of a two-step fit as `step` says (`two_step_fit.StepOptions`)."""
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
        check_engine_options(request, fit_mode.quantities)
        data = {
            q: (
                np.asarray(request.measurements[q].temperature_k, dtype=float),
                np.asarray(request.measurements[q].values, dtype=float),
            )
            for q in (fit_mode.quantities if step.quantities is None else step.quantities)
        }
        composition_from(request.band_structure, start)  # Check the structure before solving.
        try:
            fit = _EngineFit(request, fit_mode, scattering, start, free, bounds, data)
            step.apply(fit)
            return fit.run(on_iteration)
        except CallbackFailed as failed:
            raise failed.error from None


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
        # κ_e = LσT; L leaves out the bipolar part Σwᵢ(Sᵢ − S)², reported as κ_bip = L_bip σT
        # (#312), so κ_e + κ_bip is the open-circuit electronic thermal conductivity.
        sigma_t = curves["electrical_conductivity_s_per_m"] * t
        return {
            "thermal_conductivity_w_per_m_k": sigma_t * curves["lorenz_number_w_ohm_per_k2"],
            THERMAL_BIPOLAR_CURVE: sigma_t * curves[LORENZ_BIPOLAR_CURVE],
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


class _EngineFit(EngineFit):
    """The three-band model as a `fit_engine.FitProblem`; `EngineFit` makes the result."""

    energies = _ENERGIES
    # The fit's fast forward model (tabulated Fermi integrals, Newton μ(T) to the charge tolerance)
    # agrees with the exact one to about 1e-10, so a tighter stop would only chase its rounding.
    fine_tolerance = 1e-9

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
        super().__init__(request, fit_mode, scattering, start, free, bounds, data)
        self.scattering: str = scattering
        self.structure = request.band_structure
        self.grid = np.unique(np.concatenate([t for t, _ in data.values()]))
        self.index = {q: np.searchsorted(self.grid, t) for q, (t, _) in data.items()}
        # Recent μ(T) solves by `potential_key` and grid: a finite-difference step in a weight, a
        # crossover or A leaves μ(T) unchanged, so it reuses the solve, to the bit.
        self._potentials: OrderedDict[tuple[object, ...], ChemicalPotentials] = OrderedDict()
        self._last_mu: dict[bytes, np.ndarray] = {}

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
                previous = self._last_mu.get(grid.tobytes())
                potentials = chemical_potentials(composition, grid, fast=True, guess_k=previous)
                self._last_mu[grid.tobytes()] = potentials.mu_k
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
                fast=True,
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

    def canonical_labelling(self) -> bool:
        return True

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

    def exact_twins(self, values: Mapping[str, float]) -> list[dict[str, float]]:
        return self.valley_twins(values)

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
        if grain_boundary.GB_RATIO in values:
            # G is band 1's μ₀/μ_GB; the new band 1's is G·q with q = b/M² (`grain_boundary`).
            mapped[grain_boundary.GB_RATIO] = (
                float(values[grain_boundary.GB_RATIO]) * weights[first] / (masses[first] / m1) ** 2
            )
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

    def fermi_energy_in_gap(self, values: Mapping[str, float]) -> bool:
        return fermi_energy_in_gap(composition_from(self.structure, values))

    def distant_offsets(self, values: Mapping[str, float]) -> dict[str, float]:
        composition = composition_from(self.structure, values)
        far = distant_bands(
            composition.signs,
            composition.edges_k,
            composition.fermi_energy_k,
            self.energy_floor,
        )
        # A band's edge is its offset: moving it by sign·Δ empties that band further.
        return {
            name: float(values[name]) + float(sign) * DISTANT_BAND_PUSH * self.energy_floor
            for band, is_far, sign in zip(composition.bands, far, composition.signs, strict=True)
            if is_far and (name := f"{band.id}.edge_offset_k") in self.free
        }

    def distant_shifts(
        self, values: Mapping[str, float]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        # Band 1's edge is the zero of E_F and both offsets, so moving it further out moves all
        # three by the same amount and leaves bands 2 and 3 where they are. If the curves do not
        # see that move, band 1 is not seen, and every parameter measured from it is not
        # determined: E_F and the offsets, and m₁, the mass ratios, the weights and the amplitude,
        # which the data fix only as products with band 1's (m₁·Mᵢ, A·bᵢ/Mᵢ).
        energies = ("fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k")
        if not all(name in self.free for name in energies):
            return []
        composition = composition_from(self.structure, values)
        far = distant_bands(
            composition.signs,
            composition.edges_k,
            composition.fermi_energy_k,
            self.energy_floor,
        )
        if not far[0]:
            return []
        # Lowering s₁·E_F empties band 1: E_F and both offsets move by −s₁·Δ.
        shift = -float(composition.signs[0]) * DISTANT_BAND_PUSH * self.energy_floor
        relative = (
            "b1.mass_me",
            "b2.mass_ratio",
            "b3.mass_ratio",
            "b2.weight",
            "b3.weight",
            "A",
            "F",
            "b1.crossover_ratio",
        )
        names = tuple(n for n in (*energies, *relative) if n in self.free)
        return [(names, {n: float(values[n]) + shift for n in energies})]

    def subsets(self) -> list[EngineFit]:
        # Each two-band subset, and band 1 alone: each band left out moved SUBSET_REACH·T_max onto
        # its empty side of the start's E_F, where it holds no carriers at 0 K and, with a band of
        # each type left, changes the curves by about 1e-10 or less; held there with its mass,
        # weight and crossover. Each subset's best solution starts the three-band fit in that
        # basin, so that the fit has a start where the bands it can do without are out of reach.
        # Bands 2 and 3 alone, without band 1, have no subset: band 1 is the energy zero.
        assert self.structure is not None
        fermi = float(self.start["fermi_energy"])
        far: dict[int, float] = {}
        for j in (2, 3):
            offset = f"b{j}.edge_offset_k"
            if offset not in self.free:
                continue
            sign = 1.0 if self.structure.types[j - 1] == "cb" else -1.0
            limits = self.bounds[offset]
            edge = subset_edge(fermi, sign, limits.lower, limits.upper, self.energy_floor)
            if edge is not None:
                far[j] = edge
        found: list[EngineFit] = []
        for left_out in ([2], [3], [2, 3]):
            if not all(j in far for j in left_out):
                continue
            band = {
                f"b{j}.{name}"
                for j in left_out
                for name in ("edge_offset_k", "mass_ratio", "weight", "crossover_ratio")
            }
            free = [name for name in self.free if name not in band]
            if not free:
                continue
            subset = _EngineFit(
                self.request,
                self.mode,
                self.scattering,
                self.start | {f"b{j}.edge_offset_k": far[j] for j in left_out},
                free,
                {name: self.bounds[name] for name in free},
                self.data,
            )
            subset.label = "band 1 alone" if len(left_out) == 2 else f"without band {left_out[0]}"
            found.append(subset)
        return found

    def issues(self, values: Mapping[str, float]) -> tuple[str, ...]:
        temperatures = np.concatenate([t for t, _ in self.data.values()])
        return _issues(
            composition_from(self.structure, values), temperatures, self.request.extrapolated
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

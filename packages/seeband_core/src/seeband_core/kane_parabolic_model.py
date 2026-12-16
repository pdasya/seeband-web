"""One Kane band and one parabolic band (KPB, P38, #284) behind the model interface.

The forward model is `band_composition` with two bands, one of them a Kane band (`kane_band`,
Lin and Liu 2022: E(1 + E/E_K) = ħ²k²/2m, the acoustic rate with K = Ξ_v/Ξ_c = 1). The request's
`BandStructure` gives each band's type, valley count and shape, with exactly one "kane"; a fit never
changes them. Band 1 is the reference: its edge is 0 K and its mass ratio and weight are 1.

The weight is the constant relative channel factor b₂ of explicit DPB and TPB (the project owner's
choice, 2026-12-11, #284): σᵢ = A·(Nᵢ/N₁)(bᵢ/Mᵢ)·Tᵢ with T = 3J₀ for the Kane band and F₀ for the
parabolic one. With Ξ_v = Ξ_c, Ravich's acoustic Kane rate keeps the parabolic prefactor
σ_E0 ∝ N·C_l/(m·Ξ²), so b₂ = (Ξ₁/Ξ₂)², as in the multiband models of Chasapis et al. (PbSe, PRB 91,
085207 (2015)), with m the inertial mass, equal to the mass here only for isotropic valleys
(the L valleys of PbSe and PbTe are not). Chasapis et al. did not keep the ratio constant: they
refitted the light-to-heavy conductivity ratio at every temperature, which a constant b₂ with
fixed m and E_K cannot follow. No physicist has confirmed it for this
code. On p-PbSe no constant weight reproduced
the high-temperature Hall downturn (#284), so a poor fit there is a valid result. Scattering is
acoustic phonons only, as the Kane rate is derived for them alone. E_K is held at the researcher's
value by default, as in SKB.

The fit is `fit-engine-v1`, as for TPB: one joint bounded least-squares problem over every
quantity of the mode, from the researcher's start and a fixed-seed multistart. The two bands are
not interchangeable (one is Kane), so there is no relabelling and no twin.
"""

import dataclasses
from collections import OrderedDict
from collections.abc import Mapping
from math import isfinite

import numpy as np

from seeband_core import (
    derived_curves,
    diagram_window,
    fit_warnings,
    grain_boundary,
    kane_band,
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
    lone_band_starts,
    potential_key,
)
from seeband_core.derived_curves import DERIVED_KINDS
from seeband_core.engine_fit import ALGORITHM as ENGINE_ALGORITHM
from seeband_core.engine_fit import CallbackFailed, EngineFit, check_engine_options
from seeband_core.fit_engine import OutsideDomain
from seeband_core.kane_model import (
    BIPOLAR_GAP_THERMAL_ENERGIES,
    GAP,
    GAP_BELOW_BIPOLAR_LIMIT,
    GAP_BOUNDS,
    GAP_EXPLORATION,
    GAP_FITTED_BELOW_BIPOLAR_LIMIT,
    bipolar_issue,
    fitted_bipolar_issue,
    gap_below_bipolar_limit,
    with_fitted_gap,
)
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
from seeband_core.three_band_model import FERMI_ENERGY_IN_GAP, _select
from seeband_core.two_step_fit import WHOLE_FIT, StepOptions

MODEL_ID = "kpb"
ALGORITHM: FitAlgorithm = ENGINE_ALGORITHM
BANDS = 2
SCATTERING = ("acPh", "acPhGB")
_MODE_KEYS = {"kpb_s": "s", "kpb_s_rho": "s_rho", "kpb_s_rho_rh": "s_rho_hall"}
_QUANTITY_KEYS: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
_POTENTIALS_KEPT = 8
_ENERGIES = ("fermi_energy", "b2.edge_offset_k")
UNCONFIRMED_WEIGHT = "kane_parabolic_weight_unconfirmed"
# E_K below 6 k_B·T_max with a parabolic band of the other type: the carriers across the gap are
# in the model, but in a parabolic band (review of 2026-12-14).
PARABOLIC_PARTNER = "kane_parabolic_partner_band"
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


def _spec(
    name: str,
    meaning: str,
    unit: str,
    value_range: ValueRange,
    bounds: Bounds | None,
    **extra: object,
) -> ParameterSpec:
    return ParameterSpec(
        name=name,
        meaning=meaning,
        unit=unit,
        role="fitted" if bounds is not None else "fixed",
        scattering=(),
        value_range=value_range,
        display_scale=1,
        fit_scale=1,
        calc_scale=1,
        fit_bounds=bounds,
        bounds_editable=bounds is not None,
        **extra,  # type: ignore[arg-type]
    )


def _energy(name: str, meaning: str, value_range: ValueRange) -> ParameterSpec:
    return _spec(
        name,
        meaning,
        "K",
        value_range,
        Bounds(value_range.minimum, value_range.maximum),
        display_unit=ENERGY_DISPLAY_UNIT,
        display_factor=BOLTZMANN_EV_PER_K,
    )


def _parameters(mode_id: str) -> tuple[ParameterSpec, ...]:
    with_rho = mode_id != "kpb_s"
    hall = mode_id == "kpb_s_rho_rh"
    specs = [
        _energy(
            "fermi_energy",
            "Zero-temperature Fermi energy relative to band 1",
            ValueRange(-EXPLICIT_FERMI_ENERGY_LIMIT_K, EXPLICIT_FERMI_ENERGY_LIMIT_K, 1, -100),
        ),
        _energy(
            "b2.edge_offset_k",
            "Band offset E₂ − E₁",
            ValueRange(-EXPLICIT_OFFSET_LIMIT_K, EXPLICIT_OFFSET_LIMIT_K, 10, 500),
        ),
        _spec(
            "b1.mass_me",
            "Single-valley mass m₁ of band 1",
            "m_e",
            ValueRange(0.01, 100, 0.01, 1),
            Bounds(0.01, 100) if hall else None,
        ),
        _spec(
            "b2.mass_ratio",
            "Single-valley mass ratio m₂/m₁",
            "dimensionless",
            ValueRange(0.01, 100, 0.01, 1),
            Bounds(0.01, 100),
        ),
        # The constant relative weight B of band 2 (#284), as explicit DPB's: held in S-only.
        _spec(
            "b2.weight",
            parameter_meanings.KANE_PARABOLIC_WEIGHT,
            "dimensionless",
            ValueRange(0, 10000, 0.01, 1),
            Bounds(0.1, 10) if with_rho else None,
        ),
        ParameterSpec(
            name=GAP,
            meaning="Kane gap E_K of the Kane band",
            unit="eV",
            role="fitted",
            scattering=(),
            value_range=ValueRange(0.01, 10, 0.01, 0.3),
            display_scale=1,
            fit_scale=1,
            calc_scale=1,
            fit_bounds=GAP_BOUNDS,
            bounds_editable=True,
            exploration_bounds=GAP_EXPLORATION,
            held_by_default=True,
        ),
    ]
    if with_rho:
        specs.append(
            _spec(
                "A",
                parameter_meanings.KANE_PARABOLIC_A,
                "S/m",
                ValueRange(1000, 1000000, 1000, 40000),
                AMPLITUDE_BOUNDS["A"],
            )
        )
    return tuple(specs)


def _weight_issue(mode_ids: tuple[str, ...]) -> KnownIssue:
    return KnownIssue(
        id=UNCONFIRMED_WEIGHT,
        severity="caution",
        fixed_by="#284",
        fit_modes=mode_ids,
        curve_kinds=_ALL_KINDS,
        affects_fit=True,
        explanation="The Kane and parabolic bands are weighed by one constant factor b₂, "
        "(Ξ₁/Ξ₂)², the acoustic multiband form of Chasapis et al., PRB 91, 085207 (2015), for "
        "isotropic valleys; no physicist has confirmed it here. It holds only with masses and E_K "
        "fixed in "
        "temperature; in real Kane bands both grow with T, so the ratio drifts. Chasapis et al. "
        "did not keep the ratio constant: they refitted the light-to-heavy conductivity ratio at "
        "every temperature. On p-PbSe, with the gap and masses fixed at published values, no "
        "constant weight reproduced the high-temperature Hall downturn.",
    )


def _in_gap_issue(mode_ids: tuple[str, ...]) -> KnownIssue:
    return KnownIssue(
        id=FERMI_ENERGY_IN_GAP,
        severity="caution",
        fixed_by="#284",
        fit_modes=mode_ids,
        curve_kinds=_ALL_KINDS,
        affects_fit=True,
        explanation="The bands are of both types and the 0 K Fermi energy fills neither, edges "
        "included. The excess is then zero at every such Fermi energy, so with the other "
        "parameters fixed, transport cannot tell them apart.",
    )


def _partner_issue(mode_ids: tuple[str, ...]) -> KnownIssue:
    return KnownIssue(
        id=PARABOLIC_PARTNER,
        severity="caution",
        fixed_by="#284",
        fit_modes=mode_ids,
        curve_kinds=_ALL_KINDS,
        affects_fit=True,
        explanation="E_K is below 6 k_B·T at the highest temperature, and the parabolic band is of "
        "the other type with its edge within 6 k_B·T of the Kane band, so the model has these "
        "carriers. If that band is the one across the Kane gap, it should be nonparabolic too: "
        "with a 0.3 eV gap, masses of 0.1 mₑ, four valleys each and n = 10¹⁸ cm⁻³, S at 800 K is "
        "+86 µV/K here and −40 µV/K with both bands Kane. A heavy band beside the Kane band, as in "
        "InSb or HgTe, suits the model.",
    )


def describe_kane_parabolic() -> ModelDescription:
    quantities: dict[str, tuple[Quantity, ...]] = {
        "kpb_s": ("seebeck",),
        "kpb_s_rho": ("seebeck", "resistivity"),
        "kpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
    }
    issues = (
        _weight_issue(tuple(quantities)),
        _in_gap_issue(tuple(quantities)),
        bipolar_issue(tuple(quantities), _ALL_KINDS),
        fitted_bipolar_issue(tuple(quantities), _ALL_KINDS),
        _partner_issue(tuple(quantities)),
    )
    modes = []
    for mode_id, observed in quantities.items():
        only_s = mode_id == "kpb_s"
        modes.append(
            FitMode(
                id=mode_id,
                quantities=observed,
                parameters=_parameters(mode_id),
                # Grain boundaries act on ρ alone, which S-only does not see.
                scattering=("acPh",) if only_s else SCATTERING,
                parameter_overrides=(
                    () if only_s else grain_boundary.parameter_overrides(("acPhGB",))
                ),
                default_scattering="acPh",
                curve_kinds=(_S_ONLY_KINDS if only_s else _ALL_KINDS)
                + (("hall_mobility",) if "hall" in observed else ()),
                known_issues=issues + fit_warnings.declared((mode_id,), observed, False),
                unavailable_curves=(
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
                )
                + (
                    () if "hall" in observed else (UnavailableCurve("hall_mobility", "needs_hall"),)
                ),
                relative_curve_kinds=()
                if "hall" in observed
                else ("carrier_concentration_by_band",),
                band_2_edge="b2.edge_offset_k",
            )
        )
    return ModelDescription(
        id=MODEL_ID,
        name="Kane and parabolic bands",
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
        raise ValueError("Kane and parabolic bands need a band structure with two bands")
    if sorted(structure.shapes) != ["kane", "parabolic"]:
        raise ValueError("Kane and parabolic bands need one Kane and one parabolic band")

    def value(name: str, default: float | None = None) -> float:
        if name in parameters:
            return float(parameters[name])
        if default is None:
            raise ValueError(f"Missing parameter {name}")
        return default

    gap = value(GAP)
    if not (isfinite(gap) and gap > 0):
        raise ValueError("The Kane gap E_K must be positive")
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
                kane_gap_ev=gap if structure.shapes[i] == "kane" else 0.0,
            )
        )
    return BandComposition(
        tuple(bands),
        value("fermi_energy"),
        value("b1.mass_me"),
        value(grain_boundary.GB_RATIO, 0.0),
        value(grain_boundary.GB_BARRIER, 0.0),
    )


def _partner_near(composition: BandComposition, max_temperature_k: float) -> bool:
    """Whether the parabolic band is of the other type and its edge within 6 k_B·T_max of the Kane
    band's (or past it), so that it holds the carriers across a small gap. The model does not tie
    that edge to E_K: a far partner leaves the band across the Kane gap out, as one type does."""
    if len({band.type for band in composition.bands}) < 2:
        return False
    kane = next(i for i, band in enumerate(composition.bands) if band.kane)
    signs, edges = composition.signs, composition.edges_k
    gap_k = signs[kane] * (edges[kane] - edges[1 - kane])
    return bool(gap_k < BIPOLAR_GAP_THERMAL_ENERGIES * max_temperature_k)


def _issues(
    composition: BandComposition, max_temperature_k: float, extrapolated: bool = False
) -> tuple[str, ...]:
    issues = [UNCONFIRMED_WEIGHT]
    if fermi_energy_in_gap(composition):
        issues.append(FERMI_ENERGY_IN_GAP)
    kane = next(band for band in composition.bands if band.kane)
    if gap_below_bipolar_limit(kane.kane_gap_ev, max_temperature_k):
        issues.append(
            PARABOLIC_PARTNER
            if _partner_near(composition, max_temperature_k)
            else GAP_BELOW_BIPOLAR_LIMIT
        )
    if extrapolated:
        issues.append("interpolation_extrapolates")
    return tuple(issues)


def _amplitude(parameters: Mapping[str, float]) -> float:
    return float(parameters.get("A", 1.0))


class KaneParabolicModel:
    def __init__(self) -> None:
        self._description = describe_kane_parabolic()

    def describe(self) -> ModelDescription:
        return self._description

    def _mode(self, mode_id: str, scattering: str | None) -> tuple[FitMode, str]:
        fit_mode = self._description.fit_mode(mode_id)
        if scattering is None:
            scattering = fit_mode.default_scattering
        if scattering not in fit_mode.scattering:
            raise ValueError(
                "A Kane band has acoustic-phonon scattering only, with or without grain"
                f" boundaries, not {scattering}"
            )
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
            _amplitude(request.parameters),
            structural_s_only=False,
        )
        return CurveResult(
            t,
            _select(request.kind, fit_mode, curves, composition, t, scattering),
            _issues(composition, request.max_temperature_k, request.extrapolated),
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
            _amplitude(parameters),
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
        kane_gap_k = next(
            band.kane_gap_ev * kane_band.KANE_GAP_K_PER_EV
            for band in composition.bands
            if band.kane
        )
        extent = diagram_window.wavevector_extent_per_m(levels, masses, kane_gap_k) / 1e10
        k = extent * np.linspace(-1.0, 1.0, 101)
        curves: dict[str, np.ndarray] = {}
        with np.errstate(over="ignore", invalid="ignore"):
            for i, band in enumerate(composition.bands):
                if band.kane:
                    shape = kane_band.dispersion_k(k * 1e10, signs[i] * masses[i], band.kane_gap_ev)
                else:
                    shape = (
                        signs[i] * mm.hbar**2 * (k * 1e10) ** 2 / (2 * masses[i] * mm.me * mm.kB)
                    )
                curves[f"band_{i + 1}_energy_k"] = edges[i] + shape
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
        (`two_step_fit.fit_in_two_steps`), and "nested" places the band of the minority type, or
        the second band of the majority type, on a grid (`nested_three_band_fit`)."""
        if request.band_parameters_from == "nested":
            from seeband_core.nested_three_band_fit import fit_nested_kane_parabolic

            fit_mode, _ = self._mode(request.fit_mode, request.scattering)
            return fit_nested_kane_parabolic(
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
        if request.algorithm != ENGINE_ALGORITHM:
            raise ValueError("Kane and parabolic bands fit with fit-engine-v1 only")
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


class _EngineFit(EngineFit):
    """The Kane and parabolic bands as a `fit_engine.FitProblem`."""

    energies = _ENERGIES
    # The Kane quadrature and the Newton μ(T) agree with the exact curves to about 1e-10.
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
                _amplitude(values),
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

    def fermi_energy_in_gap(self, values: Mapping[str, float]) -> bool:
        return fermi_energy_in_gap(composition_from(self.structure, values))

    def distant_offsets(self, values: Mapping[str, float]) -> dict[str, float]:
        composition = composition_from(self.structure, values)
        far = distant_bands(
            composition.signs, composition.edges_k, composition.fermi_energy_k, self.energy_floor
        )
        name = "b2.edge_offset_k"
        if not far[1] or name not in self.free:
            return {}
        return {
            name: float(values[name])
            + float(composition.signs[1]) * DISTANT_BAND_PUSH * self.energy_floor
        }

    def distant_shifts(
        self, values: Mapping[str, float]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        # Band 1's edge is the zero of E_F and the offset: moving it further out moves both by the
        # same amount. If the curves do not see that move, every parameter measured from band 1 is
        # not determined.
        if not all(name in self.free for name in _ENERGIES):
            return []
        composition = composition_from(self.structure, values)
        far = distant_bands(
            composition.signs, composition.edges_k, composition.fermi_energy_k, self.energy_floor
        )
        if not far[0]:
            return []
        shift = -float(composition.signs[0]) * DISTANT_BAND_PUSH * self.energy_floor
        # E_K is absolute: it moves with band 1 only when band 1 is the Kane band.
        kane_first = self.structure is not None and self.structure.shapes[0] == "kane"
        relative = (
            "b1.mass_me",
            "b2.mass_ratio",
            "b2.weight",
            "A",
            *((GAP,) if kane_first else ()),
        )
        names = tuple(n for n in (*_ENERGIES, *relative) if n in self.free)
        return [(names, {n: float(values[n]) + shift for n in _ENERGIES})]

    def subsets(self) -> list[EngineFit]:
        # Each band alone, so that the fit has a start where it can do without the other band, as
        # SKB or SPB would fit it (`lone_band_starts`). Band 1 alone: band 2 held out of reach with
        # its mass, weight and, if it is the Kane band, E_K. Band 2 alone: band 1, the energy zero,
        # out of reach by moving E_F and band 2's edge together; E_F, band 1's mass, A and band 1's
        # E_K held, since then only band 2's mass m₁·m₂/m₁, its prefactor A·b₂ and E_F − offset
        # reach the curves.
        assert self.structure is not None
        offset = "b2.edge_offset_k"
        if offset not in self.free:
            return []
        kane_first = self.structure.shapes[0] == "kane"
        s1, s2 = (1.0 if t == "cb" else -1.0 for t in self.structure.types)
        limits = self.bounds[offset]
        fermi_limits = self.bounds.get("fermi_energy") if "fermi_energy" in self.free else None
        starts = lone_band_starts(
            (s1, s2),
            float(self.start["fermi_energy"]),
            float(self.start[offset]),
            None if fermi_limits is None else (fermi_limits.lower, fermi_limits.upper),
            (limits.lower, limits.upper),
            self.energy_floor,
        )
        holds = {
            1: {offset, "b2.mass_ratio", "b2.weight", *(() if kane_first else (GAP,))},
            2: {"fermi_energy", "b1.mass_me", "A", *((GAP,) if kane_first else ())},
        }
        moves = [
            (f"band {k} alone", {"fermi_energy": e[0], offset: e[1]}, holds[k])
            for k, e in starts.items()
        ]
        found: list[EngineFit] = []
        for label, moved, held in moves:
            free = [name for name in self.free if name not in held]
            if not free:
                continue
            subset = _EngineFit(
                self.request,
                self.mode,
                self.scattering,
                self.start | moved,
                free,
                {name: self.bounds[name] for name in free},
                self.data,
            )
            subset.label = label
            found.append(subset)
        return found

    def issues(self, values: Mapping[str, float]) -> tuple[str, ...]:
        fitted = GAP in self.free
        issues = with_fitted_gap(
            _issues(
                composition_from(self.structure, values),
                max(float(t.max()) for t, _ in self.data.values()),
                self.request.extrapolated,
            ),
            fitted,
        )
        if fitted and PARABOLIC_PARTNER in issues:
            # A fitted E_K below the limit is still worth its own caution beside the partner's.
            issues = (*issues, GAP_FITTED_BELOW_BIPOLAR_LIMIT)
        return issues


__all__ = [
    "ALGORITHM",
    "MODEL_ID",
    "UNCONFIRMED_WEIGHT",
    "KaneParabolicModel",
    "composition_from",
    "describe_kane_parabolic",
]

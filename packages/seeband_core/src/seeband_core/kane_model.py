"""Single Kane band (SKB) behind the model interface (P37, #283).

The physics is `kane_band`; this module gives it a description, curves, a band diagram and a fit
on `fit-engine-v1`, the same engine, error model, multistart, live iterations and identifiability
report as SPB, DPB and TPB.

Parameters are SPB's, with SPB's units, scales and carrier-branch rules, plus the Kane gap E_K:
- `band_mass`: signed band-edge density-of-states mass in mₑ, −1 valence band, +1 conduction band.
  As in SPB its size enters only n and R_H, so it is fitted only with Hall data.
- `fermi_energy`: the 0 K Fermi energy from the band edge, in K, on the mass's branch.
- `A`: the acoustic conductivity amplitude, the same scale as SPB's: SKB at E_K → ∞ is SPB.
- `kane_gap_ev`: the Kane gap E_K in eV. Held at the researcher's value by default (a gap from
  optics or the literature), as Lin and Liu take it; freed, it is fitted within 0.02–5 eV and the
  identifiability report says whether the data determine it (the project owner, 2026-12-10).

Scattering is acoustic phonons only: Lin and Liu derive no other rate for a Kane band, and the rate
assumes equal deformation potentials of the two Kane-coupled bands, Ξ_v/Ξ_c = 1 (#283). As E_K → ∞
refusing the other mechanisms is a choice of scope, not physics.
"""

import dataclasses
from collections.abc import Mapping
from math import isfinite

import numpy as np

from seeband_core import (
    derived_curves,
    diagram_window,
    fit_warnings,
    kane_band,
    parameter_meanings,
)
from seeband_core import math_module as mm
from seeband_core.band_models import (
    LORENZ_CURVE,
    LORENZ_LIMIT_CURVES,
    THERMAL_SOMMERFELD_CURVE,
    lorenz_limit_curves,
)
from seeband_core.derived_curves import DERIVED_KINDS
from seeband_core.engine_fit import ALGORITHM as ENGINE_ALGORITHM
from seeband_core.engine_fit import CallbackFailed, EngineFit, check_engine_options
from seeband_core.fit_engine import OutsideDomain
from seeband_core.fit_module import branch_bounds
from seeband_core.model_descriptions import load_desktop_descriptions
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
from seeband_core.two_step_fit import WHOLE_FIT, StepOptions
from seeband_core.verified_fit import SPB_FERMI_ENERGY_FLOOR_K, SPB_MASS_FLOOR_ME

MODEL_ID = "skb"
ALGORITHM: FitAlgorithm = ENGINE_ALGORITHM
SCATTERING = ("acPh",)
GAP = "kane_gap_ev"
# The default fit bounds of a freed E_K, in eV: from narrow-gap semiconductors (InSb ≈ 0.17 eV,
# PbTe ≈ 0.3 eV at 300 K, Bi₂Te₃ ≈ 0.15 eV) up to where the band is parabolic over any measured
# window. A numerical search preset in log space, editable, not a range of any sample.
GAP_BOUNDS = Bounds(0.02, 5.0)
# The wide exploration preset (P31, #261) of E_K, a numerical allowance for a first look: from a
# gap of a few meV to one where any measured window sees a parabolic band.
GAP_EXPLORATION = Bounds(0.005, 20.0)
# One band has no carriers across E_K, so a gap within a few k_B·T of the highest temperature
# leaves out the bipolar conduction it must carry. Bipolar terms are negligible only above about
# 6–10 k_B·T (Gibbs, Kim, Wang and Snyder, Appl. Phys. Lett. 106 (2015), doi:10.1063/1.4905922;
# Pei et al., Energy Environ. Sci. 5, 7963 (2012), use SKB for n-PbTe, E_K ≈ 0.3 eV, only below
# about 600 K). The flag uses the lower end, 6 k_B·T_max (the project owner, 2026-12-12 and
# 2026-12-13): two equal-mass parabolic bands at 6 k_B·T lose under 2 % of S at η ≥ 0 (degenerate
# samples, where SKB is used), but 7 % at η = −1, 25 % with a minority band four times heavier,
# and all of S at η = −3, midgap (physics reviews, PRs 376 and 386). A lightly doped sample at
# 6–10 k_B·T_max is therefore not flagged although carriers across the gap can matter; the data
# check `data_suggest_bipolar` covers part of that case. At 10 k_B·T every n-PbTe/PbSe fit held
# at a literature gap of 0.30–0.36 eV was flagged. It is a rough guide: the real minority gap can
# also differ from E_K. The Kane dispersion itself has no such limit, so the bounds of E_K stay a
# search range.
BIPOLAR_GAP_THERMAL_ENERGIES = 6.0
GAP_BELOW_BIPOLAR_LIMIT = "kane_gap_below_bipolar_limit"
# The same, where the fit set E_K: a lower E_K steepens S(T) and r_H(T), so a free gap can
# take up a mass or gap that rises with temperature, which the model holds fixed, and the fitted
# value need not be the real gap (blind PbTe test, 2026-12-12: a free E_K fell to 0.02–0.17 eV
# against about 0.3 eV in the literature). It cannot take up carriers across the gap, which
# flatten S and lower ρ and |R_H| (physics review, PR 381).
GAP_FITTED_BELOW_BIPOLAR_LIMIT = "kane_gap_fitted_below_bipolar_limit"
_MODES: dict[str, tuple[str, tuple[Quantity, ...]]] = {
    "skb_s": ("spb_s", ("seebeck",)),
    "skb_s_rho": ("spb_s_rho", ("seebeck", "resistivity")),
    "skb_s_rho_rh": ("spb_s_rho_rh", ("seebeck", "resistivity", "hall")),
}
_QUANTITY_KEYS: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
_FIT_KINDS: tuple[CurveKind, ...] = (
    "measured",
    "chemical_potential",
    "electrical_conductivity",
    "thermal_conductivity",
    "lorenz_number",
)
_S_ONLY_KINDS: tuple[CurveKind, ...] = ("measured", "chemical_potential")
_SINGLE_BAND: tuple[UnavailableCurve, ...] = (
    UnavailableCurve("seebeck", "same_as_measured"),
    UnavailableCurve("seebeck_by_band", "single_band"),
    UnavailableCurve("electrical_conductivity_by_band", "single_band"),
    UnavailableCurve("carrier_concentration_by_band", "single_band"),
)
_NEEDS_RESISTIVITY: tuple[UnavailableCurve, ...] = (
    UnavailableCurve("electrical_conductivity", "needs_resistivity"),
    UnavailableCurve("thermal_conductivity", "needs_resistivity"),
    UnavailableCurve("lorenz_number", "needs_resistivity"),
    UnavailableCurve("power_factor", "needs_resistivity"),
)
_MEANINGS = {
    "band_mass": "band-edge density-of-states mass; the sign sets the carrier type",
    "fermi_energy": "Fermi energy at T = 0 from the band edge",
    "A": parameter_meanings.KANE_A,
}


def _gap_spec() -> ParameterSpec:
    return ParameterSpec(
        name=GAP,
        meaning="Kane gap E_K of the dispersion E(1 + E/E_K) = ħ²k²/2m",
        unit="eV",
        role="fitted",
        scattering=SCATTERING,
        value_range=ValueRange(0.01, 10, 0.01, 0.3),
        display_scale=1,
        fit_scale=1,
        calc_scale=1,
        fit_bounds=GAP_BOUNDS,
        bounds_editable=True,
        exploration_bounds=GAP_EXPLORATION,
        held_by_default=True,
    )


def gap_below_bipolar_limit(gap_ev: float, max_temperature_k: float) -> bool:
    """Whether E_K is below 6 k_B·T_max, where the band across the gap would carry carriers."""
    return gap_ev * kane_band.KANE_GAP_K_PER_EV < BIPOLAR_GAP_THERMAL_ENERGIES * max_temperature_k


# With acoustic phonons alone the nondegenerate Kane Hall factor grows with ε = k_BT/E_K, about
# linearly near 2 and as 3.2ε² for ε ≫ 1 (Ravich (A.5); Askerov (15.4)), and passes 2 at
# E_K ≈ 4.5 k_BT, inside the 6 k_BT
# cautions. It is the model's exact value, not clipped: clipping would break R_H's tie to S and σ.
_HALL_FACTOR_NOTE = (
    "With acoustic phonons alone the Kane band's Hall factor also grows with k_B·T/E_K and "
    "passes 2 below about 4.5 k_B·T. That comes from the few carriers near the band edge, where "
    "impurity and polar optical scattering, left out here, dominate: treat r_H above 2, and the "
    "carrier density from R_H, as unreliable."
)


def bipolar_issue(mode_ids: tuple[str, ...], curve_kinds: tuple[CurveKind, ...]) -> KnownIssue:
    return KnownIssue(
        id=GAP_BELOW_BIPOLAR_LIMIT,
        severity="caution",
        fixed_by="#312",
        fit_modes=mode_ids,
        curve_kinds=curve_kinds,
        affects_fit=True,
        explanation="E_K is below 6 k_B·T at the highest temperature. Carriers across the Kane "
        "gap, which the model leaves out, may then change S, ρ and R_H (bipolar conduction, "
        "#312). How much depends on doping: strongly in lightly doped samples, little in "
        "degenerate ones, and not at all if E_K is not the gap the minority carriers cross. "
        + _HALL_FACTOR_NOTE,
    )


def fitted_bipolar_issue(
    mode_ids: tuple[str, ...], curve_kinds: tuple[CurveKind, ...]
) -> KnownIssue:
    return KnownIssue(
        id=GAP_FITTED_BELOW_BIPOLAR_LIMIT,
        severity="caution",
        fixed_by=fit_warnings.CHECKS_ISSUE,
        fit_modes=mode_ids,
        curve_kinds=curve_kinds,
        affects_fit=True,
        explanation="The fit set E_K below 6 k_B·T at the highest temperature. A free E_K there "
        "can take up a mass or gap that changes with temperature, which the model holds fixed, so "
        "the fitted value need not be the real gap; carriers across the gap matter too, and only a "
        "band of the other type near the Kane band holds them. " + _HALL_FACTOR_NOTE,
    )


def with_fitted_gap(issues: tuple[str, ...], fitted: bool) -> tuple[str, ...]:
    """`issues`, with the bipolar caution of a fitted E_K in place of a held one's when `fitted`."""
    if not fitted:
        return issues
    return tuple(
        GAP_FITTED_BELOW_BIPOLAR_LIMIT if i == GAP_BELOW_BIPOLAR_LIMIT else i for i in issues
    )


def _parameters(spb_mode: FitMode) -> tuple[ParameterSpec, ...]:
    """SPB's acoustic parameters, with their units, scales and bounds, and the Kane gap."""
    specs = []
    for spec in spb_mode.parameters:
        if "acPh" not in spec.scattering:
            continue
        meaning = spec.meaning if spec.role == "fixed" else _MEANINGS.get(spec.name, spec.meaning)
        specs.append(dataclasses.replace(spec, scattering=SCATTERING, meaning=meaning))
    specs.append(_gap_spec())
    return tuple(specs)


def describe_kane_band() -> ModelDescription:
    spb = load_desktop_descriptions()["spb"]
    modes = []
    issues = (
        bipolar_issue(tuple(_MODES), _FIT_KINDS),
        fitted_bipolar_issue(tuple(_MODES), _FIT_KINDS),
    )
    for mode_id, (spb_id, quantities) in _MODES.items():
        only_s = quantities == ("seebeck",)
        modes.append(
            FitMode(
                id=mode_id,
                quantities=quantities,
                parameters=_parameters(spb.fit_mode(spb_id)),
                scattering=SCATTERING,
                default_scattering="acPh",
                curve_kinds=(_S_ONLY_KINDS if only_s else (*_FIT_KINDS, "power_factor"))
                + (("hall_mobility",) if "hall" in quantities else ()),
                unavailable_curves=_SINGLE_BAND
                + (_NEEDS_RESISTIVITY if only_s else ())
                # σ_E0 and μ_w are defined for a parabolic band, not a Kane band.
                + (UnavailableCurve("weighted_mobility", "kane_band"),)
                + (
                    ()
                    if "hall" in quantities
                    else (UnavailableCurve("hall_mobility", "needs_hall"),)
                ),
                known_issues=issues + fit_warnings.declared((mode_id,), quantities, True),
            )
        )
    return ModelDescription(
        id=MODEL_ID,
        name="Single Kane band",
        fit_modes=tuple(modes),
        default_min_temperature_k=spb.default_min_temperature_k,
        default_max_temperature_k=spb.default_max_temperature_k,
        default_curve_points=spb.default_curve_points,
    )


class SkbModel:
    def __init__(self) -> None:
        self._description = describe_kane_band()

    def describe(self) -> ModelDescription:
        return self._description

    def _mode(self, mode_id: str, scattering: str | None) -> FitMode:
        fit_mode = self._description.fit_mode(mode_id)
        if scattering is not None and scattering not in SCATTERING:
            raise ValueError(
                f"The single Kane band has acoustic-phonon scattering only, not {scattering}: "
                "no other rate is derived for a Kane band here"
            )
        return fit_mode

    def calculate(self, request: CurveRequest) -> CurveResult:
        if request.kind in DERIVED_KINDS:
            return derived_curves.calculate(self, request)
        fit_mode = self._mode(request.fit_mode, request.scattering)
        if request.kind not in fit_mode.curve_kinds:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve {request.kind}")
        t = np.linspace(request.min_temperature_k, request.max_temperature_k, request.points)
        parameters = _with_amplitude(fit_mode, request.parameters)
        curves = kane_band.curves(t, parameters)
        issues = _issues(parameters[GAP], request.max_temperature_k, request.extrapolated)
        return CurveResult(t, _select(request.kind, fit_mode, curves, t, parameters[GAP]), issues)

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
        del band_structure
        fit_mode = self._mode(fit_mode_id, scattering)
        unknown = [q for q in quantities if q not in fit_mode.quantities]
        if unknown:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve for {unknown}")
        grid = np.unique(np.asarray(temperatures_k, dtype=float))
        curves = kane_band.curves(grid, _with_amplitude(fit_mode, parameters))
        index = np.searchsorted(grid, temperatures_k)
        return {q: curves[_QUANTITY_KEYS[q]][index] for q in quantities}

    def band_diagram(self, request: BandDiagramRequest) -> BandDiagramResult:
        """E(k) of the Kane band and the 0 K Fermi energy. Without Hall data only the mass's sign is
        set by the data, so the curvature takes |m| = mₑ, as SPB's diagram does."""
        fit_mode = self._mode(request.fit_mode, None)
        mass = float(request.parameters["band_mass"])
        gap = float(request.parameters[GAP])
        fermi = float(request.parameters["fermi_energy"])
        reference_mass_assumed = "hall" not in fit_mode.quantities
        if reference_mass_assumed:
            mass = float(np.sign(mass)) or 1.0
        if mass == 0 or not gap > 0:
            raise ValueError("The band diagram needs a nonzero mass and a positive Kane gap")
        levels = [0.0, fermi]
        extent = diagram_window.wavevector_extent_per_m(
            levels, [mass], gap * kane_band.KANE_GAP_K_PER_EV
        )
        k = extent * np.linspace(-1.0, 1.0, 101)
        energy = kane_band.dispersion_k(k, mass, gap)
        if not np.all(np.isfinite(energy)):
            raise ValueError("Band diagram geometry is outside the finite numerical range")
        return BandDiagramResult(
            k * 1e-9,
            {"band_1_energy_k": energy, "fermi_energy_k": np.full_like(k, fermi)},
            reference_mass_assumed=reference_mass_assumed,
            energy_window_k=diagram_window.energy_window_k(levels),
        )

    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        """One fit on fit-engine-v1; `on_iteration` hears of iterations as `EngineFit.run` says.
        `band_parameters_from` "seebeck" fits S + ρ (+ R_H) in two steps
        (`two_step_fit.fit_in_two_steps`)."""
        if request.band_parameters_from == "nested":
            from seeband_core.nested_band_fit import NESTED_REFUSAL

            raise ValueError(NESTED_REFUSAL)
        if request.band_parameters_from == "seebeck":
            from seeband_core import two_step_fit

            fit_mode = self._mode(request.fit_mode, request.scattering)
            if request.algorithm != ENGINE_ALGORITHM or not two_step_fit.two_step_mode(fit_mode.id):
                raise ValueError(two_step_fit.TWO_STEP_REFUSAL)
            joint = dataclasses.replace(request, band_parameters_from="joint")
            return two_step_fit.fit_in_two_steps(
                request,
                fit_mode.id,
                [spec.name for spec in fit_mode.parameters if spec.role == "fitted"],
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
        if request.algorithm != ALGORITHM:
            raise ValueError("The single Kane band fits with fit-engine-v1 only")
        fit_mode = self._mode(request.fit_mode, request.scattering)
        declared = {spec.name: spec for spec in fit_mode.parameters}
        start = dict(request.start)
        missing = [name for name in declared if name not in start]
        if missing:
            raise ValueError(f"Start values are missing for {missing}")
        unknown = [name for name in start if name not in declared]
        if unknown:
            raise ValueError(f"Fit mode {fit_mode.id} has no parameters {unknown}")
        fitted = [name for name, spec in declared.items() if spec.role == "fitted"]
        not_fitted = sorted(set(request.held) - set(fitted))
        if not_fitted:
            raise ValueError(f"Fit mode {fit_mode.id} does not fit parameters {not_fitted}")
        free = [name for name in fitted if name not in request.held]
        if not free:
            raise ValueError("Every fitted parameter is held")
        for name in request.bounds:
            if name not in fitted:
                raise ValueError(f"Fit mode {fit_mode.id} does not fit a parameter {name}")
        kane_band.check_parameters(start["band_mass"], start["fermi_energy"], start[GAP])
        bounds: dict[str, Bounds] = {}
        for name in free:
            limits = request.bounds.get(name, declared[name].fit_bounds)
            if limits is None:
                raise ValueError(f"Choose fit bounds for {name}")
            if not (isfinite(limits.lower) and isfinite(limits.upper)):
                raise ValueError(f"The bounds of {name} must be finite")
            if not limits.lower < limits.upper:
                raise ValueError(f"The lower bound of {name} must be below its upper bound")
            if not limits.lower <= start[name] <= limits.upper:
                raise ValueError(f"The start value of {name} must lie within its bounds")
            bounds[name] = _on_branch(name, limits, start)
        if "A" in bounds and bounds["A"].lower <= 0 or GAP in bounds and bounds[GAP].lower <= 0:
            raise ValueError("Use positive bounds for A and the Kane gap")
        for quantity in fit_mode.quantities:
            if quantity not in request.measurements:
                raise ValueError(f"Fit mode {fit_mode.id} needs {quantity} measurements")
        check_engine_options(request, fit_mode.quantities)
        data = {}
        for q in fit_mode.quantities if step.quantities is None else step.quantities:
            m = request.measurements[q]
            order = np.argsort(m.temperature_k, kind="stable")
            data[q] = (
                np.asarray(m.temperature_k, dtype=float)[order],
                np.asarray(m.values, dtype=float)[order],
            )
        try:
            fit = _SkbEngineFit(request, fit_mode, "acPh", start, free, bounds, data)
            step.apply(fit)
            return fit.run(on_iteration)
        except CallbackFailed as failed:
            raise failed.error from None


def _on_branch(name: str, limits: Bounds, start: Mapping[str, float]) -> Bounds:
    """The mass keeps its start's sign, and E_F the mass's branch, each at least SPB's floor from
    0, as SPB's carrier-branch rule (`verified_fit`) keeps them."""
    if name == "band_mass":
        return Bounds(*branch_bounds(limits.lower, limits.upper, start[name], SPB_MASS_FLOOR_ME))
    if name == "fermi_energy":
        return Bounds(
            *branch_bounds(limits.lower, limits.upper, start[name], SPB_FERMI_ENERGY_FLOOR_K)
        )
    return limits


def _issues(gap_ev: float, max_temperature_k: float, extrapolated: bool) -> tuple[str, ...]:
    issues = [GAP_BELOW_BIPOLAR_LIMIT] if gap_below_bipolar_limit(gap_ev, max_temperature_k) else []
    if extrapolated:
        issues.append("interpolation_extrapolates")
    return tuple(issues)


def _with_amplitude(fit_mode: FitMode, parameters: Mapping[str, float]) -> dict[str, float]:
    """Core-unit parameters, without A in S alone, where σ is not part of the mode."""
    names = ("band_mass", "fermi_energy", GAP) + (
        ("A",) if "resistivity" in fit_mode.quantities else ()
    )
    missing = [name for name in names if name not in parameters]
    if missing:
        raise ValueError(f"Missing parameters {missing}")
    return {name: float(parameters[name]) for name in names}


def _select(
    kind: CurveKind,
    fit_mode: FitMode,
    curves: Mapping[str, np.ndarray],
    t: np.ndarray,
    gap_ev: float,
) -> dict[str, np.ndarray]:
    if kind == "measured":
        return {_QUANTITY_KEYS[q]: curves[_QUANTITY_KEYS[q]] for q in fit_mode.quantities}
    if kind == "chemical_potential":
        return {"chemical_potential_k": curves["chemical_potential_k"]}
    if kind == "electrical_conductivity":
        return {"electrical_conductivity_s_per_m": curves["electrical_conductivity_s_per_m"]}
    if kind == "thermal_conductivity":
        sigma_t = curves["electrical_conductivity_s_per_m"] * t
        sommerfeld = lorenz_limit_curves(t, None)[LORENZ_LIMIT_CURVES[0]]
        return {
            "thermal_conductivity_w_per_m_k": curves["electronic_thermal_conductivity_w_per_m_k"],
            THERMAL_SOMMERFELD_CURVE: sommerfeld * sigma_t,
        }
    if kind == "lorenz_number":
        # The Sommerfeld value holds for any band. The nondegenerate limit of a Kane band falls
        # from the parabolic 2(k_B/e)² as ε = k_BT/E_K grows, so it depends on T and on E_K.
        limits = lorenz_limit_curves(t, "acPh")
        eps = t / (gap_ev * kane_band.KANE_GAP_K_PER_EV)
        limits[LORENZ_LIMIT_CURVES[1]] = kane_band.nondegenerate_lorenz(eps) * (mm.kB / mm.e) ** 2
        return {LORENZ_CURVE: curves["lorenz_w_ohm_per_k2"]} | limits
    raise ValueError(f"Unknown curve kind {kind}")


class _SkbEngineFit(EngineFit):
    """SKB as a `fit_engine.FitProblem`; `EngineFit` makes the result."""

    energies = ("fermi_energy",)
    single_band = True
    # μ(T) is solved to 1e-13 in ln n and the quadrature is exact to about 1e-12.
    fine_tolerance = 1e-10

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
        self.grid = np.unique(np.concatenate([t for t, _ in data.values()]))
        self.index = {q: np.searchsorted(self.grid, t) for q, (t, _) in data.items()}
        self._last_eta: dict[bytes, np.ndarray] = {}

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
        key = grid.tobytes()
        try:
            with np.errstate(all="ignore"):
                curves = kane_band.curves(
                    grid, _with_amplitude(self.mode, values), self._last_eta.get(key)
                )
        except (kane_band.KaneDomainError, mm.ChemicalPotentialError, FloatingPointError) as error:
            raise OutsideDomain from error
        if len(self._last_eta) >= 8 and key not in self._last_eta:
            self._last_eta.pop(next(iter(self._last_eta)))
        self._last_eta[key] = curves["reduced_fermi_level"]
        out: dict[Quantity, np.ndarray] = {}
        for q in self.data:
            prediction = np.asarray(curves[_QUANTITY_KEYS[q]], dtype=float)[index[q]]
            if not np.isfinite(prediction).all():
                raise OutsideDomain
            out[q] = prediction
        return out

    def issues(self, values: Mapping[str, float]) -> tuple[str, ...]:
        return with_fitted_gap(
            _issues(float(values[GAP]), float(self.grid[-1]), self.request.extrapolated),
            GAP in self.free,
        )


__all__ = [
    "GAP",
    "GAP_BELOW_BIPOLAR_LIMIT",
    "GAP_FITTED_BELOW_BIPOLAR_LIMIT",
    "GAP_BOUNDS",
    "MODEL_ID",
    "SkbModel",
    "bipolar_issue",
    "describe_kane_band",
    "fitted_bipolar_issue",
    "gap_below_bipolar_limit",
    "with_fitted_gap",
]

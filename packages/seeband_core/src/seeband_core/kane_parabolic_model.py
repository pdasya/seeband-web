"""One Kane band and one parabolic band (KPB, #284) behind the model interface.

The forward model is `band_composition` with one Kane band (Lin and Liu 2022, K = Ξ_v/Ξ_c = 1).
The weight is the constant channel factor b₂ of explicit DPB and TPB, σᵢ = A·(Nᵢ/N₁)(bᵢ/Mᵢ)·Tᵢ
with T = 3J₀ for the Kane band and F₀ for the parabolic one. With Ξ_v = Ξ_c the parabolic
prefactor σ_E0 ∝ N·C_l/(m·Ξ²) holds, so b₂ = (Ξ₁/Ξ₂)², as in Chasapis et al. (PbSe, PRB 91,
085207 (2015)), with m the inertial mass, equal to the mass here only for isotropic valleys (the
L valleys of PbSe and PbTe are not). Chasapis et al. refitted the conductivity ratio at every
temperature, which a constant b₂ cannot follow. No physicist has confirmed this for this code. On
p-PbSe no constant weight reproduced the high-temperature Hall downturn (#284), so a poor fit
there is a valid result. Acoustic phonons only, as the Kane rate is derived for them alone.

The band offset takes a held temperature slope (`BandStructure`), as for the L and Σ bands of the
lead chalcogenides. A fit never changes it: with one slope for another, m₂/m₁ and b₂ trade against
it at nearly the same χ², so an error in the slope passes into m₂/m₁.
"""

import dataclasses
from collections.abc import Mapping
from math import isfinite

import numpy as np

from seeband_core import (
    band_filling,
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
    ParabolicBand,
    fermi_energy_in_gap,
    lone_band_starts,
    out_of_reach_at_every_temperature,
)
from seeband_core.band_filling import FERMI_ENERGY_IN_GAP
from seeband_core.composition_model import CompositionEngineFit, CompositionModel
from seeband_core.engine_result import ALGORITHM as ENGINE_ALGORITHM
from seeband_core.engine_result import EngineFit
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
    offset_slope_of,
)
from seeband_core.model_scales import (
    AMPLITUDE_BOUNDS,
    BOLTZMANN_EV_PER_K,
    ENERGY_DISPLAY_UNIT,
)

MODEL_ID = "kpb"
ALGORITHM: FitAlgorithm = ENGINE_ALGORITHM
BANDS = 2
SCATTERING = ("acPh", "acPhGB")
_MODE_KEYS = {"kpb_s": "s", "kpb_s_rho": "s_rho", "kpb_s_rho_rh": "s_rho_hall"}
_OFFSET = "b2.edge_offset_k"
UNCONFIRMED_WEIGHT = "kane_parabolic_weight_unconfirmed"
# E_K below 6 k_B·T_max with a parabolic band of the other type: the carriers across the gap are
# in the model, but in a parabolic band.
PARABOLIC_PARTNER = "kane_parabolic_partner_band"
# E_K in k_B·T from which on the partner band must be near (`_partner_near`).
PARTNER_GAP_THERMAL_ENERGIES = 5.0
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
            Bounds(0.1, 10),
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
                edge_slope_k_per_k=0.0 if i == 0 else structure.band_offset_slope_k_per_k,
            )
        )
    excess = structure.net_electron_density_per_m3
    if excess is None:
        fermi_energy_k, mu_300_k = band_filling.composition_filling(parameters)
    elif {band_filling.FERMI_ENERGY, band_filling.POTENTIAL} & set(parameters):
        raise ValueError("Give either n − p or a level that sets it")
    else:
        fermi_energy_k = mu_300_k = None
    return BandComposition(
        tuple(bands),
        fermi_energy_k,
        value("b1.mass_me"),
        value(grain_boundary.GB_RATIO, 0.0),
        value(grain_boundary.GB_BARRIER, 0.0),
        mu_300_k,
        excess,
    )


def _partner_near(
    composition: BandComposition, min_temperature_k: float, max_temperature_k: float
) -> bool:
    """Whether the parabolic band is of the other type and its edge within 6 k_B·T of the Kane
    band's (or past it), so that it holds the carriers across a small gap. The model does not tie
    that edge to E_K: a far partner leaves the band across the Kane gap out, as one type does.

    It must do so from the temperature where E_K is 5 k_B·T, or the lowest of the range if that is
    higher, up to the highest: near at the highest alone, it can still be far where carriers across
    E_K already matter. The start at 5 k_B·T, not 6, leaves room for an edge up to 1.2 E_K, where
    the range reaches that low. With masses of 0.1 mₑ, 10¹⁸ cm⁻³ and E_K of 0.2 eV or more, two
    thirds or more of the change of S that an edge at E_K gives is then in the model; it is less
    for a smaller E_K, lighter bands or more carriers."""
    if len({band.type for band in composition.bands}) < 2:
        return False
    kane = next(i for i, band in enumerate(composition.bands) if band.kane)
    start = composition.bands[kane].kane_gap_ev / (
        PARTNER_GAP_THERMAL_ENERGIES * BOLTZMANN_EV_PER_K
    )
    # Edges and limit are linear in T, so the two ends decide.
    t = np.array([min(max(min_temperature_k, start), max_temperature_k), max_temperature_k])
    edges = composition.edges_at(t)
    gap_k = composition.signs[kane] * (edges[:, kane] - edges[:, 1 - kane])
    return bool(np.all(gap_k < BIPOLAR_GAP_THERMAL_ENERGIES * t))


def _issues(
    composition: BandComposition,
    min_temperature_k: float,
    max_temperature_k: float,
    extrapolated: bool = False,
) -> tuple[str, ...]:
    issues = [UNCONFIRMED_WEIGHT]
    if fermi_energy_in_gap(composition):
        issues.append(FERMI_ENERGY_IN_GAP)
    kane = next(band for band in composition.bands if band.kane)
    if gap_below_bipolar_limit(kane.kane_gap_ev, max_temperature_k):
        issues.append(
            PARABOLIC_PARTNER
            if _partner_near(composition, min_temperature_k, max_temperature_k)
            else GAP_BELOW_BIPOLAR_LIMIT
        )
    if extrapolated:
        issues.append("interpolation_extrapolates")
    return tuple(issues)


def _amplitude(parameters: Mapping[str, float]) -> float:
    return float(parameters.get("A", 1.0))


class KaneParabolicModel(CompositionModel):
    mode_keys = _MODE_KEYS

    def __init__(self) -> None:
        self._description = describe_kane_parabolic()
        self.engine_fit = _EngineFit

    def composition(
        self, structure: BandStructure | None, parameters: Mapping[str, float]
    ) -> BandComposition:
        return composition_from(structure, parameters)

    def amplitude(self, scattering: str, parameters: Mapping[str, float]) -> float:
        return _amplitude(parameters)

    def scattering_refusal(self, mode_id: str, scattering: str | None) -> str:
        return (
            "A Kane band has acoustic-phonon scattering only, with or without grain"
            f" boundaries, not {scattering}"
        )

    def curve_issues(
        self, composition: BandComposition, t: np.ndarray, request: CurveRequest
    ) -> tuple[str, ...]:
        return _issues(
            composition,
            request.min_temperature_k,
            request.max_temperature_k,
            request.extrapolated,
        )

    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        structure = request.band_structure
        if structure is not None and structure.net_electron_density_per_m3 is not None:
            raise ValueError("A Kane + parabolic fit takes the chemical potential at 300 K")
        result = super().fit(request, on_iteration)
        if structure is None or (
            structure.band_offset_slope_ev_per_k == 0
            and structure.band_offset_slope_status == "unknown"
        ):
            return result
        return dataclasses.replace(result, band_offset_slope=offset_slope_of(structure))

    def fit_nested(
        self, request: FitRequest, mode_id: str, on_iteration: IterationCallback | None
    ) -> FitResult:
        from seeband_core.nested_three_band_fit import fit_nested_kane_parabolic

        return fit_nested_kane_parabolic(request, mode_id, self.fit, on_iteration)

    def check_algorithm(self, request: FitRequest) -> None:
        if request.algorithm != ENGINE_ALGORITHM:
            raise ValueError("Kane and parabolic bands fit with fit-engine-v1 only")

    def band_diagram(self, request: BandDiagramRequest) -> BandDiagramResult:
        fit_mode = self._description.fit_mode(request.fit_mode)
        composition = composition_from(request.band_structure, request.parameters)
        edges, signs, masses = composition.edges_k, composition.signs, composition.masses_me
        level = composition.level_k
        levels = [*map(float, edges), level]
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
        name = "fermi_energy_k" if composition.mu_300_k is None else "mu_300_k"
        curves[name] = np.full_like(k, level)
        return BandDiagramResult(
            k * 10.0,
            curves,
            reference_mass_assumed="hall" not in fit_mode.quantities,
            energy_window_k=diagram_window.energy_window_k(levels),
        )


class _EngineFit(CompositionEngineFit):
    energies = ("fermi_energy", "mu_300_k", _OFFSET)
    mode_keys = _MODE_KEYS
    # The Kane quadrature and the Newton μ(T) agree with the exact curves to about 1e-10.
    fine_tolerance = 1e-9

    def composition(self, values: Mapping[str, float]) -> BandComposition:
        return composition_from(self.structure, values)

    def amplitude(self, values: Mapping[str, float]) -> float:
        return _amplitude(values)

    def distant_offsets(self, values: Mapping[str, float]) -> dict[str, float]:
        composition = composition_from(self.structure, values)
        far = self.distant(composition)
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
        # Band 1's edge is the zero of the level and the offset: moving it further out moves both by
        # the same amount. If the curves do not see that move, every parameter measured from band 1
        # is not determined.
        energies = (self.level, _OFFSET)
        if not all(name in self.free for name in energies):
            return []
        composition = composition_from(self.structure, values)
        far = self.distant(composition)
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
        names = tuple(n for n in (*energies, *relative) if n in self.free)
        return [(names, {n: float(values[n]) + shift for n in energies})]

    def subsets(self) -> list[EngineFit]:
        # Each band alone, so that the fit has a start where it can do without the other band
        # (`lone_band_starts`); band 1, the energy zero, goes out of reach by moving the level
        # and band 2's edge together.
        assert self.structure is not None
        offset = "b2.edge_offset_k"
        if offset not in self.free:
            return []
        kane_first = self.structure.shapes[0] == "kane"
        s1, s2 = (1.0 if t == "cb" else -1.0 for t in self.structure.types)
        limits = self.bounds[offset]
        fermi_limits = self.bounds.get(self.level) if self.level in self.free else None
        starts = lone_band_starts(
            (s1, s2),
            float(self.start[self.level]),
            float(self.start[offset]),
            None if fermi_limits is None else (fermi_limits.lower, fermi_limits.upper),
            (limits.lower, limits.upper),
            self.energy_floor,
            level_is_potential=self.level == "mu_300_k",
        )
        if self.structure.band_offset_slope_ev_per_k != 0:
            starts = out_of_reach_at_every_temperature(
                (s1, s2),
                starts,
                self.structure.band_offset_shift_k(self.grid),
                None if fermi_limits is None else (fermi_limits.lower, fermi_limits.upper),
                (limits.lower, limits.upper),
                self.energy_floor,
            )
        holds = {
            1: {offset, "b2.mass_ratio", "b2.weight", *(() if kane_first else (GAP,))},
            2: {self.level, "b1.mass_me", "A", *((GAP,) if kane_first else ())},
        }
        moves = [
            (f"band {k} alone", {self.level: e[0], offset: e[1]}, holds[k])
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
                float(self.grid.min()),
                float(self.grid.max()),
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

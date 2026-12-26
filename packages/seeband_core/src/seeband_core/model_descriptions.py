"""Build the SPB and DPB descriptions from the table of desktop modes."""

import json
from dataclasses import replace
from functools import cache
from importlib import resources
from typing import Any

from seeband_core import fit_warnings, grain_boundary, parameter_meanings
from seeband_core.known_issues import issues_for_mode
from seeband_core.model_interface import (
    Bounds,
    CurveKind,
    Degeneracy,
    ExplicitBands,
    FitMode,
    FitStage,
    ModelDescription,
    ParameterSpec,
    Quantity,
    UnavailableCurve,
    ValueRange,
)
from seeband_core.model_scales import (
    AMPLITUDE_BOUNDS,
    BOLTZMANN_EV_PER_K,
    ENERGY_DISPLAY_STEP_EV,
    ENERGY_DISPLAY_UNIT,
    IONIZED_WEIGHT_BOUNDS,
)

MODEL_NAMES = {"SPB": "Single parabolic band", "DPB": "Double parabolic band"}
MODELS_WITH_INITIAL_GUESS = ("SPB", "DPB")
FIT_MODE_QUANTITIES: dict[str, tuple[Quantity, ...]] = {
    "S": ("seebeck",),
    "S+rho": ("seebeck", "resistivity"),
    "S+rho+R_H": ("seebeck", "resistivity", "hall"),
}
# The curves of each mode: the main curve, and those of the desktop's additional graphs windows.
_SPB_FIT_CURVES: tuple[CurveKind, ...] = (
    "measured",
    "chemical_potential",
    "electrical_conductivity",
    "thermal_conductivity",
    "lorenz_number",
    "power_factor",
    "weighted_mobility",
)
_DPB_FIT_CURVES: tuple[CurveKind, ...] = (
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
)
CURVE_KINDS: dict[str, tuple[CurveKind, ...]] = {
    "spb_s": ("measured", "chemical_potential"),
    "spb_s_rho": _SPB_FIT_CURVES,
    "spb_s_rho_rh": (*_SPB_FIT_CURVES, "hall_mobility"),
    "dpb_s": ("measured", "seebeck_by_band", "chemical_potential", "carrier_concentration_by_band"),
    "dpb_s_rho": _DPB_FIT_CURVES,
    "dpb_s_rho_rh": (*_DPB_FIT_CURVES, "hall_mobility"),
}
_Unavailable = tuple[tuple[CurveKind, str], ...]
_NEEDS_RESISTIVITY: _Unavailable = (
    ("electrical_conductivity", "needs_resistivity"),
    ("thermal_conductivity", "needs_resistivity"),
    # L = κ_e/(σT) needs both, and for two bands their weights, which only ρ gives.
    ("lorenz_number", "needs_resistivity"),
    # S²σ and σ_E0 take the amplitude A that only ρ gives.
    ("power_factor", "needs_resistivity"),
    ("weighted_mobility", "needs_resistivity"),
)
# μ_w is offered for the explicit DPB (`explicit_dpb_description`), which the app always uses; the
# legacy parameterization is left out by choice of scope, not because σ_E0 is unknown there.
_NEEDS_BAND_TYPES: _Unavailable = (("weighted_mobility", "needs_band_types"),)
# μ_H = σ|R_H| and the drift mobilities σᵢ/(e|nᵢ|) take R_H, and nᵢ the mass that only R_H sets.
_NEEDS_HALL: _Unavailable = (("hall_mobility", "needs_hall"),)
_SPB_UNAVAILABLE: _Unavailable = (
    ("seebeck", "same_as_measured"),
    ("seebeck_by_band", "single_band"),
    ("electrical_conductivity_by_band", "single_band"),
    ("carrier_concentration_by_band", "not_on_desktop"),
)
UNAVAILABLE_CURVES: dict[str, _Unavailable] = {
    "spb_s": (*_SPB_UNAVAILABLE, *_NEEDS_RESISTIVITY, *_NEEDS_HALL),
    "spb_s_rho": (*_SPB_UNAVAILABLE, *_NEEDS_HALL),
    "spb_s_rho_rh": _SPB_UNAVAILABLE,
    "dpb_s": (
        ("seebeck", "same_as_measured"),
        *_NEEDS_RESISTIVITY,
        ("electrical_conductivity_by_band", "needs_resistivity"),
        *_NEEDS_HALL,
    ),
    "dpb_s_rho": (*_NEEDS_HALL, *_NEEDS_BAND_TYPES),
    "dpb_s_rho_rh": _NEEDS_BAND_TYPES,
}
# The parameters of the solver runs, which `band_models` passes in this order.
SPB_SCATTERING = ("A", "C", "F")
DPB_BANDS = ("m_eff", "band_gap", "fermi_energy")
DPB_SCATTERING = ("A", "B", "C", "D", "F", "G")
# The solver runs of each mode, in the order of `fit_module`: an SPB fit runs each once, and a DPB
# fit with ρ repeats its S and ρ runs until they settle, and fits m1 to R_H after them.
STAGES: dict[str, tuple[FitStage, ...]] = {
    "spb_s": (FitStage("seebeck", ("fermi_energy",)),),
    "spb_s_rho": (
        FitStage("seebeck", ("fermi_energy",)),
        FitStage("resistivity", ("A", "C", "F")),
    ),
    "spb_s_rho_rh": (
        FitStage("seebeck", ("fermi_energy",)),
        FitStage("resistivity", ("A", "C", "F")),
        FitStage("hall", ("band_mass",)),
    ),
    "dpb_s": (FitStage("seebeck", DPB_BANDS),),
    "dpb_s_rho": (
        FitStage("seebeck", DPB_BANDS, repeats=True),
        FitStage("resistivity", ("A", "B", "C", "D", "F", "G"), repeats=True),
    ),
    "dpb_s_rho_rh": (
        FitStage("seebeck", DPB_BANDS, repeats=True),
        FitStage("resistivity", ("A", "B", "C", "D", "F", "G"), repeats=True),
        FitStage("hall", ("m1",)),
    ),
}
# With no Hall data, these use m1 = 1, so the size of n is not measured.
RELATIVE_CURVE_KINDS: dict[str, tuple[CurveKind, ...]] = {
    "dpb_s": ("carrier_concentration_by_band",),
    "dpb_s_rho": ("carrier_concentration_by_band",),
}


# Every parameter in K is an energy, which a user reads in eV. Temperatures are no parameters.
_ENERGY_DISPLAY: dict[str, Any] = {
    "display_unit": ENERGY_DISPLAY_UNIT,
    "display_factor": BOLTZMANN_EV_PER_K,
    "display_step": ENERGY_DISPLAY_STEP_EV,
}


# The desktop wording leaves out conventions that the web states. m₁ is the mass of one valley,
# not the total density-of-states mass N₁^(2/3)m₁ (PH-09). With S alone, the relative scattering
# prefactor is fixed at 1, so m₂/m₁ also sets band 2's weight (PH-10).
_AMPLITUDE_UNITS = {"A": "S/m", "F": "S/(m K)"}
_MODE_MEANINGS = {
    ("dpb_s", "m_eff"): (
        "single-valley mass ratio m₂/m₁, the sign sets the type of band 2. S alone assumes equal "
        "scattering prefactors, so the ratio also sets band 2's conductivity weight N₂/(N₁|m₂/m₁|)"
    ),
    ("dpb_s_rho", "m_eff"): "single-valley mass ratio m₂/m₁, the sign sets the type of band 2",
    ("dpb_s_rho_rh", "m_eff"): "single-valley mass ratio m₂/m₁, the sign sets the type of band 2",
    ("dpb_s_rho_rh", "m1"): (
        "single-valley mass |m₁| of band 1, not its density-of-states mass N₁^(2/3)|m₁|"
    ),
}


# The wide exploration preset, in core units. These are numerical allowances for a first look at a
# sample, not bounds for it: whether a parabolic band applies, what bounds suit the sample and how
# many valleys it has stay the researcher's judgment. Energies are given in eV and kept in K. The
# historical ±3000 K is ±0.25852 eV.
_EV_IN_K = 1 / BOLTZMANN_EV_PER_K
EXPLORATION_BOUNDS: dict[str, Bounds] = {
    # Signed band-edge separation: negative is an overlap only for a valence and a conduction band.
    "band_gap": Bounds(-5 * _EV_IN_K, 5 * _EV_IN_K),
    "band_offset_k": Bounds(-5 * _EV_IN_K, 5 * _EV_IN_K),
    "fermi_energy": Bounds(-8 * _EV_IN_K, 8 * _EV_IN_K),
    "mu_300_k": Bounds(-8 * _EV_IN_K, 8 * _EV_IN_K),
    # Magnitudes in m_e, on the branch of the start's sign for a signed mass.
    "band_mass": Bounds(0.005, 100),
    "m1": Bounds(0.005, 100),
    # A practical range of the mass ratio |R| = |m₂/m₁|.
    "m_eff": Bounds(0.001, 1000),
    "mass_ratio": Bounds(0.001, 1000),
    # The physical amplitude envelope; the exploration preset spans no more than physics allows.
    "A": AMPLITUDE_BOUNDS["A"],
    "F": AMPLITUDE_BOUNDS["F"],
    "B": Bounds(1e-4, 1e4),
    "G": Bounds(1e-4, 1e4),
}
# Signed masses, whose preset bounds the magnitude on the start's branch.
EXPLORATION_BY_BRANCH = frozenset({"band_mass", "m_eff"})


def with_exploration(spec: ParameterSpec) -> ParameterSpec:
    """The parameter with its exploration preset, where it has one.

    A fitted parameter gets it where its bounds may change, and a fixed one only as the SPB mass,
    whose typed value may then take either sign up to 100 mₑ.
    """
    bounds = EXPLORATION_BOUNDS.get(spec.name)
    offered = (spec.role == "fitted" and spec.bounds_editable) or (
        spec.role == "fixed" and spec.name == "band_mass"
    )
    return replace(
        spec,
        exploration_bounds=bounds if offered else None,
        exploration_by_branch=offered and bounds is not None and spec.name in EXPLORATION_BY_BRANCH,
    )


def _parameter(entry: dict[str, Any], mode_id: str = "") -> ParameterSpec:
    slider = entry["slider"]
    # The web bounds replace the desktop's where the table records a deviation, such as D1.
    bounds = entry.get("web_fit_bounds") or entry.get("default_fit_bounds")
    fit_scale = entry.get("web_fit_scale", entry["fit_scale"])
    # SPB A and F take a researcher's bounds as the other amplitudes do.
    editable = entry.get("editable", False) or entry["name"] in ("C", "A", "F")
    return with_exploration(
        ParameterSpec(
            name=entry["name"],
            # A, F, B, G, C and D take their texts by scattering law in `parameter_meanings`.
            meaning=_MODE_MEANINGS.get((mode_id, entry["name"]), entry["meaning"]),
            # The desktop table leaves the amplitudes' units unknown: σ = A·F₀ and σ = F·T·F₀.
            unit=_AMPLITUDE_UNITS.get(entry["name"], entry["unit"]),
            role=entry["role"],
            scattering=_with_grain_boundary_laws(
                tuple(entry["scattering"]) + (("ionized",) if "acPh" in entry["scattering"] else ())
            ),
            value_range=ValueRange(slider["min"], slider["max"], slider["step"], slider["default"]),
            # C is the actual dimensionless ratio, including SPB where the desktop
            # display divided the core value by 100. Stored core values stay unchanged.
            display_scale=fit_scale if entry["name"] == "C" else entry["display_scale"],
            fit_scale=fit_scale,
            calc_scale=entry["calc_scale"],
            fit_bounds=Bounds(bounds["lower"], bounds["upper"]) if bounds else None,
            bounds_editable=editable,
            **(_ENERGY_DISPLAY if entry["unit"] == "K" else {}),
        )
    )


def _with_grain_boundary_laws(scattering: tuple[str, ...]) -> tuple[str, ...]:
    """A parameter of acPh is one of acPhGB too, and one of acPhDis one of acPhDisGB."""
    added = tuple(
        law
        for law, base in grain_boundary.GB_BASE.items()
        if base in scattering and law not in scattering
    )
    return scattering + added


def _fit_mode(entry: dict[str, Any]) -> FitMode:
    scattering = entry["scattering"] or {}
    iteration = entry["iteration"]
    degeneracy = entry.get("degeneracy")
    # Grain boundaries (`grain_boundary`) act on ρ: SPB offers them in the modes with ρ. Legacy
    # DPB does not; explicit DPB adds them in `explicit_dpb_description`.
    grain = entry["model"] == "SPB" and entry["fit_mode"] != "S"
    mode = FitMode(
        id=entry["id"],
        quantities=FIT_MODE_QUANTITIES[entry["fit_mode"]],
        parameters=tuple(_parameter(parameter, entry["id"]) for parameter in entry["parameters"]),
        parameter_overrides=grain_boundary.parameter_overrides() if grain else (),
        scattering=("acPh", "dis", "acPhDis", "ionized")
        + (grain_boundary.GB_SCATTERING if grain else ()),
        default_scattering=scattering.get("default", "acPh"),
        iterative=iteration["kind"] == "iterative",
        max_iterations=iteration.get("max_iterations"),
        degeneracy=(
            Degeneracy(degeneracy["n1_default"], degeneracy["n2_default"]) if degeneracy else None
        ),
        curve_kinds=CURVE_KINDS[entry["id"]],
        known_issues=issues_for_mode(entry["id"])
        + fit_warnings.declared(
            (entry["id"],), FIT_MODE_QUANTITIES[entry["fit_mode"]], entry["id"].startswith("spb")
        ),
        unavailable_curves=tuple(
            UnavailableCurve(kind, reason) for kind, reason in UNAVAILABLE_CURVES[entry["id"]]
        ),
        relative_curve_kinds=RELATIVE_CURVE_KINDS.get(entry["id"], ()),
        stages=STAGES[entry["id"]],
        # In DPB, E_g is the edge of band 2 above that of band 1, in K at every scale.
        band_2_edge="band_gap" if entry["id"].startswith("dpb_") else None,
    )
    return parameter_meanings.with_meanings(mode, entry["model"].lower())


def load_desktop_descriptions() -> dict[str, ModelDescription]:
    path = resources.files("seeband_core") / "data" / "desktop_modes.json"
    table = json.loads(path.read_text(encoding="utf-8"))
    modes = table["modes"]
    return {
        name.lower(): ModelDescription(
            id=name.lower(),
            name=full_name,
            fit_modes=tuple(_fit_mode(mode) for mode in modes if mode["model"] == name),
            default_min_temperature_k=table["fit_range"]["default_min_k"],
            default_max_temperature_k=table["fit_range"]["default_max_k"],
            default_curve_points=table["curve_points"]["count"],
            has_initial_guess=name in MODELS_WITH_INITIAL_GUESS,
            initial_guess_method="numerical" if name == "SPB" else "neural",
        )
        for name, full_name in MODEL_NAMES.items()
    }


# E_F and the band offsets of every model with more than one band span ±3 eV (D36), one range for
# the slider, the bounds dialog and a fit. It narrows D34's E_F of the offset range plus 3000 K
# into band 2 (±38000 K): with band 2 above 2.74 eV, E_F reaches less than 0.26 eV into it, and a
# fit there ends at its bound, which Result marks. Bounds stay editable. A physicist has not
# confirmed this range.
ENERGY_LIMIT_K = 3 * _EV_IN_K
EXPLICIT_OFFSET_LIMIT_K = ENERGY_LIMIT_K
EXPLICIT_FERMI_ENERGY_LIMIT_K = ENERGY_LIMIT_K
EXPLICIT_SCATTERING_RATIO_BOUNDS = Bounds(1e-3, 1e3)


def _explicit_parameter(p: ParameterSpec, fermi_energy: bool) -> ParameterSpec | None:
    """Return a desktop DPB parameter as explicit DPB has it, or None where it has none."""
    if p.name == "m_eff":
        return replace(
            p,
            name="mass_ratio",
            meaning="Single-valley mass magnitude ratio m₂/|m₁|",
            value_range=ValueRange(1, 10000, 1, 100),
            # m₂ divides the band-2 weight, so the fit starts at the slider's minimum.
            fit_bounds=Bounds(0.01, 100),
        )
    if p.name in ("A", "F"):
        # Explicit curves need a positive amplitude: zero conductivity has no finite
        # resistivity, so the slider starts at its first positive step. The fit bounds are
        # the physical amplitude envelope (D33).
        return replace(
            p,
            value_range=replace(
                p.value_range, minimum=max(p.value_range.minimum, p.value_range.step)
            ),
        )
    if p.name == "band_gap":
        return replace(
            p,
            name="band_offset_k",
            meaning="Band offset E₂ − E₁",
            value_range=ValueRange(-EXPLICIT_OFFSET_LIMIT_K, EXPLICIT_OFFSET_LIMIT_K, 10, 1000),
            fit_bounds=Bounds(-EXPLICIT_OFFSET_LIMIT_K, EXPLICIT_OFFSET_LIMIT_K),
        )
    if p.name == "fermi_energy":
        if not fermi_energy:
            return None
        return replace(
            p,
            meaning="Zero-temperature Fermi energy relative to band 1",
            # E_F is measured from band 1, so it must reach band 2 across the offset range (D34,
            # narrowed to ±3 eV by D36). The legacy ±3000 K kept n-type vb_cb fits with a gap
            # above 0.26 eV out of their conduction band.
            value_range=replace(
                p.value_range,
                minimum=-EXPLICIT_FERMI_ENERGY_LIMIT_K,
                maximum=EXPLICIT_FERMI_ENERGY_LIMIT_K,
            ),
            fit_bounds=Bounds(-EXPLICIT_FERMI_ENERGY_LIMIT_K, EXPLICIT_FERMI_ENERGY_LIMIT_K),
        )
    if p.name in ("C", "D"):
        # tau_ac/tau_dis per band at 300 K runs from pure acoustic phonons (1e-3: disorder takes
        # over below 0.3 K) to pure disorder (1e3: above 3e5 K), so a band may keep one mechanism
        # (D34). 0.5-2 forced both mechanisms into both bands.
        return replace(p, fit_bounds=EXPLICIT_SCATTERING_RATIO_BOUNDS)
    return p


def _reference_potential(p: ParameterSpec) -> ParameterSpec:
    """μ at 300 K in place of the explicit E_F(0) `p`, with its range: a fit in E_F(0) already
    searches μ(300 K) within these bounds (`spb_dpb_engine`)."""
    return replace(
        p, name="mu_300_k", meaning="Chemical potential at 300 K relative to band 1's edge"
    )


def explicit_mode_description(bands: ExplicitBands) -> ModelDescription:
    """Explicit DPB with the parameters of the way `bands` gives its filling."""
    return explicit_dpb_description(
        bands.uses_fermi_energy, bands.uses_chemical_potential, bands.uses_net_doping_exponent
    )


def _net_doping_exponent(template: ParameterSpec) -> ParameterSpec:
    """γ of n − p ∝ (T/300 K)^γ, with every scale 1. A physicist has not confirmed its range."""
    return replace(
        template,
        name="net_doping_exponent",
        meaning="Effective growth exponent γ of n − p at constant masses, n − p ∝ (T/300 K)^γ",
        unit="",
        role="fitted",
        scattering=(),
        value_range=ValueRange(0, 2, 0.01, 0),
        display_scale=1,
        fit_scale=1,
        calc_scale=1,
        fit_bounds=Bounds(0, 2),
        bounds_editable=True,
    )


@cache
def explicit_dpb_description(
    fermi_energy: bool = False,
    chemical_potential: bool = False,
    net_doping_exponent: bool = False,
) -> ModelDescription:
    """Explicit DPB filled by E_F(0), by μ at 300 K, or with neither by a fixed n − p; with
    `net_doping_exponent`, n − p grows from 300 K with a fitted exponent."""
    if fermi_energy and chemical_potential:
        raise ValueError("The filling is E_F(0) or the chemical potential at 300 K, not both")
    if fermi_energy and net_doping_exponent:
        raise ValueError("E_F(0) takes no growth of the net doping")
    filling = ("fermi_energy",) if fermi_energy else ("mu_300_k",) if chemical_potential else ()
    growth = ("net_doping_exponent",) if net_doping_exponent else ()
    desktop = load_desktop_descriptions()["dpb"]
    hall_mass = next(p for p in desktop.fit_mode("dpb_s_rho_rh").parameters if p.name == "m1")
    modes = []
    for mode in desktop.fit_modes:
        parameters = []
        for p in mode.parameters:
            explicit = _explicit_parameter(p, bool(filling))
            if explicit is not None and p.name == "fermi_energy" and chemical_potential:
                explicit = _reference_potential(explicit)
            if explicit is not None:
                parameters.append(explicit)
        if growth:
            weight = next(p for p in desktop.fit_modes[1].parameters if p.name == "B")
            parameters.append(_net_doping_exponent(weight))
        if "hall" not in mode.quantities:
            parameters.append(
                replace(hall_mass, role="fixed", fit_bounds=None, bounds_editable=False)
            )
        # Empirical NB/M weight; B=M² is a conditional equal-prefactor benchmark.
        weight = next(p for p in desktop.fit_modes[1].parameters if p.name == "B")
        ionized_weight = replace(
            weight,
            scattering=("ionized",),
            role="fixed" if mode.id == "dpb_s" else "fitted",
            value_range=ValueRange(0, 10000, 0.0001, 1),
            display_scale=1,
            fit_scale=1,
            calc_scale=1,
            # 0 removes band 2, outside the model: the floor is 10⁻⁴, explicit DPB's ionized (D33).
            fit_bounds=None if mode.id == "dpb_s" else IONIZED_WEIGHT_BOUNDS,
            bounds_editable=mode.id != "dpb_s",
        )
        # S alone cannot tell band 2's weight: S-only holds it at the researcher's value.
        held_weights: tuple[tuple[str, tuple[ParameterSpec, ...]], ...] = ()
        if mode.id == "dpb_s":
            rho = {p.name: p for p in desktop.fit_modes[1].parameters}
            held_weights = tuple(
                (
                    law,
                    tuple(
                        with_exploration(
                            replace(
                                rho[name],
                                role="fixed",
                                scattering=(law,),
                                value_range=ValueRange(0, 10000, 0.0001, default),
                                display_scale=1,
                                fit_scale=1,
                                calc_scale=1,
                                fit_bounds=None,
                                bounds_editable=False,
                            )
                        )
                        for name, default in held
                    ),
                )
                for law, held in (
                    ("acPh", (("B", 1.0),)),
                    ("dis", (("G", 1.0),)),
                    ("acPhDis", (("B", 1.0), ("C", 0.0), ("D", 0.0))),
                )
            )
        grain = mode.id != "dpb_s"
        modes.append(
            parameter_meanings.with_meanings(
                replace(
                    mode,
                    parameters=tuple(with_exploration(p) for p in parameters),
                    # Grain boundaries act on ρ alone, which S-only does not see.
                    scattering=mode.scattering + (grain_boundary.GB_SCATTERING if grain else ()),
                    parameter_overrides=(
                        ("ionized", (with_exploration(ionized_weight),)),
                        *held_weights,
                        *(grain_boundary.parameter_overrides() if grain else ()),
                    ),
                    band_2_edge="band_offset_k",
                    relative_curve_kinds=(),
                    # Band types known, so σ_E0 and μ_w of each band are too, with ρ.
                    curve_kinds=mode.curve_kinds
                    + (("weighted_mobility",) if "resistivity" in mode.quantities else ()),
                    unavailable_curves=tuple(
                        u for u in mode.unavailable_curves if u.reason != "needs_band_types"
                    ),
                    known_issues=tuple(
                        i
                        for i in mode.known_issues
                        if i.id
                        in (
                            "collapsed_m_eff",
                            "hall_dis_no_reference",
                            "interpolation_extrapolates",
                        )
                        or (fermi_energy and i.id == "fermi_energy_in_gap")
                        or i.fixed_by == fit_warnings.CHECKS_ISSUE
                    ),
                    stages=tuple(
                        replace(
                            stage,
                            parameters=("mass_ratio", "band_offset_k", *filling, *growth),
                        )
                        if stage.quantity == "seebeck"
                        else replace(stage, repeats=mode.iterative)
                        for stage in mode.stages
                    ),
                ),
                "dpb",
            )
        )
    return replace(
        desktop, fit_modes=tuple(modes), has_initial_guess=False, initial_guess_method=None
    )

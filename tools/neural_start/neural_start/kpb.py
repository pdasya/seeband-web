"""Draw and simulate Kane + parabolic (KPB) structures for the neural start, as for DPB.

One band is a Kane band (Lin and Liu 2022 dispersion, gap E_K), the other parabolic, in either
order and of either type. E_K is held from the literature in the app by default, so the net takes
it as a condition, never as a target. Scattering is acoustic phonons only, with or without grain
boundaries, as the core allows for a Kane band.

The curves come from `composition_curves`, the function the KPB fit evaluates, and E_F(0) from
inverting `zero_temperature_excess`, so a structure here is one the app can hold. The excess is
drawn as in DPB (fill classes of |D~| = |D|/m1^1.5): S does not see m1 at fixed D~ for a Kane band
either, because E_K is an energy and the density of states scales as m^1.5 at any filling.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from seeband_core import grain_boundary
from seeband_core import math_module as mm
from seeband_core.band_composition import (
    BandComposition,
    ParabolicBand,
    chemical_potentials,
    composition_curves,
    zero_temperature_excess,
)
from seeband_core.kane_model import GAP_BOUNDS
from seeband_core.kane_parabolic_model import describe_kane_parabolic
from seeband_core.model_interface import Bounds
from seeband_core.verified_fit import NonFiniteModelError

from neural_start.priors import (
    FILL_CLASSES,
    GAP_CLASSES,
    K_PER_EV,
    VALLEYS,
    Window,
    _log_uniform,
    draw_window,
)
from neural_start.simulate import (
    NO_CARRIERS,
    OK,
    OVERFLOW,
    RHO_MAX_OHM_M,
    SEEBECK_MAX_V_PER_K,
    SOLVER,
    UNMEASURABLE,
    ConfigurationError,
    QuantityResult,
)

# Band 1 type, band 2 type. "vb_cb" has the gap Δ = E₂ − E₁; "cb_vb" has the gap −Δ.
CONFIGURATIONS = ("vb_cb", "cb_vb", "vb_vb", "cb_cb")
CONFIGURATION_WEIGHTS = (0.25, 0.25, 0.25, 0.25)
TYPES = {"vb_cb": ("vb", "cb"), "cb_vb": ("cb", "vb"), "vb_vb": ("vb", "vb"), "cb_cb": ("cb", "cb")}
KANE_FIRST_SHARE = 0.5
SCATTERING = ("acPh", "acPhGB")
SCATTERING_WEIGHTS = (0.7, 0.3)
MODES = ("kpb_s", "kpb_s_rho", "kpb_s_rho_rh")
MODE_WEIGHTS = (0.15, 0.45, 0.40)
CORE_MODE = {"kpb_s": "s", "kpb_s_rho": "s_rho", "kpb_s_rho_rh": "s_rho_hall"}
QUANTITIES = {
    "kpb_s": ("seebeck",),
    "kpb_s_rho": ("seebeck", "resistivity"),
    "kpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
}
# Kane gaps of the materials the model is for (PbTe, PbSe, PbS, SnTe, Bi₂Te₃, InSb, HgCdTe) span
# about 0.03 to 0.5 eV at their working temperatures; wider gaps barely bend the band.
KANE_GAP_EV = (0.02, 1.5)
FILL_WEIGHTS = {
    "mixed": (("exact_zero", 0.10), ("small", 0.20), ("nondegenerate", 0.30), ("degenerate", 0.40)),
    "same": (("small", 0.20), ("nondegenerate", 0.35), ("degenerate", 0.45)),
}
_DOMAIN = (
    mm.ChemicalPotentialError,
    NonFiniteModelError,
    OverflowError,
    ZeroDivisionError,
    FloatingPointError,
)
_CURVE = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m", "hall": "hall_m3_per_c"}


@dataclass
class KpbStructure:
    configuration: str
    kane_first: bool
    n1: int
    n2: int
    m1: float
    mass_ratio: float
    offset_k: float
    offset_class: str
    fill_class: str
    density: float
    kane_gap_ev: float
    scattering: str
    mode: str
    parameters: dict[str, float] = field(default_factory=dict)
    windows: list[Window] = field(default_factory=list)
    fermi_energy_k: float = math.nan

    @property
    def mixed(self) -> bool:
        return self.configuration in ("vb_cb", "cb_vb")

    def composition(self, fermi_energy_k: float | None = None) -> BandComposition:
        t1, t2 = TYPES[self.configuration]
        gaps = (self.kane_gap_ev, 0.0) if self.kane_first else (0.0, self.kane_gap_ev)
        p = self.parameters
        return BandComposition(
            (
                ParabolicBand("b1", t1, self.n1, kane_gap_ev=gaps[0]),  # type: ignore[arg-type]
                ParabolicBand(
                    "b2",
                    t2,  # type: ignore[arg-type]
                    self.n2,
                    self.offset_k,
                    self.mass_ratio,
                    p.get("b2.weight", 1.0),
                    kane_gap_ev=gaps[1],
                ),
            ),
            self.fermi_energy_k if fermi_energy_k is None else fermi_energy_k,
            self.m1,
            p.get(grain_boundary.GB_RATIO, 0.0),
            p.get(grain_boundary.GB_BARRIER, 0.0),
        )

    def app_parameters(self) -> dict[str, float]:
        """The structure as the KPB fit's parameters (names of `kane_parabolic_model`)."""
        return {
            "fermi_energy": self.fermi_energy_k,
            "b2.edge_offset_k": self.offset_k,
            "b1.mass_me": self.m1,
            "b2.mass_ratio": self.mass_ratio,
            "kane_gap_ev": self.kane_gap_ev,
            **self.parameters,
        }


def mode_bounds(mode: str, scattering: str) -> dict[str, Bounds]:
    description = describe_kane_parabolic()
    fit_mode = next(m for m in description.fit_modes if m.id == mode)
    bounds = {p.name: p.fit_bounds for p in fit_mode.parameters if p.fit_bounds is not None}
    for law, overrides in fit_mode.parameter_overrides or ():
        if law == scattering:
            for p in overrides:
                if p.fit_bounds is not None:
                    bounds[p.name] = p.fit_bounds
    return bounds


def _choice(rng: np.random.Generator, items: tuple[tuple[str, float], ...]) -> str:
    names = [n for n, _ in items]
    weights = np.array([w for _, w in items])
    return str(rng.choice(names, p=weights / weights.sum()))


def _offset(rng: np.random.Generator, configuration: str) -> tuple[float, str]:
    """Δ = E₂ − E₁ in K. Mixed types draw the gap from DPB's classes; same types, as in DPB."""
    if configuration in ("vb_cb", "cb_vb"):
        weights = np.array([c[3] for c in GAP_CLASSES])
        index = int(rng.choice(len(GAP_CLASSES), p=weights / weights.sum()))
        name, low, high, _ = GAP_CLASSES[index]
        gap = 0.0 if name == "touch" and rng.random() < 0.2 else float(rng.uniform(low, high))
        return (gap if configuration == "vb_cb" else -gap) * K_PER_EV, name
    deeper = -1.0 if configuration == "vb_vb" else 1.0
    draw = rng.random()
    if draw < 0.05:
        return 0.0, "coincident"
    if draw < 0.15:
        return deeper * float(rng.uniform(2.0, 3.0)) * K_PER_EV, "far"
    shift = float(rng.uniform(-0.3, 0.85))
    return deeper * shift * K_PER_EV, "above" if shift < 0 else "below"


def _density(rng: np.random.Generator, configuration: str, m1: float) -> tuple[float, str]:
    mixed = configuration in ("vb_cb", "cb_vb")
    name = _choice(rng, FILL_WEIGHTS["mixed" if mixed else "same"])
    if name == "exact_zero":
        return 0.0, name
    low, high = FILL_CLASSES[name]
    magnitude = _log_uniform(rng, low, high) * m1**1.5
    if mixed:
        sign = 1.0 if rng.random() < 0.5 else -1.0
    else:
        sign = 1.0 if configuration == "cb_cb" else -1.0
    return sign * magnitude, name


def _scattering_parameters(rng: np.random.Generator, scattering: str, mode: str) -> dict:
    if mode == "kpb_s":
        return {}
    bounds = mode_bounds(mode, scattering)

    def draw(name: str, low: float, high: float) -> float:
        b = bounds[name]
        low, high = max(low, b.lower, 1e-12), min(high, b.upper)
        return _log_uniform(rng, low, high)

    out = {"A": draw("A", 1e2, 1e6), "b2.weight": draw("b2.weight", 0.1, 10.0)}
    if scattering == "acPhGB":
        out[grain_boundary.GB_RATIO] = draw(grain_boundary.GB_RATIO, 0.01, 30.0)
        out[grain_boundary.GB_BARRIER] = float(
            rng.uniform(bounds[grain_boundary.GB_BARRIER].lower, 0.3 * K_PER_EV)
        )
    return out


def fermi_energy_for(structure: KpbStructure) -> float:
    """E_F(0) in K that holds the drawn excess D at T = 0, by bisection on a monotone excess.

    Mixed bands with D = 0 take the middle of the gap (any E_F inside gives the same state); with
    overlapping edges D = 0 is the one E_F where both fillings agree, found the same way.
    """
    c = structure
    edges = np.array([0.0, c.offset_k])
    signs = np.array([1.0 if t == "cb" else -1.0 for t in TYPES[c.configuration]])
    if c.mixed and c.density == 0.0:
        vb, cb = edges[signs < 0][0], edges[signs > 0][0]
        if cb >= vb:
            return float((vb + cb) / 2)
    target = c.density
    span = 60.0 * K_PER_EV
    lo, hi = float(edges.min() - span), float(edges.max() + span)

    def excess(ef: float) -> float:
        return zero_temperature_excess(c.composition(ef))

    if not excess(lo) <= target <= excess(hi):
        raise ConfigurationError("drawn excess outside the reach of E_F")
    # To the last bit: a dilute excess sits a fraction of a kelvin inside an edge far from 0.
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid in (lo, hi):
            break
        if excess(mid) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def draw_structure(rng: np.random.Generator) -> KpbStructure:
    configuration = str(rng.choice(CONFIGURATIONS, p=np.array(CONFIGURATION_WEIGHTS)))
    kane_first = bool(rng.random() < KANE_FIRST_SHARE)
    n1 = int(rng.choice(VALLEYS))
    n2 = int(rng.choice(VALLEYS))
    m1 = _log_uniform(rng, 0.02, 5.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 50.0)
    mass_ratio = (
        _log_uniform(rng, 0.05, 20.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 100.0)
    )
    offset_k, offset_class = _offset(rng, configuration)
    density, fill_class = _density(rng, configuration, m1)
    gap = _log_uniform(rng, *KANE_GAP_EV)
    scattering = str(rng.choice(SCATTERING, p=np.array(SCATTERING_WEIGHTS)))
    mode = str(rng.choice(MODES, p=np.array(MODE_WEIGHTS)))
    parameters = _scattering_parameters(rng, scattering, mode)
    windows = [draw_window(rng, QUANTITIES[mode]) for _ in range(int(rng.integers(2, 5)))]
    return KpbStructure(
        configuration,
        kane_first,
        n1,
        n2,
        m1,
        mass_ratio,
        offset_k,
        offset_class,
        fill_class,
        density,
        gap,
        scattering,
        mode,
        parameters,
        windows,
    )


def check_bounds(structure: KpbStructure) -> str:
    """'' if every drawn value is inside the app's fit bounds, else why not."""
    bounds = mode_bounds(structure.mode, structure.scattering)
    values = structure.app_parameters()
    for name in ("fermi_energy", "b2.edge_offset_k", "b2.mass_ratio"):
        b = bounds.get(name)
        if b is not None and not b.lower <= values[name] <= b.upper:
            return f"{name} outside the fit bounds"
    if not GAP_BOUNDS.lower <= structure.kane_gap_ev <= GAP_BOUNDS.upper:
        return "kane_gap_ev outside the fit bounds"
    return ""


def _call(structure: KpbStructure, quantity: str, t: np.ndarray) -> np.ndarray:
    mode = "s" if quantity == "seebeck" else CORE_MODE[structure.mode]
    amplitude = structure.parameters.get("A", 1.0)
    with np.errstate(all="ignore"):
        curves = composition_curves(
            structure.composition(), t, structure.scattering, mode, amplitude
        )
    return np.asarray(curves[_CURVE[quantity]], dtype=float)


def _evaluate(structure: KpbStructure, quantity: str, t: np.ndarray):
    values = np.full(t.shape, np.nan)
    reasons = np.zeros(t.shape, dtype=np.uint8)

    def solve(lo: int, hi: int) -> None:
        try:
            values[lo:hi] = _call(structure, quantity, t[lo:hi])
        except _DOMAIN as error:
            if hi - lo == 1:
                reasons[lo] = NO_CARRIERS if isinstance(error, mm.NoCarriersError) else SOLVER
                return
            mid = (lo + hi) // 2
            solve(lo, mid)
            solve(mid, hi)
        except ValueError as error:
            raise ConfigurationError(str(error)) from error

    solve(0, len(t))
    ok = reasons == OK
    reasons[ok & ~np.isfinite(values)] = OVERFLOW
    ok = reasons == OK
    if quantity == "resistivity":
        reasons[ok & ((values <= 0) | (values > RHO_MAX_OHM_M))] = UNMEASURABLE
    elif quantity == "seebeck":
        reasons[ok & (np.abs(values) > SEEBECK_MAX_V_PER_K)] = UNMEASURABLE
    return values, reasons


def simulate_window(structure: KpbStructure, temperatures: dict[str, np.ndarray]):
    out: dict[str, QuantityResult] = {}
    for quantity, t in temperatures.items():
        values, reasons = _evaluate(structure, quantity, t)
        out[quantity] = QuantityResult(t, values, reasons)
    return out


REFERENCE_T_K = 300.0
D_TILDE_SCALE_PER_M3 = 1e24


def labels(structure: KpbStructure) -> dict[str, float]:
    """Filling target as in DPB (labels.py): μ at 300 K from a reference that exists.

    Mixed: (μ300 − μ_int300)/300 K with μ_int300 the μ of the same bands at D = 0. Same type: from
    the innermost edge, positive inside the bands.
    """
    s = structure
    mu300 = float(chemical_potentials(s.composition(), [REFERENCE_T_K]).mu_k[0])
    mu_int = math.nan
    if s.mixed:
        twin = KpbStructure(**{**s.__dict__, "density": 0.0, "windows": []})
        twin.fermi_energy_k = fermi_energy_for(twin)
        mu_int = float(chemical_potentials(twin.composition(), [REFERENCE_T_K]).mu_k[0])
        filling = (mu300 - mu_int) / REFERENCE_T_K
    elif s.configuration == "cb_cb":
        filling = (mu300 - min(0.0, s.offset_k)) / REFERENCE_T_K
    else:
        filling = (max(0.0, s.offset_k) - mu300) / REFERENCE_T_K
    return {
        "fermi_energy_k": s.fermi_energy_k,
        "mu300_k": mu300,
        "mu_intrinsic300_k": mu_int,
        "filling": filling,
        "d_tilde_asinh": math.asinh(s.density / s.m1**1.5 / D_TILDE_SCALE_PER_M3),
        "exact_zero": float(s.density == 0.0),
    }


OFFSET_CLASSES = tuple(c[0] for c in GAP_CLASSES) + ("coincident", "far", "above", "below")
FILL_NAMES = ("exact_zero", "small", "nondegenerate", "degenerate")
PARAMETER_NAMES = ("A", "b2.weight", grain_boundary.GB_RATIO, grain_boundary.GB_BARRIER)


def _row(index: int, s: KpbStructure) -> dict[str, float]:
    row: dict[str, float] = {
        "index": index,
        "configuration": CONFIGURATIONS.index(s.configuration),
        "kane_first": int(s.kane_first),
        "n1": s.n1,
        "n2": s.n2,
        "m1": s.m1,
        "mass_ratio": s.mass_ratio,
        "offset_k": s.offset_k,
        "offset_class": OFFSET_CLASSES.index(s.offset_class),
        "fill_class": FILL_NAMES.index(s.fill_class),
        "density_per_m3": s.density,
        "kane_gap_ev": s.kane_gap_ev,
        "scattering": SCATTERING.index(s.scattering),
        "mode": MODES.index(s.mode),
    }
    for name in PARAMETER_NAMES:
        row[name] = s.parameters.get(name, np.nan)
    return row


def generate_one(seed: int, index: int, slope: bool = False):
    """One KPB structure, in the record `generate.write_shard` stores (statuses of generate.py)."""
    import time

    from neural_start.generate import QUANTITY_NAMES, STATUS, Generated, structure_rng
    from neural_start.simulate import window_is_usable

    start = time.perf_counter()
    s = draw_structure(structure_rng(seed, index))
    out = Generated(_row(index, s))
    row = out.structure
    row.update(
        status=0,
        fermi_energy_k=np.nan,
        mu300_k=np.nan,
        mu_intrinsic300_k=np.nan,
        filling=np.nan,
        d_tilde_asinh=np.nan,
        exact_zero=0,
        usable_windows=0,
    )
    try:
        s.fermi_energy_k = fermi_energy_for(s)
        row["fermi_energy_k"] = s.fermi_energy_k
        why = check_bounds(s)
        if why:
            row["status"] = STATUS.index("outside_bounds")
            out.error = why
        else:
            row.update(labels(s))
    except ConfigurationError as error:
        row["status"] = STATUS.index("configuration")
        out.error = str(error)
    except Exception as error:
        row["status"] = STATUS.index("label_error")
        out.error = f"{type(error).__name__}: {error}"
    if row["status"] == 0:
        try:
            for number, window in enumerate(s.windows):
                results = simulate_window(s, window.temperatures)
                usable = window_is_usable(results, window.hall_sparse)
                n = 0
                for q, r in results.items():
                    code = QUANTITY_NAMES.index(q)
                    for t, v, reason in zip(r.temperature_k, r.value, r.reason, strict=True):
                        out.points.append((number, code, float(t), float(v), int(reason)))
                        n += 1
                out.windows.append((int(window.hall_sparse), int(usable), n))
                row["usable_windows"] += int(usable)
            if row["usable_windows"] == 0:
                row["status"] = STATUS.index("no_usable_window")
        except ConfigurationError as error:
            row["status"] = STATUS.index("configuration")
            out.error = str(error)
            out.windows.clear()
            out.points.clear()
        except Exception as error:
            row["status"] = STATUS.index("unexpected")
            out.error = f"{type(error).__name__}: {error}"
            out.windows.clear()
            out.points.clear()
    row["seconds"] = time.perf_counter() - start
    return out


CODES = {
    "configuration": CONFIGURATIONS,
    "offset_class": OFFSET_CLASSES,
    "fill_class": FILL_NAMES,
    "scattering": SCATTERING,
    "mode": MODES,
}

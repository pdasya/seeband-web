"""What the KPB and TPB generators share: a structure of `band_composition` bands at a drawn excess.

A model module draws a `Drawn` (bands, excess, law, mode, windows) and its own table row; this
module finds E_F(0) for the excess, computes the labels, and simulates the windows with
`composition_curves`, the function those fits evaluate. Statuses and records are generate.py's.
"""

from __future__ import annotations

import dataclasses
import math
import time
from collections.abc import Callable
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
from seeband_core.verified_fit import NonFiniteModelError

from neural_start.priors import FILL_CLASSES, GAP_CLASSES, K_PER_EV, Window, _log_uniform
from neural_start.simulate import (
    MIN_POINTS,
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

SIGN = {"vb": -1.0, "cb": 1.0}
OFFSET_CLASSES = tuple(c[0] for c in GAP_CLASSES) + ("coincident", "far", "above", "below")
FILL_NAMES = ("exact_zero", "small", "nondegenerate", "degenerate")
FILL_WEIGHTS = {
    "mixed": (("exact_zero", 0.10), ("small", 0.20), ("nondegenerate", 0.30), ("degenerate", 0.40)),
    "same": (("small", 0.20), ("nondegenerate", 0.35), ("degenerate", 0.45)),
}
REFERENCE_T_K = 300.0
D_TILDE_SCALE_PER_M3 = 1e24
_DOMAIN = (
    mm.ChemicalPotentialError,
    NonFiniteModelError,
    OverflowError,
    ZeroDivisionError,
    FloatingPointError,
)
_CURVE = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m", "hall": "hall_m3_per_c"}
_CORE_MODE = {"s": "s", "s_rho": "s_rho", "s_rho_rh": "s_rho_hall"}


@dataclass
class Drawn:
    """Band k: types[k], valleys[k], offsets_k[k] (E_k − E_1), ratios[k] (m_k/m_1), weights[k]
    (b_k), crossovers[k] (τ_ac/τ_dis at 300 K), kane_gaps_ev[k] (0: parabolic). Band 1 has offset
    0, ratio 1 and weight 1. `mode` is the app's fit mode id; its suffix names the quantities."""

    types: tuple[str, ...]
    valleys: tuple[int, ...]
    offsets_k: tuple[float, ...]
    ratios: tuple[float, ...]
    weights: tuple[float, ...]
    crossovers: tuple[float, ...]
    kane_gaps_ev: tuple[float, ...]
    m1: float
    density: float
    scattering: str
    mode: str
    amplitude: float = 1.0
    gb_ratio: float = 0.0
    gb_barrier_k: float = 0.0
    windows: list[Window] = field(default_factory=list)
    fermi_energy_k: float = math.nan

    @property
    def mixed(self) -> bool:
        return len(set(self.types)) == 2

    @property
    def core_mode(self) -> str:
        return _CORE_MODE[self.mode.split("_", 1)[1]]

    def composition(self, fermi_energy_k: float | None = None) -> BandComposition:
        bands = tuple(
            ParabolicBand(
                f"b{k + 1}",
                self.types[k],  # type: ignore[arg-type]
                self.valleys[k],
                self.offsets_k[k],
                self.ratios[k],
                self.weights[k],
                self.crossovers[k],
                self.kane_gaps_ev[k],
            )
            for k in range(len(self.types))
        )
        return BandComposition(
            bands,
            self.fermi_energy_k if fermi_energy_k is None else fermi_energy_k,
            self.m1,
            self.gb_ratio,
            self.gb_barrier_k,
        )


def choice(rng: np.random.Generator, items: tuple[tuple[str, float], ...]) -> str:
    names = [n for n, _ in items]
    weights = np.array([w for _, w in items])
    return str(rng.choice(names, p=weights / weights.sum()))


def draw_offset(rng: np.random.Generator, first: str, other: str) -> tuple[float, str]:
    """E_k − E_1 in K of band k of type `other` against band 1 of type `first`, as DPB draws it:
    of other types, the gap classes of DPB (gap = CB edge − VB edge); of one type, band k lies
    `shift` deeper (rarely coincident or far)."""
    if first != other:
        weights = np.array([c[3] for c in GAP_CLASSES])
        index = int(rng.choice(len(GAP_CLASSES), p=weights / weights.sum()))
        name, low, high, _ = GAP_CLASSES[index]
        gap = 0.0 if name == "touch" and rng.random() < 0.2 else float(rng.uniform(low, high))
        return SIGN[other] * gap * K_PER_EV, name
    deeper = SIGN[first]
    draw = rng.random()
    if draw < 0.05:
        return 0.0, "coincident"
    if draw < 0.15:
        return deeper * float(rng.uniform(2.0, 3.0)) * K_PER_EV, "far"
    shift = float(rng.uniform(-0.3, 0.85))
    return deeper * shift * K_PER_EV, "above" if shift < 0 else "below"


def draw_density(rng: np.random.Generator, types: tuple[str, ...], m1: float) -> tuple[float, str]:
    """D = n − p in m⁻³ from DPB's fill classes of |D~| = |D|/m1^1.5."""
    mixed = len(set(types)) == 2
    name = choice(rng, FILL_WEIGHTS["mixed" if mixed else "same"])
    if name == "exact_zero":
        return 0.0, name
    low, high = FILL_CLASSES[name]
    magnitude = _log_uniform(rng, low, high) * m1**1.5
    sign = (1.0 if rng.random() < 0.5 else -1.0) if mixed else SIGN[types[0]]
    return sign * magnitude, name


def fermi_energy_for(s: Drawn) -> float:
    """E_F(0) in K that holds the drawn excess at T = 0, by bisection on the monotone excess.

    Mixed bands with D = 0 and a gap take the middle of the gap (any E_F inside gives the same
    state); with overlapping edges D = 0 is the one E_F where both fillings agree. There the upper
    end of the last bracket is taken: at the lower one the rounded excess is negative, which would
    make holes the majority carriers.
    """
    edges = np.asarray(s.offsets_k, dtype=float)
    signs = np.array([SIGN[t] for t in s.types])
    if s.mixed and s.density == 0.0:
        vb, cb = edges[signs < 0].max(), edges[signs > 0].min()
        if cb >= vb:
            return float((vb + cb) / 2)
    span = 60.0 * K_PER_EV
    lo, hi = float(edges.min() - span), float(edges.max() + span)

    def excess(ef: float) -> float:
        return zero_temperature_excess(s.composition(ef))

    if not excess(lo) <= s.density <= excess(hi):
        raise ConfigurationError("drawn excess outside the reach of E_F")
    # To the last bit: a dilute excess sits a fraction of a kelvin inside an edge far from 0.
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid in (lo, hi):
            break
        if excess(mid) < s.density:
            lo = mid
        else:
            hi = mid
    return hi if s.density == 0.0 else 0.5 * (lo + hi)


def labels(s: Drawn) -> dict[str, float]:
    """Filling target as in DPB (labels.py): μ at 300 K from a reference that exists.

    Mixed: (μ300 − μ_int300)/300 K with μ_int300 the μ of the same bands at D = 0. One type: from
    the innermost edge (lowest CB, highest VB), positive inside the bands.
    """
    mu300 = float(chemical_potentials(s.composition(), [REFERENCE_T_K]).mu_k[0])
    mu_int = math.nan
    edges = np.asarray(s.offsets_k, dtype=float)
    if s.mixed:
        twin = dataclasses.replace(s, density=0.0, windows=[])
        twin.fermi_energy_k = fermi_energy_for(twin)
        mu_int = float(chemical_potentials(twin.composition(), [REFERENCE_T_K]).mu_k[0])
        filling = (mu300 - mu_int) / REFERENCE_T_K
    elif s.types[0] == "cb":
        filling = (mu300 - edges.min()) / REFERENCE_T_K
    else:
        filling = (edges.max() - mu300) / REFERENCE_T_K
    return {
        "fermi_energy_k": s.fermi_energy_k,
        "mu300_k": mu300,
        "mu_intrinsic300_k": mu_int,
        "filling": filling,
        "d_tilde_asinh": math.asinh(s.density / s.m1**1.5 / D_TILDE_SCALE_PER_M3),
        "exact_zero": float(s.density == 0.0),
    }


def _call(s: Drawn, quantity: str, t: np.ndarray) -> np.ndarray:
    """Every quantity in the structure's own mode, as the site's fit computes it: where ρ is fitted,
    S also depends on the weights, crossovers and grain boundaries."""
    with np.errstate(all="ignore"):
        curves = composition_curves(
            s.composition(), t, s.scattering, s.core_mode, s.amplitude, structural_s_only=False
        )
    return np.asarray(curves[_CURVE[quantity]], dtype=float)


def _evaluate(s: Drawn, quantity: str, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    values = np.full(t.shape, np.nan)
    reasons = np.zeros(t.shape, dtype=np.uint8)

    def solve(lo: int, hi: int) -> None:
        try:
            values[lo:hi] = _call(s, quantity, t[lo:hi])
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


def simulate_window(s: Drawn, temperatures: dict[str, np.ndarray]) -> dict[str, QuantityResult]:
    out: dict[str, QuantityResult] = {}
    for quantity, t in temperatures.items():
        values, reasons = _evaluate(s, quantity, t)
        out[quantity] = QuantityResult(t, values, reasons)
    return out


def gb_parameters(rng: np.random.Generator, bounds: dict) -> tuple[float, float]:
    """G (log-uniform 0.01–30) and E_b (uniform up to 0.3 eV) inside the app's bounds."""
    b = bounds[grain_boundary.GB_RATIO]
    ratio = _log_uniform(rng, max(0.01, b.lower), min(30.0, b.upper))
    barrier = float(rng.uniform(bounds[grain_boundary.GB_BARRIER].lower, 0.3 * K_PER_EV))
    return ratio, barrier


def _boundary_side(s: Drawn) -> str:
    """'' unless n = p exactly and rounding of E_F puts the grain boundary on the other carrier type
    than the core's convention (band 1's): such a structure's curves depend on the rounding. Rare,
    as `fermi_energy_for` returns an E_F whose rounded excess is 0 nearly always."""
    if s.density != 0 or not grain_boundary.has_grain_boundary(s.scattering):
        return ""
    excess = zero_temperature_excess(s.composition())
    if (
        grain_boundary.majority_sign(np.array([SIGN[t] for t in s.types]), excess)
        == SIGN[s.types[0]]
    ):
        return ""
    return "the majority carriers of an exactly compensated structure follow rounding"


def channels_usable(results: dict[str, QuantityResult]) -> bool:
    """A window fitted with ρ keeps at least MIN_POINTS usable ρ points. Without them the site would
    fit S alone, whose weights are 1 and which reads no R_H, unlike this structure."""
    rho = results.get("resistivity")
    return rho is None or rho.usable >= MIN_POINTS


def record(
    index: int,
    s: Drawn,
    row: dict[str, float],
    check_bounds: Callable[[Drawn], str],
):
    """The `generate.Generated` record of a drawn structure: E_F, labels, then every window."""
    from neural_start.generate import QUANTITY_NAMES, STATUS, Generated
    from neural_start.simulate import window_is_usable

    start = time.perf_counter()
    out = Generated(row)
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
        why = check_bounds(s) or _boundary_side(s)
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
                usable = window_is_usable(results, window.hall_sparse) and channels_usable(results)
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

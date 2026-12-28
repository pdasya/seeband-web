"""Draw explicit DPB structures, scattering, fit modes and measurement windows (plan v3.1, 3.4-3.5).

Energies are in K as in the core (1 eV = 11604.5 K); band 1 sits at 0. In VB+CB, band 1 is the
VB and band 2 the CB, so the band offset is the gap (negative: overlap). For two bands of one
type the offset is `deeper * shift`, as `nested_band_fit` writes it: band 2 lies `shift` deeper.
Densities are the net excess D = n - p in m^-3; D~ = D / (m1/m_e)^{3/2}.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import Bounds

K_PER_EV = 1.0 / BOLTZMANN_EV_PER_K
CONFIGURATIONS = ("vb_cb", "vb_vb", "cb_cb")
CONFIGURATION_WEIGHTS = (0.5, 0.25, 0.25)
VALLEYS = (1, 2, 3, 4, 6, 8, 12)
SCATTERING = ("acPh", "acPhDis", "dis", "ionized")
SCATTERING_WEIGHTS = (0.35, 0.25, 0.15, 0.25)
# Joint mix of quantity sets (third review: independent flags made S + R_H without ρ).
MODES = ("dpb_s", "dpb_s_rho", "dpb_s_rho_rh")
MODE_WEIGHTS = (0.15, 0.45, 0.40)
QUANTITIES = {
    "dpb_s": ("seebeck",),
    "dpb_s_rho": ("seebeck", "resistivity"),
    "dpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
}
# VB+CB gap classes in eV, with their shares (plan 3.4). "touch" includes exact zeros.
GAP_CLASSES = (
    ("overlap_strong", -1.0, -0.1, 0.05),
    ("overlap_small", -0.1, -0.005, 0.12),
    ("touch", -0.005, 0.005, 0.08),
    ("gap_narrow", 0.005, 0.05, 0.15),
    ("gap_small", 0.05, 0.3, 0.25),
    ("gap_medium", 0.3, 1.0, 0.20),
    ("gap_wide", 1.0, 2.0, 0.10),
    ("gap_far", 2.0, 3.0, 0.05),
)
EXACT_TOUCH_SHARE = 0.2
# Filling classes by |D~| in m^-3; boundaries are fixed here, before any run (third review).
FILL_CLASSES = {
    "small": (1e18, 1e22),
    "nondegenerate": (1e22, 2e25),
    "degenerate": (2e25, 2e27),
}
FILL_WEIGHTS = {
    "vb_cb": (("exact_zero", 0.10), ("small", 0.20), ("nondegenerate", 0.30), ("degenerate", 0.40)),
    "same": (("small", 0.20), ("nondegenerate", 0.35), ("degenerate", 0.45)),
}
# Fixed measurement windows in K that every run covers (second review), then random ones.
FIXED_WINDOWS = (
    (5, 30),
    (5, 100),
    (10, 300),
    (50, 150),
    (80, 400),
    (200, 400),
    (300, 500),
    (300, 800),
    (300, 1000),
    (500, 1300),
)
T_LIMITS = (2.0, 1300.0)


@dataclass
class Window:
    temperatures: dict[str, np.ndarray]
    hall_sparse: bool = False


@dataclass
class Structure:
    configuration: str
    n1: int
    n2: int
    m1: float
    mass_ratio: float
    offset_k: float
    offset_class: str
    fill_class: str
    density: float
    scattering: str
    mode: str
    parameters: dict[str, float] = field(default_factory=dict)
    windows: list[Window] = field(default_factory=list)
    # α of Δ(T) = Δ₃₀₀ + α·(T − 300 K) in eV/K, Δ = E₂ − E₁ (core PR 445); offset_k is Δ₃₀₀.
    alpha_ev_per_k: float = 0.0

    def core_parameters(self) -> dict[str, float]:
        return {
            "m1": self.m1,
            "mass_ratio": self.mass_ratio,
            "band_offset_k": self.offset_k,
            **self.parameters,
        }


def _log_uniform(rng: np.random.Generator, low: float, high: float) -> float:
    return float(math.exp(rng.uniform(math.log(low), math.log(high))))


def _choice(rng: np.random.Generator, items: tuple[tuple[str, float], ...]) -> str:
    names = [name for name, _ in items]
    weights = np.array([w for _, w in items])
    return str(rng.choice(names, p=weights / weights.sum()))


def mode_bounds(mode: str, scattering: str) -> dict[str, Bounds]:
    """Fit bounds of a mode and law, with the law's overrides, from the app's own description."""
    description = explicit_dpb_description(fermi_energy=True)
    fit_mode = next(m for m in description.fit_modes if m.id == mode)
    bounds = {p.name: p.fit_bounds for p in fit_mode.parameters if p.fit_bounds is not None}
    for law, overrides in fit_mode.parameter_overrides or ():
        if law == scattering:
            for p in overrides:
                if p.fit_bounds is not None:
                    bounds[p.name] = p.fit_bounds
    return bounds


def _within(value: float, bounds: Bounds | None) -> bool:
    return bounds is None or bounds.lower <= value <= bounds.upper


def _offset(rng: np.random.Generator, configuration: str) -> tuple[float, str]:
    if configuration == "vb_cb":
        names = [c[0] for c in GAP_CLASSES]
        weights = np.array([c[3] for c in GAP_CLASSES])
        index = int(rng.choice(len(names), p=weights / weights.sum()))
        name, low, high, _ = GAP_CLASSES[index]
        if name == "touch" and rng.random() < EXACT_TOUCH_SHARE:
            return 0.0, name
        return float(rng.uniform(low, high)) * K_PER_EV, name
    deeper = -1.0 if configuration == "vb_vb" else 1.0
    draw = rng.random()
    if draw < 0.05:
        return 0.0, "coincident"
    if draw < 0.15:
        return deeper * float(rng.uniform(2.0, 3.0)) * K_PER_EV, "far"
    shift = float(rng.uniform(-0.3, 0.85))
    return deeper * shift * K_PER_EV, "above" if shift < 0 else "below"


def _density(rng: np.random.Generator, configuration: str, m1: float) -> tuple[float, str]:
    weights = FILL_WEIGHTS["vb_cb" if configuration == "vb_cb" else "same"]
    name = _choice(rng, weights)
    if name == "exact_zero":
        return 0.0, name
    low, high = FILL_CLASSES[name]
    magnitude = _log_uniform(rng, low, high) * m1**1.5
    if configuration == "vb_cb":
        sign = 1.0 if rng.random() < 0.5 else -1.0
    else:
        sign = 1.0 if configuration == "cb_cb" else -1.0
    return sign * magnitude, name


def _scattering_parameters(
    rng: np.random.Generator, scattering: str, mode: str, mass_ratio: float
) -> dict[str, float]:
    if mode == "dpb_s":
        return {}
    bounds = mode_bounds(mode, scattering)

    def draw(name: str, low: float, high: float) -> float:
        for _ in range(50):
            value = _log_uniform(rng, low, high)
            if _within(value, bounds.get(name)):
                return value
        b = bounds[name]
        return _log_uniform(rng, max(b.lower, 1e-12), b.upper)

    if scattering == "dis":
        return {"F": draw("F", 0.1, 1e3), "G": draw("G", 0.1, 10.0)}
    out = {"A": draw("A", 1e2, 1e6)}
    if scattering == "ionized":
        # b = M^2 for equal impurities in isotropic valleys, with spread; resampled, not clipped.
        weight = None
        for _ in range(50):
            candidate = mass_ratio**2 * math.exp(rng.normal(0.0, 0.5))
            if _within(candidate, bounds.get("B")):
                weight = candidate
                break
        out["B"] = weight if weight is not None else draw("B", 1e-4, 1e4)
    else:
        out["B"] = draw("B", 0.1, 10.0)
    if scattering == "acPhDis":
        out["C"] = draw("C", 0.03, 30.0)
        out["D"] = draw("D", 0.03, 30.0)
    return out


def _temperatures(rng: np.random.Generator, low: float, high: float, count: int) -> np.ndarray:
    if count == 1:
        return np.array([float(rng.uniform(low, high))])
    base = np.linspace(low, high, count)
    step = (high - low) / (count - 1)
    jitter = rng.uniform(-0.3, 0.3, count) * step
    jitter[0] = jitter[-1] = 0.0
    t = np.clip(base + jitter, low, high)
    return np.unique(np.round(t, 3))


def _window_range(rng: np.random.Generator) -> tuple[float, float]:
    if rng.random() < 0.5:
        low, high = FIXED_WINDOWS[int(rng.integers(len(FIXED_WINDOWS)))]
        return float(low), float(high)
    low = float(rng.uniform(250.0, 350.0)) if rng.random() < 0.5 else _log_uniform(rng, 2.0, 900.0)
    width = _log_uniform(rng, 20.0, 1200.0)
    high = min(low + width, T_LIMITS[1])
    if high - low < 10.0:
        low = max(T_LIMITS[0], high - 20.0)
    return low, high


def _point_count(rng: np.random.Generator) -> int:
    return int(round(_log_uniform(rng, 5.0, 80.0)))


def draw_window(rng: np.random.Generator, quantities: tuple[str, ...]) -> Window:
    low, high = _window_range(rng)
    temperatures: dict[str, np.ndarray] = {}
    temperatures["seebeck"] = _temperatures(rng, low, high, _point_count(rng))
    if "resistivity" in quantities:
        temperatures["resistivity"] = (
            temperatures["seebeck"].copy()
            if rng.random() < 0.7
            else _temperatures(rng, low, high, _point_count(rng))
        )
    hall_sparse = False
    if "hall" in quantities:
        draw = rng.random()
        if draw < 0.1:
            hall_sparse = True
            count = int(rng.integers(1, 3))
        elif draw < 0.5:
            count = int(rng.integers(3, 16))
        else:
            count = int(rng.integers(5, 41))
        sub_low, sub_high = low, high
        if rng.random() < 0.5 and high - low > 40.0:
            span = high - low
            sub_low = low + float(rng.uniform(0.0, 0.3)) * span
            sub_high = high - float(rng.uniform(0.0, 0.3)) * span
        temperatures["hall"] = _temperatures(rng, sub_low, sub_high, count)
    return Window(temperatures, hall_sparse)


def draw_structure(rng: np.random.Generator) -> Structure:
    configuration = str(rng.choice(CONFIGURATIONS, p=np.array(CONFIGURATION_WEIGHTS)))
    n1 = int(rng.choice(VALLEYS))
    n2 = int(rng.choice(VALLEYS))
    m1 = _log_uniform(rng, 0.05, 10.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 100.0)
    if rng.random() < 0.95:
        mass_ratio = _log_uniform(rng, 0.05, 20.0)
    else:
        mass_ratio = _log_uniform(rng, 0.01, 100.0)
    offset_k, offset_class = _offset(rng, configuration)
    density, fill_class = _density(rng, configuration, m1)
    scattering = str(rng.choice(SCATTERING, p=np.array(SCATTERING_WEIGHTS)))
    mode = str(rng.choice(MODES, p=np.array(MODE_WEIGHTS)))
    parameters = _scattering_parameters(rng, scattering, mode, mass_ratio)
    windows = [draw_window(rng, QUANTITIES[mode]) for _ in range(int(rng.integers(2, 5)))]
    return Structure(
        configuration,
        n1,
        n2,
        m1,
        mass_ratio,
        offset_k,
        offset_class,
        fill_class,
        density,
        scattering,
        mode,
        parameters,
        windows,
    )


# Band offset slope (stage A, 21.12): half the structures keep α = 0, the others draw α uniformly
# within ±ALPHA_MAX_EV_PER_K. Gaps of semiconductors and the L–Σ offset of PbTe move by
# 1e-4 to 5e-4 eV/K (plan dpb-offset-slope §6; the table waits for a physicist).
ALPHA_ZERO_SHARE = 0.5
ALPHA_MAX_EV_PER_K = 5e-4


def draw_alpha(rng: np.random.Generator) -> float:
    """α from its own stream (`alpha_rng`), so the structure drawn with α = 0 is the same."""
    if rng.random() < ALPHA_ZERO_SHARE:
        return 0.0
    return float(rng.uniform(-ALPHA_MAX_EV_PER_K, ALPHA_MAX_EV_PER_K))

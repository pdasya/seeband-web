"""Single Kane band (SKB): acoustic-phonon transport in one band with two-band Kane dispersion.

Source: Lin and Liu, Sci. Rep. 12, 7056 (2022), Eqs. (1)–(14), (19)–(26); TDD §12–13 (#272) and
P37 (#283). Every formula here is the TDD's; nothing is tuned to a sample.

Dispersion: E(1 + E/E_K) = ħ²k²/(2m_b), with E_K > 0 the Kane gap (α = 1/E_K). In reduced
energy x = E/k_BT, with ε = k_BT/E_K: z = x(1 + εx), d = 1 + 2εx, Q = d² + 2.

Rate (K1, Lin–Liu Eq. 23): 1/τ ∝ T^{3/2}·√z·Q/d. It is Ravich's acoustic rate with equal
deformation potentials of the two Kane-coupled bands, K = Ξ_v/Ξ_c = 1: an assumption of the
model, not a fitted quantity (#283). No other scattering mechanism is derived for Kane here.

Integrals (K2): I(a, b, c) = ∫₀^∞ f(1 − f) xᵃ z^b Q^{c/2} dx, J₀ = I(0,1,−2), J₁ = I(1,1,−2),
J₂ = I(2,1,−2), U = I(0,½,−4), V = I(0,3/2,0).

Transport (K3, K4), with s = sign(m) (−1 valence band, holes; +1 conduction band, electrons) and
η = s·μ/(k_BT) measured into the band:
- S = −s·(k_B/e)·(J₁/J₀ − η)
- L = (k_B/e)²·[J₂/J₀ − (J₁/J₀)²]
- σ = 3A·J₀. As ε → 0, J₀ → F₀/3, so σ → A·F₀, SPB's acoustic amplitude A unchanged.
- n = (2|m| k_BT)^{3/2}·V/(3π²ħ³), which μ(T) holds at its 0 K value (one band, fixed carriers).
- r_H = U·V/J₀², R_H = −s·r_H/(e·n).

`band_mass` is the band-edge density-of-states mass m_D = N^{2/3}m_b, as SPB's: for isotropic,
identical valleys at fixed m_D the valley count N enters no measured quantity (the rate scales as
m_D^{3/2}/N = m_b^{3/2}, which A absorbs), so the model takes none. It enters only the curvature
of one valley in the band diagram, which is drawn for the DOS mass as SPB draws it.

Numerics: Gauss–Legendre in t = √x (the Hall integrand's √x endpoint becomes smooth), with panels
split at η − 16, η and η + 16 so that the Fermi window is resolved at any degeneracy, a window
from max(0, η − 60) to max(80, η + 60), and every integral scaled by exp(−min(η, 0)) so that
nondegenerate states do not underflow. Every temperature is evaluated at once.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from scipy.special import roots_legendre

from seeband_core import math_module as mm

_NODES, _WEIGHTS = roots_legendre(64)
_NODES.setflags(write=False)
_WEIGHTS.setflags(write=False)
_SPLITS = np.array([-16.0, 0.0, 16.0])
# The window either side of η; the omitted tails are below exp(−60) of the integrals.
_WINDOW = 60.0
_LOWEST_UPPER = 80.0
# μ(T): the relative tolerance of n(T) = n(0 K), and the most Newton steps.
_DENSITY_RTOL = 1e-13
_MAX_STEPS = 100

KANE_GAP_K_PER_EV = mm.e / mm.kB


class KaneDomainError(ValueError):
    """The parameters lie outside the model: no carriers in the band, or a non-positive gap."""


@dataclass(frozen=True)
class KaneMoments:
    """The integrals at each temperature, all scaled by the same exp(−min(η, 0)).

    `mean` is J₁/J₀ − η and `variance` J₂/J₀ − (J₁/J₀)², computed about η and about the mean so
    that neither cancels; `hall_factor` is U·V/J₀²; `log_v` is ln V unscaled."""

    j0: np.ndarray
    mean: np.ndarray
    variance: np.ndarray
    hall_factor: np.ndarray
    log_v: np.ndarray
    log_j0: np.ndarray


def _grid(eta: np.ndarray, eps: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Nodes x, weights w·f(1−f)·exp(−min(η,0)) and (1 − 2f), each of shape (n, nodes)."""
    lower = np.sqrt(np.maximum(0.0, eta - _WINDOW))
    upper = np.sqrt(np.maximum(_LOWEST_UPPER, eta + _WINDOW))
    inner = np.sqrt(
        np.clip(eta[:, None] + _SPLITS[None, :], (lower**2)[:, None], (upper**2)[:, None])
    )
    edges = np.sort(np.column_stack([lower, inner, upper]), axis=1)
    lo = edges[:, :-1, None]
    width = np.diff(edges, axis=1)[:, :, None]
    t = (lo + (_NODES + 1.0) * width / 2.0).reshape(eta.size, -1)
    # dx = 2t dt and the interval's Jacobian width/2.
    jacobian = (_WEIGHTS * width).reshape(eta.size, -1) * t
    x = t * t
    offset = x - eta[:, None]
    tail = np.exp(-np.abs(offset))
    occupancy = np.exp(-np.abs(offset) - np.minimum(eta, 0.0)[:, None]) / (1.0 + tail) ** 2
    # 1 − 2f = tanh((x − η)/2), which d/dη of f(1 − f) brings in.
    return x, jacobian * occupancy, np.tanh(offset / 2.0)


def _density_terms(eta: np.ndarray, eps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """ln V and d ln V/dη at each (η, ε)."""
    x, w, slope = _grid(eta, eps)
    z = x * (1.0 + eps[:, None] * x)
    v = np.sum(w * z**1.5, axis=1)
    dv = np.sum(w * slope * z**1.5, axis=1)
    return np.log(v) + np.minimum(eta, 0.0), dv / v


def density_terms(eta: np.ndarray, eps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """ln V(η, ε) unscaled and d ln V/dη, for a charge balance that holds a Kane band."""
    eta = np.asarray(eta, dtype=float)
    eps = np.broadcast_to(np.asarray(eps, dtype=float), eta.shape)
    if eta.size == 0:
        return np.zeros(eta.shape), np.zeros(eta.shape)
    return _density_terms(eta, eps)


def moments(eta: np.ndarray, eps: np.ndarray) -> KaneMoments:
    """The SKB integrals at reduced Fermi levels `eta` and nonparabolicities ε = k_BT/E_K."""
    eta = np.asarray(eta, dtype=float)
    eps = np.broadcast_to(np.asarray(eps, dtype=float), eta.shape)
    x, w, _ = _grid(eta, eps)
    e = eps[:, None]
    z = x * (1.0 + e * x)
    q = (1.0 + 2.0 * e * x) ** 2 + 2.0
    longitudinal = w * z / q
    j0 = np.sum(longitudinal, axis=1)
    offset = x - eta[:, None]
    mean = np.sum(longitudinal * offset, axis=1) / j0
    variance = np.sum(longitudinal * (offset - mean[:, None]) ** 2, axis=1) / j0
    u = np.sum(w * np.sqrt(z) / q**2, axis=1)
    v = np.sum(w * z**1.5, axis=1)
    scale = np.minimum(eta, 0.0)
    return KaneMoments(
        j0=j0,
        mean=mean,
        variance=variance,
        hall_factor=u * v / j0**2,
        log_v=np.log(v) + scale,
        log_j0=np.log(j0) + scale,
    )


# Deep enough in the tail that every moment has reached its η → −∞ value to rounding.
_NONDEGENERATE_ETA = -40.0


def nondegenerate_lorenz(eps: np.ndarray) -> np.ndarray:
    """L/(k_B/e)² for η → −∞ at ε = k_BT/E_K: the variance of x with weight e^(−x)·z/Q.

    It is 2 at ε = 0, the parabolic acoustic value, and falls as ε grows (1.80 at ε = 0.086).
    """
    eps = np.asarray(eps, dtype=float)
    return moments(np.full(eps.shape, _NONDEGENERATE_ETA), eps).variance


def check_parameters(band_mass: float, fermi_energy_k: float, kane_gap_ev: float) -> None:
    for name, value in (
        ("band_mass", band_mass),
        ("fermi_energy", fermi_energy_k),
        ("kane_gap_ev", kane_gap_ev),
    ):
        if not np.isfinite(value):
            raise KaneDomainError(f"{name} must be finite")
    if band_mass == 0:
        raise KaneDomainError("The Kane band mass must not be 0")
    if kane_gap_ev <= 0:
        raise KaneDomainError("The Kane gap E_K must be positive")
    if np.sign(band_mass) * fermi_energy_k <= 0:
        raise KaneDomainError(
            "The 0 K Fermi energy must lie inside the band: sign(m)·E_F > 0 (no carriers otherwise)"
        )


def reduced_fermi_levels(
    temperature_k: np.ndarray,
    band_mass: float,
    fermi_energy_k: float,
    kane_gap_ev: float,
    guess: np.ndarray | None = None,
) -> np.ndarray:
    """η(T) into the band such that n(T) equals the density of the 0 K Fermi energy.

    n(0 K) ∝ [E_F(1 + E_F/E_K)]^{3/2} and n(T) ∝ T^{3/2}·V(η, ε): the mass cancels, as in SPB, so
    the condition is ln V(η, ε) = (3/2)·ln[(E_F/T)(1 + E_F/E_K)]. ln V rises strictly with η; a
    Newton step on it, kept inside the bracket the signs of the residual give, converges at every
    temperature at once."""
    check_parameters(band_mass, fermi_energy_k, kane_gap_ev)
    t = np.asarray(temperature_k, dtype=float)
    if t.ndim != 1 or not np.all(np.isfinite(t)) or np.any(t <= 0):
        raise ValueError("Temperatures must be a finite positive one-dimensional array")
    gap_k = kane_gap_ev * KANE_GAP_K_PER_EV
    fermi = abs(fermi_energy_k)
    eps = t / gap_k
    zf = (fermi / t) * (1.0 + fermi / gap_k)
    target = 1.5 * np.log(zf)
    if guess is not None and np.shape(guess) == t.shape and np.all(np.isfinite(guess)):
        eta = np.array(guess, dtype=float)
    else:
        # Degenerate: x(1 + εx) = z_F; nondegenerate: V ≈ Γ(5/2)·e^η at small ε.
        degenerate = 2.0 * zf / (1.0 + np.sqrt(1.0 + 4.0 * eps * zf))
        eta = np.where(degenerate > 2.0, degenerate, target - np.log(1.329340388))
    # ln V carries round-off of a few ulp of its own size, so the tolerance scales with it.
    tolerance = _DENSITY_RTOL * np.maximum(1.0, np.abs(target))
    lo = np.full_like(t, -np.inf)
    hi = np.full_like(t, np.inf)
    active = np.arange(t.size)
    residual = np.full_like(t, np.inf)
    for _ in range(_MAX_STEPS):
        # Only the temperatures not yet converged are evaluated again.
        log_v, slope = _density_terms(eta[active], eps[active])
        g = log_v - target[active]
        residual[active] = g
        pending = np.abs(g) > tolerance[active]
        if not np.any(pending):
            return eta
        active, g, slope = active[pending], g[pending], slope[pending]
        e, lo_a, hi_a = eta[active], lo[active], hi[active]
        lo_a = np.where(g < 0, np.maximum(lo_a, e), lo_a)
        hi_a = np.where(g > 0, np.minimum(hi_a, e), hi_a)
        # Large Newton jumps are limited; outside the bracket, bisect where it is closed.
        trial = e + np.clip(-g / slope, -20.0, 20.0)
        outside = (trial <= lo_a) | (trial >= hi_a)
        closed = np.isfinite(lo_a) & np.isfinite(hi_a)
        trial = np.where(outside & closed, 0.5 * (lo_a + hi_a), trial)
        trial = np.where(outside & ~closed & np.isfinite(lo_a), lo_a + 20.0, trial)
        trial = np.where(outside & ~closed & np.isfinite(hi_a), hi_a - 20.0, trial)
        lo[active], hi[active] = lo_a, hi_a
        if np.all(trial == e):
            break  # a closed bracket one ulp wide: no further progress is possible
        eta[active] = trial
    worst = int(np.argmax(np.abs(residual) / tolerance))
    raise mm.ChemicalPotentialError(
        float(t[worst]), "SKB density condition did not converge", float(residual[worst])
    )


def zero_temperature_density_per_m3(
    band_mass: float, fermi_energy_k: float, kane_gap_ev: float
) -> float:
    """n = [2|m|·k_B·E_F(1 + E_F/E_K)]^{3/2}/(3π²ħ³), E_F in K, m the DOS mass in mₑ."""
    check_parameters(band_mass, fermi_energy_k, kane_gap_ev)
    fermi = abs(fermi_energy_k)
    gamma_j = mm.kB * fermi * (1.0 + fermi / (kane_gap_ev * KANE_GAP_K_PER_EV))
    return float((2.0 * abs(band_mass) * mm.me * gamma_j) ** 1.5 / (3.0 * np.pi**2 * mm.hbar**3))


def curves(
    temperature_k: np.ndarray,
    parameters: Mapping[str, float],
    guess: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Every SKB curve at `temperature_k`, in SI units and K. `A` may be absent (S alone)."""
    mass = float(parameters["band_mass"])
    fermi = float(parameters["fermi_energy"])
    gap = float(parameters["kane_gap_ev"])
    t = np.asarray(temperature_k, dtype=float)
    eta = reduced_fermi_levels(t, mass, fermi, gap, guess)
    m = moments(eta, t / (gap * KANE_GAP_K_PER_EV))
    sign = float(np.sign(mass))
    unit = mm.kB / mm.e
    lorenz = unit**2 * m.variance
    out = {
        "reduced_fermi_level": eta,
        "chemical_potential_k": sign * eta * t,
        "seebeck_v_per_k": -sign * unit * m.mean,
        "lorenz_w_ohm_per_k2": lorenz,
        "hall_factor": m.hall_factor,
    }
    density = zero_temperature_density_per_m3(mass, fermi, gap)
    out["carrier_concentration_per_m3"] = np.full_like(t, density)
    out["hall_m3_per_c"] = -sign * m.hall_factor / (mm.e * density)
    if "A" in parameters:
        amplitude = float(parameters["A"])
        if not amplitude > 0:
            raise KaneDomainError("Conductivity amplitude must be positive")
        sigma = 3.0 * amplitude * np.exp(m.log_j0)
        out["electrical_conductivity_s_per_m"] = sigma
        out["resistivity_ohm_m"] = 1.0 / sigma
        out["electronic_thermal_conductivity_w_per_m_k"] = lorenz * sigma * t
        out["mobility_m2_per_v_s"] = sigma / (mm.e * density)
    for name, values in out.items():
        if not np.all(np.isfinite(values)):
            raise KaneDomainError(f"The SKB {name} is not finite")
    return out


def dispersion_k(wavevector_per_m: np.ndarray, band_mass: float, kane_gap_ev: float) -> np.ndarray:
    """E(k) in K from the band edge, signed as the band: 2γ/(1 + √(1 + 4γ/E_K)), γ = ħ²k²/2m.

    The rationalised root keeps the band-edge curvature exact."""
    k = np.asarray(wavevector_per_m, dtype=float)
    gamma = mm.hbar**2 * k**2 / (2.0 * abs(band_mass) * mm.me * mm.kB)
    gap_k = kane_gap_ev * KANE_GAP_K_PER_EV
    return float(np.sign(band_mass)) * 2.0 * gamma / (1.0 + np.sqrt(1.0 + 4.0 * gamma / gap_k))


__all__ = [
    "KANE_GAP_K_PER_EV",
    "KaneDomainError",
    "KaneMoments",
    "check_parameters",
    "curves",
    "density_terms",
    "dispersion_k",
    "moments",
    "nondegenerate_lorenz",
    "reduced_fermi_levels",
    "zero_temperature_density_per_m3",
]

"""S, ρ and R_H of a KPB or TPB structure from the Boltzmann equation, without `seeband_core`.

Moments of e²v²τ over each band, with 1/τ from golden-rule prefactors: acoustic phonons ∝ m^1.5·kT·
√E/b, alloy ∝ m^1.5·√E/b, unscreened ionized impurities ∝ m^-1/2·E^-3/2·M²/b, a Kane band by
Ravich's acoustic rate with equal deformation potentials. SI units, energies of edges and barriers
in K. The grain-boundary term (majority carriers, bulk energy shape), the meaning of b and of the
crossovers and the scale of A follow the core's definitions: this checks how they are computed, not
whether they hold in a material.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
from scipy.optimize import brentq

from neural_start.composition_gen import SIGN, Drawn

KB, E, HBAR, ME = 1.380649e-23, 1.602176634e-19, 6.62607015e-34 / (2 * math.pi), 9.1093837139e-31
K_PER_EV = E / KB
T0 = 300.0
NODES = 1201
# Reduced distance from a band edge below which a band holds no carriers in float64.
EMPTY = -600.0

Rate = Callable[[int, np.ndarray, float], np.ndarray]


def _grid(eta: float) -> tuple[np.ndarray, np.ndarray]:
    """x = E/kT and Simpson weights in √x over the Fermi window."""
    u = np.linspace(math.sqrt(max(0.0, eta - 45)), math.sqrt(max(eta, 0.0) + 45), NODES)
    w = np.ones(NODES)
    w[1:-1:2], w[2:-1:2] = 4, 2
    # The first node can sit on the band edge, where v = 0 and 1/τ is 0 or infinite.
    return np.maximum(u * u, 1e-30), 2 * u * w * (u[1] - u[0]) / 3


def _occupation(x: np.ndarray, eta: float) -> tuple[np.ndarray, np.ndarray]:
    a = np.clip(x - eta, -700, 700)
    f = 1 / (1 + np.exp(a))
    return f, f / (1 + np.exp(-a))


class Transport:
    def __init__(self, s: Drawn) -> None:
        self.s = s
        self.law = s.scattering.removesuffix("GB")
        self.barrier = s.scattering.endswith("GB")
        self.signs = [SIGN[t] for t in s.types]
        self.masses = [s.m1 * r for r in s.ratios]
        self.gaps = [g * K_PER_EV for g in s.kane_gaps_ev]
        self.crossovers = s.crossovers if self.law == "acPhDis" else (0.0,) * len(s.types)

    def _eta(self, i: int, mu: float, t: float) -> float:
        return self.signs[i] * (mu - self.s.offsets_k[i]) / t

    def _kane(self, i: int, energy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """γ(E) = E(1 + E/E_K) and dγ/dE."""
        a = 1 / (self.gaps[i] * KB) if self.gaps[i] else 0.0
        return energy * (1 + a * energy), 1 + 2 * a * energy

    def _carriers(self, i: int, mu: float, t: float) -> float:
        eta = self._eta(i, mu, t)
        if eta < EMPTY:
            return 0.0
        x, w = _grid(eta)
        gamma, _ = self._kane(i, x * t * KB)
        k3 = (2 * self.masses[i] * ME * gamma) ** 1.5 / HBAR**3
        return self.s.valleys[i] / (3 * math.pi**2) * float((w * _occupation(x, eta)[1] * k3).sum())

    def _mu(self, t: float) -> float:
        bands = range(len(self.signs))
        net = self.s.density
        low, high = min(self.s.offsets_k) - 30 * t, max(self.s.offsets_k) + 30 * t

        def balance(mu: float) -> float:
            n = [self._carriers(i, mu, t) for i in bands]
            if net == 0:
                electrons = sum(n[i] for i in bands if self.signs[i] > 0)
                holes = sum(n[i] for i in bands if self.signs[i] < 0)
                return math.log(electrons + 1e-280) - math.log(holes + 1e-280)
            charge = sum(self.signs[i] * n[i] for i in bands)
            return (charge - net) / (sum(n) + abs(net))

        while balance(low) > 0:
            low -= abs(low) + 1e3
        while balance(high) < 0:
            high += abs(high) + 1e3
        return float(brentq(balance, low, high, xtol=1e-11, rtol=1e-15, maxiter=500))

    def _acoustic(self, i: int, energy: np.ndarray, t: float) -> np.ndarray:
        rate = self.masses[i] ** 1.5 * t / self.s.weights[i]
        if not self.gaps[i]:
            return rate * np.sqrt(energy)
        gamma, slope = self._kane(i, energy)
        z = energy / (self.gaps[i] * KB)
        return rate * np.sqrt(gamma) * slope * (1 - (8 / 3) * z * (1 + z) / slope**2)

    def _bulk(self, i: int, energy: np.ndarray, t: float) -> np.ndarray:
        if self.law == "ionized":
            m = self.masses[i]
            return energy**-1.5 * m**-0.5 * self.s.ratios[i] ** 2 / self.s.weights[i]
        if self.law == "dis":
            return self._acoustic(i, energy, 1.0)
        return self._acoustic(i, energy, t) + self.crossovers[i] * self._acoustic(i, energy, T0)

    def _boundary(self, i: int, t: float) -> float:
        """μ₀/μ_GB of a majority band, G for band 1 at 300 K: μ₀ ∝ b·m^-5/2·T^-3/2 (T^-1/2 for
        alloy), μ_GB ∝ (mT)^-1/2·exp(−E_b/T)."""
        net = self.s.density
        majority = math.copysign(1.0, net) if net else self.signs[0]
        if not self.barrier or self.signs[i] != majority:
            return 0.0
        power = 0.5 if self.law == "dis" else 1.5
        shape = self.s.weights[i] * self.s.ratios[i] ** -2.0 * (t / T0) ** (0.5 - power)
        return self.s.gb_ratio * shape * math.exp(self.s.gb_barrier_k * (1 / t - 1 / T0))

    def _rate(self, i: int, energy: np.ndarray, t: float) -> np.ndarray:
        phonon = 1.0 if self.law == "dis" else t
        return self._bulk(i, energy, t) + self._boundary(i, t) * self._acoustic(i, energy, phonon)

    def _amplitude_scale(self) -> float:
        """τ in units of the drawn A (or F): σ₁ = A·F₀ (acPh), F·T·F₀ (dis), A·(T/300)³·F₂
        (ionized) for band 1, parabolic, at 300 K and η = 1."""
        x, w = _grid(1.0)
        f, df = _occupation(x, 1.0)
        energy, m = x * T0 * KB, self.masses[0]
        k = np.sqrt(2 * m * ME * energy) / HBAR
        rate = {"ionized": energy**-1.5 * m**-0.5}.get(self.law, m**1.5 * np.sqrt(energy))
        rate = rate * (1.0 if self.law in ("ionized", "dis") else T0)
        core = self.s.valleys[0] * k**2 / (math.pi**2 * HBAR) * (HBAR * k / (m * ME)) / 3
        sigma = E**2 * float((core / rate * df * w).sum())
        integral = float((w * x ** (2 if self.law == "ionized" else 0) * f).sum())
        return self.s.amplitude * integral * (T0 if self.law == "dis" else 1.0) / sigma

    def curves(self, t: float) -> dict[str, float]:
        mu = self._mu(t)
        k0 = k1 = hall = 0.0
        for i, sign in enumerate(self.signs):
            eta = self._eta(i, mu, t)
            if eta < EMPTY:
                continue
            x, w = _grid(eta)
            energy = x * t * KB
            gamma, slope = self._kane(i, energy)
            m = self.masses[i] * ME
            k = np.sqrt(2 * m * gamma) / HBAR
            tau = 1 / self._rate(i, energy, t)
            core = self.s.valleys[i] * k**2 / (math.pi**2 * HBAR) * (HBAR * k / (m * slope)) / 3
            core = core * tau * _occupation(x, eta)[1] * w
            k0 += E**2 * float(core.sum())
            k1 -= sign * KB * E * float((core * (x - eta)).sum())
            hall -= sign * E**3 * float((core * tau / (m * slope)).sum())
        return {
            "seebeck": k1 / k0,
            "resistivity": 1 / (k0 * self._amplitude_scale()),
            "hall": hall / k0**2,
        }

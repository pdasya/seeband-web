"""Three parabolic bands with ionized impurities against an independent calculation (TDD §11).

The independent side does not use the core: SI energy integrals per band with an explicit
τᵢ(E) = τ₀ᵢ(E/k_B·300 K)^{3/2}, the spin-2 density of states Nᵢ(2mᵢ)^{3/2}√E/(2π²ħ³), v² = 2E/mᵢ,
CODATA constants from SciPy and its own μ(T) root from the zero-temperature excess.

- σᵢ = e²∫τ(2E/3m)g(−∂f/∂E)dE and σᵢ²R_H,ᵢ = −sᵢ(e³/m)∫τ²(2E/3m)g(−∂f/∂E)dE, so R_H = −1/(ne)
  for one degenerate CB with constant τ.
- σᵢ ∝ Nᵢ√mᵢ τ₀ᵢ, so τ₀ᵢ/τ₀₁ = bᵢ/Mᵢ^{3/2} realises the core's weight (Nᵢ/N₁)bᵢ/Mᵢ, and equal
  impurities, τ₀ᵢ ∝ √mᵢ, correspond to bᵢ = Mᵢ².

Amplitude-free quantities (μ, S, R_H, L, band fractions) are compared directly; σ(T) up to its
constant amplitude.
"""

import math

import numpy as np
import pytest
from scipy import constants
from scipy.integrate import quad
from scipy.optimize import brentq
from seeband_core.band_composition import BandComposition, ParabolicBand, composition_curves

KB, E, HBAR, ME = constants.k, constants.e, constants.hbar, constants.m_e
E0_J = KB * 300.0
T = np.array([80.0, 300.0, 900.0])
TAU_01_S = 1e-14


def _minus_df(x: float, eta: float) -> float:
    z = (x - eta) / 2
    return 0.0 if abs(z) > 350 else 1 / (4 * math.cosh(z) ** 2)


def _occupation(x: float, eta: float) -> float:
    z = x - eta
    return math.exp(-z) / (1 + math.exp(-z)) if z > 0 else 1 / (1 + math.exp(z))


def _moment(power: float, eta: float, weight=_minus_df) -> float:
    upper = max(eta, 0.0) + 120
    points = [eta] if 0 < eta < upper else None
    value, _ = quad(
        lambda x: x**power * weight(x, eta),
        0,
        upper,
        points=points,
        epsabs=0,
        epsrel=1e-13,
        limit=400,
    )
    return value


class _Band:
    def __init__(self, kind: str, valleys: int, mass_me: float, edge_k: float, tau0_s: float):
        self.sign = 1 if kind == "cb" else -1
        self.mass = mass_me * ME
        self.edge_k, self.tau0 = edge_k, tau0_s
        self.dos = valleys * (2 * self.mass) ** 1.5 / (2 * math.pi**2 * HBAR**3)

    def eta(self, mu_k: float, t: float) -> float:
        return self.sign * (mu_k - self.edge_k) / t

    def density(self, mu_k: float, t: float) -> float:
        return self.dos * (KB * t) ** 1.5 * _moment(0.5, self.eta(mu_k, t), _occupation)

    def density_at_zero(self, fermi_k: float) -> float:
        depth = self.sign * (fermi_k - self.edge_k)
        return 0.0 if depth <= 0 else self.dos * (KB * depth) ** 1.5 / 1.5

    def transport(self, mu_k: float, t: float) -> tuple[float, float, float, float]:
        eta, kt = self.eta(mu_k, t), KB * t
        j3, j4, j5, j45 = (_moment(p, eta) for p in (3, 4, 5, 4.5))
        base = self.dos * kt**1.5 * 2 / (3 * self.mass)
        sigma = E**2 * self.tau0 * base * (kt / E0_J) ** 1.5 * j3
        seebeck = -self.sign * (KB / E) * (j4 / j3 - eta)
        lorenz = (KB / E) ** 2 * (j5 / j3 - (j4 / j3) ** 2)
        hall = -self.sign * E**3 / self.mass * self.tau0**2 * base * (kt / E0_J) ** 3 * j45
        return sigma, seebeck, lorenz, hall


def _independent(bands: list[_Band], fermi_k: float) -> dict[str, np.ndarray]:
    excess = sum(b.sign * b.density_at_zero(fermi_k) for b in bands)
    rows = []
    for t in T:
        mu = brentq(
            lambda m: sum(b.sign * b.density(m, t) for b in bands) - excess,  # noqa: B023
            -2e5,
            2e5,
            xtol=1e-12,
            rtol=4 * np.finfo(float).eps,
            maxiter=500,
        )
        sigma, seebeck, lorenz, hall = np.array([b.transport(mu, t) for b in bands]).T
        w = sigma / sigma.sum()
        rows.append((mu, sigma.sum(), w @ seebeck, hall.sum() / sigma.sum() ** 2, w @ lorenz, w))
    mu, sigma, seebeck, hall, lorenz, w = zip(*rows, strict=True)
    return {
        "mu": np.array(mu),
        "sigma": np.array(sigma),
        "S": np.array(seebeck),
        "RH": np.array(hall),
        "L": np.array(lorenz),
        "w": np.array(w),
    }


def _core(spec, fermi_k, m1_me, amplitude=1.0, fit_mode="s_rho_hall"):
    bands = tuple(
        ParabolicBand(f"b{i + 1}", kind, valleys, edge, ratio, weight)
        for i, (kind, valleys, ratio, edge, weight) in enumerate(spec)
    )
    composition = BandComposition(bands, fermi_k, m1_me)
    return composition_curves(composition, T, "ionized", fit_mode, amplitude)


# (type, N, M, edge in K, b); band 1 is the reference. Unequal masses and valley counts.
CASES = {
    "VB+CB+VB": (
        [("vb", 1, 1.0, 0.0, 1.0), ("cb", 3, 2.5, 1200.0, 0.7), ("vb", 4, 0.4, -800.0, 12.0)],
        150.0,
        0.6,
    ),
    "CB+CB+CB": (
        [("cb", 2, 1.0, 0.0, 1.0), ("cb", 1, 0.3, -400.0, 3.0), ("cb", 6, 4.0, 2500.0, 0.05)],
        -60.0,
        1.3,
    ),
    "VB+VB+VB": (
        [("vb", 4, 1.0, 0.0, 1.0), ("vb", 12, 7.0, 300.0, 40.0), ("vb", 1, 0.15, 300.0, 0.2)],
        -900.0,
        0.25,
    ),
    "CB+VB+CB": (
        [("cb", 1, 1.0, 0.0, 1.0), ("vb", 3, 2.5, 1200.0, 0.7), ("cb", 4, 0.4, -800.0, 12.0)],
        150.0,
        0.6,
    ),
}


@pytest.mark.parametrize("law", ["empirical", "equal_impurities"])
@pytest.mark.parametrize("case", CASES)
def test_each_band_and_the_totals_match_an_independent_boltzmann_calculation(case, law):
    spec, fermi_k, m1 = CASES[case]
    if law == "equal_impurities":
        spec = [(k, n, m, e, 1.0 if i == 0 else m**2) for i, (k, n, m, e, _) in enumerate(spec)]
        taus = [TAU_01_S * math.sqrt(m) for (_, _, m, _, _) in spec]
    else:
        taus = [TAU_01_S * b / m**1.5 for (_, _, m, _, b) in spec]
    expected = _independent(
        [_Band(k, n, m1 * m, e, tau) for (k, n, m, e, _), tau in zip(spec, taus, strict=True)],
        fermi_k,
    )
    found = _core(spec, fermi_k, m1)
    np.testing.assert_allclose(found["chemical_potential_k"], expected["mu"], rtol=0, atol=1e-8)
    np.testing.assert_allclose(found["seebeck_v_per_k"], expected["S"], rtol=1e-10, atol=1e-13)
    np.testing.assert_allclose(found["hall_m3_per_c"], expected["RH"], rtol=1e-10)
    np.testing.assert_allclose(found["lorenz_number_w_ohm_per_k2"], expected["L"], rtol=1e-10)
    fractions = np.array([found[f"b{i + 1}.conductivity_fraction"] for i in range(3)]).T
    np.testing.assert_allclose(fractions, expected["w"], rtol=0, atol=1e-11)
    ratio = found["electrical_conductivity_s_per_m"] / expected["sigma"]
    np.testing.assert_allclose(ratio, ratio[0], rtol=1e-10)
    # S-only holds the same bᵢ, so it gives the same S.
    s_only = _core(spec, fermi_k, m1, fit_mode="s")["seebeck_v_per_k"]
    np.testing.assert_array_equal(s_only, found["seebeck_v_per_k"])


def test_relabelling_with_another_reference_band_gives_the_same_curves():
    spec, fermi_k, m1 = CASES["VB+CB+VB"]
    found = _core(spec, fermi_k, m1)
    (k1, n1, m_1, e1, b1), (k2, n2, m_2, e2, b2), (k3, n3, m_3, e3, b3) = spec
    relabelled = [
        (k2, n2, 1.0, 0.0, 1.0),
        (k3, n3, m_3 / m_2, e3 - e2, b3 / b2),
        (k1, n1, m_1 / m_2, e1 - e2, b1 / b2),
    ]
    amplitude = (n2 / n1) * b2 / m_2  # the new reference band's channel factor
    again = _core(relabelled, fermi_k - e2, m1 * m_2, amplitude)
    np.testing.assert_allclose(
        again["chemical_potential_k"] + e2, found["chemical_potential_k"], rtol=1e-12
    )
    for key in (
        "seebeck_v_per_k",
        "resistivity_ohm_m",
        "hall_m3_per_c",
        "lorenz_number_w_ohm_per_k2",
    ):
        np.testing.assert_allclose(again[key], found[key], rtol=1e-12, err_msg=key)


def test_an_empty_third_band_reduces_to_the_two_band_result():
    # test_band_composition ties two bands to explicit DPB (#247) for ionized impurities.
    spec, fermi_k, m1 = CASES["VB+CB+VB"]
    two = _core(spec[:2], fermi_k, m1)
    far = _core([*spec[:2], ("vb", 4, 0.4, -60000.0, 12.0)], fermi_k, m1)
    for key in ("chemical_potential_k", "seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
        np.testing.assert_allclose(far[key], two[key], rtol=1e-12, err_msg=key)

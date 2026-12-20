"""P37 (#283): the single Kane band (SKB), checked against independent values and limits.

- E_K → ∞ is production SPB (acoustic phonons) in S, ρ, R_H and L.
- The integrals equal an independent adaptive quadrature (scipy `quad`) of the TDD's K2.
- Lin and Liu's Tables 1–2: their published SKBcal masses within the paper's 0.2 %, and the TDD's
  design anchors, computed with the same core constants, within 1e-8.
- The TDD rate bracket Q/(3d²) is Ravich's [(1 − A)² − B] at K = Ξ_v/Ξ_c = 1.
- μ(T) keeps the 0 K density; the Hall factor reaches 3π/8 nondegenerate and parabolic.
"""

import math
import time

import numpy as np
import pytest
from scipy.integrate import quad
from seeband_core import kane_band as kb
from seeband_core import math_module as mm
from seeband_core.kane_model import GAP_BELOW_BIPOLAR_LIMIT, GAP_BOUNDS, SkbModel
from seeband_core.model_interface import CurveRequest, FitRequest, Measurement
from seeband_core.spb_dpb_evaluation import evaluate_quantity

T = np.linspace(50.0, 800.0, 40)


@pytest.mark.parametrize(
    ("mass", "fermi"), [(1.3, 300.0), (-0.4, -1500.0), (2.0, 20.0), (-1.0, -3000.0), (0.05, 5.0)]
)
def test_an_infinite_gap_is_spb(mass: float, fermi: float) -> None:
    p = {"band_mass": mass, "fermi_energy": fermi, "kane_gap_ev": 1e9, "A": 4e4}
    curves = kb.curves(T, p)
    for quantity, key in (
        ("seebeck", "seebeck_v_per_k"),
        ("resistivity", "resistivity_ohm_m"),
        ("hall", "hall_m3_per_c"),
    ):
        spb = evaluate_quantity(quantity, T, p, "spb_s_rho_rh", "acPh", 1.0)
        np.testing.assert_allclose(curves[key], spb, rtol=1e-8, err_msg=quantity)
    np.testing.assert_allclose(
        curves["lorenz_w_ohm_per_k2"], mm.spb_lorNum_vs_temp(T, fermi, mass), rtol=1e-8
    )


def _reference(eta: float, eps: float) -> tuple[float, float, float, float]:
    """J₁/J₀ − η, J₂/J₀ − (J₁/J₀)², U·V/J₀² and ln V by adaptive quadrature."""

    def window(x: float) -> float:
        return 0.25 / math.cosh((x - eta) / 2) ** 2

    def integral(a: int, b: float, c: int) -> float:
        def f(x: float) -> float:
            z = x * (1 + eps * x)
            q = (1 + 2 * eps * x) ** 2 + 2
            return window(x) * x**a * z**b * q ** (c / 2)

        top = max(eta, 0) + 80
        points = [p for p in (eta - 10, eta, eta + 10) if 0 < p < top]
        return quad(f, 0, top, points=points or None, epsabs=0, epsrel=1e-13, limit=500)[0]

    j0, j1, j2 = (integral(a, 1, -2) for a in (0, 1, 2))
    u, v = integral(0, 0.5, -4), integral(0, 1.5, 0)
    return j1 / j0 - eta, j2 / j0 - (j1 / j0) ** 2, u * v / j0**2, math.log(v)


@pytest.mark.parametrize("eta", [-6.0, -1.0, 0.0, 3.0, 15.0, 40.0])
@pytest.mark.parametrize("eps", [0.0, 0.05, 0.4, 3.0])
def test_the_integrals_are_those_of_an_independent_quadrature(eta: float, eps: float) -> None:
    m = kb.moments(np.array([eta]), np.array([eps]))
    mean, variance, hall, log_v = _reference(eta, eps)
    assert m.mean[0] == pytest.approx(mean, rel=1e-9, abs=1e-11)
    assert m.variance[0] == pytest.approx(variance, rel=1e-9)
    assert m.hall_factor[0] == pytest.approx(hall, rel=1e-9)
    assert m.log_v[0] == pytest.approx(log_v, rel=1e-10, abs=1e-10)


def test_the_parabolic_nondegenerate_hall_factor_is_3pi_over_8() -> None:
    m = kb.moments(np.array([-20.0]), np.array([0.0]))
    assert m.hall_factor[0] == pytest.approx(3 * math.pi / 8, rel=1e-8)


def test_the_rate_bracket_is_ravich_at_equal_deformation_potentials() -> None:
    x = np.linspace(0, 60, 601)
    for eps in (0.05, 0.1, 0.2, 0.5, 3.0):
        d = 1 + 2 * eps * x
        z = x * (1 + eps * x)
        a = eps * x * (1 - 1.0) / d
        b = 8 * eps * z * 1.0 / (3 * d**2)
        np.testing.assert_allclose((1 - a) ** 2 - b, (d**2 + 2) / (3 * d**2), atol=1e-14)


@pytest.mark.parametrize(("mass", "fermi", "gap"), [(0.3, 800.0, 0.2), (-2.0, -50.0, 0.05)])
def test_the_chemical_potential_keeps_the_zero_kelvin_density(
    mass: float, fermi: float, gap: float
) -> None:
    eta = kb.reduced_fermi_levels(T, mass, fermi, gap)
    log_v = kb.moments(eta, T / (gap * kb.KANE_GAP_K_PER_EV)).log_v
    density = (
        (2 * abs(mass) * mm.me * mm.kB * T) ** 1.5 * np.exp(log_v) / (3 * math.pi**2 * mm.hbar**3)
    )
    np.testing.assert_allclose(
        density, kb.zero_temperature_density_per_m3(mass, fermi, gap), rtol=1e-12
    )
    curves = kb.curves(T, {"band_mass": mass, "fermi_energy": fermi, "kane_gap_ev": gap})
    # R_H = −sign(m)·r_H/(e n); holes (m < 0) give R_H > 0 and S > 0.
    assert np.all(np.sign(curves["hall_m3_per_c"]) == -np.sign(mass))
    assert np.all(np.sign(curves["seebeck_v_per_k"]) == -np.sign(mass))


# Lin and Liu (2022), Tables 1–2 (pp. 11–12): T [K], E_K [eV], signed S [V/K], n_H [m⁻³], and their
# SKBcal m_D/mₑ, N = K = 1. The TDD §13 replays them (scripts/verify_skb_design_reference.py).
LIN_LIU = [
    (350, 0.43, 342.3e-6, 3.646e24, 0.9523),
    (400, 0.43, 354.4e-6, 4.327e24, 1.031),
    (425, 0.43, 367.3e-6, 4.894e24, 1.169),
    (525, 0.43, 395.7e-6, 14.71e24, 2.484),
    (550, 0.43, 370.7e-6, 22.28e24, 2.573),
    (600, 0.43, 366.0e-6, 33.96e24, 3.023),
    (300, 0.39, -47.75e-6, 2.260e24, 0.03877),
    (400, 0.39, -71.77e-6, 2.252e24, 0.04488),
    (500, 0.39, -86.59e-6, 2.240e24, 0.04480),
    (600, 0.39, -103.8e-6, 2.252e24, 0.04728),
    (700, 0.39, -108.6e-6, 2.417e24, 0.04560),
]
# The TDD's anchors with the core's CODATA 2022 constants: (η, r_H, m_D/mₑ).
ANCHORS = {
    350: (-1.983784063904367, 1.3600870575730852, 0.9522753322585457),
    300: (4.77681701828924, 1.1422377676033464, 0.03876149027574691),
}


def _invert(temperature: float, gap: float, seebeck: float, hall_density: float) -> tuple:
    """Lin and Liu's single-band procedure: η from |S|, then r_H and m_D from n_H."""
    eps = np.array([temperature * mm.kB / (gap * mm.e)])
    lo, hi = -15.0, 15.0
    for _ in range(80):
        eta = (lo + hi) / 2
        s = mm.kB / mm.e * kb.moments(np.array([eta]), eps).mean[0]
        lo, hi = (eta, hi) if s > abs(seebeck) else (lo, eta)
    m = kb.moments(np.array([eta]), eps)
    v = math.exp(m.log_v[0])
    r_h = m.hall_factor[0]
    mass = (
        mm.hbar**2
        / (2 * mm.kB * temperature * mm.me)
        * (3 * math.pi**2 * r_h * hall_density / v) ** (2 / 3)
    )
    return eta, r_h, mass


@pytest.mark.parametrize("row", LIN_LIU, ids=lambda r: f"{r[0]}K-{r[1]}eV")
def test_lin_liu_published_masses(row: tuple) -> None:
    temperature, gap, seebeck, hall_density, published = row
    eta, r_h, mass = _invert(temperature, gap, seebeck, hall_density)
    assert mass == pytest.approx(published, rel=2e-3)
    if temperature in ANCHORS and (temperature == 350) == (seebeck > 0):
        np.testing.assert_allclose((eta, r_h, mass), ANCHORS[temperature], rtol=1e-8)


@pytest.mark.timing
def test_the_curves_are_fast_at_many_points() -> None:
    t = np.linspace(50.0, 800.0, 2000)
    p = {"band_mass": 0.3, "fermi_energy": 800.0, "kane_gap_ev": 0.2, "A": 4e4}
    kb.curves(t, p)
    began = time.perf_counter()
    kb.curves(t, p)
    assert time.perf_counter() - began < 2.0


def test_the_dispersion_is_kane() -> None:
    k = np.linspace(-3e9, 3e9, 31)
    energy = kb.dispersion_k(k, -0.2, 0.3) * mm.kB
    gamma = mm.hbar**2 * k**2 / (2 * 0.2 * mm.me)
    gap = 0.3 * mm.e
    np.testing.assert_allclose(-energy * (1 - energy / gap), gamma, rtol=1e-12, atol=1e-40)


TRUE = {"band_mass": 0.22, "fermi_energy": 450.0, "kane_gap_ev": 0.18, "A": 26000.0}
FIT_T = np.linspace(80.0, 800.0, 25)
BOUNDS = {"band_mass": (-100, 100), "fermi_energy": (-3000, 3000), "A": (0.1, 1e7)}


def _measurements(noise: float = 0.0) -> dict:
    found = SkbModel().measured_values(
        "skb_s_rho_rh", TRUE, FIT_T, "acPh", None, ("seebeck", "resistivity", "hall")
    )
    rng = np.random.default_rng(20261210)
    return {
        q: Measurement(FIT_T, v * (1 + noise * rng.standard_normal(v.size)))
        for q, v in found.items()
    }


def _fit(mode: str, held: frozenset[str], noise: float = 0.0, **start: float):
    from seeband_core.model_interface import Bounds

    measurements = _measurements(noise)
    fit_mode = SkbModel().describe().fit_mode(mode)
    fitted = {spec.name for spec in fit_mode.parameters if spec.role == "fitted"}
    declared = {spec.name for spec in fit_mode.parameters}
    bounds = {k: Bounds(*v) for k, v in BOUNDS.items()} | {"kane_gap_ev": GAP_BOUNDS}
    values = TRUE | {"band_mass": 0.35, "fermi_energy": 250.0, "A": 40000.0} | start
    request = FitRequest(
        mode,
        {q: measurements[q] for q in fit_mode.quantities},
        {k: v for k, v in values.items() if k in declared},
        bounds={k: v for k, v in bounds.items() if k in fitted and k not in held},
        scattering="acPh",
        held=held,
        algorithm="fit-engine-v1",
    )
    updates: list = []
    began = time.perf_counter()
    result = SkbModel().fit(request, updates.append)
    return result, updates, time.perf_counter() - began


@pytest.mark.timing
def test_a_fit_with_the_gap_held_recovers_the_rest() -> None:
    result, updates, elapsed = _fit("skb_s_rho_rh", frozenset({"kane_gap_ev"}))
    assert result.status == "converged", result.message
    assert result.algorithm == "fit-engine-v1"
    for name in ("band_mass", "fermi_energy", "A"):
        assert result.parameters[name] == pytest.approx(TRUE[name], rel=1e-6), name
    assert result.parameters["kane_gap_ev"] == TRUE["kane_gap_ev"]
    assert updates and elapsed < 10.0


@pytest.mark.timing
def test_a_freed_gap_is_fitted_from_noisy_data() -> None:
    result, _, elapsed = _fit("skb_s_rho_rh", frozenset(), noise=0.01, kane_gap_ev=0.35)
    assert result.status in ("converged", "not_determined"), result.message
    assert result.parameters["kane_gap_ev"] == pytest.approx(TRUE["kane_gap_ev"], rel=0.05)
    assert result.parameters["fermi_energy"] == pytest.approx(TRUE["fermi_energy"], rel=0.05)
    assert elapsed < 10.0


def test_seebeck_alone_finds_the_fermi_energy_and_not_the_mass() -> None:
    result, _, _ = _fit("skb_s", frozenset({"kane_gap_ev"}))
    assert result.status == "converged", result.message
    assert result.parameters["fermi_energy"] == pytest.approx(TRUE["fermi_energy"], rel=1e-6)
    assert result.parameters["band_mass"] == 0.35


@pytest.mark.parametrize("scattering", ["dis", "acPhDis", "ionized"])
def test_other_scattering_is_refused(scattering: str) -> None:
    with pytest.raises(ValueError, match="acoustic-phonon"):
        SkbModel().calculate(CurveRequest("skb_s_rho_rh", TRUE, 100, 800, 5, scattering))


def test_the_gap_is_held_by_default_with_its_bounds() -> None:
    for mode in SkbModel().describe().fit_modes:
        gap = next(spec for spec in mode.parameters if spec.name == "kane_gap_ev")
        assert gap.held_by_default and gap.fit_bounds == GAP_BOUNDS
        assert mode.scattering == ("acPh",)


def test_density_condition_converges_deep_in_the_band() -> None:
    """At η ≈ 2.5·10⁴ round-off in ln V exceeds 1e-13 absolute; the tolerance scales with ln V."""
    temperature = np.array([1.0, 1.5, 2.0, 300.0])
    eta = kb.reduced_fermi_levels(temperature, 0.5, 36000.0, 0.3)
    gap_k = 0.3 * kb.KANE_GAP_K_PER_EV
    log_v, _ = kb._density_terms(eta, temperature / gap_k)
    target = 1.5 * np.log((36000.0 / temperature) * (1.0 + 36000.0 / gap_k))
    assert np.all(np.abs(log_v - target) <= 1e-12 * np.maximum(1.0, np.abs(target)))


@pytest.mark.parametrize("eps", [0.01, 0.1, 1.0])
def test_degenerate_limit_is_metallic(eps: float) -> None:
    """Deep in the band r_H → 1 and L → π²/3 (k/e)², whatever the nonparabolicity."""
    moments = kb.moments(np.array([400.0]), np.array([eps]))
    assert moments.hall_factor[0] == pytest.approx(1.0, abs=2e-3)
    assert moments.variance[0] == pytest.approx(math.pi**2 / 3, rel=1e-3)


@pytest.mark.parametrize(
    ("gap_ev", "max_t", "flagged"),
    [(0.02, 800.0, True), (0.3, 500.0, False), (0.3, 650.0, True), (1.0, 800.0, False)],
)
def test_a_gap_below_six_thermal_energies_is_flagged(
    gap_ev: float, max_t: float, flagged: bool
) -> None:
    # 6 k_B·T at 580 K is 0.300 eV.
    result = SkbModel().calculate(
        CurveRequest("skb_s_rho_rh", TRUE | {"kane_gap_ev": gap_ev}, 100, max_t, 5, "acPh")
    )
    assert (GAP_BELOW_BIPOLAR_LIMIT in result.known_issues) is flagged
    issue = next(
        i
        for i in SkbModel().describe().fit_mode("skb_s").known_issues
        if i.id == GAP_BELOW_BIPOLAR_LIMIT
    )
    assert issue.severity == "caution" and issue.affects_fit


def test_a_fit_reports_the_bipolar_limit_at_its_highest_temperature() -> None:
    # 0.18 eV is 2.6 k_B·T at 800 K, the highest fitted temperature; 1 eV is 14.5.
    assert TRUE["kane_gap_ev"] * kb.KANE_GAP_K_PER_EV < 6 * FIT_T.max() < kb.KANE_GAP_K_PER_EV
    result, _, _ = _fit("skb_s", frozenset({"kane_gap_ev"}))
    assert GAP_BELOW_BIPOLAR_LIMIT in result.known_issues
    result, _, _ = _fit("skb_s", frozenset({"kane_gap_ev"}), kane_gap_ev=1.0)
    assert GAP_BELOW_BIPOLAR_LIMIT not in result.known_issues


def _nondegenerate_lorenz_by_quadrature(eps: float) -> float:
    """The variance of x under e^(−x)·x(1 + εx)/((1 + 2εx)² + 2), by adaptive quadrature."""

    def moment(power: int) -> float:
        def f(x: float) -> float:
            return math.exp(-x) * x * (1 + eps * x) / ((1 + 2 * eps * x) ** 2 + 2) * x**power

        return quad(f, 0, 200, epsabs=0, epsrel=1e-13, limit=500)[0]

    mean = moment(1) / moment(0)
    return moment(2) / moment(0) - mean**2


@pytest.mark.parametrize("eps", [0.0, 0.0862, 0.172, 0.5, 3.0])
def test_the_nondegenerate_lorenz_limit_is_that_of_an_independent_quadrature(eps: float) -> None:
    limit = kb.nondegenerate_lorenz(np.array([eps]))[0]
    assert limit == pytest.approx(_nondegenerate_lorenz_by_quadrature(eps), rel=1e-9)


def test_the_nondegenerate_lorenz_limit_falls_with_the_gap() -> None:
    # 2 for a parabolic band; 1.80 at 0.3 eV and 300 K; Ravich's ε → ∞ tail lies lower still.
    limit = kb.nondegenerate_lorenz(np.array([0.0, 0.0862, 0.5]))
    np.testing.assert_allclose(limit, [2.0, 1.79883, 1.32734], atol=1e-5)


def test_the_lorenz_chart_draws_the_kane_nondegenerate_limit() -> None:
    """The lower grey curve is the Kane limit at this E_K and T; a nondegenerate L lies on it."""
    nondegenerate = TRUE | {"fermi_energy": 20.0, "kane_gap_ev": 0.3}
    result = SkbModel().calculate(
        CurveRequest("skb_s_rho_rh", nondegenerate, 300, 600, 2, "acPh", kind="lorenz_number")
    )
    unit = (mm.kB / mm.e) ** 2
    limit = result.curves["lorenz_number_nondegenerate_limit_w_ohm_per_k2"] / unit
    np.testing.assert_allclose(limit, [1.799, 1.627], atol=1e-3)
    lorenz = result.curves["lorenz_number_w_ohm_per_k2"] / unit
    assert np.all(lorenz >= limit) and np.all(lorenz - limit < 5e-3)
    degenerate = result.curves["lorenz_number_degenerate_limit_w_ohm_per_k2"] / unit
    np.testing.assert_allclose(degenerate, math.pi**2 / 3)
    # An infinite gap gives back the parabolic 2 (k_B/e)².
    parabolic = SkbModel().calculate(
        CurveRequest(
            "skb_s_rho_rh", TRUE | {"kane_gap_ev": 1e7}, 300, 600, 2, "acPh", kind="lorenz_number"
        )
    )
    np.testing.assert_allclose(
        parabolic.curves["lorenz_number_nondegenerate_limit_w_ohm_per_k2"] / unit, 2.0, rtol=1e-6
    )

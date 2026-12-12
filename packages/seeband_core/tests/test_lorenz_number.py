"""Model Lorenz moments, independent of the absolute conductivity amplitude."""

import math

import numpy as np
import pytest
from seeband_core.band_models import (
    BIPOLAR_CURVES,
    LORENZ_BAND_CURVES,
    LORENZ_BIPOLAR_CURVE,
    LORENZ_CURVE,
    LORENZ_LIMIT_CURVES,
    THERMAL_BIPOLAR_CURVE,
    THERMAL_SOMMERFELD_CURVE,
)
from seeband_core.math_module import e, kB
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest
from seeband_core.model_scales import default_start

# L in units of (k_B/e)², where its limits are pure numbers.
UNIT = (kB / e) ** 2


def _curve(model_id: str, mode_id: str, scattering: str, kind: str, **changes: float):
    model = registry.get(model_id)
    fit_mode = model.describe().fit_mode(mode_id)
    low, high = changes.pop("low", 100.0), changes.pop("high", 800.0)
    n2 = changes.pop("n2", 1.0)
    parameters = default_start(fit_mode) | changes
    # With the bipolar curves that `calculate` leaves out, to check them too.
    return model._calculate_with_bipolar(
        CurveRequest(
            mode_id,
            parameters,
            low,
            high,
            5,
            scattering,
            kind,  # type: ignore[arg-type]
            band_2_degeneracy=n2,
        )
    )


@pytest.mark.parametrize("scattering", ["acPh", "dis"])
def test_one_band_reaches_2_when_nondegenerate_and_pi2_over_3_when_degenerate(
    scattering: str,
) -> None:
    """The limits of L for an energy-independent mean free path, Kim et al. (2015)."""
    # E_F just inside the band, at temperatures far above it: η → 0⁺, then far below it: η from
    # 300 to 600, short of the λ = 0 integrals' overflow above about 709.
    nondegenerate = _curve(
        "spb",
        "spb_s_rho",
        scattering,
        "lorenz_number",
        band_mass=1.0,
        fermi_energy=1e-3,
        low=1000.0,
        high=3000.0,
    )
    degenerate = _curve(
        "spb",
        "spb_s_rho",
        scattering,
        "lorenz_number",
        band_mass=1.0,
        fermi_energy=6000.0,
        low=10.0,
        high=20.0,
    )
    assert np.asarray(nondegenerate.curves[LORENZ_CURVE]) / UNIT == pytest.approx(2.0, rel=1e-4)
    assert np.asarray(degenerate.curves[LORENZ_CURVE]) / UNIT == pytest.approx(
        math.pi**2 / 3, rel=1e-4
    )


def test_ionized_impurities_reach_their_own_nondegenerate_limit_and_pi2_over_3() -> None:
    """With τ ∝ E^(3/2), L is 4 (k_B/e)² when nondegenerate; the degenerate limit is the same."""
    nondegenerate = _curve(
        "spb",
        "spb_s_rho",
        "ionized",
        "lorenz_number",
        band_mass=1.0,
        fermi_energy=1e-3,
        low=1000.0,
        high=3000.0,
    )
    degenerate = _curve(
        "spb",
        "spb_s_rho",
        "ionized",
        "lorenz_number",
        band_mass=1.0,
        fermi_energy=6000.0,
        low=10.0,
        high=20.0,
    )
    assert np.asarray(nondegenerate.curves[LORENZ_CURVE]) / UNIT == pytest.approx(4.0, rel=1e-4)
    assert np.asarray(degenerate.curves[LORENZ_CURVE]) / UNIT == pytest.approx(
        math.pi**2 / 3, rel=1e-3
    )


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
def test_one_band_l_is_kappa_over_sigma_t(scattering: str) -> None:
    lorenz = _curve("spb", "spb_s_rho", scattering, "lorenz_number", C=0.1)
    kappa = _curve("spb", "spb_s_rho", scattering, "thermal_conductivity", C=0.1)
    sigma = _curve("spb", "spb_s_rho", scattering, "electrical_conductivity", C=0.1)
    expected = np.asarray(kappa.curves["thermal_conductivity_w_per_m_k"]) / (
        np.asarray(sigma.curves["electrical_conductivity_s_per_m"]) * lorenz.temperature_k
    )
    np.testing.assert_allclose(lorenz.curves[LORENZ_CURVE], expected, rtol=1e-12)
    assert set(lorenz.curves) == {LORENZ_CURVE, *LORENZ_LIMIT_CURVES}


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
def test_two_bands_give_the_effective_l_and_each_band_s(scattering: str) -> None:
    """L = (L₁σ₁ + L₂σ₂)/σ and κ_e = LσT, with κ_bip = L_bip σT, which both leave out, apart.

    With acPhDis and C ≠ D, band 2's weight varies with T, which a constant B would miss.
    """

    def curve(kind):
        return _curve("dpb", "dpb_s_rho", scattering, kind, B=2.3, G=0.4, C=0.1, D=5.0, n2=3)

    lorenz = curve("lorenz_number")
    sigma = curve("electrical_conductivity_by_band")
    s1, s2 = (
        np.asarray(sigma.curves[name])
        for name in (
            "electrical_conductivity_band_1_s_per_m",
            "electrical_conductivity_band_2_s_per_m",
        )
    )
    l1, l2 = (np.asarray(lorenz.curves[name]) for name in LORENZ_BAND_CURVES)
    weighted = (l1 * s1 + l2 * s2) / (s1 + s2)
    effective = np.asarray(lorenz.curves[LORENZ_CURVE])
    assert set(lorenz.curves) == {
        LORENZ_CURVE,
        *LORENZ_BAND_CURVES,
        LORENZ_BIPOLAR_CURVE,
        *LORENZ_LIMIT_CURVES,
    }
    # L is the σ-weighted band L, without the bipolar part.
    np.testing.assert_allclose(effective, weighted, rtol=1e-12)
    bipolar = np.asarray(lorenz.curves[LORENZ_BIPOLAR_CURVE])
    assert np.all(bipolar >= 0)
    kappa = curve("thermal_conductivity").curves
    sigma_t = (s1 + s2) * lorenz.temperature_k
    np.testing.assert_allclose(
        effective * sigma_t, kappa["thermal_conductivity_w_per_m_k"], rtol=1e-12
    )
    np.testing.assert_allclose(
        bipolar * sigma_t, kappa["thermal_conductivity_bipolar_w_per_m_k"], rtol=1e-12
    )
    # Each band alone is a parabolic band, so its L lies between the limits of its scattering.
    low, high = sorted((4.0 if scattering == "ionized" else 2.0, math.pi**2 / 3))
    for band in (l1, l2):
        assert np.all((band / UNIT > low - 1e-9) & (band / UNIT < high + 1e-9))


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
@pytest.mark.parametrize(
    ("band_gap", "fermi_energy", "m_eff"),
    [
        (gap, ef, m)
        for gap in (300.0, 1500.0, 5000.0)
        for ef in (-400.0, 100.0, 1200.0)
        for m in (1.7, -0.6)
        # Two valence bands with E_F above both hold no carriers, so μ(T) has no root.
        if not (m < 0 and ef > gap)
    ],
)
def test_l_from_moments_stays_kappa_over_sigma_t_across_bands(
    scattering: str, band_gap: float, fermi_energy: float, m_eff: float
) -> None:
    """L comes from the moments, κ_e from its own curve: the two must agree everywhere.

    The grid spans a narrow and a wide gap, E_F in band 1, in the gap and beyond band 2, and a
    conduction or a second valence band, so a later change to κ_e or σ alone fails here.
    """

    def curve(kind):
        return _curve(
            "dpb",
            "dpb_s_rho",
            scattering,
            kind,
            band_gap=band_gap,
            fermi_energy=fermi_energy,
            m_eff=m_eff,
            B=2.3,
            G=0.4,
            C=0.1,
            D=5.0,
            n2=3,
            low=50.0,
            high=1000.0,
        )

    lorenz = curve("lorenz_number")
    sigma = curve("electrical_conductivity").curves["electrical_conductivity_s_per_m"]
    thermal = curve("thermal_conductivity").curves["thermal_conductivity_w_per_m_k"]
    effective = np.asarray(lorenz.curves[LORENZ_CURVE])
    np.testing.assert_allclose(
        effective * np.asarray(sigma) * lorenz.temperature_k, thermal, rtol=1e-11
    )


@pytest.mark.parametrize(
    ("model_id", "scattering"),
    [("spb", "acPh"), ("dpb", "acPh"), ("dpb", "dis"), ("dpb", "ionized")],
)
def test_lorenz_moments_survive_conductivity_underflow(model_id, scattering):
    # A subnormal amplitude: σ and κ_e underflow, but L does not depend on the amplitude.
    amplitude = {"F" if scattering == "dis" else "A": 1e-320}
    if model_id == "spb":
        parameters = {"band_mass": 1.0, "fermi_energy": 1e-6}
        expected = UNIT * 2.0
    else:
        # Symmetric intrinsic bands have equal unit-amplitude conductivities. A relative weight
        # of 3 gives weights 1/4 and 3/4, even after absolute underflow. Each band is
        # nondegenerate with η = −1000, so L_i = λ + 2 and S_i = ±(λ + 2 + 1000). L leaves the
        # bipolar part 3/16 (2 (λ + 2 + 1000))² out.
        lam = 2.0 if scattering == "ionized" else 0.0
        parameters = {"m_eff": 1.0, "band_gap": 4000.0, "fermi_energy": 0.0, "B": 3.0, "G": 3.0}
        expected = UNIT * (lam + 2)
        bipolar = UNIT * 3.0 / 16.0 * (2 * (lam + 2 + 1000.0)) ** 2
    with np.errstate(all="ignore"):
        result = _curve(
            model_id,
            f"{model_id}_s_rho",
            scattering,
            "lorenz_number",
            **parameters,
            **amplitude,
            low=2.0,
            high=2.0,
        )
    np.testing.assert_allclose(result.curves[LORENZ_CURVE], expected, rtol=1e-8)
    if model_id == "dpb":
        np.testing.assert_allclose(result.curves[LORENZ_BIPOLAR_CURVE], bipolar, rtol=1e-8)


def test_zero_conductivity_leaves_only_individual_band_moments():
    with np.errstate(all="ignore"):
        result = _curve("dpb", "dpb_s_rho", "acPh", "lorenz_number", A=0.0)
    assert np.isnan(result.curves[LORENZ_CURVE]).all()
    assert all(np.isfinite(result.curves[name]).all() for name in LORENZ_BAND_CURVES)


@pytest.mark.parametrize("amplitude", [0.0, math.nan, math.inf])
@pytest.mark.parametrize("model_id", ["spb", "dpb"])
def test_an_undefined_conductivity_leaves_the_effective_l_undefined(model_id, amplitude):
    # σ and κ_e are zero, undefined or infinite, so κ_e/(σT) has no value either.
    with np.errstate(all="ignore"):
        result = _curve(model_id, f"{model_id}_s_rho", "acPh", "lorenz_number", A=amplitude)
    assert np.isnan(result.curves[LORENZ_CURVE]).all()


def test_a_mechanism_without_lorenz_moments_is_refused():
    model = registry.get("dpb")
    fit_mode = model.describe().fit_mode("dpb_s_rho")
    request = CurveRequest(
        fit_mode.id, default_start(fit_mode), 100, 300, 3, "acPh", "lorenz_number"
    )
    # Not a declared mechanism: it must not get the moments of another one.
    with pytest.raises(ValueError, match="No Lorenz moments"):
        model._lorenz_number(request, fit_mode, "unknown")


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
@pytest.mark.parametrize("model_id", ["spb", "dpb"])
def test_l_carries_the_known_issues_of_kappa_and_sigma(model_id, scattering):
    issues = {
        kind: set(_curve(model_id, f"{model_id}_s_rho", scattering, kind).known_issues)
        for kind in ("lorenz_number", "thermal_conductivity", "electrical_conductivity")
    }
    assert (
        issues["thermal_conductivity"] | issues["electrical_conductivity"]
        <= issues["lorenz_number"]
    )


def test_modes_without_resistivity_say_why_they_have_no_l() -> None:
    for model_id, mode_id in (("spb", "spb_s"), ("dpb", "dpb_s")):
        fit_mode = registry.get(model_id).describe().fit_mode(mode_id)
        assert "lorenz_number" not in fit_mode.curve_kinds
        assert fit_mode.unavailable_reason("lorenz_number") == "needs_resistivity"


@pytest.mark.parametrize(
    ("model_id", "scattering", "nondegenerate"),
    [
        ("spb", "acPh", 2.0),
        ("spb", "dis", 2.0),
        ("spb", "acPhDis", 2.0),
        ("spb", "ionized", 4.0),
        ("dpb", "acPh", 2.0),
        ("dpb", "ionized", 4.0),
    ],
)
def test_the_limit_curves_are_one_band_s_degenerate_and_nondegenerate_l(
    model_id, scattering, nondegenerate
):
    """(π²/3)(k/e)² for any λ, and (λ + 2)(k/e)², the variance of a Gamma(λ + 2) window."""
    result = _curve(model_id, f"{model_id}_s_rho", scattering, "lorenz_number", C=0.1, D=0.2)
    degenerate_curve, nondegenerate_curve = (
        np.asarray(result.curves[name]) / UNIT for name in LORENZ_LIMIT_CURVES
    )
    np.testing.assert_allclose(degenerate_curve, math.pi**2 / 3, rtol=1e-15)
    np.testing.assert_allclose(nondegenerate_curve, nondegenerate, rtol=1e-15)


@pytest.mark.parametrize(("scattering", "lam"), [("acPh", 0.0), ("dis", 0.0), ("ionized", 2.0)])
def test_nondegenerate_bipolar_part_is_price_s(scattering, lam):
    """Price (1956): with both bands nondegenerate, S₁ − S₂ = (k/e)(2λ + 4 + Δ/(k_B T)).

    So the bipolar part is w₁w₂(k/e)²(2λ + 4 + Δ/(k_B T))², whatever μ is. A gap of 25 k_B T
    with E_F at midgap keeps both η near −12, where Fermi–Dirac corrections are below 1e-5.
    """
    temperature = 400.0

    def curve(kind):
        return _curve(
            "dpb",
            "dpb_s_rho",
            scattering,
            kind,
            m_eff=1.0,
            band_gap=25 * temperature,
            fermi_energy=12.5 * temperature,
            B=2.0,
            G=2.0,
            low=temperature,
            high=temperature,
        )

    lorenz = curve("lorenz_number")
    sigma = curve("electrical_conductivity_by_band").curves
    s1, s2 = (np.asarray(sigma[f"electrical_conductivity_band_{i}_s_per_m"]) for i in (1, 2))
    w1, w2 = s1 / (s1 + s2), s2 / (s1 + s2)
    expected = w1 * w2 * (2 * lam + 4 + 25.0) ** 2
    bipolar = np.asarray(lorenz.curves[LORENZ_BIPOLAR_CURVE]) / UNIT
    np.testing.assert_allclose(bipolar, expected, rtol=1e-4)


@pytest.mark.parametrize(
    ("model_id", "scattering"),
    [("spb", "acPh"), ("spb", "ionized"), ("dpb", "acPh"), ("dpb", "dis"), ("dpb", "ionized")],
)
def test_sommerfeld_kappa_is_l0_sigma_t_beside_the_model_kappa(model_id, scattering):
    def curve(kind):
        return _curve(model_id, f"{model_id}_s_rho", scattering, kind)

    thermal = curve("thermal_conductivity").curves
    sigma = np.asarray(curve("electrical_conductivity").curves["electrical_conductivity_s_per_m"])
    lorenz = np.asarray(curve("lorenz_number").curves[LORENZ_CURVE])
    temperature = np.linspace(100.0, 800.0, 5)
    np.testing.assert_allclose(
        thermal[THERMAL_SOMMERFELD_CURVE], math.pi**2 / 3 * UNIT * sigma * temperature, rtol=1e-12
    )
    np.testing.assert_allclose(
        thermal["thermal_conductivity_w_per_m_k"], lorenz * sigma * temperature, rtol=1e-11
    )


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized"])
def test_calculate_reports_kappa_bip_and_keeps_l_bip_inside(scattering):
    """#312: `calculate` returns κ_bip = L_bip σT with κ_e (Price 1956), and not L_bip."""
    model = registry.get("dpb")
    fit_mode = model.describe().fit_mode("dpb_s_rho")
    parameters = default_start(fit_mode) | {"C": 0.1, "D": 5.0}

    def request(kind):
        return CurveRequest(fit_mode.id, parameters, 100, 800, 3, scattering, kind)

    kappa = model.calculate(request("thermal_conductivity")).curves
    assert LORENZ_BIPOLAR_CURVE not in model.calculate(request("lorenz_number")).curves
    lorenz = model._calculate_with_bipolar(request("lorenz_number")).curves
    sigma = np.asarray(
        model.calculate(request("electrical_conductivity")).curves[
            "electrical_conductivity_s_per_m"
        ]
    )
    t = np.array([100.0, 450.0, 800.0])
    bipolar = np.asarray(lorenz[LORENZ_BIPOLAR_CURVE])
    assert (bipolar >= 0).all()
    np.testing.assert_allclose(kappa[THERMAL_BIPOLAR_CURVE], bipolar * sigma * t, rtol=1e-12)
    # κ_e + κ_bip is the open-circuit κ_e of (L + L_bip)σT, the desktop's two-band κ_e.
    np.testing.assert_allclose(
        np.asarray(kappa["thermal_conductivity_w_per_m_k"]) + kappa[THERMAL_BIPOLAR_CURVE],
        (np.asarray(lorenz[LORENZ_CURVE]) + bipolar) * sigma * t,
        rtol=1e-12,
    )


def test_one_band_reports_no_bipolar_curves():
    model = registry.get("spb")
    fit_mode = model.describe().fit_mode("spb_s_rho")
    for kind in ("lorenz_number", "thermal_conductivity"):
        request = CurveRequest(fit_mode.id, default_start(fit_mode), 100, 800, 3, "acPh", kind)
        assert not BIPOLAR_CURVES & set(model.calculate(request).curves)

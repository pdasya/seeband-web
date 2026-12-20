"""P33 (#263) and P34 (#264): two-band density roots at low temperature.

P33: both populations of an intrinsic VB+CB pair underflow binary64. μ, the channel weights and S
stay defined and are checked against the Boltzmann-limit closed form; ρ and R_H are reported as
unrepresentable, never clipped.

P34: μ lies a few kelvin from a distant occupied band edge. One float of absolute μ moves the
density by more than the 1e-12 tolerance there, so the solver certifies μ − E_g in band 2's own
coordinate and transport reads that offset. The reference is an independent high-precision root
of the same density equation.
"""

from dataclasses import replace

import mpmath
import numpy as np
import pytest
from seeband_core import explicit_transport as et
from seeband_core import math_module as mm
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.model_scales import BOLTZMANN_EV_PER_K, default_start
from seeband_core.partial_calculation import partial_curve
from seeband_core.transport import SCATTERING_LAWS

MODES = ("dpb_s", "dpb_s_rho", "dpb_s_rho_rh")
SCATTERINGS = ("acPh", "dis", "ionized")
QUANTITIES = {
    "dpb_s": ("seebeck_v_per_k",),
    "dpb_s_rho": ("seebeck_v_per_k", "resistivity_ohm_m"),
    "dpb_s_rho_rh": ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"),
}

# P34 snapshot, as reported in #264: two valence bands, legacy signed mass ratio R.
P34_TEMPERATURE_K = 2.7533519128498125
P34_GAP_K = 57433.42380133924
P34_FERMI_ENERGY_K = 57431.63135029828
P34_MASS_RATIO = -64.37785695535317
P34_VALLEYS = (3, 2)
P34_LEGACY = {
    "m_eff": P34_MASS_RATIO,
    "band_gap": P34_GAP_K,
    "fermi_energy": P34_FERMI_ENERGY_K,
    "A": 2e4,
    "B": 0.7,
    "C": 1.0,
    "D": 1.0,
    "F": 1000.0,
    "G": 1.0,
    "m1": 1.0,
}
P34_EXPLICIT = {
    "m1": 1.0,
    "mass_ratio": -P34_MASS_RATIO,
    "band_offset_k": P34_GAP_K,
    "fermi_energy": P34_FERMI_ENERGY_K,
    "A": 2e4,
    "B": 0.7,
    "C": 1.0,
    "D": 1.0,
    "F": 1000.0,
    "G": 1.0,
}


def _p34_reference_offset_k(temperature_k: float = P34_TEMPERATURE_K) -> float:
    """μ − E_g from 40-digit arithmetic, independent of the core's Fermi integrals.

    Band 1 lies 2e4 kT away, so only band 2 holds carriers: Γ(3/2) T^{3/2} F(−δ/T) = (2/3) ΔE^{3/2},
    with F(η) = −Li_{3/2}(−e^η) and ΔE = E_g − E_F. The density prefactor is common to both sides.
    """
    with mpmath.workdps(40):
        temperature = mpmath.mpf(temperature_k)
        depth = mpmath.mpf(P34_GAP_K) - mpmath.mpf(P34_FERMI_ENERGY_K)
        target = mpmath.mpf(2) / 3 * depth**1.5

        def balance(offset: mpmath.mpf) -> mpmath.mpf:
            occupation = -mpmath.polylog(1.5, -mpmath.exp(-offset / temperature))
            return mpmath.gamma(1.5) * temperature**1.5 * occupation - target

        return float(mpmath.findroot(balance, mpmath.mpf(2)))


def test_reference_offset_is_independent_of_the_retired_interpolation_table():
    """#264 quotes δ = 2.174044255934925 K from the interpolation cell that #243 retired.

    Against the polylogarithm the quadrature F_{1/2} now in the core is good to about 3e-15, and the
    root moves by 1.2e-7 relative. The reference here is the polylogarithm root.
    """
    assert _p34_reference_offset_k() == pytest.approx(2.174044255934925, rel=2e-7)
    assert _p34_reference_offset_k() != pytest.approx(2.174044255934925, rel=1e-8)


def test_absolute_mu_cannot_meet_the_tolerance_but_the_edge_offset_does():
    """The representational limit is real: near T0 no absolute float meets 1e-12 at some points."""
    effective_mass = P34_MASS_RATIO * (P34_VALLEYS[1] / P34_VALLEYS[0]) ** (5 / 3)
    target = -mm.spb_carCon(P34_FERMI_ENERGY_K, -1, 0) - mm.spb_carCon(
        P34_FERMI_ENERGY_K - P34_GAP_K, effective_mass, 0
    )
    unrepresentable = 0
    for temperature in _p34_temperatures():
        result = mm.dpb_chemPot_diagnostics(
            np.array([temperature]),
            P34_GAP_K,
            P34_MASS_RATIO,
            P34_FERMI_ENERGY_K,
            P34_VALLEYS[1] / P34_VALLEYS[0],
        )
        assert result.band_2_offset_k is not None
        offset = float(result.band_2_offset_k[0])

        def relative(value: float, temperature: float = temperature) -> float:
            density = -mm.spb_carCon(P34_GAP_K + value, -1, temperature) - mm.spb_carCon(
                value, effective_mass, temperature
            )
            return abs(density - target) / abs(target)

        assert relative(offset) < 1e-15
        absolute = P34_GAP_K + offset
        neighbours = (np.nextafter(absolute, -np.inf), absolute, np.nextafter(absolute, np.inf))
        unrepresentable += min(relative(float(mu) - P34_GAP_K) for mu in neighbours) > 1e-12
    assert unrepresentable > 0


def test_legacy_solver_certifies_the_offset_in_band_2_coordinates():
    temperatures = np.array([P34_TEMPERATURE_K])
    degeneracy = P34_VALLEYS[1] / P34_VALLEYS[0]
    result = mm.dpb_chemPot_diagnostics(
        temperatures, P34_GAP_K, P34_MASS_RATIO, P34_FERMI_ENERGY_K, degeneracy
    )
    assert result.band_2_offset_k is not None
    assert result.band_2_offset_k[0] == pytest.approx(_p34_reference_offset_k(), rel=1e-13)
    for temperature in _p34_temperatures()[1::10]:
        offset = mm.dpb_chemPot_diagnostics(
            np.array([temperature]), P34_GAP_K, P34_MASS_RATIO, P34_FERMI_ENERGY_K, degeneracy
        ).band_2_offset_k
        assert offset is not None
        assert offset[0] == pytest.approx(_p34_reference_offset_k(temperature), rel=1e-13)
    assert result.normalized_residual[0] < 1e-14
    potentials = mm.dpb_chemPot_vs_temp(
        temperatures, P34_GAP_K, P34_MASS_RATIO, P34_FERMI_ENERGY_K, degeneracy
    )
    np.testing.assert_array_equal(mm.band_2_offset(potentials, P34_GAP_K), result.band_2_offset_k)
    np.testing.assert_array_equal(np.asarray(potentials), result.chemical_potential)


def test_derived_arrays_never_carry_a_stale_offset():
    temperatures = np.array([P34_TEMPERATURE_K, 2 * P34_TEMPERATURE_K])
    potentials = mm.dpb_chemPot_vs_temp(
        temperatures, P34_GAP_K, P34_MASS_RATIO, P34_FERMI_ENERGY_K, 2 / 3
    )
    assert isinstance(potentials, mm.EdgeReferencedPotential)
    for derived in (potentials + 1.0, -potentials, potentials[:1], potentials.copy()):
        assert getattr(derived, "band_2_offset_k", None) is None
        np.testing.assert_array_equal(
            mm.band_2_offset(derived, P34_GAP_K), np.asarray(derived) - P34_GAP_K
        )
    # An offset is read only for the gap it was solved with.
    np.testing.assert_array_equal(
        mm.band_2_offset(potentials, P34_GAP_K + 1.0), np.asarray(potentials) - P34_GAP_K - 1.0
    )


def test_explicit_solver_certifies_the_offset_in_band_2_coordinates():
    settings = et.density_settings(
        ExplicitBands("vb_vb", carrier_type="p"), P34_EXPLICIT, *P34_VALLEYS
    )
    _, masses, valleys, edges = et._bands("vb_vb", P34_EXPLICIT, *P34_VALLEYS)
    with et.independent_explicit_potentials():
        mu, offsets, _ = et._potentials(
            settings, masses, valleys, edges, np.array([P34_TEMPERATURE_K])
        )
    assert offsets[0, 1] == pytest.approx(_p34_reference_offset_k(), rel=1e-12)
    assert offsets[0, 0] == mu[0]


def _p34_temperatures() -> list[float]:
    return [P34_TEMPERATURE_K, *(P34_TEMPERATURE_K * (1 + np.linspace(-1e-3, 1e-3, 41)))]


@pytest.mark.parametrize("explicit", [False, True], ids=["legacy", "explicit"])
@pytest.mark.parametrize("scattering", SCATTERINGS)
@pytest.mark.parametrize("mode", MODES)
def test_p34_curves_are_finite_with_holes_at_and_around_the_reported_temperature(
    mode, scattering, explicit
):
    model = registry.get("dpb")
    for temperature in _p34_temperatures():
        request = CurveRequest(
            mode,
            P34_EXPLICIT if explicit else P34_LEGACY,
            temperature,
            temperature * (1 + 1e-7),
            2,
            scattering,
            band_1_degeneracy=P34_VALLEYS[0],
            band_2_degeneracy=P34_VALLEYS[1],
            explicit_bands=ExplicitBands("vb_vb", carrier_type="p") if explicit else None,
        )
        curve, issues = partial_curve(model, request)
        assert issues == (), (temperature, issues)
        curves = curve.curves
        assert np.isfinite(curves["seebeck_v_per_k"]).all()
        assert (curves["seebeck_v_per_k"] > 0).all()
        if "resistivity_ohm_m" in QUANTITIES[mode]:
            assert (curves["resistivity_ohm_m"] > 0).all()
            assert np.isfinite(curves["resistivity_ohm_m"]).all()
        if "hall_m3_per_c" in QUANTITIES[mode]:
            assert (curves["hall_m3_per_c"] > 0).all()
            assert np.isfinite(curves["hall_m3_per_c"]).all()


def test_legacy_and_explicit_p34_snapshots_agree():
    """The two parameterizations describe the same bands, so they share S, ρ and R_H."""
    model = registry.get("dpb")
    for scattering in SCATTERINGS:
        curves = []
        for explicit in (False, True):
            request = CurveRequest(
                "dpb_s_rho_rh",
                P34_EXPLICIT if explicit else P34_LEGACY,
                P34_TEMPERATURE_K,
                P34_TEMPERATURE_K * 1.001,
                3,
                scattering,
                band_1_degeneracy=P34_VALLEYS[0],
                band_2_degeneracy=P34_VALLEYS[1],
                explicit_bands=ExplicitBands("vb_vb", carrier_type="p") if explicit else None,
            )
            curves.append(model.calculate(request).curves)
        for name in QUANTITIES["dpb_s_rho_rh"]:
            np.testing.assert_allclose(curves[0][name], curves[1][name], rtol=1e-9)


@pytest.mark.parametrize("explicit", [False, True], ids=["legacy", "explicit"])
def test_p34_fit_evaluates_the_same_snapshot(explicit):
    """A fit on data from the snapshot converges back to it through the fit evaluation path."""
    model = registry.get("dpb")
    if explicit:
        mode = explicit_dpb_description(fermi_energy=True).fit_mode("dpb_s_rho_rh")
        settings = ExplicitBands("vb_vb", carrier_type="p")
        target = default_start(mode) | P34_EXPLICIT
    else:
        mode = model.describe().fit_mode("dpb_s_rho_rh")
        settings = None
        target = default_start(mode) | P34_LEGACY
    request = CurveRequest(
        mode.id,
        target,
        P34_TEMPERATURE_K,
        P34_TEMPERATURE_K * 1.002,
        5,
        "acPh",
        band_1_degeneracy=P34_VALLEYS[0],
        band_2_degeneracy=P34_VALLEYS[1],
        explicit_bands=settings,
    )
    synthetic = model.calculate(request)
    data = {
        q: Measurement(synthetic.temperature_k, synthetic.curves[CURVE_NAMES[q]])
        for q in mode.quantities
    }
    active = {p.name for p in mode.parameters_for("acPh") if p.role == "fitted"}
    # Held parameters keep the snapshot; every fitted one needs bounds around it.
    bounds = {
        name: Bounds(*sorted((target[name] * 0.8, target[name] * 1.2)))
        if target[name]
        else Bounds(-1.0, 1.0)
        for name in active
    }
    result = model.fit(
        FitRequest(
            mode.id,
            data,
            target | {"A": target["A"] * 1.04},
            bounds,
            "acPh",
            *P34_VALLEYS,
            held=frozenset(active - {"A"}),
            explicit_bands=settings,
        )
    )
    assert result.status == "converged", (result.message, result.diagnostics)
    assert result.parameters["A"] == pytest.approx(target["A"], rel=1e-6)
    retained = model.calculate(replace(request, parameters=result.parameters))
    for q, measured in data.items():
        np.testing.assert_allclose(retained.curves[CURVE_NAMES[q]], measured.values, rtol=1e-6)


# P33 snapshot, as reported in #263: intrinsic VB+CB, explicit valleys N1=2, N2=6.
P33_VALLEYS = (2, 6)
P33_MASS_RATIO = 1.2


def _p33_parameters(gap_ev: float) -> dict[str, float]:
    gap_k = gap_ev / BOLTZMANN_EV_PER_K
    return {
        "m1": 1.7,
        "mass_ratio": P33_MASS_RATIO,
        "band_offset_k": gap_k,
        "fermi_energy": gap_k / 2,
        "A": 2e4,
        "B": 0.7,
        "C": 1.0,
        "D": 1.0,
        "F": 1000.0,
        "G": 1.0,
    }


def _p33_reference(
    gap_ev: float, temperature: float, scattering: str
) -> tuple[float, float, float]:
    """μ in kelvin, band-2 weight and S in V/K from the Boltzmann limit of both bands.

    μ = E_g/2 − (T/2) ln[(N2/N1) R^{3/2}]. Each band contributes S_i = ±(k_B/e)(λ + 2 − η_i) with
    weight ∝ (N_i/N_1)(B_i/R_i) e^{η_i}; the Γ(λ + 2) of the two bands cancel.
    """
    p = _p33_parameters(gap_ev)
    gap_k = p["band_offset_k"]
    ratio = P33_VALLEYS[1] / P33_VALLEYS[0]
    mu = gap_k / 2 - temperature / 2 * np.log(ratio * P33_MASS_RATIO**1.5)
    eta1, eta2 = -mu / temperature, (mu - gap_k) / temperature
    relative = p["G" if scattering == "dis" else "B"]
    log_weight = np.log(ratio * relative / P33_MASS_RATIO) + eta2 - eta1
    weight2 = 1 / (1 + np.exp(-log_weight))
    lam = SCATTERING_LAWS[scattering].energy_lambda
    kb_over_e = mm.kB / mm.e
    seebeck = (1 - weight2) * kb_over_e * (lam + 2 - eta1) - weight2 * kb_over_e * (lam + 2 - eta2)
    return float(mu), float(weight2), float(seebeck)


@pytest.mark.parametrize("gap_ev", [3.0, 5.0])
def test_p33_reference_reproduces_the_issue_values(gap_ev):
    mu, weight2, seebeck = _p33_reference(gap_ev, 2.0, "ionized")
    expected = {3.0: (17405.4051, 0.289030), 5.0: (29009.9232, 0.481667)}[gap_ev]
    assert mu == pytest.approx(expected[0], abs=1e-4)
    assert seebeck == pytest.approx(expected[1], abs=1e-6)
    assert weight2 == pytest.approx(0.307363, abs=1e-6)


@pytest.mark.parametrize("gap_ev", [3.0, 5.0])
def test_p33_intrinsic_root_matches_the_closed_form(gap_ev):
    p = _p33_parameters(gap_ev)
    settings = et.density_settings(ExplicitBands("vb_cb", carrier_type="n"), p, *P33_VALLEYS)
    assert settings.net_electron_density_per_m3 == 0.0
    _, masses, valleys, edges = et._bands("vb_cb", p, *P33_VALLEYS)
    temperatures = np.array([2.0, 50.0, 300.0])
    with et.independent_explicit_potentials():
        mu, offsets, _ = et._potentials(settings, masses, valleys, edges, temperatures)
    expected = [_p33_reference(gap_ev, t, "acPh")[0] for t in temperatures]
    np.testing.assert_allclose(mu, expected, rtol=1e-15)
    np.testing.assert_allclose(offsets[:, 1], mu - p["band_offset_k"], rtol=1e-15)


@pytest.mark.parametrize("gap_ev", [3.0, 5.0])
@pytest.mark.parametrize("scattering", SCATTERINGS)
def test_p33_seebeck_survives_underflow_and_resistivity_is_not_clipped(gap_ev, scattering):
    model = registry.get("dpb")
    p = _p33_parameters(gap_ev)
    for temperature in (2.0, 50.0, 300.0):
        request = CurveRequest(
            "dpb_s_rho_rh",
            p,
            temperature,
            temperature * (1 + 1e-9),
            2,
            scattering,
            band_1_degeneracy=P33_VALLEYS[0],
            band_2_degeneracy=P33_VALLEYS[1],
            explicit_bands=ExplicitBands("vb_cb", carrier_type="n"),
        )
        curve, issues = partial_curve(model, request)
        _, _, seebeck = _p33_reference(gap_ev, temperature, scattering)
        # S in V/K against the closed form, in and out of the representable regime.
        assert curve.curves["seebeck_v_per_k"][0] == pytest.approx(seebeck, rel=1e-10)
        if temperature == 2.0:
            # ln(ρ) ≈ 8.7e3 at 3 eV: beyond binary64, so no clipped value is reported.
            codes = {(issue.quantity, issue.code) for issue in issues}
            assert codes == {
                ("resistivity_ohm_m", "no_carriers"),
                ("hall_m3_per_c", "no_carriers"),
            }
            assert not np.isfinite(curve.curves["resistivity_ohm_m"]).any()
            assert not np.isfinite(curve.curves["hall_m3_per_c"]).any()
        else:
            assert issues == ()
            assert (curve.curves["resistivity_ohm_m"] > 0).all()
            assert np.isfinite(curve.curves["resistivity_ohm_m"]).all()


def test_p33_legacy_solver_keeps_the_intrinsic_root_at_2_k():
    """The common solver's intrinsic branch, for the legacy parameterization (#243)."""
    for gap_ev in (3.0, 5.0):
        gap_k = gap_ev / BOLTZMANN_EV_PER_K
        temperatures = np.array([2.0, 50.0, 300.0])
        # Legacy density weight is degen^{5/2} R^{3/2}; degen^{5/2} = N2/N1 reproduces P33.
        degen = (P33_VALLEYS[1] / P33_VALLEYS[0]) ** 0.4
        result = mm.dpb_chemPot_diagnostics(temperatures, gap_k, P33_MASS_RATIO, gap_k / 2, degen)
        expected = [_p33_reference(gap_ev, t, "acPh")[0] for t in temperatures]
        np.testing.assert_allclose(result.chemical_potential, expected, rtol=1e-14)
        assert (result.normalized_residual <= 1e-12).all()


@pytest.mark.parametrize("gap_ev", [3.0, 5.0])
def test_p33_every_in_gap_fermi_energy_gives_the_same_state(gap_ev):
    """Any E_F in the gap sets the same zero-T target n − p = 0 (#107), so the curves agree.

    The data, bounds and E_F are not adjusted to tell them apart: E_F is not identifiable there.
    """
    model = registry.get("dpb")
    p = _p33_parameters(gap_ev)
    curves = []
    for fraction in (0.1, 0.5, 0.9):
        parameters = p | {"fermi_energy": p["band_offset_k"] * fraction}
        before = dict(parameters)
        request = CurveRequest(
            "dpb_s_rho_rh",
            parameters,
            2.0,
            300.0,
            3,
            "ionized",
            band_1_degeneracy=P33_VALLEYS[0],
            band_2_degeneracy=P33_VALLEYS[1],
            explicit_bands=ExplicitBands("vb_cb", carrier_type="n"),
        )
        curve, _ = partial_curve(model, request)
        assert parameters == before
        curves.append(curve.curves)
    for other in curves[1:]:
        for name, values in curves[0].items():
            np.testing.assert_array_equal(other[name], values)


def test_verified_fit_root_provider_keeps_the_certified_offset():
    """The fit evaluator and the drawn curve read the same μ − E_g (review of #317)."""
    from seeband_core.spb_dpb_evaluation import CheckedRootProvider

    degeneracy = P34_VALLEYS[1] / P34_VALLEYS[0]
    # Near 2.04 K the absolute μ − E_g misses the tolerance by the widest margin in 2–4 K.
    temperatures = np.array([2.038, P34_TEMPERATURE_K])
    expected = mm.dpb_chemPot_vs_temp(
        temperatures, P34_GAP_K, P34_MASS_RATIO, P34_FERMI_ENERGY_K, degeneracy
    )
    provider = CheckedRootProvider()
    for _ in range(2):  # a fresh solve, then the cached copy
        roots = provider(
            "dpb", temperatures, P34_MASS_RATIO, P34_FERMI_ENERGY_K, P34_GAP_K, degeneracy
        )
        np.testing.assert_array_equal(
            mm.band_2_offset(roots, P34_GAP_K), mm.band_2_offset(expected, P34_GAP_K)
        )
        assert roots.flags.writeable
        roots[0] = 0.0  # the caller's copy is its own
    np.testing.assert_array_equal(
        mm.copy_potentials(expected).band_2_offset_k, expected.band_2_offset_k
    )

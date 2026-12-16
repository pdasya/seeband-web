"""Power factor, Hall, drift and weighted mobilities, and the doping sweep (Pisarenko, Jonker)."""

import dataclasses
import math

import numpy as np
import pytest
from seeband_core import derived_curves as dc
from seeband_core.doping_sweep import doping_sweep, spb_comparison, spb_reference
from seeband_core.measured_points import (
    HALL_MOBILITY_COLUMN,
    POWER_FACTOR_COLUMN,
    SNYDER_MOBILITY_COLUMN,
    paired_points,
    values_at,
)
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest, ExplicitBands
from seeband_core.model_scales import default_start

T_LOW, T_HIGH, POINTS = 100.0, 700.0, 7


def _request(model_id, mode_id, scattering, kind, explicit=None, **changes):
    model = registry.get(model_id)
    if explicit is not None:
        from seeband_core.model_descriptions import explicit_dpb_description

        fit_mode = explicit_dpb_description(explicit.uses_fermi_energy).fit_mode(mode_id)
    else:
        fit_mode = model.describe().fit_mode(mode_id)
    parameters = default_start(fit_mode) | changes
    return model, CurveRequest(
        mode_id,
        parameters,
        T_LOW,
        T_HIGH,
        POINTS,
        scattering,
        kind,
        explicit_bands=explicit,
    )


def _curves(model_id, mode_id, scattering, kind, explicit=None, **changes):
    model, request = _request(model_id, mode_id, scattering, kind, explicit, **changes)
    return model.calculate(request).curves


def _measured(model_id, mode_id, scattering, explicit=None, **changes):
    return _curves(model_id, mode_id, scattering, "measured", explicit, **changes)


# A valence band (negative mass), E_F inside it: its sign follows the mass in the legacy SPB.
SPB = {"band_mass": -1.2, "fermi_energy": -300.0}
VB_CB = ExplicitBands("vb_cb", carrier_type="p")
DPB = {"m1": 1.0, "mass_ratio": 2.0, "band_offset_k": 2500.0, "fermi_energy": -200.0}


@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis"])
def test_power_factor_is_s_squared_over_rho(scattering: str) -> None:
    measured = _measured("spb", "spb_s_rho", scattering, **SPB)
    pf = _curves("spb", "spb_s_rho", scattering, "power_factor", **SPB)[dc.POWER_FACTOR]
    expected = measured["seebeck_v_per_k"] ** 2 / measured["resistivity_ohm_m"]
    np.testing.assert_allclose(pf, expected, rtol=1e-12)


def test_hall_mobility_is_sigma_times_r_h() -> None:
    measured = _measured("spb", "spb_s_rho_rh", "acPh", **SPB)
    curves = _curves("spb", "spb_s_rho_rh", "acPh", "hall_mobility", **SPB)
    expected = np.abs(measured["hall_m3_per_c"]) / measured["resistivity_ohm_m"] * 1e4
    np.testing.assert_allclose(curves[dc.HALL_MOBILITY], expected, rtol=1e-12)
    # One band: μ_H = r_H μ_d, with r_H of acoustic phonons between 1 and 3π/8.
    ratio = curves[dc.HALL_MOBILITY] / curves[dc.drift_name(1)]
    assert np.all(ratio >= 1 - 1e-9) and np.all(ratio <= 3 * math.pi / 8 + 1e-9)


def test_acoustic_phonon_weighted_mobility_goes_as_t_to_minus_three_halves() -> None:
    curves = _curves("spb", "spb_s_rho", "acPh", "weighted_mobility", **SPB)
    t = np.linspace(T_LOW, T_HIGH, POINTS)
    scaled = curves[dc.weighted_name(1)] * t**1.5
    np.testing.assert_allclose(scaled, scaled[0], rtol=1e-12)


@pytest.mark.parametrize("fermi_energy", [-20.0, -300.0, -1000.0, -2000.0])
def test_snyder_estimate_matches_the_one_band_acoustic_phonon_model(fermi_energy: float) -> None:
    """Snyder's eq 1 is a fit to exactly this model: within its stated few per cent."""
    curves = _curves(
        "spb", "spb_s_rho", "acPh", "weighted_mobility", band_mass=-1.2, fermi_energy=fermi_energy
    )
    np.testing.assert_allclose(curves[dc.SNYDER_MOBILITY], curves[dc.weighted_name(1)], rtol=0.05)


def test_mixed_scattering_splits_by_matthiessen() -> None:
    curves = _curves("dpb", "dpb_s_rho_rh", "acPhDis", "hall_mobility", VB_CB, **DPB, C=1.0, D=0.5)
    for band in (1, 2):
        drift = curves[dc.drift_name(band)]
        inverse = 1 / curves[dc.phonon_name(band)] + 1 / curves[dc.disorder_name(band)]
        np.testing.assert_allclose(1 / drift, inverse, rtol=1e-12)


def test_dpb_weighted_mobility_of_band_2_carries_its_weight() -> None:
    """σ_E0,2/σ_E0,1 = (N₂/N₁)·B/M₂ under acPh, so μ_w,2/μ_w,1 = B/M₂ with one valley each."""
    curves = _curves("dpb", "dpb_s_rho", "acPh", "weighted_mobility", VB_CB, **DPB, B=1.5)
    ratio = curves[dc.weighted_name(2)] / curves[dc.weighted_name(1)]
    np.testing.assert_allclose(ratio, 1.5 / 2.0, rtol=1e-12)


def test_transport_coefficient_times_f0_is_the_band_conductivity() -> None:
    from seeband_core.fermi_integrals import fermi_integral

    model, request = _request("spb", "spb_s_rho", "acPh", "measured", **SPB)
    t = np.array([300.0])
    (coefficient,) = dc.transport_coefficients(model, request, t)
    assert coefficient is not None
    mu = _curves("spb", "spb_s_rho", "acPh", "chemical_potential", **SPB)
    eta = float(np.interp(300.0, np.linspace(T_LOW, T_HIGH, POINTS), mu["chemical_potential_k"]))
    eta = -eta / 300.0  # a valence band: η = sign(m)·μ/T
    rho = _measured("spb", "spb_s_rho", "acPh", **SPB)["resistivity_ohm_m"]
    sigma = 1 / float(np.interp(300.0, np.linspace(T_LOW, T_HIGH, POINTS), rho))
    # The η read off a 7-point μ(T) grid at 300 K, a grid point: only the solver's tolerance.
    assert coefficient[0] * fermi_integral(0.0, eta) == pytest.approx(sigma, rel=1e-9)


def test_ionized_impurities_get_no_mobility() -> None:
    model, request = _request("spb", "spb_s_rho_rh", "ionized", "hall_mobility", **SPB)
    with pytest.raises(ValueError):
        model.calculate(request)


def test_values_at_interpolates_inside_and_never_extrapolates() -> None:
    assert values_at([100.0, 150.0, 300.0, 50.0], [100.0, 200.0], [1.0, 3.0]) == [
        1.0,
        2.0,
        None,
        None,
    ]


def test_paired_points_on_the_rho_grid() -> None:
    points = paired_points(
        ([100.0, 200.0], [1e-4, 2e-4]),
        ([100.0, 150.0], [1e-5, 0.0]),
        ([100.0, 200.0], [-1e-8, -2e-8]),
    )
    assert points[POWER_FACTOR_COLUMN] == [pytest.approx(1e-3), None]
    assert points[HALL_MOBILITY_COLUMN] == [pytest.approx(10.0), None]
    assert points[SNYDER_MOBILITY_COLUMN][1] is None


def test_spb_reference_limits() -> None:
    ref = spb_reference(1.0, 1e5, +1, 300.0, eta=[-8.0, 30.0])
    kb_e = 8.617333262e-5
    # Nondegenerate: S = (k_B/e)(2 − η), r_H = 3π/8.
    assert ref["spb_seebeck_v_per_k"][0] == pytest.approx(kb_e * 10.0, rel=1e-3)
    # Degenerate: S → (k_B/e) π²/(3η), r_H → 1, and σ = σ_E0·F₀ ≈ σ_E0·η.
    assert ref["spb_seebeck_v_per_k"][1] == pytest.approx(kb_e * math.pi**2 / 90.0, rel=2e-2)
    assert ref["spb_electrical_conductivity_s_per_m"][1] == pytest.approx(30e5, rel=1e-3)


def test_doping_sweep_of_one_band_follows_its_spb_reference() -> None:
    """The same band seen two ways: the swept model and the SPB curve of its own mass and σ_E0."""
    model, request = _request("spb", "spb_s_rho_rh", "acPh", "measured", **SPB)
    sweep = doping_sweep(model, request, 300.0, points=41)
    band, reference = spb_comparison(model, request, 300.0, carrier_sign=+1)
    assert band == 1
    n_model = sweep["hall_concentration_per_cm3"]
    good = np.isfinite(n_model)
    assert good.sum() > 10
    order = np.argsort(reference["spb_hall_concentration_per_cm3"])
    s_ref = np.interp(
        np.log(n_model[good]),
        np.log(reference["spb_hall_concentration_per_cm3"][order]),
        reference["spb_seebeck_v_per_k"][order],
    )
    inside = (n_model[good] > reference["spb_hall_concentration_per_cm3"].min()) & (
        n_model[good] < reference["spb_hall_concentration_per_cm3"].max()
    )
    np.testing.assert_allclose(sweep["seebeck_v_per_k"][good][inside], s_ref[inside], rtol=2e-3)


def test_doping_sweep_leaves_the_request_unchanged_and_needs_a_positive_t() -> None:
    model, request = _request("dpb", "dpb_s_rho_rh", "acPh", "measured", VB_CB, **DPB)
    before = dict(request.parameters)
    sweep = doping_sweep(model, request, 300.0, points=21)
    assert dict(request.parameters) == before
    assert set(sweep) >= {"seebeck_v_per_k", "electrical_conductivity_s_per_m"}
    with pytest.raises(ValueError):
        doping_sweep(model, request, 0.0)


def test_disorder_weighted_mobility_goes_as_t_to_minus_one_half() -> None:
    """σ_E0 = F·T under dis, so μ_w ∝ T·T^(-3/2)."""
    curves = _curves("spb", "spb_s_rho", "dis", "weighted_mobility", **SPB)
    t = np.linspace(T_LOW, T_HIGH, POINTS)
    scaled = curves[dc.weighted_name(1)] * t**0.5
    np.testing.assert_allclose(scaled, scaled[0], rtol=1e-12)


def test_dpb_band_2_weight_carries_its_valleys() -> None:
    """σ_E0,2/σ_E0,1 = (N₂/N₁)·B/M₂: with N₁ = 2, N₂ = 3, μ_w,2/μ_w,1 = 1.5·B/M₂."""
    model, request = _request("dpb", "dpb_s_rho", "acPh", "weighted_mobility", VB_CB, **DPB, B=1.5)
    request = dataclasses.replace(request, band_1_degeneracy=2.0, band_2_degeneracy=3.0)
    curves = model.calculate(request).curves
    ratio = curves[dc.weighted_name(2)] / curves[dc.weighted_name(1)]
    np.testing.assert_allclose(ratio, 1.5 * 1.5 / 2.0, rtol=1e-12)


def test_the_sweep_resolves_the_low_doping_range() -> None:
    """A log grid in density: S reaches far past its degenerate values, and n_H goes down to
    about 10¹⁵ cm⁻³, where a linear grid in E_F jumped from heavy doping to nothing."""
    model, request = _request("spb", "spb_s_rho_rh", "acPh", "measured", **SPB)
    sweep = doping_sweep(model, request, 300.0)
    assert np.nanmax(sweep["seebeck_v_per_k"]) > 800e-6
    assert np.nanmin(sweep["hall_concentration_per_cm3"]) < 1e16
    # Every point has a result, and S falls as the doping (holes, at the start) grows.
    assert np.all(np.isfinite(sweep["seebeck_v_per_k"]))
    assert np.all(np.diff(sweep["seebeck_v_per_k"]) > 0)


def test_the_bipolar_sweep_samples_the_s_peak_and_cuts_the_fold() -> None:
    model, request = _request(
        "dpb", "dpb_s_rho_rh", "acPh", "measured", VB_CB, **(DPB | {"band_offset_k": 5000.0})
    )
    sweep = doping_sweep(model, request, 300.0)
    seebeck = sweep["seebeck_v_per_k"]
    # Many points on either side of zero: holes, the intrinsic state once, electrons.
    assert (seebeck > 150e-6).sum() > 15 and (seebeck < -150e-6).sum() > 15
    assert sweep["fermi_energy_k"].tolist() == sorted(sweep["fermi_energy_k"])
    # n_H of the holes falls monotonically from heavy doping: the fold back is cut.
    n_h = sweep["hall_concentration_per_cm3"]
    shown = n_h[np.isfinite(n_h)]
    assert len(shown) > 10
    assert np.all(np.diff(shown) < 0)

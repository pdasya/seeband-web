"""P18 explicit-density physics checked against the independent design oracle."""

import itertools
import runpy
from pathlib import Path

import numpy as np
import pytest
from seeband_core import explicit_transport as et
from seeband_core import math_module as mm
from seeband_core.band_models import BIPOLAR_CURVES, REFERENCE_CURVES, DpbModel
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.explicit_transport import (
    density_at_potential,
    explicit_curves,
    explicit_diagram,
    fermi_energy_at_density,
    independent_explicit_potentials,
    potential_at_density,
    reuse_explicit_potentials,
    zero_temperature_density,
)
from seeband_core.model_interface import CurveRequest, ExplicitBands

REFERENCE = runpy.run_path(
    str(Path(__file__).resolve().parents[3] / "scripts/verify_p18_contract.py")
)


@pytest.mark.parametrize("offset_ev", [-3.0, 3.0])
def test_intrinsic_wide_offset_matches_independent_quadrature(offset_ev):
    band = REFERENCE["Band"]
    offset_k = offset_ev * REFERENCE["E"] / REFERENCE["KB"]
    bands = (band(-1, 0.0, 1.7, 2, 1e-14), band(1, offset_k, 0.8, 6, 1.7e-14))
    temperatures = np.array([300.0, 800.0])
    parameters = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=offset_k)
    actual = explicit_curves(
        ExplicitBands("vb_cb", 0.0),
        "dpb_s",
        parameters,
        temperatures,
        None,
        2.0,
        6.0,
        "chemical_potential",
    )
    expected = [REFERENCE["solve"](bands, 0.0, t)[0] for t in temperatures]
    np.testing.assert_allclose(actual["chemical_potential_k"], expected, atol=2e-7, rtol=0)


@pytest.mark.parametrize(
    "configuration,doping,signs",
    [
        ("vb_vb", -2e24, (-1, -1)),
        ("vb_cb", 0.0, (-1, 1)),
        ("vb_cb", -2e24, (-1, 1)),
        ("vb_cb", 2e24, (-1, 1)),
        ("cb_cb", 2e24, (1, 1)),
    ],
)
def test_absolute_density_matches_independent_roots_and_grid_order(configuration, doping, signs):
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=650.0)
    settings = ExplicitBands(configuration, doping)
    band = REFERENCE["Band"]
    bands = (band(signs[0], 0.0, 1.7, 2, 1e-14), band(signs[1], 650.0, 0.8, 6, 1e-14))
    t = np.array([100.0, 300.0, 800.0])
    actual = explicit_curves(settings, "dpb_s", p, t, None, 2, 6, "chemical_potential")
    mu = actual["chemical_potential_k"]
    expected = [REFERENCE["solve"](bands, doping, ti)[0] for ti in t]
    np.testing.assert_allclose(mu, expected, atol=5e-4, rtol=1e-7)
    reorder = np.array([2, 0, 1, 0])
    reordered = explicit_curves(settings, "dpb_s", p, t[reorder], None, 2, 6, "chemical_potential")[
        "chemical_potential_k"
    ]
    np.testing.assert_array_equal(reordered, mu[reorder])
    carriers = explicit_curves(settings, "dpb_s", p, t, None, 2, 6, "carrier_concentration_by_band")
    values = np.asarray(list(carriers.values())) * 1e6
    residual = abs(values.sum(axis=0) - doping) / np.maximum(abs(values).sum(axis=0), abs(doping))
    assert np.max(residual) < 1e-12


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("scattering", ["acPh", "dis", "ionized", "acPhDis"])
def test_migrated_curves_match_legacy_transport(sign, scattering):
    p = dict(
        m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=650.0, A=1e5, B=0.8, F=2e4, G=1.2, C=0.5, D=2.0
    )
    configuration = "vb_vb" if sign < 0 else "vb_cb"
    ef = -300.0
    doping = zero_temperature_density(configuration, p, ef, 2, 6)
    settings = ExplicitBands(configuration, doping)
    old_p = {k: v for k, v in p.items() if k not in ("mass_ratio", "band_offset_k")}
    old_p |= dict(m_eff=sign * p["mass_ratio"], band_gap=p["band_offset_k"], fermi_energy=ef)
    for kind in (
        "measured",
        "seebeck_by_band",
        "electrical_conductivity_by_band",
        "thermal_conductivity",
        "lorenz_number",
    ):
        expected = (
            DpbModel()
            .calculate(CurveRequest("dpb_s_rho_rh", old_p, 100.0, 800.0, 3, scattering, kind, 2, 6))
            .curves
        )
        # `calculate` adds the comparison and bipolar curves for both alike.
        added = REFERENCE_CURVES | BIPOLAR_CURVES
        expected = {k: v for k, v in expected.items() if k not in added}
        actual = explicit_curves(
            settings, "dpb_s_rho_rh", p, np.linspace(100, 800, 3), scattering, 2, 6, kind
        )
        actual = {k: v for k, v in actual.items() if k not in added}
        assert actual.keys() == expected.keys()
        for name in expected:
            np.testing.assert_allclose(
                actual[name],
                expected[name],
                rtol=3e-5,
                atol=1e-12,
                err_msg=f"{configuration}/{scattering}/{name}",
            )


@pytest.mark.parametrize("scattering", ["acPh", "dis", "ionized"])
def test_same_type_reflection_and_exchange_preserve_all_transport(scattering):
    t = np.array([100.0, 300.0, 800.0])
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=-450.0, A=1e5, B=0.8, F=2e4, G=1.2)
    for kind in ("measured", "thermal_conductivity", "lorenz_number"):
        actual = explicit_curves(
            ExplicitBands("vb_vb", -2e24), "dpb_s_rho_rh", p, t, scattering, 2, 6, kind
        )
        reflected = explicit_curves(
            ExplicitBands("cb_cb", 2e24),
            "dpb_s_rho_rh",
            p | {"band_offset_k": 450.0},
            t,
            scattering,
            2,
            6,
            kind,
        )
        swapped = p | dict(
            m1=0.8,
            mass_ratio=1 / p["mass_ratio"],
            band_offset_k=450.0,
            A=p["A"] * 3 * p["B"] / p["mass_ratio"],
            B=1 / p["B"],
            F=p["F"] * 3 * p["G"] / p["mass_ratio"],
            G=1 / p["G"],
        )
        exchanged = explicit_curves(
            ExplicitBands("vb_vb", -2e24), "dpb_s_rho_rh", swapped, t, scattering, 6, 2, kind
        )
        for name, value in actual.items():
            sign = -1 if name in ("seebeck_v_per_k", "hall_m3_per_c") else 1
            np.testing.assert_allclose(reflected[name], value * sign, rtol=2e-11, atol=1e-18)
            exchanged_name = name
            if "_band_1_" in name:
                exchanged_name = name.replace("_band_1_", "_band_2_")
            elif "_band_2_" in name:
                exchanged_name = name.replace("_band_2_", "_band_1_")
            np.testing.assert_allclose(exchanged[exchanged_name], value, rtol=2e-11, atol=1e-18)


def test_explicit_diagram_uses_physical_single_valley_curvature_and_gap_interval():
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=650.0)
    diagram = explicit_diagram(ExplicitBands("vb_cb", 0.0), p, 2, 6)
    assert len(diagram.wavevector_nm_inv) == 101 and diagram.wavevector_nm_inv[50] == 0
    for i, mass, sign, edge in ((1, 1.7, -1, 0), (2, 0.8, 1, 650)):
        expected = edge + sign * mm.hbar**2 * (diagram.wavevector_nm_inv * 1e9) ** 2 / (
            2 * mass * mm.me * mm.kB
        )
        np.testing.assert_allclose(diagram.curves[f"band_{i}_energy_k"], expected)
    assert np.all(diagram.curves["fermi_energy_lower_k"] == 0)
    assert np.all(diagram.curves["fermi_energy_upper_k"] == 650)
    assert "fermi_energy_k" not in diagram.curves


def test_intrinsic_underflow_is_solved_in_log_space_not_from_rounded_densities():
    # E/2T = 1000: n and p are near exp(-1000) and underflow, so a linear density balance would
    # compare zeros. log(n/p) = 0 is still exact: with Boltzmann tails,
    # mu = E/2 + T*(3/4 ln(m_v/m_c) + 1/2 ln(N_v/N_c)), independent of the magnitudes.
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=3000.0)
    t = np.array([1.5])
    settings = ExplicitBands("vb_cb", 0)
    mu = explicit_curves(settings, "dpb_s", p, t, None, 2, 6, "chemical_potential")
    expected = 1500.0 + 1.5 * (0.75 * np.log(1.7 / 0.8) + 0.5 * np.log(2 / 6))
    np.testing.assert_allclose(mu["chemical_potential_k"], expected, rtol=0, atol=1e-11)
    with pytest.raises(mm.NoCarriersError):
        explicit_curves(settings, "dpb_s_rho", p, t, "acPh", 2, 6)
    # At E/2 = 17500 K and 0.5 K one float step in mu moves log(n/p) by about 1.4e-11, more than
    # the tolerance: a limit of binary64, reported as such and not as a domain error. Near 1 K the
    # step is about 7e-12, so whether some float meets the tolerance there depends on rounding;
    # with the CODATA 2022 constants (P20) one does at 1 K.
    wide = p | {"band_offset_k": 35000.0}
    with pytest.raises(mm.ChemicalPotentialError, match="no representable") as failure:
        explicit_curves(settings, "dpb_s", wide, np.array([0.5]), None, 2, 6, "chemical_potential")
    assert not isinstance(failure.value, mm.NoFiniteChemicalPotentialError)


@pytest.mark.parametrize(
    "configuration,doping,signs",
    [
        ("vb_vb", -2e24, (-1, -1)),
        ("vb_cb", 2e24, (-1, 1)),
        ("cb_cb", 2e24, (1, 1)),
    ],
)
@pytest.mark.parametrize("scattering", ["acPh", "dis", "ionized", "acPhDis"])
def test_transport_matches_independent_si_relaxation_time_moments(
    configuration, doping, signs, scattering
):
    p = dict(
        m1=1.7,
        mass_ratio=0.8 / 1.7,
        band_offset_k=450.0,
        A=1e5,
        B=0.8,
        F=2e4,
        G=1.2,
        C=0.5,
        D=2.0,
    )
    settings = ExplicitBands(configuration, doping)
    band = REFERENCE["Band"]
    t = np.array([100.0, 300.0, 800.0])
    mu = explicit_curves(settings, "dpb_s_rho_rh", p, t, scattering, 2, 6, "chemical_potential")[
        "chemical_potential_k"
    ]
    actual = explicit_curves(settings, "dpb_s_rho_rh", p, t, scattering, 2, 6)
    actual |= explicit_curves(
        settings, "dpb_s_rho_rh", p, t, scattering, 2, 6, "thermal_conductivity"
    )
    # The reference gives the open-circuit κ, which is κ_e = LσT plus κ_bip = L_bip σT.
    bipolar_l = explicit_curves(settings, "dpb_s_rho_rh", p, t, scattering, 2, 6, "lorenz_number")[
        "lorenz_number_bipolar_w_ohm_per_k2"
    ]
    actual["thermal_conductivity_w_per_m_k"] = (
        actual["thermal_conductivity_w_per_m_k"] + bipolar_l * t / actual["resistivity_ohm_m"]
    )
    law = "alloy/dis" if scattering == "dis" else "acPh" if scattering == "acPhDis" else scattering
    r, power_t = REFERENCE["LAWS"][law]
    lam = r + 0.5
    expected = []
    for temperature, potential in zip(t, mu, strict=True):
        first = band(signs[0], 0.0, 1.7, 2, 1e-14)
        amplitude = (
            p["F"] * temperature
            if scattering == "dis"
            else p["A"] * (temperature / 300) ** 3
            if scattering == "ionized"
            else p["A"]
        )
        if scattering == "acPhDis":
            amplitude *= temperature / (temperature + 300 * p["C"])
        # Calibrate the independent physical relaxation time to public amplitude,
        # using integral x^(lambda+1)(-df/dx)=(lambda+1)*F_lambda, not core values.
        physical_factor = (
            REFERENCE["E"] ** 2
            * first.dos_si
            * (REFERENCE["KB"] * temperature) ** 1.5
            * 2
            / (3 * 1.7 * REFERENCE["m_e"])
            * (lam + 1)
        )
        tau = amplitude / physical_factor / (temperature / 300) ** power_t
        relative = p["G"] if scattering == "dis" else p["B"]
        if scattering == "acPhDis":
            relative *= (temperature + 300 * p["C"]) / (temperature + 300 * p["D"])
        first = band(signs[0], 0.0, 1.7, 2, tau)
        second = band(signs[1], 450.0, 0.8, 6, tau * relative / p["mass_ratio"] ** 1.5)
        expected.append(REFERENCE["transport"]((first, second), potential, temperature, law))
    for index, name in enumerate(
        ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c", "thermal_conductivity_w_per_m_k")
    ):
        np.testing.assert_allclose(
            actual[name], np.asarray(expected)[:, index], rtol=3e-6, atol=1e-12
        )


def test_depleted_alloy_hall_matches_independent_p18_reference():
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=450.0, F=2e4, G=1.2)
    actual = explicit_curves(
        ExplicitBands("cb_cb", 2e24), "dpb_s_rho_rh", p, np.array([800.0]), "dis", 2, 6
    )["hall_m3_per_c"]
    # Independent P18 oracle with inherited core constants, in m^3/C.
    np.testing.assert_allclose(actual, [-7.038039355547361e-6], rtol=1e-7, atol=0.0)


def test_seebeck_only_does_not_require_unused_resistivity_or_hall_scale():
    settings = ExplicitBands("vb_cb", 0.0)
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=35000.0)
    t = np.array([23.0])
    implicit = explicit_curves(settings, "dpb_s", p, t, None, 2, 6)
    explicit = explicit_curves(settings, "dpb_s", p, t, "acPh", 2, 6)
    np.testing.assert_array_equal(implicit["seebeck_v_per_k"], explicit["seebeck_v_per_k"])
    assert np.isfinite(implicit["seebeck_v_per_k"]).all()
    with pytest.raises(mm.NoCarriersError, match="no representable"):
        explicit_curves(settings, "dpb_s_rho", p, t, "acPh", 2, 6)


def test_scoped_roots_do_not_leak_outputs_or_changed_absolute_mass():
    settings = ExplicitBands("vb_cb", 2e24)
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=650.0)
    t = np.array([800.0, 100.0, 300.0, 100.0])
    with reuse_explicit_potentials():
        first = explicit_curves(settings, "dpb_s", p, t, None, 2, 6, "chemical_potential")
        expected = first["chemical_potential_k"].copy()
        first["chemical_potential_k"][:] = -999
        repeated = explicit_curves(settings, "dpb_s", p, t, None, 2, 6, "chemical_potential")
        np.testing.assert_array_equal(repeated["chemical_potential_k"], expected)
        changed = explicit_curves(
            settings, "dpb_s", p | {"m1": 2.0}, t, None, 2, 6, "chemical_potential"
        )
        assert np.any(changed["chemical_potential_k"] != expected)
        with independent_explicit_potentials():
            audited = explicit_curves(settings, "dpb_s", p, t, None, 2, 6, "chemical_potential")
        np.testing.assert_array_equal(audited["chemical_potential_k"], expected)


def test_finite_thermal_curve_at_large_conductivity():
    settings = ExplicitBands("cb_cb", 2e25)
    p = {"m1": 1.2, "mass_ratio": 1.7, "band_offset_k": 140.0, "A": 1.0e308, "B": 1.0}
    t = np.array([300.0])
    small = explicit_curves(
        settings, "dpb_s_rho", p | {"A": 1.0}, t, "acPh", 2, 3, "thermal_conductivity"
    )["thermal_conductivity_w_per_m_k"]
    large = explicit_curves(settings, "dpb_s_rho", p, t, "acPh", 2, 3, "thermal_conductivity")[
        "thermal_conductivity_w_per_m_k"
    ]
    np.testing.assert_allclose(large / p["A"], small, rtol=1e-12)


def test_overlap_compensation_roundoff_allows_both_carrier_signs():
    from seeband_core.explicit_transport import density_settings

    ratio, n1, n2, offset = 1.7, 2, 3, -140.0
    neutral = offset / (1 + (n1 / n2) ** (2 / 3) / ratio)
    p = dict(m1=1.2, mass_ratio=ratio, band_offset_k=offset, fermi_energy=neutral)
    for carrier in ("p", "n"):
        settings = ExplicitBands("vb_cb", carrier_type=carrier)
        assert density_settings(settings, p, n1, n2).net_electron_density_per_m3 == 0.0
        sign = 1 if carrier == "n" else -1
        doped = p | {"fermi_energy": neutral + sign * 1e-8}
        assert sign * density_settings(settings, doped, n1, n2).net_electron_density_per_m3 > 0
        with pytest.raises(mm.NoFiniteChemicalPotentialError):
            density_settings(settings, p | {"fermi_energy": neutral - sign * 1e-8}, n1, n2)


def test_ef_diagram_draws_only_supplied_fermi_line_and_ignores_carrier_selection():
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=650.0, fermi_energy=200)
    for carrier in ("p", "n"):
        diagram = explicit_diagram(ExplicitBands("vb_cb", carrier_type=carrier), p, 2, 6)
        assert set(diagram.curves["fermi_energy_k"]) == {200}
        assert "fermi_energy_lower_k" not in diagram.curves
        assert "fermi_energy_upper_k" not in diagram.curves


@pytest.mark.parametrize(
    "configuration,density", [("vb_vb", -2e24), ("cb_cb", 2e24), ("vb_cb", 2e24)]
)
def test_density_diagram_still_inverts_fixed_density(configuration, density):
    p = dict(m1=1.7, mass_ratio=0.8 / 1.7, band_offset_k=650.0)
    diagram = explicit_diagram(ExplicitBands(configuration, density), p, 2, 6)
    ef = diagram.curves["fermi_energy_k"][0]
    assert zero_temperature_density(configuration, p, ef, 2, 6) == pytest.approx(density, rel=1e-12)


@pytest.mark.parametrize("ef", [float("inf"), float("nan"), 1e308])
def test_ef_diagram_rejects_nonfinite_or_unrepresentable_geometry(ef):
    p = dict(m1=1.0, mass_ratio=1.0, band_offset_k=1000.0, fermi_energy=ef)
    with pytest.raises(ValueError):
        explicit_diagram(ExplicitBands("cb_cb", carrier_type="n"), p, 1, 1)


def test_unsigned_fermi_contract_crosses_compensation_and_draws_one_ef_line():
    p = dict(m1=1.0, mass_ratio=1.0, band_offset_k=-100.0, fermi_energy=-80.0)
    settings = ExplicitBands("vb_cb")
    t = np.array([300.0])
    holes = explicit_curves(settings, "dpb_s", p, t, "acPh", 1, 1, "chemical_potential")
    electrons = explicit_curves(
        settings,
        "dpb_s",
        p | {"fermi_energy": -20.0},
        t,
        "acPh",
        1,
        1,
        "chemical_potential",
    )
    assert holes["chemical_potential_k"][0] < -50.0
    assert electrons["chemical_potential_k"][0] > -50.0
    diagram = explicit_diagram(settings, p | {"band_offset_k": 100.0, "fermi_energy": 50.0}, 1, 1)
    assert "fermi_energy_lower_k" not in diagram.curves
    np.testing.assert_array_equal(diagram.curves["fermi_energy_k"], 50.0)


def test_explicit_valley_counts_are_integers():
    p = dict(m1=1.0, mass_ratio=1.0, band_offset_k=100.0)
    with pytest.raises(ValueError, match="integer"):
        explicit_curves(ExplicitBands("vb_cb", 0.0), "dpb_s", p, np.array([300.0]), "acPh", 1.5, 1)


def test_symmetric_intrinsic_transport_cancels_exactly_on_preview_grid():
    t = np.linspace(50, 800, 50)
    p = dict(m1=1.0, mass_ratio=1.0, band_offset_k=1000.0, fermi_energy=350.0, A=4e4, B=1.0)
    curves = explicit_curves(ExplicitBands("vb_cb"), "dpb_s_rho_rh", p, t, "acPh", 1, 1)

    np.testing.assert_array_equal(curves["seebeck_v_per_k"], 0.0)
    np.testing.assert_array_equal(curves["hall_m3_per_c"], 0.0)
    # Equal acoustic channels add, with F_0 evaluated at the exact midpoint.
    rho = 1 / (2 * p["A"] * np.logaddexp(0.0, -p["band_offset_k"] / (2 * t)))
    np.testing.assert_allclose(curves["resistivity_ohm_m"], rho, rtol=1e-12, atol=0)


@pytest.mark.parametrize("weight, sign", [(0.5, 1), (2.0, -1)])
def test_intrinsic_symmetric_bands_keep_asymmetric_transport_weight(weight, sign):
    t = np.array([800.0])
    p = dict(
        m1=1.0,
        mass_ratio=1.0,
        band_offset_k=3945.53616139,
        fermi_energy=1972.7680807,
        A=4e4,
        B=weight,
    )
    curves = explicit_curves(ExplicitBands("vb_cb"), "dpb_s_rho_rh", p, t, "acPh", 1, 1)

    # Independent SI quadrature gives |S_i|=388.39059 µV/K and |R_H,i|=8.117680e-7 m³/C.
    # Weighting the opposite contributions by (1/3, 2/3) gives one third of each magnitude.
    assert curves["seebeck_v_per_k"][0] == pytest.approx(sign * 129.463531e-6, rel=1e-6)
    assert curves["hall_m3_per_c"][0] == pytest.approx(sign * 2.70589333e-7, rel=1e-6)


_EV_K = 1.0 / BOLTZMANN_EV_PER_K


def _logs(configuration, p, mu, temperature, n1, n2):
    """ln n_i in m^-3 as `density_at_potential` forms them: finite where n_i underflows."""
    signs, masses, valleys, edges = et._bands(configuration, p, n1, n2)
    return (
        et._log_prefactors(masses, valleys)
        + 1.5 * np.log(temperature)
        + np.array(
            [
                et._log_fhalf(float(s * (mu - e) / temperature))
                for s, e in zip(signs, edges, strict=True)
            ]
        )
    )


@pytest.mark.parametrize("ratio", [0.5, 2.0, 7.0])
def test_exact_compensation_survives_the_round_trip_through_mu(ratio):
    # E_F(0) → D = 0 → μ(T) → D′ → E_F(0)′. The intrinsic μ is the float nearest n = p, so n and
    # p there differ by a few roundings of their logs; read as doping, that residue put E_F(0)
    # on a band edge and flipped S at 50 K (gaps 0.30–0.59 eV, platform-dependent).
    for gap_ev in np.round(np.arange(-0.3, 1.31, 0.01), 2):
        p = dict(m1=1.0, mass_ratio=ratio, band_offset_k=gap_ev * _EV_K)
        for temperature in (300.0, 900.0):
            mu = potential_at_density("vb_cb", p, 0.0, temperature, 1, 2)
            back = density_at_potential(
                "vb_cb", p, mu, temperature, 1, 2, resolve_compensation=True
            )
            assert back == 0.0, (gap_ev, temperature)
        energy = fermi_energy_at_density("vb_cb", p, 0.0, 1, 2)
        if gap_ev >= 0:
            assert energy == p["band_offset_k"] / 2
        else:
            # An overlap compensates at one E_F(0) inside it.
            assert zero_temperature_density(
                "vb_cb", p, energy, 1, 2, resolve_compensation=True
            ) == pytest.approx(0.0, abs=1e-9 * zero_temperature_density("vb_cb", p, 0.0, 1, 2))


@pytest.mark.parametrize("gap_ev", [-0.04, 0.0, 0.05, 0.34, 0.44, 1.2])
@pytest.mark.parametrize("temperature", [50.0, 300.0, 1000.0])
def test_weak_doping_of_either_sign_survives_the_round_trip(gap_ev, temperature):
    # Only an excess below what μ resolves becomes 0: one a hundred-billionth of the carriers,
    # either sign, comes back with its sign and to within the solver's 1e-13 of them.
    p = dict(m1=1.0, mass_ratio=2.0, band_offset_k=gap_ev * _EV_K)
    intrinsic = potential_at_density("vb_cb", p, 0.0, temperature, 1, 1)
    carriers = np.exp(_logs("vb_cb", p, intrinsic, temperature, 1, 1)).max()
    for fraction in (1e-12, 1e-9, 1e-6, 1e-2):
        for sign in (1.0, -1.0):
            density = sign * fraction * carriers
            mu = potential_at_density("vb_cb", p, density, temperature, 1, 1)
            back = density_at_potential(
                "vb_cb", p, mu, temperature, 1, 1, resolve_compensation=True
            )
            assert back * density > 0, (fraction, sign)
            assert abs(back - density) <= 1e-13 * carriers, (fraction, sign)


def test_the_intrinsic_root_residue_stays_well_inside_the_compensation_bound():
    # The bound is a derived one, not a tuned constant: the raw residue n − p of every intrinsic
    # root must stay below half of it, over extreme gaps, mass ratios, valley counts and T.
    worst, checked = 0.0, 0
    for gap_ev, ratio, temperature, (n1, n2) in itertools.product(
        [-3.0, -1.0, -0.3, -0.01, 0.0, 0.01, 0.5, 1.2, 2.0, 3.0, 5.0],
        [1e-3, 0.1, 1.0, 10.0, 1e3],
        [2.0, 10.0, 50.0, 300.0, 2000.0],
        [(1, 1), (1, 12), (48, 1)],
    ):
        p = dict(m1=1.0, mass_ratio=ratio, band_offset_k=gap_ev * _EV_K)
        mu = potential_at_density("vb_cb", p, 0.0, temperature, n1, n2)
        _, _, _, edges = et._bands("vb_cb", p, n1, n2)
        logs = _logs("vb_cb", p, mu, temperature, n1, n2)
        raw = density_at_potential("vb_cb", p, mu, temperature, n1, n2)
        bound = et._compensation_resolution(logs, mu, edges, temperature)
        assert np.isfinite(bound), (gap_ev, ratio, temperature)
        if bound == 0:
            # Both populations underflow (wide gap, a few kelvin): nothing is left to subtract.
            assert raw == 0, (gap_ev, ratio, temperature)
            continue
        checked += 1
        worst = max(worst, abs(raw) / bound)
    assert checked > 600
    assert worst <= 0.5


@pytest.mark.parametrize("configuration", ["vb_vb", "cb_cb"])
def test_same_type_bands_and_the_default_keep_the_raw_excess(configuration):
    p = dict(m1=1.0, mass_ratio=2.0, band_offset_k=0.34 * _EV_K)
    density = 1e20 if configuration == "cb_cb" else -1e20
    mu = potential_at_density(configuration, p, density, 300.0, 1, 1)
    resolved = density_at_potential(configuration, p, mu, 300.0, 1, 1, resolve_compensation=True)
    assert resolved == density_at_potential(configuration, p, mu, 300.0, 1, 1)
    assert resolved == pytest.approx(density, rel=1e-12)
    # A weak VB + CB excess (3e-10 of the carriers) reads the same with the flag and without.
    mu = potential_at_density("vb_cb", p, 1e13, 300.0, 1, 1)
    raw = density_at_potential("vb_cb", p, mu, 300.0, 1, 1)
    assert raw == density_at_potential("vb_cb", p, mu, 300.0, 1, 1, resolve_compensation=True)
    assert raw == pytest.approx(1e13, rel=1e-3)


def test_a_tiny_excess_beside_a_wide_gap_has_a_fermi_energy():
    # Seen on n-Si: the excess is flat over the gap, and the root search ran out of steps.
    p = {"mass_ratio": 0.8333883247069158, "band_offset_k": 33867.37833489556, "m1": 100.0}
    energy = fermi_energy_at_density("vb_cb", p, 573.5731354488289, 1.0, 6.0)
    # n-type: at the conduction band edge, as so few electrons fill less than one float of depth.
    assert energy == pytest.approx(p["band_offset_k"], abs=1e-9)

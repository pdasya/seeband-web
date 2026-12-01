"""#247: band 2's conductivity weight against direct Boltzmann integrals, independent of the core.

For an isotropic parabolic band with N valleys of single-valley mass m and a lifetime τ(E),
σ = (e²/3) ∫ v² τ g (−∂f/∂E) dE with g = N (2m)^{3/2} √E / (2π²ħ³) and v² = 2E/m. The lifetimes
below are written out in SI units from their textbook forms, with the same scattering centres in
both bands, so the expected ratio σ₂/σ₁ comes from quadrature, not from the core's weight formula:

- acoustic deformation potential, common C_l and E_d: σ ∝ N/m, weight N/M;
- unscreened Coulomb power law τ ∝ √m E^{3/2}, common impurities and ε: σ ∝ N·m, weight N·M.

The core's explicit DPB weight is N·B/M, so the Coulomb case is B = M², and the acoustic case B = 1.
"""

import numpy as np
import pytest
from scipy.constants import e, epsilon_0, hbar, m_e
from scipy.constants import k as k_b
from scipy.integrate import quad
from seeband_core.explicit_transport import explicit_curves
from seeband_core.model_interface import ExplicitBands

TEMPERATURES_K = np.array([200.0, 300.0, 500.0])
M1 = 1.3
SETTINGS = ExplicitBands("cb_cb", 2e25)
# Acoustic phonons: elastic constant (Pa) and deformation potential (J), same in both bands.
C_L_PA, E_D_J = 1e11, 10 * e
# Ionized impurities: density (m^-3), charge and relative permittivity, same in both bands.
N_I_PER_M3, Z, EPS_R = 1e25, 1, 20.0


def _tau_acoustic(energy_j, mass_kg, kt_j):
    return (
        np.pi
        * hbar**4
        * C_L_PA
        / (np.sqrt(2) * (mass_kg * kt_j) ** 1.5 * E_D_J**2)
        / np.sqrt(energy_j / kt_j)
    )


def _tau_coulomb(energy_j, mass_kg, kt_j):
    eps = EPS_R * epsilon_0
    return 16 * np.pi * np.sqrt(2 * mass_kg) * eps**2 * energy_j**1.5 / (N_I_PER_M3 * Z**2 * e**4)


def _sigma(mass_rel, valleys, eta, temperature_k, tau):
    mass, kt = mass_rel * m_e, k_b * temperature_k

    def integrand(x):
        energy = x * kt
        g = valleys * (2 * mass) ** 1.5 * np.sqrt(energy) / (2 * np.pi**2 * hbar**3)
        minus_df_dx = 1 / (4 * np.cosh((x - eta) / 2) ** 2)
        return (2 * energy / mass) * tau(energy, mass, kt) * g * minus_df_dx

    value, _ = quad(integrand, 0, max(eta, 0) + 80, limit=400, epsabs=0, epsrel=1e-11)
    return e**2 / 3 * value


def _core_ratio(scattering, mass_ratio, offset_k, n1, n2, weight):
    parameters = dict(m1=M1, mass_ratio=mass_ratio, band_offset_k=offset_k, A=1.0, B=weight)
    by_band = explicit_curves(
        SETTINGS,
        "dpb_s_rho",
        parameters,
        TEMPERATURES_K,
        scattering,
        n1,
        n2,
        "electrical_conductivity_by_band",
    )
    mu_k = explicit_curves(
        SETTINGS, "dpb_s_rho", parameters, TEMPERATURES_K, scattering, n1, n2, "chemical_potential"
    )["chemical_potential_k"]
    ratio = (
        by_band["electrical_conductivity_band_2_s_per_m"]
        / by_band["electrical_conductivity_band_1_s_per_m"]
    )
    return ratio, mu_k / TEMPERATURES_K, (mu_k - offset_k) / TEMPERATURES_K


def _boltzmann_ratio(tau, mass_ratio, n1, n2, eta1, eta2):
    return np.array(
        [
            _sigma(M1 * mass_ratio, n2, b, t, tau) / _sigma(M1, n1, a, t, tau)
            for a, b, t in zip(eta1, eta2, TEMPERATURES_K, strict=True)
        ]
    )


@pytest.mark.parametrize("mass_ratio", [0.25, 0.5, 2.0, 4.0])
@pytest.mark.parametrize(("n1", "n2"), [(1, 1), (2, 3)])
@pytest.mark.parametrize("offset_k", [0.0, 150.0])
def test_ionized_weight_at_mass_squared_matches_coulomb_boltzmann_ratio(
    mass_ratio, n1, n2, offset_k
):
    core, eta1, eta2 = _core_ratio("ionized", mass_ratio, offset_k, n1, n2, mass_ratio**2)
    expected = _boltzmann_ratio(_tau_coulomb, mass_ratio, n1, n2, eta1, eta2)
    np.testing.assert_allclose(core, expected, rtol=1e-7)


@pytest.mark.parametrize("mass_ratio", [0.25, 4.0])
@pytest.mark.parametrize(("n1", "n2"), [(1, 1), (2, 3)])
def test_ionized_weight_at_one_is_the_acoustic_mass_law(mass_ratio, n1, n2):
    """B = 1 gives N/M, the acoustic law, so it differs from the Coulomb ratio by M²."""
    core, eta1, eta2 = _core_ratio("ionized", mass_ratio, 0.0, n1, n2, 1.0)
    coulomb = _boltzmann_ratio(_tau_coulomb, mass_ratio, n1, n2, eta1, eta2)
    np.testing.assert_allclose(core * mass_ratio**2, coulomb, rtol=1e-7)


@pytest.mark.parametrize("mass_ratio", [0.25, 4.0])
def test_acoustic_weight_matches_deformation_potential_boltzmann_ratio(mass_ratio):
    """The control: acoustic phonons at B = 1 against their own lifetime."""
    core, eta1, eta2 = _core_ratio("acPh", mass_ratio, 0.0, 2, 3, 1.0)
    expected = _boltzmann_ratio(_tau_acoustic, mass_ratio, 2, 3, eta1, eta2)
    np.testing.assert_allclose(core, expected, rtol=1e-7)


@pytest.mark.parametrize("mass_ratio", [0.5, 2.0, 4.0])
@pytest.mark.parametrize("valleys", [1, 3])
def test_legacy_ionized_weight_is_the_acoustic_mass_law(mass_ratio, valleys):
    """Signed-mass DPB at B = 1 weighs band 2 by N/R, a factor R² below the Coulomb ratio.

    This pins the reason for `dpb_ionized_acoustic_weight`: if the legacy weight changes, this
    test fails and prompts removing the flag.
    """
    from seeband_core.transport import ionized_transport

    parameters = dict(m_eff=mass_ratio, band_gap=150.0, fermi_energy=100.0, m1=M1, A=1.0, B=1.0)
    legacy = ionized_transport(TEMPERATURES_K, parameters, "dpb_s_rho", float(valleys))
    ratio = legacy["electrical_conductivity_band_2"] / legacy["electrical_conductivity_band_1"]
    mu_k = legacy["chemical_potential"]
    # Band 1 is a valence band and band 2, with positive R, a conduction band at the gap.
    eta1, eta2 = -mu_k / TEMPERATURES_K, (mu_k - 150.0) / TEMPERATURES_K
    coulomb = _boltzmann_ratio(_tau_coulomb, mass_ratio, 1, valleys, eta1, eta2)
    np.testing.assert_allclose(ratio * mass_ratio**2, coulomb, rtol=1e-7)

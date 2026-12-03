"""The fit's fast forward model against the exact one: Newton μ(T) and tabulated transport.

The fast path (`fast=True`) replaces Brent's μ(T) roots by warm-started Newton steps to the same
charge tolerance, and the transport quadrature by tabulated Fermi integrals. It is used inside
fits only; reported curves keep the exact path. These tests bound the difference.
"""

import numpy as np
import pytest
from seeband_core.band_composition import (
    CHARGE_TOLERANCE,
    BandComposition,
    ParabolicBand,
    chemical_potentials,
    composition_curves,
)
from seeband_core.transport import band_transport, fast_band_transport

TEMPERATURES = np.linspace(5.0, 1200.0, 60)
LAWS = ("acPh", "dis", "acPhDis", "ionized")
CASES = [
    (("vb", "cb", "vb"), 150.0),  # intrinsic
    (("vb", "cb", "vb"), 900.0),
    (("vb", "cb", "vb"), -600.0),
    (("cb", "cb", "cb"), 700.0),
    (("vb", "vb", "vb"), -700.0),
    (("cb", "vb", "cb"), 30.0),  # overlap
]
# Agreement of the fast curves: the tables' 1e-13 grown by the S cancellation ⟨x⟩ − η.
CURVE_RELATIVE_ERROR = 1e-10


def three(types, ef_k) -> BandComposition:
    rows = (
        (types[0], 2, 0.0, 1.0, 1.0, 0.5),
        (types[1], 6, 450.0, 0.8 / 1.7, 0.8, 2.0),
        (types[2], 3, -400.0, 1.1 / 1.7, 1.3, 1.2),
    )
    return BandComposition(
        tuple(ParabolicBand(f"b{i + 1}", *row) for i, row in enumerate(rows)), ef_k, 1.7
    )


def balance_residual(potentials, composition) -> np.ndarray:
    total = potentials.populations_per_m3 @ composition.signs
    return abs(total - potentials.excess_per_m3) / np.maximum(
        potentials.populations_per_m3.sum(axis=1), abs(potentials.excess_per_m3)
    )


@pytest.mark.parametrize("lam", [0.0, 2.0])
def test_fast_transport_matches_the_quadrature(lam):
    t = np.full(4001, 300.0)
    eta = np.linspace(-60.0, 80.0, t.size)
    exact = band_transport(t, eta, 1.3, lam, weighted_hall=True)
    fast = fast_band_transport(t, eta, 1.3, lam)
    for a, b in zip(exact, fast, strict=True):
        assert np.max(np.abs(b / a - 1.0)) <= CURVE_RELATIVE_ERROR


@pytest.mark.parametrize("types, ef_k", CASES)
def test_newton_roots_meet_the_charge_tolerance_and_match_brent(types, ef_k):
    composition = three(types, ef_k)
    exact = chemical_potentials(composition, TEMPERATURES)
    for guess in (None, exact.mu_k + 3.0 * TEMPERATURES, np.full(TEMPERATURES.size, np.nan)):
        fast = chemical_potentials(composition, TEMPERATURES, fast=True, guess_k=guess)
        assert np.max(balance_residual(fast, composition)) <= CHARGE_TOLERANCE
        assert np.max(np.abs(fast.mu_k - exact.mu_k) / TEMPERATURES) <= 1e-9


def test_a_guess_of_the_wrong_shape_is_ignored():
    composition = three(("vb", "cb", "vb"), 900.0)
    fast = chemical_potentials(composition, TEMPERATURES, fast=True, guess_k=np.zeros(3))
    assert np.max(balance_residual(fast, composition)) <= CHARGE_TOLERANCE


@pytest.mark.parametrize("types, ef_k", CASES)
@pytest.mark.parametrize("scattering", LAWS)
def test_fast_curves_match_the_exact_ones(types, ef_k, scattering):
    composition = three(types, ef_k)
    exact = composition_curves(composition, TEMPERATURES, scattering, "s_rho_hall", 1e5)
    potentials = chemical_potentials(composition, TEMPERATURES, fast=True)
    fast = composition_curves(
        composition, TEMPERATURES, scattering, "s_rho_hall", 1e5, potentials=potentials, fast=True
    )
    for name in ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
        scale = np.max(np.abs(exact[name]))
        assert np.max(np.abs(fast[name] - exact[name])) <= CURVE_RELATIVE_ERROR * scale, name


@pytest.mark.parametrize("types, ef_k", CASES)
def test_finite_difference_slopes_of_the_warm_started_model_match_the_exact_ones(types, ef_k):
    # The fit differentiates the fast model by forward differences, each μ(T) warm-started from
    # the last. The step is the engine's, about 1.5e-8 of a 6000 K bound width on E_F. The
    # stationarity test allows ε^(1/4) ≈ 1.2e-4 in the projected gradient, so the slope error,
    # relative to the slope's largest value, must stay well below that.
    step = 1.5e-8 * 6000.0
    composition = three(types, ef_k)
    moved = BandComposition(composition.bands, ef_k + step, composition.reference_mass_me)

    def seebeck(c, *, fast, guess=None):
        potentials = chemical_potentials(c, TEMPERATURES, fast=fast, guess_k=guess)
        curves = composition_curves(
            c, TEMPERATURES, "acPh", "s_rho_hall", 1e5, potentials=potentials, fast=fast
        )
        return curves["seebeck_v_per_k"], potentials.mu_k

    base_exact, mu = seebeck(composition, fast=False)
    exact = (seebeck(moved, fast=False)[0] - base_exact) / step
    base_fast, mu_fast = seebeck(composition, fast=True, guess=mu + 0.1 * TEMPERATURES)
    fast = (seebeck(moved, fast=True, guess=mu_fast)[0] - base_fast) / step
    assert np.max(np.abs(fast - exact)) <= 3e-5 * np.max(np.abs(exact))

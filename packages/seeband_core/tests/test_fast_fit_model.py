"""The fits' fast forward models (TPB and explicit DPB) against the exact ones.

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
from seeband_core.explicit_transport import explicit_curves, fast_explicit_curves
from seeband_core.model_interface import ExplicitBands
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


def assert_close_pointwise(fast: np.ndarray, exact: np.ndarray, name: str) -> None:
    """Each point within CURVE_RELATIVE_ERROR of itself, with a floor of 1e-6 of the curve's
    largest value for points near a sign change, where S of two bands cancels."""
    floor = 1e-6 * np.max(np.abs(exact))
    error = np.abs(fast - exact)
    assert np.all(error <= CURVE_RELATIVE_ERROR * np.maximum(np.abs(exact), floor)), name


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
        assert_close_pointwise(fast[name], exact[name], name)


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
    # Where S is flat in E_F (E_F in a gap), the scale is S's own size per 1000 K instead.
    scale = max(np.max(np.abs(exact)), np.max(np.abs(base_exact)) / 1000.0)
    assert np.max(np.abs(fast - exact)) <= 3e-5 * scale


def test_newton_roots_do_not_depend_on_the_guess_beyond_rounding():
    # Steps past the tolerance take each root to rounding, so warm starts leave no history in it.
    for types, ef_k in CASES:
        composition = three(types, ef_k)
        exact = chemical_potentials(composition, TEMPERATURES).mu_k
        a = chemical_potentials(
            composition, TEMPERATURES, fast=True, guess_k=exact + 0.1 * TEMPERATURES
        )
        b = chemical_potentials(
            composition, TEMPERATURES, fast=True, guess_k=exact - 0.3 * TEMPERATURES
        )
        assert np.max(np.abs(a.mu_k - b.mu_k) / TEMPERATURES) <= 1e-12


# ---- Explicit DPB ---------------------------------------------------------------------------

EXPLICIT_CASES = [
    ("vb_vb", -2e24, -350.0),
    ("vb_cb", 0.0, 1500.0),  # intrinsic
    ("vb_cb", -2e24, 900.0),
    ("vb_cb", 1e25, -200.0),  # overlap
    ("cb_cb", 2e24, 600.0),
]


@pytest.mark.parametrize("configuration, density, offset_k", EXPLICIT_CASES)
@pytest.mark.parametrize("scattering", LAWS)
def test_fast_explicit_curves_match_the_exact_ones(configuration, density, offset_k, scattering):
    settings = ExplicitBands(configuration, density)
    p = dict(m1=0.9, mass_ratio=1.6, band_offset_k=offset_k, A=4e4, B=0.8, F=900.0, G=1.2)
    p |= dict(C=0.7, D=1.4)
    exact = explicit_curves(settings, "dpb_s_rho_rh", p, TEMPERATURES, scattering, 2.0, 6.0)
    mu = explicit_curves(
        settings, "dpb_s_rho_rh", p, TEMPERATURES, scattering, 2.0, 6.0, "chemical_potential"
    )["chemical_potential_k"]
    for guess in (None, mu + 0.2 * TEMPERATURES):
        fast, fast_mu = fast_explicit_curves(
            settings, "dpb_s_rho_rh", p, TEMPERATURES, scattering, 2.0, 6.0, guess_k=guess
        )
        assert np.max(np.abs(fast_mu - mu) / TEMPERATURES) <= 1e-9
        for name in ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
            assert_close_pointwise(fast[name], exact[name], name)


def test_fast_explicit_roots_are_reused_to_the_bit_for_the_same_inputs():
    # E_F in a gap leaves the density, so μ(T), unchanged: the cache must return the same bits.
    settings = ExplicitBands("vb_cb", 0.0)
    p = dict(m1=0.9, mass_ratio=1.6, band_offset_k=1500.0, A=4e4, B=0.8)
    cache: dict = {}
    first = fast_explicit_curves(
        settings, "dpb_s_rho", p, TEMPERATURES, "acPh", 2.0, 6.0, cache=cache
    )
    again = fast_explicit_curves(
        settings,
        "dpb_s_rho",
        p,
        TEMPERATURES,
        "acPh",
        2.0,
        6.0,
        guess_k=first[1] + 1.0,
        cache=cache,
    )
    assert again[1].tobytes() == first[1].tobytes()
    assert again[0]["seebeck_v_per_k"].tobytes() == first[0]["seebeck_v_per_k"].tobytes()

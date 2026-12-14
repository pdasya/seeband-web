"""P36 (#282): one to three parabolic bands from a Fermi energy, checked against what is known.

The two-band explicit core and SPB are the reductions; the independent design reference in
`scripts/verify_parabolic_mass_identifiability.py` (adaptive quadrature, no production imports)
checks three bands; the values the band-composition design quotes are asserted directly.
"""

import sys
from dataclasses import replace
from math import pi
from pathlib import Path

import numpy as np
import pytest
from scipy.special import logsumexp
from seeband_core import math_module as mm
from seeband_core.band_composition import (
    CHARGE_TOLERANCE,
    BandComposition,
    ParabolicBand,
    UnsupportedCompositionError,
    _logsumexp_rows,
    chemical_potentials,
    composition_curves,
    near_coincident_edges,
    zero_temperature_excess,
)
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.explicit_transport import explicit_curves
from seeband_core.fermi_integrals import fermi_integral
from seeband_core.identifiability import assess
from seeband_core.model_interface import Bounds, ExplicitBands
from seeband_core.transport import SCATTERING_LAWS

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
T = np.array([100.0, 300.0, 800.0])
EV_K = 1 / BOLTZMANN_EV_PER_K
LAWS = ("acPh", "dis", "acPhDis", "ionized")
SINGLE_LAWS = ("acPh", "dis", "acPhDis")


def bands(*rows: tuple) -> tuple[ParabolicBand, ...]:
    """Rows of (type, valleys, edge offset K, mass ratio, weight, crossover)."""
    return tuple(ParabolicBand(f"b{i + 1}", *row) for i, row in enumerate(rows))


def three(types=("vb", "cb", "vb"), ef_k=150.0, m1=1.7, edges=(450.0, -400.0)) -> BandComposition:
    return BandComposition(
        bands(
            (types[0], 2, 0.0, 1.0, 1.0, 0.5),
            (types[1], 6, edges[0], 0.8 / 1.7, 0.8, 2.0),
            (types[2], 3, edges[1], 1.1 / 1.7, 1.3, 1.2),
        ),
        ef_k,
        m1,
    )


def total_excess(potentials, composition) -> np.ndarray:
    return potentials.populations_per_m3 @ composition.signs


# ---- Input contract -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rows, message",
    [
        ((), "1 to 3 bands"),
        ((("cb",),) * 4, "1 to 3 bands"),
        ((("cb", 1, 5.0),), "reference"),
        ((("cb", 1, 0.0, 2.0),), "reference"),
        ((("cb", 1, 0.0, 1.0, 0.5),), "reference"),
        ((("cb",), ("cb", 0)), "positive valley"),
        ((("cb",), ("cb", 2.5)), "integer valley"),
        ((("cb",), ("cb", True)), "integer valley"),
        ((("cb",), ("cb", 1, 0.0, 0.0)), "mass ratio"),
        ((("cb",), ("cb", 1, 0.0, 1.0, -1.0)), "relative weight"),
        ((("cb",), ("cb", 1, float("nan"))), "edge offset"),
        ((("cb",), ("cb", 1, 0.0, 1.0, 1.0, -0.1)), "crossover"),
        ((("cb",), ("xb",)), "unknown type"),
    ],
)
def test_invalid_compositions_are_refused(rows, message):
    with pytest.raises(ValueError, match=message):
        BandComposition(bands(*rows), 100.0, 1.0)


def test_band_ids_must_be_unique():
    band = ParabolicBand("b1", "cb")
    with pytest.raises(ValueError, match="unique"):
        BandComposition((band, replace(band, edge_offset_k=1.0)), 100.0, 1.0)


def test_three_band_ionized_is_calculated_with_the_two_band_law():
    # The independent three-channel check is in test_three_band_ionized.py.
    found = composition_curves(three(), T, "ionized", "s_rho_hall", 1e5)
    assert np.isfinite(found["hall_m3_per_c"]).all()
    two = BandComposition(three().bands[:2], 150.0, 1.7)
    assert np.isfinite(
        composition_curves(two, T, "ionized", "s_rho_hall", 1e5)["hall_m3_per_c"]
    ).all()


@pytest.mark.parametrize("scattering, fit_mode", [("acPhDiss", "s"), ("acPh", "dpb_s")])
def test_unknown_names_are_refused(scattering, fit_mode):
    with pytest.raises(UnsupportedCompositionError):
        composition_curves(three(), T, scattering, fit_mode, 1e5)


def test_inputs_are_not_mutated():
    composition = three()
    t = T.copy()
    composition_curves(composition, t, "acPh", "s_rho_hall", 1e5)
    assert composition == three()
    np.testing.assert_array_equal(t, T)


# ---- Charge balance -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "types, ef_k",
    [
        (("vb", "cb", "vb"), 150.0),  # intrinsic: E_F in the gap, D = 0
        (("vb", "cb", "vb"), 900.0),
        (("vb", "cb", "vb"), -600.0),
        (("cb", "cb", "cb"), 700.0),
        (("vb", "vb", "vb"), -700.0),
        (("cb", "vb", "cb"), 30.0),  # overlap
    ],
)
def test_charge_balance_is_conserved_at_every_temperature(types, ef_k):
    composition = three(types, ef_k)
    potentials = chemical_potentials(composition, np.linspace(5.0, 1200.0, 25))
    excess = potentials.excess_per_m3
    residual = abs(total_excess(potentials, composition) - excess) / np.maximum(
        potentials.populations_per_m3.sum(axis=1), abs(excess)
    )
    assert np.max(residual) <= CHARGE_TOLERANCE
    assert np.all(potentials.populations_per_m3 >= 0)


@pytest.mark.parametrize(
    "types, ef_k",
    [
        (("vb", "cb", "vb"), 150.0),
        (("vb", "cb", "vb"), 900.0),
        (("cb", "cb", "cb"), 700.0),
        (("cb", "vb", "cb"), 30.0),
        (("vb", "cb", "vb"), 600.0 - 1e-9),
    ],
)
def test_temperatures_solved_together_give_each_alone_to_the_bit(types, ef_k):
    # All temperatures are solved at once; each must keep the root of a solve on its own.
    composition = three(types, ef_k)
    temperatures = np.array([800.0, 2.0, 50.0, 300.0, 2.0, 0.5, 1200.0, 77.0])
    together = chemical_potentials(composition, temperatures)
    for index, temperature in enumerate(temperatures):
        alone = chemical_potentials(composition, np.array([temperature]))
        assert alone.mu_k.tobytes() == together.mu_k[[index]].tobytes()
        assert alone.offsets_k.tobytes() == together.offsets_k[[index]].tobytes()
        assert alone.populations_per_m3.tobytes() == together.populations_per_m3[[index]].tobytes()


@pytest.mark.parametrize("terms", [1, 2, 3])
def test_row_logsumexp_is_scipys_to_the_bit(terms):
    rng = np.random.default_rng(terms)
    values = rng.normal(0.0, 300.0, (4000, terms))
    values[rng.random(values.shape) < 0.05] = -np.inf
    values[rng.random(values.shape) < 0.02] = np.inf
    values[rng.random(values.shape) < 0.02] = np.nan
    values = np.vstack([values, np.repeat(rng.normal(size=(200, 1)), terms, axis=1)])
    with np.errstate(all="ignore"):
        expected = logsumexp(values, axis=1)
    found = _logsumexp_rows(values)
    same = (found == expected) | (np.isnan(found) & np.isnan(expected))
    assert same.all()
    assert found[~np.isnan(found)].tobytes() == expected[~np.isnan(expected)].tobytes()


def test_zero_temperature_excess_counts_filled_states():
    composition = three(("cb", "cb", "vb"), 700.0)
    masses_kg = composition.masses_me * mm.me
    filled = np.maximum(composition.signs * (700.0 - composition.edges_k), 0.0) * mm.kB
    k_fermi = np.sqrt(2 * masses_kg * filled) / mm.hbar
    expected = np.dot(composition.signs, composition.valleys * k_fermi**3 / (3 * pi**2))
    assert zero_temperature_excess(composition) == pytest.approx(expected, rel=1e-13)


def test_gap_gives_one_neutral_state_and_bands_of_one_type_need_carriers():
    gap = [three(("vb", "cb", "vb"), ef) for ef in (0.0, 200.0, 450.0)]
    roots = [chemical_potentials(c, T).mu_k for c in gap]
    assert all(zero_temperature_excess(c) == 0 for c in gap)
    np.testing.assert_array_equal(roots[0], roots[1])
    np.testing.assert_array_equal(roots[0], roots[2])
    with pytest.raises(mm.NoFiniteChemicalPotentialError) as empty:
        chemical_potentials(three(("cb", "cb", "cb"), -401.0), T)
    assert empty.value.code == "fermi_energy_unoccupied_bands"


def test_the_order_of_temperatures_does_not_change_the_root():
    composition = three(("vb", "cb", "vb"), 900.0)
    t = np.array([800.0, 100.0, 300.0, 100.0])
    np.testing.assert_array_equal(
        chemical_potentials(composition, t).mu_k,
        chemical_potentials(composition, T).mu_k[[2, 0, 1, 0]],
    )


# ---- Reductions: three bands -> the explicit two-band core -> SPB -----------------------------


def _explicit_parameters(scattering: str, ef_k: float, weight: float) -> dict[str, float]:
    return dict(
        fermi_energy=ef_k,
        m1=1.7,
        mass_ratio=0.8 / 1.7,
        band_offset_k=650.0,
        A=1e5,
        B=weight,
        F=2e4,
        G=weight,
        C=0.5,
        D=2.0,
    )


@pytest.mark.parametrize(
    "configuration, ef_k",
    [("vb_cb", 120.0), ("vb_cb", 900.0), ("vb_cb", -300.0), ("vb_vb", -300.0), ("cb_cb", 900.0)],
)
@pytest.mark.parametrize("scattering", LAWS)
def test_two_bands_reproduce_the_explicit_core(configuration, ef_k, scattering):
    types = configuration.split("_")
    composition = BandComposition(
        bands((types[0], 2, 0.0, 1.0, 1.0, 0.5), (types[1], 6, 650.0, 0.8 / 1.7, 0.8, 2.0)),
        ef_k,
        1.7,
    )
    amplitude = 2e4 if scattering == "dis" else 1e5
    p = _explicit_parameters(scattering, ef_k, 0.8)
    old = explicit_curves(ExplicitBands(configuration), "dpb_s_rho_rh", p, T, scattering, 2, 6)
    new = composition_curves(composition, T, scattering, "s_rho_hall", amplitude)
    for name in ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
        np.testing.assert_allclose(new[name], old[name], rtol=1e-12, atol=0, err_msg=name)
    mu = explicit_curves(
        ExplicitBands(configuration), "dpb_s", p, T, scattering, 2, 6, "chemical_potential"
    )["chemical_potential_k"]
    np.testing.assert_allclose(new["chemical_potential_k"], mu, rtol=1e-13, atol=1e-12)
    lorenz = explicit_curves(
        ExplicitBands(configuration), "dpb_s_rho_rh", p, T, scattering, 2, 6, "lorenz_number"
    )
    np.testing.assert_allclose(
        new["lorenz_number_w_ohm_per_k2"], lorenz["lorenz_number_w_ohm_per_k2"], rtol=1e-12
    )
    np.testing.assert_allclose(
        new["lorenz_number_bipolar_w_ohm_per_k2"],
        lorenz["lorenz_number_bipolar_w_ohm_per_k2"],
        rtol=1e-12,
        atol=1e-30,
    )
    # S-only: the explicit core holds B = 1 for acPh, dis and acPhDis and uses B for ionized.
    weight = 0.8 if scattering == "ionized" else 1.0
    only_s = BandComposition(
        (composition.bands[0], replace(composition.bands[1], relative_weight=weight)), ef_k, 1.7
    )
    old_s = explicit_curves(
        ExplicitBands(configuration),
        "dpb_s",
        _explicit_parameters(scattering, ef_k, weight),
        T,
        scattering,
        2,
        6,
    )
    new_s = composition_curves(only_s, T, scattering, "s")
    np.testing.assert_allclose(new_s["seebeck_v_per_k"], old_s["seebeck_v_per_k"], rtol=1e-12)


@pytest.mark.parametrize("types", [("vb", "cb", "vb"), ("cb", "cb", "cb"), ("vb", "vb", "cb")])
@pytest.mark.parametrize("scattering", SINGLE_LAWS)
@pytest.mark.parametrize("fit_mode", ["s", "s_rho_hall"])
def test_removing_the_third_band_recovers_two_bands(types, scattering, fit_mode):
    """A third band far from μ carries neither charge nor current, so dropping it changes nothing.

    One band is pushed 10⁵ K away on the side where it stays empty: its population is below
    exp(−125) of the others at 800 K.
    """
    ef_k = 900.0 if types[0] == "cb" else -900.0 if types == ("vb", "vb", "cb") else 150.0
    far = 1e5 if types[2] == "cb" else -1e5
    full = three(types, ef_k, edges=(450.0, far))
    two = BandComposition(full.bands[:2], ef_k, 1.7)
    a = composition_curves(full, T, scattering, fit_mode, 1e5)
    b = composition_curves(two, T, scattering, fit_mode, 1e5)
    for name in b:
        np.testing.assert_allclose(a[name], b[name], rtol=1e-13, atol=1e-300, err_msg=name)
    weight = (
        "seebeck_weight" if (scattering, fit_mode) == ("acPhDis", "s") else "conductivity_fraction"
    )
    assert np.all(a[f"b3.{weight}"] < 1e-50)


@pytest.mark.parametrize("band_type", ["cb", "vb"])
@pytest.mark.parametrize("scattering", ("acPh", "dis", "ionized"))
def test_one_band_is_spb(band_type, scattering):
    """SPB in closed form: F_1/2(η) = (2/3)(E_F/T)^1.5, then P1–P3 of the design (§10)."""
    s = 1 if band_type == "cb" else -1
    ef_k, mass, valleys, amplitude = s * 2000.0, 0.6, 4, 3e4
    composition = BandComposition((ParabolicBand("b1", band_type, valleys),), ef_k, mass)
    curves = composition_curves(composition, T, scattering, "s_rho_hall", amplitude)
    lam = SCATTERING_LAWS[scattering].energy_lambda
    for i, t in enumerate(T):
        eta = curves["chemical_potential_k"][i] * s / t
        assert fermi_integral(0.5, eta) == pytest.approx((2 / 3) * (2000.0 / t) ** 1.5, rel=1e-12)
        f = {j: fermi_integral(j, eta) for j in (lam, lam + 1, lam + 2, 0.5, 2 * lam - 0.5)}
        x = (lam + 2) * f[lam + 1] / ((lam + 1) * f[lam])
        q = -s * mm.e
        seebeck = mm.kB / q * (x - eta)
        factor = (
            t
            if scattering == "dis"
            else (t / 300) ** SCATTERING_LAWS[scattering].conductivity_temperature_power
        )
        sigma = amplitude * factor * f[lam]
        density = curves["b1.carrier_concentration_per_m3"][i]
        r_hall = 1.5 * (2 * lam + 0.5) / (lam + 1) ** 2 * f[0.5] * f[2 * lam - 0.5] / f[lam] ** 2
        assert curves["seebeck_v_per_k"][i] == pytest.approx(seebeck, rel=1e-11)
        assert curves["resistivity_ohm_m"][i] == pytest.approx(1 / sigma, rel=1e-12)
        assert curves["hall_m3_per_c"][i] == pytest.approx(r_hall / (q * density), rel=1e-10)
    # Strongly degenerate: R_H -> 1/(qn) with n the zero-temperature density.
    cold = composition_curves(composition, [1.0], scattering, "s_rho_hall", amplitude)
    density = abs(zero_temperature_excess(composition))
    assert cold["hall_m3_per_c"][0] * (-s * mm.e) * density == pytest.approx(1.0, abs=1e-4)


# ---- Independent three-band reference --------------------------------------------------------


@pytest.fixture(scope="module")
def reference():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import verify_parabolic_mass_identifiability as module
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


@pytest.mark.parametrize("scattering, law", [("acPh", "acPh"), ("dis", "alloy/dis")])
@pytest.mark.parametrize("types", [("vb", "cb", "vb"), ("cb", "cb", "cb")])
def test_three_bands_match_the_independent_quadrature(reference, scattering, law, types):
    ef_k = 700.0 if types == ("cb", "cb", "cb") else 100.0
    composition = three(types, ef_k)
    rows = [
        reference.Band(b.sign, b.edge_offset_k, 1.7 * b.mass_ratio, b.valleys, 0)
        for b in composition.bands
    ]
    weights = tuple(b.relative_weight for b in composition.bands)
    expected = reference.curves(tuple(rows), weights, ef_k, law)
    # The reference uses A = 1e5 S/m and F = A/300 K.
    amplitude = 1e5 if scattering == "acPh" else 1e5 / 300
    actual = composition_curves(composition, T, scattering, "s_rho_hall", amplitude)
    np.testing.assert_allclose(actual["chemical_potential_k"], expected[:, 0], atol=1e-7)
    np.testing.assert_allclose(actual["resistivity_ohm_m"], expected[:, 1], rtol=1e-9)
    np.testing.assert_allclose(actual["seebeck_v_per_k"], expected[:, 2], rtol=0, atol=1e-13)
    # The reference rounds ħ to 1.054571817e-34 J·s; the core uses h/2π. R_H ∝ ħ³.
    hbar_ratio = (mm.hbar / 1.054571817e-34) ** 3
    # Hall on the scale of the summed channel terms, which stays finite through compensation.
    hall_error = abs(actual["hall_m3_per_c"] - expected[:, 3] * hbar_ratio) / expected[:, 6]
    assert np.max(hall_error) < 1e-9
    np.testing.assert_allclose(
        actual["lorenz_number_w_ohm_per_k2"] + actual["lorenz_number_bipolar_w_ohm_per_k2"],
        expected[:, 4],
        rtol=1e-9,
    )


# ---- Identities ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "types, ef_k",
    [
        (("vb", "cb", "vb"), 150.0),
        (("vb", "cb", "vb"), 900.0),
        (("cb", "cb", "cb"), 700.0),
        (("vb", "vb", "vb"), -700.0),
        (("cb", "vb", "cb"), 30.0),
    ],
)
@pytest.mark.parametrize("scattering", SINGLE_LAWS)
@pytest.mark.parametrize("scale", [0.25, 0.7, 4.0])
def test_a_common_mass_scale_changes_only_the_hall_amplitude(types, ef_k, scattering, scale):
    """Every mᵢ × c leaves μ, S and ρ unchanged and multiplies R_H by c^(−3/2) (TDD §6.1)."""
    composition = three(types, ef_k)
    scaled = replace(composition, reference_mass_me=composition.reference_mass_me * scale)
    a = composition_curves(composition, T, scattering, "s_rho_hall", 1e5)
    b = composition_curves(scaled, T, scattering, "s_rho_hall", 1e5)
    np.testing.assert_allclose(
        b["chemical_potential_k"], a["chemical_potential_k"], rtol=0, atol=1e-9
    )
    np.testing.assert_allclose(b["seebeck_v_per_k"], a["seebeck_v_per_k"], rtol=1e-11, atol=1e-17)
    np.testing.assert_allclose(b["resistivity_ohm_m"], a["resistivity_ohm_m"], rtol=1e-11)
    channel_scale = sum(abs(a[f"b{i}.weighted_hall_m3_per_c"]) for i in (1, 2, 3))
    hall_error = abs(b["hall_m3_per_c"] * scale**1.5 - a["hall_m3_per_c"]) / channel_scale
    assert np.max(hall_error) < 1e-11


def test_the_three_band_s_only_relative_weights_enter_and_acphdis_ignores_them():
    base = three(("vb", "cb", "vb"), 900.0)
    heavier = replace(base, bands=(*base.bands[:2], replace(base.bands[2], relative_weight=5.0)))
    single = [composition_curves(c, T, "acPh", "s")["seebeck_v_per_k"] for c in (base, heavier)]
    assert np.max(abs(single[0] - single[1])) > 1e-6
    mixed = [composition_curves(c, T, "acPhDis", "s")["seebeck_v_per_k"] for c in (base, heavier)]
    np.testing.assert_array_equal(mixed[0], mixed[1])
    crossover = replace(
        base, bands=(base.bands[0], replace(base.bands[1], crossover_ratio=9.0), base.bands[2])
    )
    np.testing.assert_array_equal(
        composition_curves(crossover, T, "acPhDis", "s")["seebeck_v_per_k"], mixed[0]
    )
    # acPhDis S-only is the structural sum gᵢ = (Nᵢ/N₁)F₀(ηᵢ)/Mᵢ with unit weights.
    unit = replace(base, bands=tuple(replace(b, relative_weight=1.0) for b in base.bands))
    np.testing.assert_allclose(
        composition_curves(unit, T, "acPh", "s")["seebeck_v_per_k"], mixed[0], rtol=1e-15
    )
    # The amplitude has no role in S-only.
    np.testing.assert_array_equal(
        composition_curves(base, T, "acPh", "s", 1.0)["seebeck_v_per_k"],
        composition_curves(base, T, "acPh", "s", 7e5)["seebeck_v_per_k"],
    )


@pytest.mark.parametrize("types, ef_k", [(("vb", "cb", "vb"), 900.0), (("cb", "cb", "cb"), 700.0)])
@pytest.mark.parametrize("scattering", SINGLE_LAWS)
def test_relabelling_the_reference_band_changes_nothing(types, ef_k, scattering):
    """Band 2 as the reference, with energies, masses, weights and amplitude re-expressed.

    σᵢ = a(Nᵢ/N₁)(bᵢ/Mᵢ)F_λ(ηᵢ) is a·Nᵢbᵢm₁/(N₁mᵢ)·F_λ, so with band 2 as reference
    a' = a(N₂/N₁)(b₂/M₂), bᵢ' = bᵢ/b₂, Mᵢ' = mᵢ/m₂, offsets and E_F shift by −E₂ and so does μ.
    """
    composition = three(types, ef_k)
    first, second, third = composition.bands
    edge, ratio, weight = second.edge_offset_k, second.mass_ratio, second.relative_weight

    def rebased(band: ParabolicBand) -> ParabolicBand:
        return replace(
            band,
            edge_offset_k=band.edge_offset_k - edge,
            mass_ratio=band.mass_ratio / ratio,
            relative_weight=band.relative_weight / weight,
        )

    relabelled = BandComposition(
        (
            replace(rebased(second), edge_offset_k=0.0, mass_ratio=1.0, relative_weight=1.0),
            rebased(first),
            rebased(third),
        ),
        ef_k - edge,
        composition.reference_mass_me * ratio,
    )
    amplitude = 1e5
    rebased_amplitude = amplitude * second.valleys / first.valleys * weight / ratio
    a = composition_curves(composition, T, scattering, "s_rho_hall", amplitude)
    b = composition_curves(relabelled, T, scattering, "s_rho_hall", rebased_amplitude)
    np.testing.assert_allclose(
        b["chemical_potential_k"], a["chemical_potential_k"] - edge, atol=1e-9
    )
    for name in ("seebeck_v_per_k", "resistivity_ohm_m", "lorenz_number_w_ohm_per_k2"):
        np.testing.assert_allclose(b[name], a[name], rtol=1e-11, err_msg=name)
    scale = sum(abs(a[f"b{i}.weighted_hall_m3_per_c"]) for i in (1, 2, 3))
    assert np.max(abs(b["hall_m3_per_c"] - a["hall_m3_per_c"]) / scale) < 1e-11
    # Band IDs follow the bands, not their positions.
    for band_id in ("b1", "b2", "b3"):
        np.testing.assert_allclose(
            b[f"{band_id}.conductivity_fraction"], a[f"{band_id}.conductivity_fraction"], rtol=1e-11
        )


# ---- Coincident edges: exact flat directions -------------------------------------------------


def _coincident(m2=1.4, m3=2.0, b2=1.0, b3=1.0, m1=1.0, edges=(0.0, 0.0)) -> BandComposition:
    return BandComposition(
        bands(("cb", 2), ("cb", 3, edges[0], m2, b2), ("cb", 1, edges[1], m3, b3)), 700.0, m1
    )


def test_coincident_edges_make_s_flat_in_masses_and_weights():
    """One η for every band, whatever the masses: S is the same for any M₂, M₃, b₂, b₃."""
    reference = composition_curves(_coincident(), T, "acPh", "s")["seebeck_v_per_k"]
    for m2, m3, b2, b3 in ((0.5, 3.0, 1.0, 1.0), (1.4, 2.0, 0.2, 7.0), (3.0, 0.3, 4.0, 0.1)):
        other = composition_curves(_coincident(m2, m3, b2, b3), T, "acPh", "s")["seebeck_v_per_k"]
        np.testing.assert_allclose(other, reference, rtol=1e-13, atol=0)


def test_coincident_edges_leave_an_exact_flat_direction_with_hall_and_free_m1():
    """(Mⱼ, bⱼ) → t(Mⱼ, bⱼ) keeps every wᵢ and scales R_H by one constant κ.

    m₁ × κ^(2/3) then undoes it, so with m₁ free the direction is exactly flat (TDD §6.1).
    """
    a = composition_curves(_coincident(), T, "acPh", "s_rho_hall", 1e5)
    moved = composition_curves(_coincident(m2=1.4 * 2.5, b2=2.5), T, "acPh", "s_rho_hall", 1e5)
    kappa = moved["hall_m3_per_c"] / a["hall_m3_per_c"]
    assert np.ptp(kappa) <= 1e-13 * abs(kappa).max()
    assert abs(kappa[0] - 1) > 1e-2
    restored = composition_curves(
        _coincident(m2=1.4 * 2.5, b2=2.5, m1=kappa[0] ** (2 / 3)), T, "acPh", "s_rho_hall", 1e5
    )
    for name in ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
        np.testing.assert_allclose(restored[name], a[name], rtol=1e-13, atol=0, err_msg=name)


def _jacobian_status(composition_of, values, names, fit_mode, temperatures):
    quantities = {"s": ("seebeck",), "s_rho_hall": ("seebeck", "resistivity", "hall")}[fit_mode]
    keys = {
        "seebeck": "seebeck_v_per_k",
        "resistivity": "resistivity_ohm_m",
        "hall": "hall_m3_per_c",
    }
    data_curves = composition_curves(
        composition_of(values), temperatures, "acPh", fit_mode, values.get("A", 1e5)
    )
    # Synthetic data: the model at `values` plus a small fixed perturbation, so that the noise
    # level is finite and the standard errors are assessed.
    rng = np.random.default_rng(7)
    data = {
        q: data_curves[keys[q]] * (1 + 1e-3 * rng.standard_normal(len(temperatures)))
        for q in quantities
    }

    def residuals(trial):
        curves = composition_curves(
            composition_of(trial), temperatures, "acPh", fit_mode, trial.get("A", 1e5)
        )
        return {q: curves[keys[q]] - data[q] for q in quantities}

    bounds = dict.fromkeys(names, Bounds(1e-3, 1e3)) | {"A": Bounds(1.0, 1e9)}
    return assess(residuals, values, names, bounds, data)


def test_the_jacobian_finds_the_s_only_coincident_flat_direction():
    """S does not depend on M₂, M₃, b₂, b₃ at all: every column is rounding noise.

    No direction stands out for the rank test, so each relative error is far above 100 % and
    every parameter is not determined. A control with separated edges shows the columns are
    rounding noise, not a weak dependence.
    """
    temperatures = np.linspace(100.0, 800.0, 15)
    names = ["M2", "M3", "b2", "b3"]
    values = dict(M2=1.4, M3=2.0, b2=1.0, b3=1.0)
    found = _jacobian_status(
        lambda v: _coincident(v["M2"], v["M3"], v["b2"], v["b3"]), values, names, "s", temperatures
    )
    assert set(found.not_determined) == set(names)
    control = _jacobian_status(
        lambda v: _coincident(v["M2"], v["M3"], v["b2"], v["b3"], edges=(450.0, -400.0)),
        values,
        names,
        "s",
        temperatures,
    )
    assert max(found.singular_values) < 1e-6 * max(control.singular_values)


def _relative_jacobian(composition_of, values, names, temperatures, step=1e-6):
    """Central differences of S, ρ and R_H in d(curve)/d ln(θ), each curve divided by its norm."""

    def curves(trial):
        c = composition_curves(
            composition_of(trial), temperatures, "acPh", "s_rho_hall", trial.get("A", 1e5)
        )
        return [c["seebeck_v_per_k"], c["resistivity_ohm_m"], c["hall_m3_per_c"]]

    base = curves(values)
    columns = []
    for name in names:
        plus, minus = dict(values), dict(values)
        plus[name] *= np.exp(step)
        minus[name] *= np.exp(-step)
        columns.append(
            np.concatenate(
                [
                    (p - m) / (2 * step) / np.linalg.norm(b)
                    for p, m, b in zip(curves(plus), curves(minus), base, strict=True)
                ]
            )
        )
    return np.column_stack(columns)


def test_the_jacobian_finds_the_hall_flat_direction_with_m1_free():
    """With Hall and m₁ free, (m₁, M₂, b₂) has one exact flat direction (TDD §6.1).

    The direction is known in closed form: d ln m₁/d ln t = (2/3)·κ' with κ' = d ln R_H/d ln t,
    and R_H ∝ Σᵢ wᵢ²/(Nᵢ mᵢ^1.5) with the wᵢ fixed along it. The status check needs only
    `not_determined`; the direction itself is checked against the closed form, which is robust
    where the rank ratio sits near the numerical noise floor.
    """
    temperatures = np.linspace(100.0, 800.0, 15)
    names = ["m1", "M2", "b2"]
    values = dict(m1=1.0, M2=1.4, b2=1.0)

    def composition_of(v):
        return _coincident(m2=v["M2"], b2=v["b2"], m1=v["m1"])

    found = _jacobian_status(composition_of, values, names, "s_rho_hall", temperatures)
    assert found.not_determined
    curves = composition_curves(composition_of(values), temperatures[:1], "acPh", "s_rho_hall", 1e5)
    w = np.array([curves[f"b{i}.conductivity_fraction"][0] for i in (1, 2, 3)])
    valleys, masses = np.array([2.0, 3.0, 1.0]), np.array([1.0, 1.4, 2.0])
    terms = w**2 / (valleys * masses**1.5)
    expected = np.array([(2 / 3) * -1.5 * terms[1] / terms.sum(), 1.0, 1.0])
    expected /= np.linalg.norm(expected)
    jacobian = _relative_jacobian(composition_of, values, names, temperatures)
    weakest = np.linalg.svd(jacobian)[2][-1]
    assert abs(weakest @ expected) > 0.999
    assert np.linalg.norm(jacobian @ expected) < 1e-6 * np.linalg.norm(jacobian, 2)


def test_with_m1_held_the_free_amplitude_still_leaves_a_flat_direction():
    """With m₁ held, Hall alone would separate bⱼ from Mⱼ, but S + ρ + Hall fits A too.

    (M₂, b₂, A) = (1.4, 1, 1e5) and (4.1657…, 2, 1.17829e5) give the same S, ρ and R_H, so the
    shared amplitude restores an exact flat direction even with m₁ held.
    """
    temperatures = np.linspace(100.0, 800.0, 15)
    values = dict(M2=1.4, b2=1.0, A=1e5)

    def composition_of(v):
        return _coincident(m2=v["M2"], b2=v["b2"])

    found = _jacobian_status(composition_of, values, ["M2", "b2", "A"], "s_rho_hall", temperatures)
    assert found.not_determined
    jacobian = _relative_jacobian(composition_of, values, ["M2", "b2", "A"], temperatures)
    singular = np.linalg.svd(jacobian, compute_uv=False)
    assert singular[-1] < 1e-6 * singular[0]
    # Held A: the same pair is separated.
    held = _relative_jacobian(composition_of, dict(M2=1.4, b2=1.0), ["M2", "b2"], temperatures)
    singular = np.linalg.svd(held, compute_uv=False)
    assert singular[-1] > 1e-3 * singular[0]


@pytest.mark.filterwarnings("ignore:invalid value:RuntimeWarning")
def test_extreme_temperatures_raise_instead_of_returning_nan():
    composition = BandComposition(bands(("cb",), ("vb", 1, -100.0)), 50.0, 1.0)
    with pytest.raises(mm.ChemicalPotentialError):
        composition_curves(composition, [1e-20], "acPh", "s")


def test_a_wide_intrinsic_gap_at_1_k_fails_loudly():
    """One float of μ − Eᵢ ≈ 17 400 K moves the 1 K balance by more than the 1e-12 tolerance.

    The two-band explicit solver fails the same way; neither returns an uncertified root.
    """
    composition = BandComposition(bands(("vb",), ("cb", 1, 3 * EV_K, 1.3)), 100.0, 1.0)
    with pytest.raises(mm.ChemicalPotentialError):
        chemical_potentials(composition, [1.0])


def test_near_coincident_edges_of_one_type_get_a_caution():
    near = _coincident(edges=(1.0, -1.0))
    assert near_coincident_edges(near, 800.0) == (
        ("b1", "b2", 1.0),
        ("b1", "b3", 1.0),
        ("b2", "b3", 2.0),
    )
    two = BandComposition(near.bands[:2], 700.0, 1.0)
    assert near_coincident_edges(two, 800.0) == (("b1", "b2", 1.0),)
    # The edges must all lie within the scale.
    assert near_coincident_edges(near, 2.0) == ()
    # A coincident pair next to a band at another edge, or of the other type, is not flagged.
    beside = _coincident(edges=(0.0, -400.0))
    assert near_coincident_edges(beside, 300.0) == ()
    mixed = BandComposition(bands(("vb",), ("vb", 1, 1.0), ("cb", 1, 1.0)), 0.5, 1.0)
    assert near_coincident_edges(mixed, 800.0) == ()


# ---- Reference values of the design ----------------------------------------------------------


def test_the_three_band_s_only_flat_profile_of_the_design():
    """TDD §6.2: VB/CB/VB at (0, 0.02, −0.12) eV, masses (1, 1.4, 0.8) mₑ, acPh, all N = b = 1."""

    def seebeck(ef_ev):
        composition = BandComposition(
            bands(("vb",), ("cb", 1, 0.02 * EV_K, 1.4), ("vb", 1, -0.12 * EV_K, 0.8)),
            ef_ev * EV_K,
            1.0,
        )
        return composition_curves(composition, T, "acPh", "s")["seebeck_v_per_k"]

    reference = seebeck(0.01)
    np.testing.assert_allclose(reference * 1e6, [90.00638, 73.35137, 98.67239], rtol=0, atol=5e-6)
    for ef_ev in (0.0, 0.005, 0.015, 0.02):
        np.testing.assert_array_equal(seebeck(ef_ev), reference)
    outside = [np.max(abs(seebeck(ef_ev) - reference)) * 1e6 for ef_ev in (-0.01, 0.03)]
    np.testing.assert_allclose(outside, [62.98315, 216.80619], rtol=0, atol=5e-6)


def test_relative_masses_move_mu_at_fixed_b_over_m_as_the_design_records():
    """TDD §7: CB×3, N = (2, 3, 1), edges (0, 450, −400) K, E_F = 700 K, acPh.

    m = (1, 1.4, 2) → (1, 1.68, 1.6) with b = (1, 1.2, 0.8) keeps every bᵢ/Mᵢ, yet re-solving the
    charge balance moves μ by −123.23 K at 800 K, S by −10.31 µV/K and ρ by 13.06 %.
    """

    def curves(m2, m3, b2, b3):
        composition = BandComposition(
            bands(("cb", 2), ("cb", 3, 450.0, m2, b2), ("cb", 1, -400.0, m3, b3)), 700.0, 1.0
        )
        return composition_curves(composition, T, "acPh", "s_rho_hall", 1e5)

    a, b = curves(1.4, 2.0, 1.0, 1.0), curves(1.68, 1.6, 1.2, 0.8)
    shift = b["chemical_potential_k"] - a["chemical_potential_k"]
    assert shift[-1] == pytest.approx(-123.2276, abs=1e-4)
    assert (b["seebeck_v_per_k"] - a["seebeck_v_per_k"])[-1] * 1e6 == pytest.approx(
        -10.3087, abs=1e-4
    )
    assert (b["resistivity_ohm_m"] / a["resistivity_ohm_m"])[-1] - 1 == pytest.approx(
        0.13061, abs=1e-5
    )


def test_the_bipolar_term_divides_by_the_total_conductivity():
    """L_bip = Σwᵢ(Sᵢ − S)² equals Σᵢ<ⱼ wᵢwⱼ(Sᵢ − Sⱼ)² with wᵢ = σᵢ/σ, the total σ. A sum of
    two-band terms, each divided by its own σᵢ + σⱼ, is too large for three bands."""
    bands = (
        ParabolicBand("b1", "vb", 4),
        ParabolicBand("b2", "vb", 12, -580.0, 2.7),
        ParabolicBand("b3", "cb", 4, 2000.0, 1.0),
    )
    curves = composition_curves(
        BandComposition(bands, -400.0, 0.14), np.array([300.0, 600.0, 800.0]), "acPh", "s_rho", 1e5
    )
    w = [curves[f"b{i}.conductivity_fraction"] for i in (1, 2, 3)]
    s = [curves[f"b{i}.seebeck_v_per_k"] for i in (1, 2, 3)]
    pairs = [(0, 1), (0, 2), (1, 2)]
    total = sum(w[i] * w[j] * (s[i] - s[j]) ** 2 for i, j in pairs)
    np.testing.assert_allclose(curves["lorenz_number_bipolar_w_ohm_per_k2"], total, rtol=1e-12)
    pairwise = sum(w[i] * w[j] / (w[i] + w[j]) * (s[i] - s[j]) ** 2 for i, j in pairs)
    assert np.all(pairwise > total * (1 + 1e-6))

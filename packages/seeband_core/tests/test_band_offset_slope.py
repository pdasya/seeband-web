"""The held slope of explicit DPB's band offset, Δ(T) = Δ₃₀₀ + α·(T − 300 K), and the filling by the
chemical potential at 300 K that it needs."""

import dataclasses

import numpy as np
import pytest
from seeband_core import explicit_transport as et
from seeband_core import math_module as mm
from seeband_core.band_models import DpbModel
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.doping_sweep import doping_sweep
from seeband_core.engine_search import error_model
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    BandDiagramRequest,
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.nested_band_fit import _clipped
from seeband_core.smart_start import placed_start

EV = 1 / BOLTZMANN_EV_PER_K
N1, N2 = 4.0, 12.0
GRIDS = {
    "one": np.array([500.0]),
    "two": np.array([300.0, 700.0]),
    "three_descending": np.array([800.0, 300.0, 100.0]),
    "fifteen": np.linspace(120.0, 900.0, 15),
    "repeated": np.array([400.0, 650.0, 400.0]),
}
# Configuration, n − p in m⁻³, Δ₃₀₀ in eV and α in eV/K. The edges cross inside the window in the
# second, fourth and last cases.
CASES = [
    ("vb_cb", 0.0, 0.10, -1e-4),
    ("vb_cb", -3e25, 0.05, -4e-4),
    ("vb_cb", 2e24, 0.30, 4e-4),
    ("vb_vb", -5e25, -0.10, 3e-4),
    ("cb_cb", 4e25, 0.10, -3e-4),
]


def parameters(offset_ev, **extra):
    return {
        "m1": 0.4,
        "mass_ratio": 2.0,
        "band_offset_k": offset_ev * EV,
        "A": 2e5,
        "B": 0.7,
        "F": 300.0,
        "G": 1.4,
        "C": 0.4,
        "D": 1.5,
        "gb_ratio": 0.6,
        "gb_barrier_k": 500.0,
    } | extra


def curves(bands, p, t, scattering="acPh", mode="dpb_s_rho_rh", kind="measured"):
    with et.independent_explicit_potentials():
        return et.explicit_curves(bands, mode, p, t, scattering, N1, N2, kind)


@pytest.mark.parametrize("grid", GRIDS)
@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("scattering", ["acPh", "dis", "acPhDis", "ionized", "acPhGB"])
def test_each_temperature_equals_a_constant_offset_at_its_own_value(case, grid, scattering):
    configuration, density, offset, slope = case
    t = GRIDS[grid]
    sloped = ExplicitBands(configuration, density, band_offset_slope_ev_per_k=slope)
    p = parameters(offset)
    for kind in ("measured", "chemical_potential", "lorenz_number"):
        actual = curves(sloped, p, t, scattering, kind=kind)
        for i, temperature in enumerate(t):
            here = p | {"band_offset_k": p["band_offset_k"] + slope * EV * (temperature - 300.0)}
            alone = curves(
                ExplicitBands(configuration, density),
                here,
                np.array([temperature]),
                scattering,
                kind=kind,
            )
            for name, value in alone.items():
                # The offset here and in the core may differ by one rounding.
                assert actual[name][i] == pytest.approx(value[0], rel=1e-10, abs=1e-18), name


@pytest.mark.parametrize("case", CASES)
def test_the_lanes_equal_one_temperature_at_a_time_to_the_bit(case):
    configuration, density, offset, slope = case
    settings = ExplicitBands(configuration, density, band_offset_slope_ev_per_k=slope)
    _, masses, valleys, edges = et._bands(configuration, parameters(offset), N1, N2)
    t = GRIDS["fifteen"]
    rows = et._edges_at(settings, edges, t)
    lanes = et._solve_potentials(settings, masses, valleys, rows, t)
    alone = et._solve_potentials_one(settings, masses, valleys, rows, t)
    for a, b in zip(lanes, alone, strict=True):
        assert np.array_equal(a, b)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("scattering", ["acPh", "acPhDis", "ionized"])
def test_the_fast_model_agrees_with_the_exact_one(case, scattering):
    configuration, density, offset, slope = case
    settings = ExplicitBands(configuration, density, band_offset_slope_ev_per_k=slope)
    t, p = GRIDS["fifteen"], parameters(offset)
    exact = curves(settings, p, t, scattering)
    mu = curves(settings, p, t, scattering, kind="chemical_potential")["chemical_potential_k"]
    fast, fast_mu = et.fast_explicit_curves(
        settings, "dpb_s_rho_rh", p, t, scattering, N1, N2, kind="measured"
    )
    np.testing.assert_allclose(fast_mu, mu, atol=1e-6, rtol=0)
    np.testing.assert_allclose(fast["seebeck_v_per_k"], exact["seebeck_v_per_k"], atol=1e-12)
    np.testing.assert_allclose(fast["resistivity_ohm_m"], exact["resistivity_ohm_m"], rtol=1e-9)
    np.testing.assert_allclose(
        fast["hall_m3_per_c"], exact["hall_m3_per_c"], atol=1e-9 * abs(exact["hall_m3_per_c"]).max()
    )


def test_a_mirrored_neutral_pair_has_its_potential_at_half_the_gap():
    # Same masses and valleys: μ(T) = Δ(T)/2 exactly, through zero gap into overlap.
    t = np.linspace(100.0, 900.0, 9)
    slope = -4e-4
    p = parameters(0.08) | {"mass_ratio": 1.0}
    bands = ExplicitBands("vb_cb", 0.0, band_offset_slope_ev_per_k=slope)
    got = et.explicit_curves(bands, "dpb_s", p, t, None, 4.0, 4.0, "chemical_potential")
    gap = 0.08 * EV + slope * EV * (t - 300.0)
    assert gap.min() < 0 < gap.max()
    np.testing.assert_allclose(got["chemical_potential_k"], gap / 2, rtol=1e-12, atol=1e-9)
    np.testing.assert_allclose(got["band_2_edge_k"], gap, rtol=1e-12, atol=1e-9)


def test_a_constant_offset_adds_no_edge_curve():
    got = curves(
        ExplicitBands("vb_cb", 0.0), parameters(0.1), GRIDS["fifteen"], kind="chemical_potential"
    )
    assert set(got) == {"chemical_potential_k"}


def test_every_slope_gives_the_same_curves_at_300_k():
    p = parameters(0.1, mu_300_k=-200.0)
    t = np.array([300.0])
    expected = curves(ExplicitBands("vb_cb", uses_chemical_potential=True), p, t)
    for slope in (-6e-4, 2e-4, 2e-3):
        bands = ExplicitBands(
            "vb_cb", uses_chemical_potential=True, band_offset_slope_ev_per_k=slope
        )
        for name, values in curves(bands, p, t).items():
            assert np.array_equal(values, expected[name])


@pytest.mark.parametrize("fast", [False, True])
def test_reused_potentials_never_mix_slopes(fast):
    p, t = parameters(-0.1), GRIDS["fifteen"]
    cache = {}

    def solve(slope, reuse):
        bands = ExplicitBands("vb_vb", -5e25, band_offset_slope_ev_per_k=slope)
        if fast:
            shared = cache if reuse else {}
            return et.fast_explicit_curves(bands, "dpb_s", p, t, "acPh", N1, N2, cache=shared)[1]
        return et.explicit_curves(bands, "dpb_s", p, t, "acPh", N1, N2, "chemical_potential")[
            "chemical_potential_k"
        ]

    fresh = {slope: solve(slope, False) for slope in (0.0, 2e-4, 3e-4)}
    assert not np.array_equal(fresh[2e-4], fresh[3e-4])
    with et.reuse_explicit_potentials():
        for slope in (2e-4, 3e-4, 0.0, 2e-4):
            assert np.array_equal(solve(slope, True), fresh[slope])


def test_shared_potentials_keep_every_filling_slope_and_kind_apart():
    # 10⁸ m⁻³ and none have the same μ(300 K) to a rounding, and S of the other sign at 30 K.
    t = np.array([30.0, 300.0])
    p = parameters(0.19, m1=1.0, mass_ratio=1.1)
    level = et.potential_at_density("vb_cb", p, 0.0, 300.0, 1.0, 1.0)
    fillings = [
        ExplicitBands("vb_cb", density, band_offset_slope_ev_per_k=slope)
        for slope in (0.0, -2e-4)
        for density in (0.0, 1e8, -1e8)
    ]
    fillings.append(ExplicitBands("vb_cb", uses_chemical_potential=True))
    kinds = ("seebeck", "measured", "chemical_potential", "lorenz_number")
    cases = [(bands, kind) for bands in fillings for kind in kinds]

    def solve(bands, kind):
        filled = p | {"mu_300_k": level} if bands.uses_chemical_potential else p
        return et.explicit_curves(bands, "dpb_s_rho_rh", filled, t, "acPh", 1.0, 1.0, kind)

    fresh = []
    for bands, kind in cases:
        with et.independent_explicit_potentials():
            fresh.append(solve(bands, kind))
    with et.reuse_explicit_potentials():
        for i in [*range(len(cases)), *reversed(range(len(cases)))]:
            for name, value in solve(*cases[i]).items():
                assert np.array_equal(value, fresh[i][name]), (cases[i], name)
    seebeck = [fresh[4 * i]["seebeck_v_per_k"] for i in range(3)]
    assert seebeck[1][0] < 0 < seebeck[2][0]
    assert abs(seebeck[1][0] - seebeck[0][0]) > 1e-3
    assert seebeck[1][1] == pytest.approx(seebeck[0][1], abs=1e-12)


@pytest.mark.parametrize("configuration, sign", [("vb_vb", -1.0), ("cb_cb", 1.0)])
def test_exchanging_two_bands_of_one_type_turns_the_offset_and_the_slope(configuration, sign):
    t = GRIDS["fifteen"]
    offset, slope, density = -sign * -0.1 * EV, -sign * 3e-4, sign * 5e25
    m, b, a = 2.5, 0.7, 2e5
    p = {"m1": 0.4, "mass_ratio": m, "band_offset_k": offset, "A": a, "B": b}
    # σᵢ ∝ A·Nᵢ/N₁·Bᵢ·m₁/mᵢ.
    amplitude = a * N2 / N1 * b / m
    q = {"m1": 0.4 * m, "mass_ratio": 1 / m, "band_offset_k": -offset, "A": amplitude, "B": 1 / b}
    for kind in ("measured", "lorenz_number"):
        first = et.explicit_curves(
            ExplicitBands(configuration, density, band_offset_slope_ev_per_k=slope),
            *("dpb_s_rho_rh", p, t, "acPh", N1, N2, kind),
        )
        second = et.explicit_curves(
            ExplicitBands(configuration, density, band_offset_slope_ev_per_k=-slope),
            *("dpb_s_rho_rh", q, t, "acPh", N2, N1, kind),
        )
        for name in ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
            if name in first:
                np.testing.assert_allclose(first[name], second[name], rtol=1e-9)
        if kind == "lorenz_number":
            name = "lorenz_number_w_ohm_per_k2"
            np.testing.assert_allclose(first[name], second[name], rtol=1e-9)


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"band_offset_slope_ev_per_k": 1e-4}, "not E_F"),
        ({"band_offset_slope_ev_per_k": 0.1, "uses_chemical_potential": True}, "within"),
        ({"band_offset_slope_ev_per_k": float("nan")}, "finite"),
        ({"net_electron_density_per_m3": 1e24, "uses_chemical_potential": True}, "not both"),
        (
            {
                "uses_chemical_potential": True,
                "band_offset_slope_ev_per_k": 1e-4,
                "band_offset_slope_status": "zero",
            },
            "must be 0",
        ),
        ({"band_offset_slope_status": "from_source"}, "source"),
        ({"band_offset_slope_source": "Paper"}, "source"),
        ({"band_offset_slope_ev_per_k": "1e-4"}, "must be a number"),
        ({"band_offset_slope_ev_per_k": None}, "must be a number"),
        ({"band_offset_slope_ev_per_k": True}, "must be a number"),
        ({"band_offset_slope_ev_per_k": False}, "must be a number"),
        ({"band_offset_slope_ev_per_k": float("inf")}, "finite"),
        ({"band_offset_slope_status": "from_source", "band_offset_slope_source": 3}, "a text"),
    ],
)
def test_the_slope_and_the_filling_are_checked(fields, message):
    with pytest.raises(ValueError, match=message):
        ExplicitBands("vb_cb", **fields)


@pytest.mark.parametrize("slope", [2e-3, -2e-3, np.float64(1e-4), np.float32(1e-4), 0])
def test_numbers_within_the_limit_are_slopes(slope):
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True, band_offset_slope_ev_per_k=slope)
    assert bands.band_offset_slope_ev_per_k == slope


@pytest.mark.parametrize("configuration", ["vb_vb", "cb_cb"])
def test_compensation_needs_both_band_types(configuration):
    with pytest.raises(ValueError, match="n − p"):
        ExplicitBands(configuration, 0.0, band_offset_slope_ev_per_k=1e-4)


# --- the filling by μ at 300 K


@pytest.mark.parametrize("mu_ev", [-0.05, 0.02, 0.036, 0.06, 0.15])
def test_the_potential_gives_back_itself_and_the_curves_of_its_density(mu_ev):
    p = parameters(0.1, mu_300_k=mu_ev * EV)
    t = np.array([30.0, 100.0, 300.0, 700.0])
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    density = et.density_settings(bands, p, N1, N2)
    assert density.uses_fermi_energy is False and density.uses_chemical_potential is False
    mu = curves(bands, p, t, kind="chemical_potential")["chemical_potential_k"]
    assert mu[2] == pytest.approx(mu_ev * EV, abs=1e-8)
    # The same n − p through E_F(0).
    d = density.net_electron_density_per_m3
    fermi = p | {"fermi_energy": et.fermi_energy_at_density("vb_cb", p, d, N1, N2)}
    by_fermi = curves(ExplicitBands("vb_cb"), fermi, t)
    for name, values in curves(bands, p, t).items():
        np.testing.assert_allclose(values, by_fermi[name], rtol=1e-7)


def test_the_intrinsic_potential_is_exact_compensation_at_low_temperature():
    p = parameters(0.1) | {"mass_ratio": 3.0}
    intrinsic = et.potential_at_density("vb_cb", p, 0.0, 300.0, N1, N2)
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    resolved = et.density_settings(bands, p | {"mu_300_k": intrinsic}, N1, N2)
    assert resolved.net_electron_density_per_m3 == 0.0
    t = np.array([30.0])
    exact = curves(ExplicitBands("vb_cb", 0.0), p, t)["seebeck_v_per_k"][0]
    kept = curves(bands, p | {"mu_300_k": intrinsic}, t)["seebeck_v_per_k"][0]
    assert kept == exact
    # A μ rounded to 0.1 meV stands for a small doping, which rules S at 30 K.
    rounded = round(intrinsic / EV, 4) * EV
    moved = curves(bands, p | {"mu_300_k": rounded}, t)["seebeck_v_per_k"][0]
    assert abs(moved - exact) > 1e-4


def test_a_potential_against_the_carrier_type_is_refused():
    bands = ExplicitBands("vb_cb", carrier_type="p", uses_chemical_potential=True)
    with pytest.raises(mm.NoFiniteChemicalPotentialError, match="opposite to carrier_type"):
        curves(bands, parameters(0.1, mu_300_k=0.09 * EV), np.array([300.0]))


@pytest.mark.parametrize("mu_ev", [0.02, 0.12])
def test_the_diagram_shows_the_edges_and_the_potential_at_300_k(mu_ev):
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True, band_offset_slope_ev_per_k=-3e-4)
    p = parameters(0.1, mu_300_k=mu_ev * EV)
    drawn = DpbModel().band_diagram(BandDiagramRequest("dpb_s", p, N1, N2, bands))
    assert set(drawn.curves) == {"band_1_energy_k", "band_2_energy_k", "mu_300_k"}
    assert np.all(drawn.curves["mu_300_k"] == mu_ev * EV)
    assert np.min(drawn.curves["band_2_energy_k"]) == pytest.approx(0.1 * EV)


@pytest.mark.parametrize("density", [0.0, -1e25])
def test_the_diagram_of_a_sloped_density_is_at_300_k(density):
    p = parameters(0.1)
    bands = ExplicitBands("vb_cb", density, band_offset_slope_ev_per_k=4e-4)
    drawn = DpbModel().band_diagram(BandDiagramRequest("dpb_s", p, N1, N2, bands))
    mu = et.potential_at_density("vb_cb", p, density, 300.0, N1, N2)
    assert np.all(drawn.curves["mu_300_k"] == mu)


# --- the doping sweep


@pytest.mark.parametrize("temperature", [100.0, 300.0, 700.0])
@pytest.mark.parametrize("offset_ev, slope", [(0.10, 4e-4), (0.10, -4e-4), (0.05, 0.0)])
def test_a_sweep_covers_both_carrier_types_with_no_false_plateau(temperature, offset_ev, slope):
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True, band_offset_slope_ev_per_k=slope)
    p = parameters(offset_ev, mu_300_k=-0.02 * EV)
    request = CurveRequest(
        *("dpb_s_rho_rh", p, 300.0, 300.0, 1, "acPh"),
        band_1_degeneracy=N1,
        band_2_degeneracy=N2,
        explicit_bands=bands,
    )
    swept = doping_sweep(DpbModel(), request, temperature)
    density = swept["net_electron_density_per_m3"]
    seebeck = swept["seebeck_v_per_k"]
    assert np.all(np.diff(density) > 0)
    assert density[0] < -1e25 and density[-1] > 1e25 and 0.0 in density
    assert seebeck.max() > 5e-5 and seebeck.min() < -5e-5
    # Deep in both bands and across the gap neighbouring points are different states.
    assert len(density) > 100
    assert np.count_nonzero(np.isclose(np.diff(seebeck), 0, atol=1e-12)) < 5


@pytest.mark.parametrize("configuration, sign", [("vb_vb", -1), ("cb_cb", 1)])
def test_a_sweep_of_one_band_type_keeps_its_sign(configuration, sign):
    bands = ExplicitBands(
        configuration, uses_chemical_potential=True, band_offset_slope_ev_per_k=-sign * 3e-4
    )
    p = parameters(sign * 0.1, mu_300_k=sign * 0.02 * EV)
    request = CurveRequest(
        *("dpb_s_rho", p, 300.0, 300.0, 1, "acPh"),
        band_1_degeneracy=N1,
        band_2_degeneracy=N2,
        explicit_bands=bands,
    )
    swept = doping_sweep(DpbModel(), request, 600.0)
    assert np.all(swept["net_electron_density_per_m3"] * sign > 0)
    assert np.all(swept["seebeck_v_per_k"] * sign < 0)


# --- fits


def fit_request(bands, truth, start, t, mode="dpb_s", held=(), bounds=None, **options):
    data_bands = dataclasses.replace(bands, carrier_type=None)
    made = et.explicit_curves(data_bands, mode, truth, t, "acPh", N1, N2)
    names = {
        "seebeck": "seebeck_v_per_k",
        "resistivity": "resistivity_ohm_m",
        "hall": "hall_m3_per_c",
    }
    fit_mode = explicit_dpb_description(False, True).fit_mode(mode)
    specs = fit_mode.parameters_for("acPh")
    limits = {s.name: s.fit_bounds for s in specs if s.fit_bounds is not None}
    limits |= bounds or {}
    return FitRequest(
        mode,
        {q: Measurement(t, made[c]) for q, c in names.items() if c in made},
        start,
        {n: b for n, b in limits.items() if n not in held},
        scattering="acPh",
        band_1_degeneracy=N1,
        band_2_degeneracy=N2,
        held=frozenset(held),
        algorithm="fit-engine-v1",
        explicit_bands=bands,
        starts=options.pop("starts", 4),
        seed=1,
        wall_clock_limits=False,
        **options,
    )


def forward(result, bands, t, mode="dpb_s"):
    """The curves of a published result, with no fold and no carrier type."""
    bare = dataclasses.replace(bands, carrier_type=None)
    return et.explicit_curves(bare, mode, result.parameters, t, "acPh", N1, N2)


T_FIT = np.linspace(100.0, 700.0, 13)


@pytest.mark.parametrize("carrier, mu_ev", [("p", 0.0213), ("n", 0.05), (None, 0.0213)])
def test_a_fit_publishes_the_physical_potential(carrier, mu_ev):
    # Starts on the other side of the intrinsic level, where the search folds.
    bands = ExplicitBands("vb_cb", carrier_type=carrier, uses_chemical_potential=True)
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": mu_ev * EV}
    truth |= {"B": 1.0}
    start = truth | {"mu_300_k": (0.06 if mu_ev < 0.04 else 0.01) * EV, "mass_ratio": 1.2}
    seen = []
    request = fit_request(bands, truth, start, T_FIT)
    result = DpbModel().fit(request, seen.append)
    assert result.status == "converged"
    assert result.parameters["mu_300_k"] == pytest.approx(truth["mu_300_k"], abs=0.5)
    settings = et.density_settings(
        dataclasses.replace(bands, carrier_type=None), result.parameters, N1, N2
    )
    assert result.net_electron_density_per_m3 == settings.net_electron_density_per_m3
    made = request.measurements["seebeck"].values
    np.testing.assert_allclose(
        forward(result, bands, T_FIT)["seebeck_v_per_k"], made, rtol=1e-4, atol=1e-8
    )
    if carrier is not None:
        sign = 1 if carrier == "n" else -1
        for update in seen:
            density = et.density_settings(
                dataclasses.replace(bands, carrier_type=None), update.parameters, N1, N2
            )
            assert density.net_electron_density_per_m3 * sign >= 0


@pytest.mark.parametrize("carrier", ["p", None])
def test_the_bounds_of_the_potential_hold_for_the_published_value(carrier):
    # p-type truth at 0.0213 eV and intrinsic at 0.0279 eV; the bounds let 0.0235 to 0.06 eV.
    bands = ExplicitBands("vb_cb", carrier_type=carrier, uses_chemical_potential=True)
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": 0.0213 * EV}
    truth |= {"B": 1.0}
    start = truth | {"mu_300_k": 0.055 * EV}
    held = ("mass_ratio", "band_offset_k")
    limits = {"mu_300_k": Bounds(0.0235 * EV, 0.06 * EV)}
    request = fit_request(bands, truth, start, T_FIT, held=held, bounds=limits)
    result = DpbModel().fit(request)
    assert result.parameters["mu_300_k"] == pytest.approx(0.0235 * EV, rel=1e-5)
    assert result.at_bounds == ("mu_300_k",)


@pytest.mark.parametrize("starts", [0, 4])
@pytest.mark.parametrize(
    "mu_ev, limits_ev",
    [
        # The folded start stands for an excess past the lower bound: every curve is that bound's.
        (0.0255, (0.0235, 0.06)),
        # From the folded start the search would run against the upper bound.
        (-0.03, (-0.5, 0.06)),
    ],
)
def test_a_start_on_the_folded_side_ends_at_the_minimum_inside(mu_ev, limits_ev, starts):
    bands = ExplicitBands("vb_cb", carrier_type="p", uses_chemical_potential=True)
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": mu_ev * EV}
    truth |= {"B": 1.0}
    start = truth | {"mu_300_k": 0.055 * EV}
    held = ("mass_ratio", "band_offset_k")
    limits = {"mu_300_k": Bounds(*(v * EV for v in limits_ev))}
    request = fit_request(bands, truth, start, T_FIT, held=held, bounds=limits, starts=starts)
    result = DpbModel().fit(request)
    assert result.status == "converged" and result.at_bounds == ()
    assert result.parameters["mu_300_k"] == pytest.approx(truth["mu_300_k"], abs=1e-3)
    assert result.diagnostics.engine.alternatives == ()

    def seebeck(mu):
        moved = dataclasses.replace(result, parameters=result.parameters | {"mu_300_k": mu})
        return forward(moved, bands, T_FIT)["seebeck_v_per_k"]

    # The standard error of one free parameter, from the exact model at the published value.
    measured = request.measurements["seebeck"].values
    sigma = error_model(("seebeck",)).sigma("seebeck", measured)
    mu = result.parameters["mu_300_k"]
    slope = (seebeck(mu + 0.1) - seebeck(mu - 0.1)) / 0.2 / sigma
    expected = 1 / np.sqrt(slope @ slope)
    assert result.parameter_errors["mu_300_k"] == pytest.approx(expected, rel=0.01)


def test_bounds_with_only_the_other_carrier_type():
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": 0.0213 * EV}
    truth |= {"B": 1.0}
    start = truth | {"mu_300_k": 0.055 * EV}
    held = ("mass_ratio", "band_offset_k")
    limits = {"mu_300_k": Bounds(0.03 * EV, 0.06 * EV)}

    def fit(carrier):
        bands = ExplicitBands("vb_cb", carrier_type=carrier, uses_chemical_potential=True)
        return DpbModel().fit(fit_request(bands, truth, start, T_FIT, held=held, bounds=limits))

    # The chosen type stands; the one S suggests gives way to the bounds.
    chosen = fit("p")
    assert chosen.status == "failed" and chosen.parameters["mu_300_k"] == start["mu_300_k"]
    assert chosen.message.startswith("No chemical potential at 300 K within its bounds")
    suggested = fit(None)
    assert suggested.parameters["mu_300_k"] == pytest.approx(0.03 * EV, rel=1e-5)
    assert "within its bounds gives it" in suggested.diagnostics.termination


def test_bounds_are_blamed_only_where_no_bands_in_the_box_have_the_type():
    # At the start's offset μ ≥ 0.055 eV makes n-type, but a free offset can make it p-type.
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.3 * EV, "mu_300_k": 0.08 * EV}
    truth |= {"B": 1.0}
    start = truth | {"band_offset_k": 0.1 * EV}
    bands = ExplicitBands("vb_cb", carrier_type="p", uses_chemical_potential=True)
    limits = {"mu_300_k": Bounds(0.055 * EV, 0.1 * EV)}
    free = fit_request(bands, truth, start, T_FIT, held=("mass_ratio",), bounds=limits)
    result = DpbModel().fit(free)
    assert result.status != "failed"
    assert result.parameters["band_offset_k"] == pytest.approx(0.3 * EV, rel=0.02)
    held = fit_request(
        bands, truth, start, T_FIT, held=("mass_ratio", "band_offset_k"), bounds=limits
    )
    refused = DpbModel().fit(held)
    assert refused.message.startswith("No chemical potential at 300 K within its bounds")


@pytest.mark.parametrize(
    "limits_ev, start_ev, carrier, expected_ev",
    [
        ((0.04, 0.06), 0.05, "n", 0.05),  # the CB edge is out of reach: the start stays
        ((0.04, 0.2), 0.05, "n", 0.2),  # the bound itself is n-type at this offset
        ((0.005, 0.06), 0.03, "p", 0.005),
        ((-0.5, 0.5), 0.05, "p", -100 / EV),
    ],
)
def test_a_placed_potential_stays_in_its_bounds(limits_ev, start_ev, carrier, expected_ev):
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.3 * EV, "mu_300_k": start_ev * EV}
    truth |= {"B": 1.0}
    limits = {"mu_300_k": Bounds(*(v * EV for v in limits_ev))}
    request = fit_request(bands, truth, truth, T_FIT, bounds=limits)
    placed = placed_start(request, carrier)
    assert placed["mu_300_k"] == pytest.approx(expected_ev * EV, rel=1e-12)


@pytest.mark.parametrize(
    "configuration, density", [("vb_cb", 0.0), ("vb_cb", 3e21), ("vb_vb", -2e25)]
)
def test_a_fit_at_a_fixed_density_returns_it_and_its_potential(configuration, density):
    offset = 0.1 if configuration == "vb_cb" else -0.1
    bands = ExplicitBands(configuration, density, band_offset_slope_ev_per_k=-2e-4)
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": offset * EV, "B": 1.0}
    request = fit_request(bands, truth, truth, T_FIT, held=("mass_ratio",))
    bounds = {name: b for name, b in request.bounds.items() if name != "mu_300_k"}
    result = DpbModel().fit(dataclasses.replace(request, bounds=bounds))
    assert result.net_electron_density_per_m3 == density
    mu = et.potential_at_density(configuration, result.parameters, density, 300.0, N1, N2)
    assert result.derived_mu_300_k == mu
    assert "mu_300_k" not in {*result.parameters, *result.held, *result.parameter_status}


@pytest.mark.parametrize("width", [0.5, 1.0, 2.0, 3.0])
@pytest.mark.parametrize("value", [-1e4, 1e4])
def test_a_nested_start_stays_inside_narrow_bounds(width, value):
    clipped = _clipped(value, 100.0 + 1.0, 100.0 + width - 1.0)
    assert 100.0 < clipped < 100.0 + width
    if width >= 2:
        assert clipped == (101.0 if value < 0 else 100.0 + width - 1.0)


@pytest.mark.parametrize("width", [0.5, 1.0])
def test_a_nested_fit_keeps_narrow_bounds_of_the_potential(width):
    truth = {"m1": 0.5, "mass_ratio": 1.5, "band_offset_k": 0.3 * EV, "mu_300_k": -0.02 * EV}
    truth |= {"A": 2e5, "B": 1.0, "F": 1.0, "G": 1.0}
    limits = Bounds(truth["mu_300_k"] - width / 2, truth["mu_300_k"] + width / 2)
    request = fit_request(
        *(ExplicitBands("vb_cb", uses_chemical_potential=True), truth, truth, T_FIT, "dpb_s_rho"),
        held=("mass_ratio",),
        bounds={"mu_300_k": limits},
        band_parameters_from="nested",
    )
    updates = []
    result = DpbModel().fit(request, updates.append)
    assert result.status != "failed"
    assert all(limits.lower <= r.parameters["mu_300_k"] <= limits.upper for r in (result, *updates))


def test_a_held_potential_is_kept_or_refused_but_never_moved():
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": 0.0213 * EV}
    truth |= {"B": 1.0}
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    wrong_side = truth | {"mu_300_k": 0.05 * EV}
    request = fit_request(bands, truth, wrong_side, T_FIT, held=("mu_300_k",))
    # The sign of S says p, but the value is the user's.
    assert DpbModel().fit(request).parameters["mu_300_k"] == 0.05 * EV
    chosen = dataclasses.replace(bands, carrier_type="p")
    held = ("mu_300_k", "band_offset_k")
    refused = DpbModel().fit(fit_request(chosen, truth, wrong_side, T_FIT, held=held))
    assert refused.status == "failed" and refused.parameters["mu_300_k"] == 0.05 * EV
    assert refused.message.startswith("The chemical potential at 300 K gives carriers of the other")


@pytest.mark.parametrize("ratio", [0.5, 2.4])
def test_the_true_slope_returns_the_offset_and_the_ratio(ratio):
    t = np.linspace(300.0, 800.0, 21)
    bands = ExplicitBands(
        "vb_vb",
        uses_chemical_potential=True,
        band_offset_slope_ev_per_k=2.9e-4,
        band_offset_slope_status="from_source",
        band_offset_slope_source="A calculation",
    )
    truth = {"m1": 0.3, "mass_ratio": ratio, "band_offset_k": -0.12 * EV, "mu_300_k": -0.03 * EV}
    truth |= {"B": 1.0}
    start = truth | {"mass_ratio": 1.3, "band_offset_k": -0.2 * EV, "mu_300_k": -0.01 * EV}
    result = DpbModel().fit(fit_request(bands, truth, start, t))
    assert result.status == "converged"
    assert result.parameters["band_offset_k"] == pytest.approx(truth["band_offset_k"], rel=1e-3)
    assert result.parameters["mass_ratio"] == pytest.approx(ratio, rel=1e-3)
    found = result.band_offset_slope
    assert (found.slope_ev_per_k, found.reference_temperature_k) == (2.9e-4, 300.0)
    assert (found.status, found.source) == ("from_source", "A calculation")
    # With the slope left out, the offset takes up what the slope would have done.
    plain = ExplicitBands("vb_vb", uses_chemical_potential=True)
    request = dataclasses.replace(fit_request(bands, truth, start, t), explicit_bands=plain)
    constant = DpbModel().fit(request)
    chi2 = constant.diagnostics.engine.chi2
    assert chi2 > 100 * result.diagnostics.engine.chi2


def test_equal_valleys_keep_the_users_labels_with_a_slope():
    from seeband_core.spb_dpb_engine import _BandEngineFit

    def labels(slope):
        bands = ExplicitBands(
            "vb_vb", uses_chemical_potential=True, band_offset_slope_ev_per_k=slope
        )
        truth = parameters(0.05, mu_300_k=-0.02 * EV, B=1.0)
        truth = {n: truth[n] for n in ("m1", "mass_ratio", "band_offset_k", "mu_300_k", "B")}
        request = fit_request(bands, truth, truth, T_FIT)
        request = dataclasses.replace(request, band_2_degeneracy=N1)
        mode = explicit_dpb_description(False, True).fit_mode("dpb_s")
        seebeck = request.measurements["seebeck"]
        data = {"seebeck": (seebeck.temperature_k, seebeck.values)}
        free = ["mu_300_k", "mass_ratio", "band_offset_k"]
        fit = _BandEngineFit(
            *(request, mode, "acPh", dict(truth), free),
            *({n: request.bounds[n] for n in free}, data),
        )
        return fit.canonical_labelling(), fit.canonical(truth)["band_offset_k"]

    assert labels(0.0) == (True, pytest.approx(-0.05 * EV))
    assert labels(2e-4) == (False, 0.05 * EV)


@pytest.mark.parametrize("how", ["seebeck", "nested"])
def test_the_two_step_and_nested_fits_take_the_slope(how):
    t = np.linspace(300.0, 700.0, 9)
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True, band_offset_slope_ev_per_k=-3e-4)
    truth = {"m1": 0.5, "mass_ratio": 1.0, "band_offset_k": 0.3 * EV, "mu_300_k": -0.02 * EV}
    truth |= {"A": 2e5, "B": 1.0, "F": 1.0, "G": 1.0}
    start = truth | {"band_offset_k": 0.2 * EV, "mu_300_k": -0.05 * EV, "m1": 1.0}
    request = fit_request(
        bands, truth, start, t, "dpb_s_rho_rh", band_parameters_from=how, starts=2
    )
    result = DpbModel().fit(request)
    assert result.status in ("converged", "not_determined")
    assert result.parameters["band_offset_k"] == pytest.approx(0.3 * EV, rel=0.02)
    assert result.parameters["mu_300_k"] == pytest.approx(-0.02 * EV, abs=5)
    assert result.net_electron_density_per_m3 < 0


def test_the_old_algorithm_refuses_the_potential():
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": 0.02 * EV}
    request = fit_request(ExplicitBands("vb_cb", uses_chemical_potential=True), truth, truth, T_FIT)
    with pytest.raises(ValueError, match="fit-engine-v1 only"):
        DpbModel().fit(dataclasses.replace(request, algorithm="verified-sequential-v2"))


@pytest.mark.parametrize("limits_ev, searched", [((-3.0, 3.0), True), ((-0.5, 0.6), False)])
def test_a_grid_needs_the_one_band_fit_within_the_bounds(limits_ev, searched):
    # n-type: with band 2 at 2 eV, no μ below 0.6 eV has net electrons, so there is no one-band fit
    # to say whether band 2 is needed.
    truth = {"m1": 0.5, "mass_ratio": 1.5, "band_offset_k": 0.3 * EV, "mu_300_k": 0.32 * EV}
    truth |= {"A": 2e5, "B": 1.0, "F": 1.0, "G": 1.0}
    bands = ExplicitBands("vb_cb", carrier_type="n", uses_chemical_potential=True)
    request = fit_request(
        *(bands, truth, truth, T_FIT, "dpb_s_rho"),
        held=("mass_ratio",),
        bounds={"mu_300_k": Bounds(*(v * EV for v in limits_ev))},
        band_parameters_from="nested",
    )
    result = DpbModel().fit(request)
    assert (result.diagnostics.engine.nested is not None) == searched
    assert ("leave out the fit of one band" in (result.message or "")) != searched


def test_a_nested_fit_with_impossible_bounds_says_so():
    truth = {"m1": 1.0, "mass_ratio": 1.5, "band_offset_k": 0.1 * EV, "mu_300_k": 0.05 * EV}
    truth |= {"A": 2e5, "B": 1.0, "F": 1.0, "G": 1.0}
    bands = ExplicitBands("vb_cb", carrier_type="p", uses_chemical_potential=True)
    request = fit_request(
        *(bands, truth, truth, T_FIT, "dpb_s_rho"),
        held=("mass_ratio", "band_offset_k"),
        bounds={"mu_300_k": Bounds(0.03 * EV, 0.06 * EV)},
        band_parameters_from="nested",
    )
    result = DpbModel().fit(request)
    assert result.status == "failed" and result.parameters["mu_300_k"] == truth["mu_300_k"]
    assert result.message.startswith("No chemical potential at 300 K within its bounds")


@pytest.mark.parametrize("ratio, carrier, stays", [(0.05, "n", True), (3.0, "n", False)])
def test_a_placed_potential_has_the_carriers_of_its_type_at_300_k(ratio, carrier, stays):
    # 100 K above both edges, a valence band 90 times heavier still holds more holes.
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    start = {"m1": 1.0, "mass_ratio": ratio, "band_offset_k": 0.0, "mu_300_k": -0.1 * EV, "B": 1.0}
    placed = placed_start(fit_request(bands, start, start, T_FIT), carrier)
    assert (placed["mu_300_k"] == start["mu_300_k"]) == stays

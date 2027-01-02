"""The held slope of the band offset in Kane + parabolic bands, Δ(T) = Δ₃₀₀ + α·(T − 300 K)."""

import dataclasses
from math import inf, pi

import numpy as np
import pytest
from scipy.integrate import quad
from seeband_core import band_composition as bc
from seeband_core import constants as si
from seeband_core import explicit_transport as et
from seeband_core.bounded_fit import fit_within_bounds
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.doping_sweep import doping_sweep
from seeband_core.kane_model import GAP_BELOW_BIPOLAR_LIMIT
from seeband_core.kane_parabolic_model import PARABOLIC_PARTNER, KaneParabolicModel, _EngineFit
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandStructure,
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.nested_three_band_fit import _closing

MODEL = KaneParabolicModel()
EV = 1 / BOLTZMANN_EV_PER_K
T = np.linspace(120.0, 900.0, 14)
CURVES = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
# Types, whether band 1 is the Kane band, n − p in m⁻³, Δ₃₀₀ in eV and α in eV/K. The edges cross
# inside the window in the first, third and last cases.
CASES = [
    ("vb_vb", True, -5e25, -0.10, 3e-4),
    ("vb_vb", False, -8e25, 0.12, 2e-4),
    ("vb_cb", True, 0.0, 0.10, -4e-4),
    ("vb_cb", False, -3e25, 0.30, -4e-4),
    ("vb_cb", True, 2e24, 0.30, 4e-4),
    ("cb_cb", True, 4e25, 0.10, -3e-4),
]


def structure(types="vb_vb", kane_first=True, slope=0.0, density=None, valleys=(4, 12)):
    shapes = ("kane", "parabolic") if kane_first else ("parabolic", "kane")
    return BandStructure(
        tuple(types.split("_")),
        valleys,
        shapes,
        band_offset_slope_ev_per_k=slope,
        net_electron_density_per_m3=density,
    )


def parameters(offset_ev, **extra):
    return {
        "b1.mass_me": 0.3,
        "b2.edge_offset_k": offset_ev * EV,
        "b2.mass_ratio": 2.5,
        "b2.weight": 0.7,
        "kane_gap_ev": 0.3,
        "A": 5e4,
    } | extra


def composition(case, **extra):
    types, kane_first, density, offset, slope = case
    return MODEL.composition(
        structure(types, kane_first, slope, density), parameters(offset, **extra)
    )


def _request(bands, values, kind="measured", t=(300.0, 800.0, 11), scattering="acPh"):
    return CurveRequest("kpb_s_rho_rh", values, *t, scattering, kind, band_structure=bands)


@pytest.mark.parametrize("fast", [False, True])
@pytest.mark.parametrize("scattering", ["acPh", "acPhGB"])
@pytest.mark.parametrize("case", CASES)
def test_each_temperature_equals_a_constant_offset_at_its_own_value(case, scattering, fast):
    grain = {"gb_ratio": 0.6, "gb_barrier_k": 500.0} if scattering == "acPhGB" else {}
    sloped = composition(case, **grain)

    def curves(bands, t):
        solved = bc.chemical_potentials(bands, t, fast=fast)
        return bc.composition_curves(
            bands, t, scattering, "s_rho_hall", 5e4, potentials=solved, fast=fast
        )

    actual = curves(sloped, T)
    for i, temperature in enumerate(T):
        here = case[3] + case[4] * (temperature - 300.0)
        alone = curves(composition((*case[:3], here, 0.0), **grain), np.array([temperature]))
        assert alone.keys() == actual.keys()
        for name, value in alone.items():
            assert actual[name][i] == pytest.approx(value[0], rel=1e-9, abs=1e-15), name


@pytest.mark.parametrize("case", CASES)
def test_the_carrier_excess_stays_and_both_solves_agree(case):
    bands = composition(case)
    exact = bc.chemical_potentials(bands, T)
    fast = bc.chemical_potentials(bands, T, fast=True)
    np.testing.assert_allclose(fast.mu_k, exact.mu_k, atol=1e-7, rtol=0)
    for solved in (exact, fast):
        excess = solved.populations_per_m3 @ bands.signs
        np.testing.assert_allclose(
            excess, case[2], atol=1e-11 * solved.populations_per_m3.sum(axis=1).max()
        )


@pytest.mark.parametrize("case", CASES)
def test_the_potential_at_300_k_gives_the_curves_of_its_density(case):
    by_density = composition(case)
    level = bc.chemical_potentials(by_density, [300.0]).mu_k[0]
    by_level = dataclasses.replace(by_density, excess_per_m3=None, mu_300_k=float(level))
    t = np.linspace(300.0, 900.0, 7)
    first = bc.composition_curves(by_density, t, "acPh", "s_rho_hall", 5e4)
    second = bc.composition_curves(by_level, t, "acPh", "s_rho_hall", 5e4)
    assert second["chemical_potential_k"][0] == pytest.approx(level, abs=1e-8)
    for name in CURVES.values():
        np.testing.assert_allclose(second[name], first[name], rtol=1e-8, atol=1e-15)


@pytest.mark.parametrize("case", CASES)
def test_a_wide_kane_gap_gives_parabolic_dpb_with_the_same_slope(case):
    types, _, density, offset, slope = case
    found = bc.composition_curves(composition(case, kane_gap_ev=1e9), T, "acPh", "s_rho_hall", 5e4)
    dpb = et.explicit_curves(
        ExplicitBands(types, density, band_offset_slope_ev_per_k=slope),
        "dpb_s_rho_rh",
        {"m1": 0.3, "mass_ratio": 2.5, "band_offset_k": offset * EV, "A": 5e4, "B": 0.7},
        *(T, "acPh", 4.0, 12.0, "measured"),
    )
    for name in CURVES.values():
        np.testing.assert_allclose(found[name], dpb[name], rtol=1e-6, atol=1e-12)


def _band_integrals(eta, eps):
    """V, J₀, J₁ and U of one band by adaptive quadrature; ε = 0 is a parabolic band."""

    def integral(power, z_power, q_power):
        def integrand(x):
            z, q = x * (1 + eps * x), (1 + 2 * eps * x) ** 2 + 2
            window = 0.25 / np.cosh(min(abs(x - eta), 700.0) / 2) ** 2
            return window * x**power * z**z_power * q**q_power

        points = sorted({0.0, *(max(0.0, eta + d) for d in (-20, -5, 0, 5, 20, 60))})
        pieces = zip(points, points[1:], strict=False)
        total = sum(quad(integrand, a, b, epsabs=0, epsrel=1e-11)[0] for a, b in pieces)
        return total + quad(integrand, points[-1], inf, epsabs=1e-300, epsrel=1e-9)[0]

    return integral(0, 1.5, 0), integral(0, 1, -1), integral(1, 1, -1), integral(0, 0.5, -2)


@pytest.mark.parametrize("case", CASES)
def test_the_curves_equal_a_direct_integration_of_the_bands(case):
    types, kane_first, density, offset, slope = case
    bands = composition(case)
    t = np.array([300.0, 750.0])
    found = bc.composition_curves(bands, t, "acPh", "s_rho_hall", 5e4)
    e, k = si.ELEMENTARY_CHARGE_C, si.BOLTZMANN_J_PER_K
    hbar = si.PLANCK_J_S / (2 * pi)
    signs = [1.0 if kind == "cb" else -1.0 for kind in types.split("_")]
    for i, temperature in enumerate(t):
        edges = (0.0, (offset + slope * (temperature - 300.0)) * EV)
        channels, seebecks, halls, excess, total = [], [], [], 0.0, 0.0
        for band in range(2):
            sign, valleys = signs[band], (4, 12)[band]
            mass = 0.3 * (1.0, 2.5)[band] * si.ELECTRON_MASS_KG
            eps = temperature / (0.3 * EV) if (band == 0) == kane_first else 0.0
            eta = sign * (found["chemical_potential_k"][i] - edges[band]) / temperature
            v, j0, j1, u = _band_integrals(eta, eps)
            carriers = valleys * (2 * mass * k * temperature) ** 1.5 * v / (3 * pi**2 * hbar**3)
            excess, total = excess + sign * carriers, total + carriers
            channels.append(5e4 * valleys / 4 * (1.0, 0.7)[band] / (1.0, 2.5)[band] * 3 * j0)
            seebecks.append(-sign * k / e * (j1 / j0 - eta))
            halls.append(-sign * u * v / j0**2 / (e * carriers))
        sigma = sum(channels)
        assert excess == pytest.approx(density, abs=1e-8 * total)
        parts = [c / sigma for c in channels]
        expected = {
            "seebeck_v_per_k": sum(w * s for w, s in zip(parts, seebecks, strict=True)),
            "resistivity_ohm_m": 1 / sigma,
            "hall_m3_per_c": sum(w**2 * r for w, r in zip(parts, halls, strict=True)),
        }
        size = {"hall_m3_per_c": max(w**2 * abs(r) for w, r in zip(parts, halls, strict=True))}
        for name, value in expected.items():
            limit = 1e-8 * size.get(name, 1e-4)
            assert found[name][i] == pytest.approx(value, rel=1e-8, abs=limit), name


def test_reused_potentials_never_mix_slopes_or_densities():
    values = [
        composition(("vb_vb", True, density, -0.1, slope))
        for slope in (0.0, 2e-4, 3e-4)
        for density in (-5e25, -6e25)
    ]
    fresh = [bc.composition_curves(c, T, "acPh", "s")["seebeck_v_per_k"] for c in values]
    assert len({curve.tobytes() for curve in fresh}) == len(values)
    assert len({bc.potential_key(c) for c in values}) == len(values)
    with bc.reuse_composition_potentials():
        for i in [*range(6), *reversed(range(6))]:
            again = bc.composition_curves(values[i], T, "acPh", "s")["seebeck_v_per_k"]
            assert np.array_equal(again, fresh[i])


@pytest.mark.parametrize("status, source", [("unknown", None), ("zero", None)])
def test_a_slope_of_0_gives_the_same_bits_as_none(status, source):
    values = parameters(-0.1, mu_300_k=-0.05 * EV)
    plain = MODEL.calculate(_request(structure(), values)).curves
    given = dataclasses.replace(
        structure(slope=0.0), band_offset_slope_status=status, band_offset_slope_source=source
    )
    for name, curve in MODEL.calculate(_request(given, values)).curves.items():
        assert np.array_equal(curve, plain[name])


@pytest.mark.parametrize(
    "shapes, fields, message",
    [
        (("kane", "parabolic"), {"band_offset_slope_ev_per_k": 0.1}, "within"),
        (("kane", "parabolic"), {"band_offset_slope_ev_per_k": float("nan")}, "finite"),
        (("kane", "parabolic"), {"band_offset_slope_ev_per_k": True}, "must be a number"),
        (("kane", "parabolic"), {"band_offset_slope_status": "from_source"}, "source"),
        ((), {"band_offset_slope_ev_per_k": 1e-4}, "only Kane"),
        ((), {"band_offset_slope_status": "zero"}, "only Kane"),
        (("parabolic", "parabolic"), {"band_offset_slope_ev_per_k": 1e-4}, "only Kane"),
        (("kane", "parabolic"), {"net_electron_density_per_m3": float("nan")}, "finite"),
        (("kane", "parabolic"), {"net_electron_density_per_m3": True}, "must be a number"),
        ((), {"net_electron_density_per_m3": -1e25}, "only Kane"),
    ],
)
def test_the_slope_and_the_density_are_checked(shapes, fields, message):
    with pytest.raises(ValueError, match=message):
        BandStructure(("vb", "vb"), (4, 12), shapes, **fields)


def test_three_bands_take_no_slope():
    with pytest.raises(ValueError, match="only Kane"):
        BandStructure(("vb", "cb", "vb"), (4, 4, 12), band_offset_slope_ev_per_k=1e-4)


def test_a_slope_needs_a_filling_away_from_0_k():
    values = parameters(-0.1, fermi_energy=-300.0)
    with pytest.raises(ValueError, match="not E_F"):
        MODEL.calculate(_request(structure(slope=1e-4), values))
    with pytest.raises(ValueError, match="either n − p or a level"):
        MODEL.calculate(_request(structure(density=-1e25), values))
    with pytest.raises(ValueError, match="no known edges at 0 K"):
        bc.zero_kelvin_potential(composition(CASES[0]))


def test_the_edge_curve_is_given_only_with_a_slope():
    values = parameters(-0.1, mu_300_k=-0.05 * EV)
    plain = MODEL.calculate(_request(structure(), values, "chemical_potential"))
    assert set(plain.curves) == {"chemical_potential_k"}
    sloped = MODEL.calculate(_request(structure(slope=2e-4), values, "chemical_potential"))
    np.testing.assert_allclose(
        sloped.curves["band_2_edge_k"],
        (-0.1 + 2e-4 * (sloped.temperature_k - 300.0)) * EV,
        atol=1e-9,
    )


def test_the_diagram_is_at_300_k():
    values = parameters(-0.1, mu_300_k=-0.05 * EV)
    drawn = [
        MODEL.band_diagram(
            BandDiagramRequest("kpb_s", values, band_structure=structure(slope=slope))
        ).curves
        for slope in (0.0, 4e-4)
    ]
    for name, curve in drawn[0].items():
        assert np.array_equal(curve, drawn[1][name])


@pytest.mark.parametrize("types", ["vb_cb", "cb_vb"])
@pytest.mark.parametrize(
    "gap_ev, offset_ev, slope, t_min, near",
    [
        # Opens: near at 300 K, 0.6 eV off at 800 K, where 6 k_B·T is 0.41 eV.
        (0.3, 0.30, 6e-4, 300.0, False),
        # Closes: near at 800 K, but 0.32 eV off at 500 K, where 6 k_B·T is 0.26 eV.
        (0.2, 0.36, -2e-4, 500.0, False),
        # The same bands from 700 K on: 0.28 eV off, where 6 k_B·T is 0.36 eV.
        (0.2, 0.36, -2e-4, 700.0, True),
        # Closes from 0.36 eV at 300 K, where E_K = 0.35 eV is not yet small, to 0.21 eV.
        (0.35, 0.36, -3e-4, 300.0, True),
        # Fixed edges: 0.36 eV is near at 800 K, but far at 500 K, as with any small slope.
        (0.2, 0.36, 0.0, 500.0, False),
        (0.2, 0.36, -1e-9, 500.0, False),
        (0.2, 0.36, 1e-9, 500.0, False),
        (0.2, 0.36, 0.0, 700.0, True),
        (0.2, 0.45, 0.0, 300.0, False),
        # A band at E_K, or a little past it, is the one across the Kane gap.
        (0.2, 0.20, 0.0, 300.0, True),
        (0.2, 0.23, 0.0, 300.0, True),
        (0.2, 0.25, 0.0, 300.0, False),
    ],
)
def test_a_partner_must_be_near_wherever_the_kane_gap_is_small(
    types, gap_ev, offset_ev, slope, t_min, near
):
    side = 1.0 if types == "vb_cb" else -1.0
    values = parameters(side * offset_ev, mu_300_k=-side * 0.02 * EV) | {"kane_gap_ev": gap_ev}
    request = _request(structure(types, slope=side * slope), values, t=(t_min, 800.0, 11))
    issues = MODEL.calculate(request).known_issues
    assert (PARABOLIC_PARTNER in issues) == near
    assert (GAP_BELOW_BIPOLAR_LIMIT in issues) != near


@pytest.mark.parametrize("types, sign", [("vb_cb", 0), ("vb_vb", -1), ("cb_cb", 1)])
@pytest.mark.parametrize("temperature", [100.0, 700.0])
def test_a_sweep_holds_the_bands_of_its_temperature(types, sign, temperature):
    offset, slope = (0.1, 3e-4) if types != "vb_vb" else (-0.1, -3e-4)
    level = 0.02 * EV if types == "cb_cb" else -0.02 * EV
    values = parameters(offset, mu_300_k=level)
    swept = doping_sweep(MODEL, _request(structure(types, slope=slope), values), temperature)
    density, seebeck = swept["net_electron_density_per_m3"], swept["seebeck_v_per_k"]
    assert len(density) > 80 and np.all(np.diff(density) > 0)
    if sign:
        assert np.all(density * sign > 0) and np.all(seebeck * sign < 0)
    else:
        assert density[0] < -1e25 and density[-1] > 1e25 and 0.0 in density
        assert seebeck.max() > 5e-5 and seebeck.min() < -5e-5
    here = offset + slope * (temperature - 300.0)
    for i in (5, len(density) // 2, -5):
        alone = composition((types, True, float(density[i]), here, 0.0))
        expected = bc.composition_curves(alone, [temperature], "acPh", "s")["seebeck_v_per_k"][0]
        assert seebeck[i] == pytest.approx(expected, rel=1e-9, abs=1e-14)


def test_a_sweep_refuses_a_fixed_density():
    bands = structure(density=-1e25)
    with pytest.raises(ValueError, match="sets n − p itself"):
        doping_sweep(MODEL, _request(bands, parameters(-0.1)), 300.0)


# --- fits

FIT_T = np.linspace(300.0, 800.0, 11)
LIMIT = Bounds(-2 * EV, 2 * EV)


def _fit_request(bands, truth, held=("kane_gap_ev",), mode="kpb_s_rho_rh", **changes):
    made = MODEL.calculate(
        CurveRequest(mode, truth, 300.0, 800.0, 11, "acPh", band_structure=bands)
    ).curves
    bounds = {
        "mu_300_k": LIMIT,
        "b2.edge_offset_k": Bounds(-3 * EV, 3 * EV),
        "b1.mass_me": Bounds(0.01, 100.0),
        "b2.mass_ratio": Bounds(0.1, 10.0),
        "b2.weight": Bounds(0.1, 10.0),
        "A": Bounds(1e3, 1e7),
    }
    if mode == "kpb_s_rho":
        del bounds["b1.mass_me"]
    request = FitRequest(
        mode,
        {q: Measurement(FIT_T, made[name]) for q, name in CURVES.items() if name in made},
        truth | {"mu_300_k": truth["mu_300_k"] * 0.8},
        {name: b for name, b in bounds.items() if name not in held},
        "acPh",
        band_structure=bands,
        algorithm="fit-engine-v1",
        held=frozenset(held),
        starts=2,
        seed=1,
        wall_clock_limits=False,
    )
    return dataclasses.replace(request, **changes)


def _true(offset_ev, mu_ev, **extra):
    return parameters(offset_ev, mu_300_k=mu_ev * EV, **{"b2.weight": 1.0} | extra)


def test_the_true_slope_returns_the_bands_and_the_result_names_it():
    bands = dataclasses.replace(
        structure(slope=3e-4),
        band_offset_slope_status="from_source",
        band_offset_slope_source="Paper",
    )
    truth = _true(-0.15, -0.03)
    result = fit_within_bounds(MODEL, _fit_request(bands, truth))
    assert result.parameters["b2.edge_offset_k"] == pytest.approx(-0.15 * EV, rel=1e-2)
    assert result.parameters["b2.mass_ratio"] == pytest.approx(2.5, rel=2e-2)
    slope = result.band_offset_slope
    assert (slope.slope_ev_per_k, slope.reference_temperature_k) == (3e-4, 300.0)
    assert (slope.status, slope.source) == ("from_source", "Paper")
    # Bands that move with a line have no known place at 0 K.
    assert result.derived_mu_0_k is None


def test_a_fit_without_a_slope_names_none():
    held = ("kane_gap_ev", "b2.mass_ratio", "b2.edge_offset_k", "b2.weight")
    result = fit_within_bounds(MODEL, _fit_request(structure(), _true(-0.15, -0.03), held))
    assert result.band_offset_slope is None and result.derived_mu_0_k is not None


def test_a_fit_takes_no_fixed_density():
    request = _fit_request(structure(), _true(-0.15, -0.03))
    with pytest.raises(ValueError, match="takes the chemical potential"):
        MODEL.fit(dataclasses.replace(request, band_structure=structure(density=-1e25)))


@pytest.mark.parametrize("kane_first", [True, False])
def test_the_nested_search_keeps_the_sign_of_the_slope_for_either_anchor(kane_first):
    # n-type, so that the conduction band anchors the search: band 1 or band 2.
    offset, slope, mu = (-0.3, 4e-4, 0.03) if kane_first else (0.3, -4e-4, 0.33)
    types = "cb_vb" if kane_first else "vb_cb"
    bands = structure(types, kane_first, slope, valleys=(4, 4))
    truth = _true(offset, mu)
    held = ("kane_gap_ev", "b2.mass_ratio") if kane_first else ("kane_gap_ev",)
    request = _fit_request(bands, truth, held, "kpb_s_rho", band_parameters_from="nested")
    result = fit_within_bounds(MODEL, request)
    grid = result.diagnostics.engine.nested
    assert grid.bands_kept == ((2,) if kane_first else (1,))
    assert result.parameters["b2.edge_offset_k"] == pytest.approx(offset * EV, rel=0.02)
    assert result.parameters["mu_300_k"] == pytest.approx(mu * EV, rel=0.02)


def test_the_slope_brings_only_the_moving_side_closer():
    request = _fit_request(structure("vb_vb", slope=2e-3), _true(-1.0, -0.03))
    # Band 2 rises by 1 eV towards band 1 over the data, and band 1 never nears band 2.
    assert _closing(request) == pytest.approx((0.0, 1.0 * EV))
    assert _closing(_fit_request(structure(), _true(-1.0, -0.03))) == ()


def test_one_band_data_need_no_band_across_a_closing_gap():
    alone = parameters(20.0) | {"b2.weight": 1.0, "b2.mass_ratio": 1.0}
    bands = structure("vb_cb", density=-1e24, valleys=(4, 4))
    curves = MODEL.calculate(_request(bands, alone, t=(300.0, 1000.0, 11))).curves
    t = np.linspace(300.0, 1000.0, 11)
    start = alone | {"b2.edge_offset_k": 1.0 * EV, "mu_300_k": 0.0}
    request = _fit_request(structure("vb_cb", slope=-1e-3, valleys=(4, 4)), start)
    request = dataclasses.replace(
        request,
        measurements={q: Measurement(t, curves[key]) for q, key in CURVES.items()},
        bounds=dict(request.bounds) | {"b2.edge_offset_k": Bounds(-3 * EV, 3 * EV)},
        band_parameters_from="nested",
    )
    result = fit_within_bounds(MODEL, request)
    assert result.diagnostics.engine.nested.bands_kept == ()
    fitted = MODEL.calculate(
        _request(request.band_structure, result.parameters, t=(300.0, 1000.0, 11))
    ).curves
    np.testing.assert_allclose(fitted["seebeck_v_per_k"], curves["seebeck_v_per_k"], atol=1e-7)


@pytest.mark.parametrize("slope", [0.0, 1e-3, -1e-3])
def test_a_band_left_out_is_out_of_reach_at_every_temperature(slope):
    request = _fit_request(structure("vb_vb", slope=slope), _true(-0.1, -0.03))
    mode, scattering = MODEL._mode("kpb_s_rho_rh", "acPh", request.start)
    data = {q: (m.temperature_k, m.values) for q, m in request.measurements.items()}
    free = list(request.bounds)
    fit = _EngineFit(request, mode, scattering, dict(request.start), free, request.bounds, data)
    subsets = fit.subsets()
    assert {s.label for s in subsets} == {"band 1 alone", "band 2 alone"}
    for subset in subsets:
        far = subset.distant(MODEL.composition(request.band_structure, subset.start))
        assert far.tolist() == ([False, True] if "1" in subset.label else [True, False])

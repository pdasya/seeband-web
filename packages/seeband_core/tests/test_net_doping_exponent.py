"""Explicit DPB with a net doping that grows on heating, n − p = D₃₀₀·(T/300 K)^γ."""

import dataclasses

import numpy as np
import pytest
from seeband_core import explicit_transport as et
from seeband_core.band_models import DpbModel
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.doping_sweep import doping_sweep
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    BandDiagramRequest,
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)

EV = 1 / BOLTZMANN_EV_PER_K
N1, N2 = 4.0, 12.0
T = np.linspace(120.0, 900.0, 15)
GAMMA = 0.8
# Configuration, n − p at 300 K in m⁻³, band offset in eV and its slope in eV/K.
CASES = [
    ("vb_cb", 0.0, 0.10, 0.0),
    ("vb_cb", -1e26, 0.80, 0.0),
    ("vb_cb", 2e24, 0.30, 4e-4),
    ("vb_vb", -5e25, -0.10, 0.0),
    ("cb_cb", 4e25, 0.10, -3e-4),
]


def parameters(offset_ev, **extra):
    return {
        "m1": 0.4,
        "mass_ratio": 2.0,
        "band_offset_k": offset_ev * EV,
        "A": 2e5,
        "B": 0.7,
        "C": 0.4,
        "D": 1.5,
    } | extra


def curves(bands, p, t=T, scattering="acPh", kind="measured", mode="dpb_s_rho_rh"):
    with et.independent_explicit_potentials():
        return et.explicit_curves(bands, mode, p, t, scattering, N1, N2, kind)


def solved(settings, p, t=T, solver=et._solve_potentials):
    _, masses, valleys, edges = et._bands(settings.band_configuration, p, N1, N2)
    return solver(settings, masses, valleys, et._edges_at(settings, edges, t), t)


@pytest.mark.parametrize("scattering", ["acPh", "acPhDis", "ionized"])
@pytest.mark.parametrize("case", CASES)
def test_each_temperature_equals_a_constant_density_of_its_own_value(case, scattering):
    configuration, density, offset, slope = case
    bands = ExplicitBands(
        configuration, density, band_offset_slope_ev_per_k=slope, net_doping_exponent=GAMMA
    )
    p = parameters(offset)
    for kind in ("measured", "chemical_potential", "carrier_concentration_by_band"):
        actual = curves(bands, p, scattering=scattering, kind=kind)
        for i, temperature in enumerate(T):
            there = ExplicitBands(
                configuration,
                density * (temperature / 300.0) ** GAMMA,
                band_offset_slope_ev_per_k=slope,
            )
            alone = curves(there, p, np.array([temperature]), scattering, kind)
            for name, value in alone.items():
                assert actual[name][i] == pytest.approx(value[0], rel=1e-9, abs=1e-17), name


@pytest.mark.parametrize("case", CASES)
def test_the_populations_carry_the_growing_density(case):
    configuration, density, offset, slope = case
    settings = ExplicitBands(
        configuration, density, band_offset_slope_ev_per_k=slope, net_doping_exponent=GAMMA
    )
    _, _, populations = solved(settings, parameters(offset))
    excess = populations @ np.array(et.BAND_SIGNS[configuration], dtype=float)
    size = populations.sum(axis=1)
    np.testing.assert_allclose(excess / size, density * (T / 300.0) ** GAMMA / size, atol=1e-11)


@pytest.mark.parametrize("case", CASES)
def test_the_lanes_equal_one_temperature_at_a_time_to_the_bit(case):
    configuration, density, offset, slope = case
    settings = ExplicitBands(
        configuration, density, band_offset_slope_ev_per_k=slope, net_doping_exponent=GAMMA
    )
    lanes = solved(settings, parameters(offset))
    alone = solved(settings, parameters(offset), solver=et._solve_potentials_one)
    for a, b in zip(lanes, alone, strict=True):
        assert np.array_equal(a, b)


@pytest.mark.parametrize("case", CASES)
def test_the_fast_model_agrees_with_the_exact_one(case):
    configuration, density, offset, slope = case
    settings = ExplicitBands(
        configuration, density, band_offset_slope_ev_per_k=slope, net_doping_exponent=GAMMA
    )
    p = parameters(offset)
    for kind in ("measured", "carrier_concentration_by_band"):
        exact = curves(settings, p, kind=kind)
        fast, _ = et.fast_explicit_curves(settings, "dpb_s_rho_rh", p, T, "acPh", N1, N2, kind=kind)
        for name, value in exact.items():
            np.testing.assert_allclose(
                fast[name], value, rtol=1e-8, atol=1e-9 * np.abs(value).max(), err_msg=name
            )


@pytest.mark.parametrize("case", CASES)
def test_an_exponent_of_zero_changes_no_bit(case):
    configuration, density, offset, slope = case
    constant = ExplicitBands(configuration, density, band_offset_slope_ev_per_k=slope)
    zero = dataclasses.replace(constant, uses_net_doping_exponent=True)
    p = parameters(offset)
    expected, actual = curves(constant, p), curves(zero, p | {"net_doping_exponent": 0.0})
    for name, value in expected.items():
        assert np.array_equal(actual[name], value), name


def test_the_curves_at_300_k_do_not_depend_on_the_exponent():
    at = np.array([300.0])
    p = parameters(0.8, mu_300_k=300.0)
    constant = curves(ExplicitBands("vb_cb", uses_chemical_potential=True), p, at)
    growing = curves(
        ExplicitBands("vb_cb", uses_chemical_potential=True, net_doping_exponent=1.7), p, at
    )
    for name, value in constant.items():
        assert np.array_equal(growing[name], value), name


def test_the_root_caches_tell_exponents_apart():
    p = parameters(0.8)
    fast_cache: dict = {}
    seen = []
    with et.reuse_explicit_potentials():
        for gamma in (0.0, 1.0, 0.0):
            bands = ExplicitBands("vb_cb", -1e26, net_doping_exponent=gamma)
            exact = et.explicit_curves(bands, "dpb_s", p, T, "acPh", N1, N2)["seebeck_v_per_k"]
            fast, _ = et.fast_explicit_curves(
                bands, "dpb_s", p, T, "acPh", N1, N2, cache=fast_cache
            )
            np.testing.assert_allclose(fast["seebeck_v_per_k"], exact, rtol=1e-8)
            seen.append(exact)
    assert np.array_equal(seen[0], seen[2])
    # More holes on heating: a lower S above 300 K, a higher one below.
    assert (seen[1][T > 301] < seen[0][T > 301]).all()
    assert (seen[1][T < 299] > seen[0][T < 299]).all()


def test_the_exponent_is_refused_with_a_0_k_fermi_energy_or_out_of_range():
    with pytest.raises(ValueError, match="not E_F"):
        ExplicitBands("vb_cb", net_doping_exponent=0.5)
    with pytest.raises(ValueError, match="not E_F"):
        ExplicitBands("vb_cb", uses_net_doping_exponent=True)
    for bad in (float("nan"), 11.0, True, "1"):
        with pytest.raises(ValueError, match="exponent"):
            ExplicitBands("vb_cb", -1e26, net_doping_exponent=bad)
    with pytest.raises(ValueError, match="not both"):
        ExplicitBands("vb_cb", -1e26, uses_net_doping_exponent=True, net_doping_exponent=0.5)


def test_only_a_mode_that_asks_for_the_exponent_has_it():
    def names(description):
        return {p.name for mode in description.fit_modes for p in mode.parameters}

    assert "net_doping_exponent" not in names(explicit_dpb_description(False, True))
    assert "net_doping_exponent" in names(explicit_dpb_description(False, True, True))
    with pytest.raises(ValueError, match="E_F"):
        explicit_dpb_description(True, False, True)


def test_the_doping_sweep_takes_the_density_at_its_own_temperature():
    # S(n) at 700 K is the same curve whatever n − p does between 300 K and 700 K.
    p = parameters(0.8, mu_300_k=300.0)
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    request = CurveRequest(
        "dpb_s_rho_rh",
        p,
        300.0,
        800.0,
        5,
        scattering="acPh",
        band_1_degeneracy=N1,
        band_2_degeneracy=N2,
        explicit_bands=bands,
    )
    grown = dataclasses.replace(
        request, explicit_bands=dataclasses.replace(bands, net_doping_exponent=1.0)
    )
    first, second = (doping_sweep(DpbModel(), r, 700.0, points=20) for r in (request, grown))
    for name, value in first.items():
        assert np.array_equal(value, second[name], equal_nan=True), name


def test_the_band_diagram_is_drawn_at_300_k():
    result = DpbModel().band_diagram(
        BandDiagramRequest(
            "dpb_s",
            parameters(0.8),
            N1,
            N2,
            explicit_bands=ExplicitBands("vb_cb", -1e26, net_doping_exponent=1.0),
        )
    )
    assert "mu_300_k" in result.curves
    assert "fermi_energy_k" not in result.curves


def growing_sample(gamma):
    """A p-type sample with a 0.8 eV gap: the bands and a fit request for S, ρ and R_H."""
    truth = parameters(0.8, mu_300_k=250.0, net_doping_exponent=gamma) | {"m1": 1.8, "B": 1.0}
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True, uses_net_doping_exponent=True)
    t = np.linspace(300.0, 800.0, 16)
    data = curves(bands, truth, t)
    mode = explicit_dpb_description(False, True, True).fit_mode("dpb_s_rho_rh")
    # C, D, F and G belong to the other scattering laws.
    unused = {"C", "D", "F", "G"}
    names = {p.name for p in mode.parameters} - unused
    start = (
        dict.fromkeys(unused, 1.0)
        | {n: truth[n] for n in names}
        | {"net_doping_exponent": 0.0, "mu_300_k": 0.0}
    )
    return truth, FitRequest(
        "dpb_s_rho_rh",
        {
            "seebeck": Measurement(t, data["seebeck_v_per_k"]),
            "resistivity": Measurement(t, data["resistivity_ohm_m"]),
            "hall": Measurement(t, data["hall_m3_per_c"]),
        },
        start | {"A": 1e5, "m1": 1.0},
        {p.name: p.fit_bounds for p in mode.parameters if p.name in names and p.fit_bounds},
        scattering="acPh",
        band_1_degeneracy=N1,
        band_2_degeneracy=N2,
        explicit_bands=bands,
        algorithm="fit-engine-v1",
        held=frozenset({"band_offset_k", "mass_ratio", "B"}),
        wall_clock_limits=False,
    )


@pytest.mark.parametrize("gamma", [0.0, 0.7])
@pytest.mark.parametrize("how", ["joint", "seebeck"])
def test_a_fit_recovers_the_exponent(gamma, how):
    truth, request = growing_sample(gamma)
    result = DpbModel().fit(dataclasses.replace(request, band_parameters_from=how))
    assert result.status != "failed", result.message
    assert result.parameters["net_doping_exponent"] == pytest.approx(gamma, abs=2e-4)
    assert result.parameters["mu_300_k"] == pytest.approx(truth["mu_300_k"], abs=0.5)
    assert result.parameters["A"] == pytest.approx(truth["A"], rel=1e-3)


def test_the_exponent_is_fitted_on_the_engine_only():
    _, request = growing_sample(0.5)
    with pytest.raises(ValueError, match="constant net doping"):
        DpbModel().fit(
            dataclasses.replace(request, band_parameters_from="nested", held=frozenset())
        )
    fixed = dataclasses.replace(
        request,
        algorithm="verified-sequential-v2",
        explicit_bands=ExplicitBands("vb_cb", -1e26, uses_net_doping_exponent=True),
        start={n: v for n, v in request.start.items() if n != "mu_300_k"},
        bounds={n: b for n, b in request.bounds.items() if n != "mu_300_k"},
    )
    with pytest.raises(ValueError, match="fit-engine-v1 only"):
        DpbModel().fit(fixed)


def test_electrons_and_holes_are_mirror_images():
    p = parameters(0.3) | {"mass_ratio": 1.0, "B": 1.0}
    with et.independent_explicit_potentials():
        holes, electrons = (
            et.explicit_curves(
                ExplicitBands("vb_cb", density, net_doping_exponent=GAMMA),
                "dpb_s_rho_rh",
                p,
                T,
                "acPh",
                N1,
                N1,
            )
            for density in (-1e25, 1e25)
        )
    for name, sign in (("seebeck_v_per_k", -1), ("hall_m3_per_c", -1), ("resistivity_ohm_m", 1)):
        np.testing.assert_allclose(electrons[name], sign * holes[name], rtol=1e-10)


def test_seebeck_alone_cannot_tell_growth_from_a_falling_mass():
    # One band: S depends on D/m^(3/2) only; R_H tells the two apart.
    p = parameters(5.0)
    growing = curves(ExplicitBands("vb_cb", -1e26, net_doping_exponent=GAMMA), p)
    for i, temperature in enumerate(T):
        lighter = p | {"m1": p["m1"] * (temperature / 300.0) ** (-GAMMA / 1.5)}
        alone = curves(ExplicitBands("vb_cb", -1e26), lighter, np.array([temperature]))
        assert alone["seebeck_v_per_k"][0] == pytest.approx(growing["seebeck_v_per_k"][i], rel=1e-9)
        ratio = growing["hall_m3_per_c"][i] / alone["hall_m3_per_c"][0]
        assert ratio == pytest.approx((temperature / 300.0) ** -GAMMA, rel=1e-9)


@pytest.mark.parametrize("gamma", [0.0, 0.7])
def test_noisy_data_determine_the_exponent_also_near_zero(gamma):
    _, request = growing_sample(gamma)
    rng = np.random.default_rng(3)
    noisy = {
        q: Measurement(m.temperature_k, m.values * np.exp(rng.normal(0, 0.01, m.values.size)))
        for q, m in request.measurements.items()
    }
    result = DpbModel().fit(dataclasses.replace(request, measurements=noisy))
    assert result.status == "converged"
    if "net_doping_exponent" in result.at_bounds:
        assert gamma == 0
        return
    error = result.parameter_errors["net_doping_exponent"]
    assert abs(result.parameters["net_doping_exponent"] - gamma) < 3 * error < 0.3
    assert result.parameter_status["net_doping_exponent"] == "estimated"


def test_a_conduction_band_out_of_sight_leaves_the_exponent_right():
    truth, request = growing_sample(0.7)
    free = dataclasses.replace(
        request,
        held=frozenset({"B"}),
        bounds=dict(request.bounds) | {"band_offset_k": Bounds(0.7 * EV, 0.9 * EV)},
    )
    result = DpbModel().fit(free)
    assert result.status != "failed"
    assert result.parameters["net_doping_exponent"] == pytest.approx(0.7, abs=0.01)


def test_the_result_says_which_exponent_it_used():
    _, request = growing_sample(0.7)
    fitted = DpbModel().fit(request)
    assert fitted.net_doping_exponent == fitted.parameters["net_doping_exponent"]
    given = dataclasses.replace(
        request,
        explicit_bands=ExplicitBands(
            "vb_cb", uses_chemical_potential=True, net_doping_exponent=0.7
        ),
        start={n: v for n, v in request.start.items() if n != "net_doping_exponent"},
        bounds={n: v for n, v in request.bounds.items() if n != "net_doping_exponent"},
    )
    assert DpbModel().fit(given).net_doping_exponent == 0.7


def test_bounds_beyond_the_allowed_exponent_are_refused():
    _, request = growing_sample(0.7)
    wide = dict(request.bounds) | {"net_doping_exponent": Bounds(0, 20)}
    with pytest.raises(ValueError, match="within ±10"):
        DpbModel().fit(dataclasses.replace(request, bounds=wide))

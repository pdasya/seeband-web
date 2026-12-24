"""Grain-boundary scattering (acPhGB, acPhDisGB): Seto's thermionic mobility added per band by
Matthiessen's rule to the acoustic one, with one G and one E_b (`grain_boundary`)."""

from dataclasses import replace

import numpy as np
import pytest
from seeband_core import grain_boundary as gb
from seeband_core.kane_parabolic_model import KaneParabolicModel
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.model_scales import default_start
from seeband_core.parameter_status import parameter_statuses
from seeband_core.three_band_model import ThreeBandModel
from seeband_core.two_step_fit import equal_weights

T_LOW, T_HIGH, POINTS = 100.0, 800.0, 15
T = np.linspace(T_LOW, T_HIGH, POINTS)


def seto_ratio(t, ratio, barrier_k):
    """μ₀/μ_GB written out: G·(300/T)·exp(E_b/T − E_b/300), from μ₀ ∝ T^(−3/2) and
    μ_GB ∝ T^(−1/2)·exp(−E_b/T)."""
    t = np.asarray(t, dtype=float)
    mu0 = (t / 300.0) ** -1.5
    mu_gb = (t / 300.0) ** -0.5 * np.exp(-barrier_k / t) / np.exp(-barrier_k / 300.0)
    return ratio * mu0 / mu_gb


def test_factor_is_matthiessen_and_stays_finite_at_low_temperature():
    t = np.array([1.0, 50.0, 300.0, 900.0])
    log_g = gb.log_factors(t, np.array([0.0, 0.4]), np.array([1.0, 2.5]), 0.3, 1500.0)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        expected = -np.log(
            1.0
            + 300.0 * np.array([0.0, 0.4])[None, :] / t[:, None]
            + seto_ratio(t, 0.3, 1500.0)[:, None] * np.array([1.0, 2.5])[None, :]
        )
    # At 1 K, exp(1500) overflows; the log-space sum does not.
    assert np.isfinite(log_g).all()
    np.testing.assert_allclose(log_g[1:], expected[1:], rtol=1e-12)
    assert log_g[0, 0] == pytest.approx(-(1500.0 - 5.0 + np.log(300.0 * 0.3)), rel=1e-12)
    # G = 0 is the bulk law to the bit.
    assert (gb.log_factors(t, np.zeros(2), np.ones(2), 0.0, 900.0) == 0.0).all()


def test_parameters_are_checked():
    with pytest.raises(ValueError, match="ratio G"):
        gb.check_parameters(-1.0, 0.0)
    with pytest.raises(ValueError, match="barrier E_b"):
        gb.check_parameters(1.0, float("nan"))


def _spb(scattering, **extra):
    model = registry.get("spb")
    mode = model.describe().fit_mode("spb_s_rho")
    p = default_start(mode) | {"band_mass": 1.3, "fermi_energy": 150.0, "A": 6e4, "C": 0.5}
    p |= extra
    request = CurveRequest("spb_s_rho", p, T_LOW, T_HIGH, POINTS, scattering, "measured")
    return model.calculate(request).curves


@pytest.mark.parametrize("base", ["acPh", "acPhDis"])
def test_spb_boundary_divides_conductivity_and_leaves_seebeck(base):
    law = base + "GB"
    bulk = _spb(base)
    ratio, barrier = 0.7, 900.0
    with_gb = _spb(law, gb_ratio=ratio, gb_barrier_k=barrier)
    np.testing.assert_array_equal(with_gb["seebeck_v_per_k"], bulk["seebeck_v_per_k"])
    crossover = 0.5 if base == "acPhDis" else 0.0
    bulk_terms = 1.0 + 300.0 * crossover / T
    expected = bulk["resistivity_ohm_m"] * (bulk_terms + seto_ratio(T, ratio, barrier)) / bulk_terms
    np.testing.assert_allclose(with_gb["resistivity_ohm_m"], expected, rtol=1e-12)
    # E_b = 0: thermionic emission over no barrier has the T law of alloy disorder.
    if base == "acPh":
        flat = _spb(law, gb_ratio=0.5, gb_barrier_k=0.0)
        np.testing.assert_allclose(
            flat["resistivity_ohm_m"], _spb("acPhDis")["resistivity_ohm_m"], rtol=1e-12
        )


def _explicit(scattering, kind="measured", configuration="vb_cb", **extra):
    model = registry.get("dpb")
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho")
    p = default_start(mode) | {
        "m1": 1.1,
        "mass_ratio": 1.6,
        "band_offset_k": 2500.0,
        "fermi_energy": 2600.0,
        "A": 5e4,
        "B": 0.8,
        "C": 0.0,
        "D": 0.0,
    }
    p |= extra
    request = CurveRequest(
        "dpb_s_rho",
        p,
        T_LOW,
        T_HIGH,
        POINTS,
        scattering,
        kind,
        explicit_bands=ExplicitBands(configuration, None),
    )
    return model.calculate(request).curves


# Bands of the net carriers' type see the barrier, band i with q = b/M² (q₁ = 1); bands of the
# other type, given a well by the same bending, none (q = 0).
Q2 = 0.8 / 1.6**2
N_TYPE = {}  # E_F(0) in the conduction band: electrons, so the valence band 1 has no term.
P_TYPE = {"fermi_energy": -200.0}
SAME_TYPE = {"configuration": "vb_vb", "fermi_energy": -200.0, "band_offset_k": 300.0}
CONFIGURATIONS = [(N_TYPE, 0.0, Q2), (P_TYPE, 1.0, 0.0), (SAME_TYPE, 1.0, Q2)]


@pytest.mark.parametrize(("setting", "q1", "q2"), CONFIGURATIONS)
def test_explicit_dpb_boundary_reduces_to_acoustic_and_to_disorder(setting, q1, q2):
    off = _explicit("acPhGB", gb_ratio=0.0, gb_barrier_k=700.0, **setting)
    bulk = _explicit("acPh", **setting)
    for name, values in bulk.items():
        np.testing.assert_array_equal(off[name], values)
    # E_b = 0 is acPhDis with C = G·q₁ and D = G·q₂.
    ratio = 0.4
    flat = _explicit("acPhGB", gb_ratio=ratio, gb_barrier_k=0.0, **setting)
    disorder = _explicit("acPhDis", C=ratio * q1, D=ratio * q2, **setting)
    for name, values in disorder.items():
        np.testing.assert_allclose(flat[name], values, rtol=1e-11)


@pytest.mark.parametrize(("setting", "q1", "q2"), CONFIGURATIONS)
def test_explicit_dpb_boundary_keeps_each_band_seebeck_and_scales_its_conductivity(setting, q1, q2):
    ratio, barrier = 0.6, 1200.0
    by_band = _explicit(
        "acPhGB", "electrical_conductivity_by_band", gb_ratio=ratio, gb_barrier_k=barrier, **setting
    )
    bulk = _explicit("acPh", "electrical_conductivity_by_band", **setting)
    scales = (q1, q2)
    for band, q in zip((1, 2), scales, strict=True):
        name = f"electrical_conductivity_band_{band}_s_per_m"
        expected = bulk[name] / (1.0 + q * seto_ratio(T, ratio, barrier))
        np.testing.assert_allclose(by_band[name], expected, rtol=1e-11)
    # Each band's own S is that of the bulk law: its contribution σᵢSᵢ/σ moves with σᵢ alone.
    parts = _explicit("acPhGB", "seebeck_by_band", gb_ratio=ratio, gb_barrier_k=barrier, **setting)
    bulk_parts = _explicit("acPh", "seebeck_by_band", **setting)
    total, bulk_total = sum(by_band.values()), sum(bulk.values())
    for band in (1, 2):
        sigma = f"electrical_conductivity_band_{band}_s_per_m"
        s_name = f"seebeck_band_{band}_v_per_k"
        np.testing.assert_allclose(
            parts[s_name] * total / by_band[sigma],
            bulk_parts[s_name] * bulk_total / bulk[sigma],
            rtol=1e-10,
        )


MIXED = BandStructure(("vb", "cb", "vb"), (2, 6, 3))
TPB = {
    "fermi_energy": -200.0,
    "b2.edge_offset_k": 600.0,
    "b3.edge_offset_k": -400.0,
    "b1.mass_me": 1.2,
    "b2.mass_ratio": 0.7,
    "b3.mass_ratio": 1.5,
    "b2.weight": 1.3,
    "b3.weight": 0.6,
    "A": 5e4,
    "b1.crossover_ratio": 0.0,
    "b2.crossover_ratio": 0.0,
    "b3.crossover_ratio": 0.0,
}


def _tpb(scattering, mode="tpb_s_rho_rh", **extra):
    request = CurveRequest(
        mode, TPB | extra, T_LOW, T_HIGH, POINTS, scattering, "measured", band_structure=MIXED
    )
    return ThreeBandModel().calculate(request).curves


def test_three_bands_boundary_reduces_to_acoustic_and_to_disorder():
    off = _tpb("acPhGB", gb_ratio=0.0, gb_barrier_k=800.0)
    for name, values in _tpb("acPh").items():
        np.testing.assert_array_equal(off[name], values)
    ratio = 0.3
    flat = _tpb("acPhGB", gb_ratio=ratio, gb_barrier_k=0.0)
    # Band 2 is a conduction band among valence bands: the bent bands give it a well, no term.
    crossovers = {
        "b1.crossover_ratio": ratio,
        "b2.crossover_ratio": 0.0,
        "b3.crossover_ratio": ratio * 0.6 / 1.5**2,
    }
    for name, values in _tpb("acPhDis", **crossovers).items():
        np.testing.assert_allclose(flat[name], values, rtol=1e-11)
    # acPhDisGB adds the boundary to the crossovers in one Matthiessen sum.
    both = _tpb("acPhDisGB", gb_ratio=ratio, gb_barrier_k=0.0, **{"b1.crossover_ratio": 0.2})
    summed = _tpb("acPhDis", **(crossovers | {"b1.crossover_ratio": ratio + 0.2}))
    for name, values in summed.items():
        np.testing.assert_allclose(both[name], values, rtol=1e-11)


def test_kane_parabolic_offers_the_boundary_on_acoustic_phonons():
    structure = BandStructure(("cb", "cb"), (1, 1), ("kane", "parabolic"))
    p = {
        "fermi_energy": 300.0,
        "b2.edge_offset_k": 1500.0,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 2.0,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 5e4,
    }
    model = KaneParabolicModel()

    def run(scattering, **extra):
        request = CurveRequest(
            "kpb_s_rho",
            p | extra,
            T_LOW,
            T_HIGH,
            POINTS,
            scattering,
            "measured",
            band_structure=structure,
        )
        return model.calculate(request).curves

    off = run("acPhGB", gb_ratio=0.0, gb_barrier_k=500.0)
    for name, values in run("acPh").items():
        np.testing.assert_array_equal(off[name], values)
    on = run("acPhGB", gb_ratio=1.0, gb_barrier_k=500.0)
    assert (on["resistivity_ohm_m"] > off["resistivity_ohm_m"]).all()


def test_modes_offer_the_boundary_with_resistivity_only():
    for model_id in ("spb", "tpb", "kpb"):
        for mode in registry.get(model_id).describe().fit_modes:
            offered = "acPhGB" in mode.scattering
            assert offered == ("resistivity" in mode.quantities), (model_id, mode.id)
            if offered:
                names = {p.name for p in mode.parameters_for("acPhGB")}
                assert {gb.GB_RATIO, gb.GB_BARRIER} <= names
                assert gb.GB_RATIO not in {p.name for p in mode.parameters_for("acPh")}
    for mode in explicit_dpb_description(True).fit_modes:
        assert ("acPhDisGB" in mode.scattering) == (mode.id != "dpb_s")
    # Legacy DPB has no grain boundaries.
    for mode in registry.get("dpb").describe().fit_modes:
        assert "acPhGB" not in mode.scattering


def test_seebeck_step_runs_without_the_boundary():
    for mode_id in ("spb_s_rho", "dpb_s_rho", "tpb_s_rho_rh", "kpb_s_rho"):
        assert equal_weights(mode_id, "acPhGB")[gb.GB_RATIO] == 0.0
        assert gb.GB_RATIO not in equal_weights(mode_id, "acPh")


def test_legacy_dpb_refuses_the_boundary():
    model = registry.get("dpb")
    mode = model.describe().fit_mode("dpb_s_rho")
    request = CurveRequest("dpb_s_rho", default_start(mode), T_LOW, T_HIGH, 4, "acPhGB", "measured")
    with pytest.raises(ValueError):
        model.calculate(replace(request))


def test_a_grain_boundary_law_needs_its_parameters():
    # Missing G and E_b are refused, not taken as no boundary.
    with pytest.raises(ValueError, match="Missing parameters"):
        _spb("acPhGB")
    with pytest.raises(ValueError, match="Missing parameters"):
        gb.require({"gb_ratio": 1.0}, "acPhDisGB")
    gb.require({}, "acPh")


def test_spb_resistivity_is_composed_in_log_space_at_a_few_kelvin():
    model = registry.get("spb")
    mode = model.describe().fit_mode("spb_s_rho")
    p = default_start(mode) | {"band_mass": 1.3, "fermi_energy": 150.0, "A": 6e4}
    p |= {"gb_ratio": 1e-3, "gb_barrier_k": 3500.0}
    t = np.array([5.0])
    curves = {
        law: model.calculate(CurveRequest("spb_s_rho", p, 5.0, 5.0, 1, law, "measured")).curves
        for law in ("acPh", "acPhGB")
    }
    log_factor = gb.spb_log_factor(t, 0.0, 1e-3, 3500.0)
    # g/f is about e^-681 here, near the floating-point floor; ρ itself is finite.
    assert log_factor[0] < -650
    rho = curves["acPhGB"]["resistivity_ohm_m"]
    assert np.isfinite(rho).all()
    np.testing.assert_allclose(
        np.log(rho) - np.log(curves["acPh"]["resistivity_ohm_m"]), -log_factor, rtol=1e-12
    )


def _synthetic_spb(law, truth):
    model = registry.get("spb")
    t = np.linspace(50.0, 600.0, 12)
    curves = model.calculate(
        CurveRequest("spb_s_rho", truth, 50.0, 600.0, 12, law, "measured")
    ).curves
    return model, {
        "seebeck": Measurement(t, curves["seebeck_v_per_k"]),
        "resistivity": Measurement(t, curves["resistivity_ohm_m"]),
    }


def test_the_staged_algorithm_refuses_grain_boundaries():
    # Its stages hold no G or E_b, which would stay at their start.
    truth = default_start(registry.get("spb").describe().fit_mode("spb_s_rho"), "acPhGB")
    model, data = _synthetic_spb("acPhGB", truth)
    with pytest.raises(ValueError, match="fit-engine-v1"):
        model.fit(FitRequest("spb_s_rho", data, truth, scattering="acPhGB"))


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(
    ("law", "amplitude", "value"), [("acPhGB", "A", 6e4), ("disGB", "F", 100.0)]
)
def test_the_engine_recovers_the_boundary_from_its_own_curves(law, amplitude, value):
    mode = registry.get("spb").describe().fit_mode("spb_s_rho")
    truth = default_start(mode, law) | {
        "band_mass": 1.3,
        "fermi_energy": 150.0,
        amplitude: value,
        "gb_ratio": 0.5,
        "gb_barrier_k": 600.0,
    }
    model, data = _synthetic_spb(law, truth)
    start = truth | {amplitude: 0.7 * value, "gb_ratio": 1.0, "gb_barrier_k": 500.0}
    result = model.fit(
        FitRequest("spb_s_rho", data, start, scattering=law, algorithm="fit-engine-v1", seed=1)
    )
    assert result.status in ("converged", "not_determined")
    for name in (amplitude, "gb_ratio", "gb_barrier_k"):
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-3), name


def test_three_bands_give_the_barrier_to_the_net_carriers_type():
    # E_F(0) in the conduction band 2: electrons; the valence bands 1 and 3 get a well, no term.
    n_type = {"fermi_energy": 900.0}
    ratio = 0.3
    flat = _tpb("acPhGB", gb_ratio=ratio, gb_barrier_k=0.0, **n_type)
    crossovers = {
        "b1.crossover_ratio": 0.0,
        "b2.crossover_ratio": ratio * 1.3 / 0.7**2,
        "b3.crossover_ratio": 0.0,
    }
    for name, values in _tpb("acPhDis", **crossovers, **n_type).items():
        np.testing.assert_allclose(flat[name], values, rtol=1e-11)


def test_spb_boundary_on_alloy_disorder_has_no_temperature_power():
    # μ_dis ∝ T^(−1/2) like μ_GB, so μ_dis/μ_GB = G·exp(E_b/T − E_b/300 K).
    ratio, barrier = 0.7, 900.0
    bulk = _spb("dis", F=100.0)
    with_gb = _spb("disGB", F=100.0, gb_ratio=ratio, gb_barrier_k=barrier)
    np.testing.assert_array_equal(with_gb["seebeck_v_per_k"], bulk["seebeck_v_per_k"])
    expected = bulk["resistivity_ohm_m"] * (1.0 + ratio * np.exp(barrier / T - barrier / 300.0))
    np.testing.assert_allclose(with_gb["resistivity_ohm_m"], expected, rtol=1e-12)


def test_explicit_dpb_boundary_on_alloy_disorder_at_no_barrier_rescales_each_band():
    # At E_b = 0 band i's factor is the constant 1/(1 + G·qᵢ): F/(1 + G) and a band-2 weight
    # G_dis·(1 + G)/(1 + G·q₂) give the same curves.
    ratio, weight = 0.4, 0.8
    flat = _explicit("disGB", F=100.0, G=weight, gb_ratio=ratio, gb_barrier_k=0.0, **SAME_TYPE)
    rescaled = _explicit(
        "dis",
        F=100.0 / (1.0 + ratio),
        G=weight * (1.0 + ratio) / (1.0 + ratio * weight / 1.6**2),
        **SAME_TYPE,
    )
    for name, values in rescaled.items():
        np.testing.assert_allclose(flat[name], values, rtol=1e-11)


def test_three_bands_offer_the_boundary_on_alloy_disorder():
    mode = ThreeBandModel().describe().fit_mode("tpb_s_rho")
    names = {spec.name for spec in mode.parameters_for("disGB")}
    assert {"F", "gb_ratio", "gb_barrier_k"} <= names
    assert "A" not in names


@pytest.mark.parametrize("law", ["acPhGB", "disGB"])
def test_spb_thermal_conductivity_follows_sigma_and_lorenz_does_not_move(law):
    model = registry.get("spb")
    mode = model.describe().fit_mode("spb_s_rho")
    p = default_start(mode, law) | {"band_mass": 1.3, "fermi_energy": 150.0, "A": 6e4, "F": 100.0}
    gb_values = {"gb_ratio": 0.7, "gb_barrier_k": 900.0}

    def curves(scattering, kind, extra):
        request = CurveRequest("spb_s_rho", p | extra, T_LOW, T_HIGH, POINTS, scattering, kind)
        return model.calculate(request).curves

    base = gb.base_scattering(law)
    factor = 1.0 / (
        1.0
        + gb_values["gb_ratio"] * np.exp(900.0 / T - 3.0) * (300.0 / T) ** gb.temperature_power(law)
    )
    kappa, bulk = (
        curves(law, "thermal_conductivity", gb_values),
        curves(base, "thermal_conductivity", {}),
    )
    name = "thermal_conductivity_w_per_m_k"
    np.testing.assert_allclose(kappa[name], bulk[name] * factor, rtol=1e-12)
    lorenz, bulk_l = curves(law, "lorenz_number", gb_values), curves(base, "lorenz_number", {})
    for key, values in bulk_l.items():
        np.testing.assert_array_equal(lorenz[key], values)


@pytest.mark.filterwarnings("ignore")
def test_the_two_step_fit_releases_the_boundary_after_the_seebeck_step():
    mode = explicit_dpb_description(True).fit_mode("dpb_s_rho")
    truth = default_start(mode, "acPhGB") | {
        "m1": 1.0,
        "mass_ratio": 1.6,
        "band_offset_k": 300.0,
        "fermi_energy": -200.0,
        "A": 5e4,
        "B": 0.8,
        "gb_ratio": 0.5,
        "gb_barrier_k": 600.0,
    }
    bands = ExplicitBands("vb_vb", None)
    model = registry.get("dpb")
    t = np.linspace(80.0, 700.0, 14)
    curves = model.calculate(
        CurveRequest(
            "dpb_s_rho", truth, 80.0, 700.0, 14, "acPhGB", "measured", explicit_bands=bands
        )
    ).curves
    data = {
        "seebeck": Measurement(t, curves["seebeck_v_per_k"]),
        "resistivity": Measurement(t, curves["resistivity_ohm_m"]),
    }
    start = truth | {"gb_ratio": 1.0, "gb_barrier_k": 500.0, "A": 4e4}
    result = model.fit(
        FitRequest(
            "dpb_s_rho",
            data,
            start,
            scattering="acPhGB",
            algorithm="fit-engine-v1",
            explicit_bands=bands,
            band_parameters_from="seebeck",
            bounds={
                spec.name: spec.fit_bounds
                for spec in mode.parameters_for("acPhGB")
                if spec.role == "fitted" and spec.fit_bounds is not None
            },
            seed=1,
        )
    )
    assert result.status != "failed"
    # G left the S step's 0 and the ρ step reproduced the curves.
    assert result.parameters["gb_ratio"] > 1e-3
    assert result.parameters["gb_barrier_k"] == pytest.approx(600.0, rel=0.05)


KPB_BANDS = BandStructure(("vb", "vb"), (1, 4), ("kane", "parabolic"))
KPB = {
    "fermi_energy": -1200.0,
    "b2.edge_offset_k": -1500.0,
    "b1.mass_me": 0.25,
    "b2.mass_ratio": 4.0,
    "b2.weight": 0.8,
    "kane_gap_ev": 0.3,
    "A": 5e4,
}
FITS = {
    "tpb": (ThreeBandModel, MIXED, TPB | {"F": 200.0}),
    "kpb": (KaneParabolicModel, KPB_BANDS, KPB),
}
BOUNDARY = {"gb_ratio": 1.0, "gb_barrier_k": 500.0}
FREE_BOUNDS = {
    "fermi_energy": Bounds(-3000.0, 3000.0),
    "b2.edge_offset_k": Bounds(-3000.0, 3000.0),
    "A": Bounds(1e3, 1e6),
    "F": Bounds(1.0, 1e5),
    "gb_ratio": Bounds(0.01, 100.0),
    "gb_barrier_k": Bounds(0.0, 3000.0),
}


def _boundary_fit(model_id, mode_id, law, band_parameters_from, **extra_start):
    """A fit of the model's own curves with the filling, one offset, the scale and the boundary
    free, each started 15 % off."""
    model_type, structure, values = FITS[model_id]
    model = model_type()
    mode = model.describe().fit_mode(mode_id)
    truth = values | BOUNDARY
    curves = model.calculate(
        CurveRequest(
            mode_id, truth, T_LOW, T_HIGH, POINTS, law, "measured", band_structure=structure
        )
    ).curves
    names = {
        "seebeck": "seebeck_v_per_k",
        "resistivity": "resistivity_ohm_m",
        "hall": "hall_m3_per_c",
    }
    fitted = {spec.name for spec in mode.parameters_for(law) if spec.role == "fitted"}
    free = fitted & set(FREE_BOUNDS)
    request = FitRequest(
        mode_id,
        {q: Measurement(T, curves[names[q]]) for q in mode.quantities},
        truth | {name: 1.15 * truth[name] for name in free} | extra_start,
        {name: FREE_BOUNDS[name] for name in free},
        law,
        band_structure=structure,
        algorithm="fit-engine-v1",
        held=frozenset(fitted - free),
        band_parameters_from=band_parameters_from,
        starts=0,
        seed=1,
    )
    return model.fit(request), truth, free


BOUNDARY_FITS = [
    (model_id, f"{model_id}_{suffix}", law)
    for model_id, laws in (("tpb", ("acPhGB", "disGB", "acPhDisGB")), ("kpb", ("acPhGB",)))
    for suffix in ("s_rho", "s_rho_rh")
    for law in laws
]


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(("model_id", "mode_id", "law"), BOUNDARY_FITS)
def test_a_joint_fit_of_a_band_composition_recovers_the_boundary(model_id, mode_id, law):
    result, truth, free = _boundary_fit(model_id, mode_id, law, "joint")
    assert result.status in ("converged", "not_determined"), result.message
    for name in free:
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-3), name


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(
    ("model_id", "mode_id", "law", "band_parameters_from"),
    [(*fit, "seebeck") for fit in BOUNDARY_FITS]
    + [(*fit, "nested") for fit in BOUNDARY_FITS if fit[1].endswith("_rh")],
)
def test_the_fits_of_the_app_run_with_a_boundary(model_id, mode_id, law, band_parameters_from):
    result, _, _ = _boundary_fit(model_id, mode_id, law, band_parameters_from)
    assert result.status != "failed", result.message
    assert result.diagnostics.engine.band_parameters_from == band_parameters_from
    for name in BOUNDARY:
        assert result.parameter_status[name] not in ("fixed", "held"), name


def test_a_name_the_law_does_not_bring_is_still_refused():
    with pytest.raises(ValueError, match="has no parameters"):
        _boundary_fit("kpb", "kpb_s_rho", "acPhGB", "joint", gb_barier_k=1.0)


def test_the_boundary_counts_among_the_parameters_the_points_must_exceed():
    mode = KaneParabolicModel().describe().fit_mode("kpb_s_rho")
    values = KPB | BOUNDARY
    fitted = {spec.name for spec in mode.parameters_for("acPhGB") if spec.role == "fitted"}

    def statuses(points):
        return parameter_statuses(
            mode,
            "acPhGB",
            values,
            values | {"gb_ratio": 0.9},
            status="converged",
            held=(),
            at_bounds=(),
            undetermined=(),
            reached=None,
            points={"seebeck": points, "resistivity": 1},
        )

    # As many points as fitted parameters pass through every one of them; one more is spare.
    assert statuses(len(fitted) - 1)["gb_ratio"] == "not_assessed"
    assert statuses(len(fitted))["gb_ratio"] != "not_assessed"


def _staged_statuses(mode, law, points, held=(), at_bounds=()):
    values = {spec.name: 1.0 for spec in (*mode.parameters, *mode.parameters_for(law))}
    return parameter_statuses(
        mode,
        law,
        values,
        {name: 1.5 for name in values},
        status="converged",
        held=held,
        at_bounds=at_bounds,
        undetermined=(),
        reached=None,
        points={"seebeck": 30, "resistivity": points, "hall": 30},
    )


STAGED = [
    ("spb", "acPhGB", {"A"}),
    ("spb", "disGB", {"F"}),
    ("spb", "acPhDisGB", {"A", "C"}),
    ("dpb", "acPhGB", {"A", "B"}),
    ("dpb", "disGB", {"F", "G"}),
    ("dpb", "acPhDisGB", {"A", "B", "C", "D"}),
]


@pytest.mark.parametrize(("model_id", "law", "bulk"), STAGED)
def test_the_boundary_counts_among_the_parameters_of_the_resistivity(model_id, law, bulk):
    description = (
        explicit_dpb_description() if model_id == "dpb" else registry.get(model_id).describe()
    )
    mode = description.fit_mode(f"{model_id}_s_rho")
    free = {*bulk, *BOUNDARY}
    assert free <= {s.name for s in mode.parameters_for(law) if s.role == "fitted"}

    def not_assessed(points, **signals):
        statuses = _staged_statuses(mode, law, points, **signals)
        return {name for name, status in statuses.items() if status == "not_assessed"}

    assert not_assessed(len(free)) == free
    assert not_assessed(len(free) + 1) == set()
    for name in free:
        # A held parameter is not one the points must exceed.
        assert not_assessed(len(free) - 1, held={name}) == free - {name}
        assert not_assessed(len(free), held={name}) == set()
    # A bound is said first.
    on_bound = _staged_statuses(mode, law, len(free), at_bounds={"gb_ratio"})
    assert on_bound["gb_ratio"] == "at_bound" and on_bound["gb_barrier_k"] == "not_assessed"
    # Without the boundary only the bulk law's parameters count.
    base = gb.base_scattering(law)
    assert set(_staged_statuses(mode, base, len(bulk) + 1).values()) <= {"estimated", "fixed"}


@pytest.mark.parametrize("points", [2, 3, 4])
def test_a_fit_with_no_spare_resistivity_point_does_not_assess_the_boundary(points):
    model = registry.get("spb")
    truth = {"band_mass": 1.0, "fermi_energy": 300.0, "A": 2e4, "F": 100.0, "C": 1.0}
    truth |= {"gb_ratio": 0.5, "gb_barrier_k": 600.0}

    def curve(name, count):
        t = np.linspace(300.0, 800.0, count)
        result = model.calculate(CurveRequest("spb_s_rho", truth, 300.0, 800.0, count, "acPhGB"))
        return Measurement(t, result.curves[name])

    data = {
        "seebeck": curve("seebeck_v_per_k", 12),
        "resistivity": curve("resistivity_ohm_m", points),
    }
    start = truth | {"gb_ratio": 1.0, "gb_barrier_k": 300.0}
    result = model.fit(
        FitRequest("spb_s_rho", data, start, scattering="acPhGB", algorithm="fit-engine-v1", seed=1)
    )
    fitted = [result.parameter_status[n] for n in ("A", "gb_ratio", "gb_barrier_k")]
    if points <= 3:
        assert set(fitted) <= {"not_assessed", "at_bound"}
    else:
        assert "not_assessed" not in fitted

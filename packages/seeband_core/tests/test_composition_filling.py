"""KPB and TPB filled by μ at 300 K instead of E_F at T = 0.

- n − p from μ(300 K) equals adaptive quadrature of the bands' states.
- Both fillings of the same bands give one set of curves, and μ(0 K) returns the Fermi energy.
- A fit in μ(300 K) reaches the minimum of the fit in E_F(0), and a held μ(300 K) does not move.
- An unneeded band is placed inside the bounds of μ(300 K).
"""

import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.constants import physical_constants
from scipy.integrate import quad
from seeband_core import band_filling, constants, nested_three_band_fit
from seeband_core.band_composition import (
    BandComposition,
    ParabolicBand,
    chemical_potentials,
    compensated_potential,
    lone_band_starts,
    net_excess,
    zero_kelvin_potential,
)
from seeband_core.bounded_fit import broken_limits, fit_within_bounds
from seeband_core.doping_sweep import doping_sweep
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    FitResult,
    Measurement,
)
from seeband_core.nested_three_band_fit import _Frame, _NestedRun
from seeband_core.smart_start import placed_start

EV_IN_K = 1 / physical_constants["Boltzmann constant in eV/K"][0]
T = np.linspace(300.0, 750.0, 10)
BOUNDS = {
    "fermi_energy": Bounds(-3 * EV_IN_K, 3 * EV_IN_K),
    "mu_300_k": Bounds(-2 * EV_IN_K, 2 * EV_IN_K),
    "b2.edge_offset_k": Bounds(-3 * EV_IN_K, 3 * EV_IN_K),
    "b3.edge_offset_k": Bounds(-3 * EV_IN_K, 3 * EV_IN_K),
    "b2.mass_ratio": Bounds(0.1, 10.0),
    "b3.mass_ratio": Bounds(0.1, 10.0),
    "A": Bounds(0.1, 1e7),
}
KEYS = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}

STRUCTURES = {
    "kpb": BandStructure(("vb", "cb"), (4, 6), ("kane", "parabolic")),
    "tpb": BandStructure(("vb", "cb", "vb"), (4, 4, 12)),
}
BANDS = {
    "kpb": {
        "b1.mass_me": 0.3,
        "b2.edge_offset_k": 0.3 * EV_IN_K,
        "b2.mass_ratio": 1.5,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 5e4,
    },
    "tpb": {
        "b1.mass_me": 0.2,
        "b2.edge_offset_k": 0.3 * EV_IN_K,
        "b2.mass_ratio": 1.0,
        "b2.weight": 1.0,
        "b3.edge_offset_k": -0.12 * EV_IN_K,
        "b3.mass_ratio": 3.0,
        "b3.weight": 1.0,
        "A": 5e4,
    },
}
# Holes, electrons, holes so few that the bands across the gap matter within T, and n = p.
FERMI_K = (-600.0, 0.3 * EV_IN_K + 250.0, -4.0, 1000.0)


def _by_potential(model_id: str, fermi_energy: float) -> dict[str, float]:
    bands = BANDS[model_id]
    composition = registry.get(model_id).composition(
        STRUCTURES[model_id], bands | {"fermi_energy": fermi_energy}
    )
    mu = chemical_potentials(composition, [300.0]).mu_k[0]
    return bands | {"mu_300_k": float(mu)}


def _curves(model_id: str, parameters, low=20.0, high=1000.0, mode="_s_rho_rh", **changes):
    request = CurveRequest(
        model_id + mode,
        parameters,
        low,
        high,
        15,
        "acPh",
        "measured",
        band_structure=STRUCTURES[model_id],
    )
    return registry.get(model_id).calculate(replace(request, **changes)).curves


def _fit_request(model_id: str, truth, start, held=(), **changes) -> FitRequest:
    curves = _curves(model_id, truth, float(T[0]), float(T[-1]), "_s_rho", points=len(T))
    return FitRequest(
        fit_mode=f"{model_id}_s_rho",
        start=start,
        held=frozenset(held),
        bounds={n: b for n, b in BOUNDS.items() if n in start and n not in held},
        measurements={q: Measurement(T, curves[name]) for q, name in KEYS.items()},
        scattering="acPh",
        algorithm="fit-engine-v1",
        band_structure=STRUCTURES[model_id],
        seed=1,
        **changes,
    )


@pytest.mark.parametrize("mu", [-900.0, 200.0, 1700.0, 4000.0])
def test_the_excess_equals_quadrature_of_the_states(mu):
    bands = (
        ParabolicBand("b1", "vb", 4, kane_gap_ev=0.25),
        ParabolicBand("b2", "cb", 6, edge_offset_k=2500.0, mass_ratio=1.7),
    )
    composition = BandComposition(bands, None, 0.4, mu_300_k=mu)

    def carriers(depth_k: float, valleys: int, mass: float, gap: float) -> float:
        # N(E) = (2m k_B E(1 + E/E_K)/ħ²)^(3/2)/(3π²), against −∂f/∂E.
        def integrand(x: float) -> float:
            occupied = 1 / (4 * math.cosh((x - depth_k / 300) / 2) ** 2)
            return (x * (1 + 300 * x / gap)) ** 1.5 * occupied

        moment = quad(integrand, 0, max(depth_k / 300, 0) + 60, epsabs=0, epsrel=1e-11, limit=300)
        scale = 2 * mass * constants.ELECTRON_MASS_KG * constants.BOLTZMANN_J_PER_K * 300
        return (
            valleys
            * (scale / (constants.PLANCK_J_S / (2 * math.pi)) ** 2) ** 1.5
            / (3 * math.pi**2)
            * moment[0]
        )

    holes = carriers(-mu, 4, 0.4, 0.25 * EV_IN_K)
    electrons = carriers(mu - 2500.0, 6, 0.4 * 1.7, math.inf)
    assert net_excess(composition) == pytest.approx(electrons - holes, rel=1e-8)


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
@pytest.mark.parametrize("fermi_energy", FERMI_K)
def test_both_fillings_give_the_same_curves(model_id, fermi_energy):
    by_potential = _by_potential(model_id, fermi_energy)
    by_fermi = BANDS[model_id] | {"fermi_energy": fermi_energy}
    # With and without 300 K among the temperatures.
    for low, high in ((20.0, 1000.0), (310.0, 900.0)):
        given = _curves(model_id, by_potential, low, high)
        expected = _curves(model_id, by_fermi, low, high)
        for name in expected:
            np.testing.assert_allclose(given[name], expected[name], rtol=1e-8, err_msg=name)


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_the_level_at_0_k_is_the_fermi_energy(model_id):
    composition = registry.get(model_id).composition
    structure = STRUCTURES[model_id]
    for fermi_energy in FERMI_K[:3]:
        level = zero_kelvin_potential(composition(structure, _by_potential(model_id, fermi_energy)))
        assert level == pytest.approx(fermi_energy, rel=1e-8)
    # n = p: any E_F in the gap, 0 to 0.3 eV, stands for it; μ tends to the middle.
    middle = zero_kelvin_potential(composition(structure, _by_potential(model_id, 1000.0)))
    assert middle == pytest.approx(0.15 * EV_IN_K)


@pytest.mark.parametrize("fermi_energy", [300.0, 1500.0, 6000.0])
def test_the_level_at_0_k_of_overlapping_bands(fermi_energy):
    bands = (
        ParabolicBand("b1", "vb", 2),
        ParabolicBand("b2", "cb", 3, edge_offset_k=-900.0, mass_ratio=0.6, kane_gap_ev=0.17),
        ParabolicBand("b3", "cb", 1, edge_offset_k=2000.0, mass_ratio=2.0),
    )
    filled = BandComposition(bands, fermi_energy, 1.0)
    mu = float(chemical_potentials(filled, [300.0]).mu_k[0])
    level = zero_kelvin_potential(BandComposition(bands, None, 1.0, mu_300_k=mu))
    assert level == pytest.approx(fermi_energy, rel=1e-8)


def test_a_composition_needs_exactly_one_filling():
    band = (ParabolicBand("b1", "cb"),)
    for fermi_energy, mu in ((None, None), (100.0, 100.0)):
        with pytest.raises(ValueError, match="either"):
            BandComposition(band, fermi_energy, 1.0, mu_300_k=mu)
    with pytest.raises(ValueError, match="300 K must be finite"):
        BandComposition(band, None, 1.0, mu_300_k=math.nan)


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_a_request_needs_exactly_one_filling(model_id):
    with pytest.raises(ValueError, match="either"):
        _curves(model_id, _by_potential(model_id, -600.0) | {"fermi_energy": -600.0})
    with pytest.raises(ValueError):
        _curves(model_id, BANDS[model_id])


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_only_a_fermi_energy_in_the_gap_is_warned_about(model_id):
    model = registry.get(model_id)
    issues = {}
    for name, parameters in (
        ("fermi_energy", BANDS[model_id] | {"fermi_energy": 1000.0}),
        ("mu_300_k", _by_potential(model_id, 1000.0)),
    ):
        result = model.calculate(
            CurveRequest(
                f"{model_id}_s_rho",
                parameters,
                300.0,
                600.0,
                5,
                "acPh",
                band_structure=STRUCTURES[model_id],
            )
        )
        issues[name] = set(result.known_issues)
    assert issues["fermi_energy"] - issues["mu_300_k"] == {band_filling.FERMI_ENERGY_IN_GAP}


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_the_doping_sweep_does_not_depend_on_the_filling(model_id):
    model = registry.get(model_id)
    sweeps = [
        doping_sweep(
            model,
            CurveRequest(
                f"{model_id}_s_rho_rh",
                parameters,
                300.0,
                600.0,
                5,
                "acPh",
                band_structure=STRUCTURES[model_id],
            ),
            400.0,
        )
        for parameters in (
            BANDS[model_id] | {"fermi_energy": -600.0},
            _by_potential(model_id, -600.0),
        )
    ]
    assert sweeps[0].keys() == sweeps[1].keys()
    for name, expected in sweeps[0].items():
        np.testing.assert_allclose(sweeps[1][name], expected, rtol=1e-8, err_msg=name)


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_the_band_diagram_draws_the_given_level(model_id):
    parameters = _by_potential(model_id, -600.0)
    curves = (
        registry.get(model_id)
        .band_diagram(
            BandDiagramRequest(f"{model_id}_s_rho", parameters, band_structure=STRUCTURES[model_id])
        )
        .curves
    )
    assert "fermi_energy_k" not in curves
    np.testing.assert_array_equal(curves["mu_300_k"], parameters["mu_300_k"])


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_the_description_names_the_filling_of_the_parameters(model_id):
    given = registry.get(model_id).describe()
    described = band_filling.filling_description(given, {"mu_300_k": 0.0})
    for mode in described.fit_modes:
        names = {p.name: p for p in mode.parameters}
        assert "fermi_energy" not in names
        assert names["mu_300_k"].fit_bounds == Bounds(
            -band_filling.POTENTIAL_LIMIT_K, band_filling.POTENTIAL_LIMIT_K
        )
        assert all("fermi_energy" not in stage.parameters for stage in mode.stages)
    assert band_filling.filling_description(given, {"fermi_energy": 0.0}) is given


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
@pytest.mark.parametrize("method", ["joint", "seebeck"])
def test_a_fit_in_the_potential_reaches_the_fit_in_the_fermi_energy(model_id, method):
    model = registry.get(model_id)
    fixed = {n for n in BANDS[model_id] if n.endswith("weight") or n == "kane_gap_ev"}
    truth = BANDS[model_id] | {"fermi_energy": -600.0}
    moved = {"b2.edge_offset_k": 0.25 * EV_IN_K, "A": 3e4}
    start = truth | moved | {"fermi_energy": -400.0}
    by_potential = _by_potential(model_id, -400.0) | moved
    settings = {"held": fixed, "band_parameters_from": method}
    expected = fit_within_bounds(model, _fit_request(model_id, truth, start, **settings))
    result = fit_within_bounds(model, _fit_request(model_id, truth, by_potential, **settings))
    assert result.status == expected.status
    assert result.parameter_status["mu_300_k"] == expected.parameter_status["fermi_energy"]
    assert "fermi_energy" not in result.parameters
    assert expected.derived_mu_0_k is None
    assert result.derived_mu_0_k == pytest.approx(expected.parameters["fermi_energy"], rel=1e-3)
    assert result.derived_mu_0_k == pytest.approx(-600.0, rel=1e-3)
    for name in ("b2.edge_offset_k", "b2.mass_ratio", "A"):
        assert result.parameters[name] == pytest.approx(expected.parameters[name], rel=1e-3)


@pytest.mark.parametrize("model_id", ["kpb", "tpb"])
def test_a_held_potential_does_not_move(model_id):
    truth = _by_potential(model_id, -600.0)
    fixed = {n for n in BANDS[model_id] if n.endswith("weight") or n == "kane_gap_ev"}
    start = truth | {"mu_300_k": truth["mu_300_k"] + 50.0, "A": 3e4}
    request = _fit_request(
        model_id, truth, start, held=fixed | {"mu_300_k"}, band_parameters_from="nested"
    )
    result = registry.get(model_id).fit(request)
    assert result.parameters["mu_300_k"] == start["mu_300_k"]
    assert "mu_300_k" in result.held


def test_an_unneeded_valence_band_stays_inside_the_bounds_of_the_potential():
    """n-type with a valence band out of sight as band 1, the zero of μ: μ lies above its bound of
    2 eV if that band goes 2 eV away."""
    truth = {
        "mu_300_k": 1.2 * EV_IN_K,
        "b1.mass_me": 0.5,
        "b2.edge_offset_k": 1.18 * EV_IN_K,
        "b2.mass_ratio": 1.0,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 5e4,
    }
    start = truth | {"mu_300_k": 0.5 * EV_IN_K, "b2.edge_offset_k": 0.45 * EV_IN_K}
    request = _fit_request(
        "kpb",
        truth,
        start,
        held={"b2.weight", "kane_gap_ev"},
        band_parameters_from="nested",
    )
    result = registry.get("kpb").fit(request)
    assert result.status == "not_determined"
    assert broken_limits(request, result.parameters) == []
    assert "mu_300_k" not in result.at_bounds
    level = result.parameters["mu_300_k"] - result.parameters["b2.edge_offset_k"]
    assert level == pytest.approx(0.02 * EV_IN_K, abs=1.0)


def test_equal_carriers_of_both_types_are_found():
    composition = registry.get("kpb").composition(STRUCTURES["kpb"], _by_potential("kpb", 1000.0))
    middle = compensated_potential(composition)
    # n = p for any E_F in the gap, so the μ(300 K) of one of them is that level.
    assert middle == pytest.approx(composition.mu_300_k, abs=1e-4)
    with pytest.raises(ValueError, match="one type"):
        compensated_potential(BandComposition((ParabolicBand("b1", "cb"),), None, 1.0, mu_300_k=0))


def _nested_run(level: str = "mu_300_k") -> tuple[_NestedRun, dict[str, float]]:
    """A nested KPB run on p-type S, and a start with few holes."""
    start = _by_potential("kpb", -100.0)
    request = _fit_request(
        "kpb",
        _by_potential("kpb", -600.0),
        start,
        held={"b2.weight", "kane_gap_ev"},
        band_parameters_from="nested",
    )
    frame = _Frame(("vb", "cb"), 0, False, level)
    structural = {"b2.edge_offset_k", "b2.mass_ratio"}
    return _NestedRun(request, None, None, frame, structural), start


def test_the_second_search_keeps_the_type_of_the_seebeck_coefficient():
    run, start = _nested_run()
    user = {"mu_300_k": BOUNDS["mu_300_k"]}
    middle = compensated_potential(registry.get("kpb").composition(STRUCTURES["kpb"], start))
    assert run.of_s_type(user, start) == {"mu_300_k": Bounds(user["mu_300_k"].lower, middle)}
    # Bounds that leave out n = p stay as the user set them.
    narrow = {"mu_300_k": Bounds(-3000.0, middle - 100.0)}
    assert run.of_s_type(narrow, start) == narrow

    def stopped(mu: float) -> FitResult:
        return FitResult(
            parameters=start | {"mu_300_k": mu},
            status="converged",
            at_bounds=("mu_300_k",),
            parameter_status={"mu_300_k": "at_bound"},
        )

    # A stop at n = p is no bound of the user's; one at the user's bound is.
    result = run.off_the_cut(stopped(middle))
    assert (result.at_bounds, result.status) == ((), "not_determined")
    assert result.parameter_status["mu_300_k"] == "not_determined"
    at_user = stopped(user["mu_300_k"].lower)
    assert run.off_the_cut(at_user) is at_user


def test_only_the_other_type_in_the_potential_asks_for_a_second_search():
    for level, mu, expected in (
        ("mu_300_k", -1000.0, False),
        ("mu_300_k", 3000.0, True),
        ("fermi_energy", 3000.0, False),
    ):
        run, start = _nested_run(level)
        run.note_type(FitResult(parameters=start | {"mu_300_k": mu}, status="converged"))
        assert run.other_type is expected


def test_a_nested_fit_finds_holes_whose_seebeck_coefficient_is_negative():
    """Light electrons outweigh heavier holes in S from 300 K up, although p > n."""
    structure = BandStructure(("cb", "vb"), (6, 4), ("parabolic", "kane"))
    truth = {
        "mu_300_k": -1187.0,
        "b1.mass_me": 0.2,
        "b2.edge_offset_k": -0.15 * EV_IN_K,
        "b2.mass_ratio": 5.0,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 5e4,
    }
    start = truth | {"mu_300_k": 100.0, "b2.edge_offset_k": -0.25 * EV_IN_K, "b2.mass_ratio": 2.0}
    curves = _curves("kpb", truth, 300.0, 750.0, "_s_rho", points=10, band_structure=structure)
    assert (curves["seebeck_v_per_k"] < 0).all()
    request = replace(
        _fit_request(
            "kpb", truth, start, held={"b2.weight", "kane_gap_ev"}, band_parameters_from="nested"
        ),
        band_structure=structure,
        measurements={q: Measurement(T, curves[name]) for q, name in KEYS.items()},
    )
    result = registry.get("kpb").fit(request)
    for name in ("mu_300_k", "b2.edge_offset_k", "b2.mass_ratio"):
        assert result.parameters[name] == pytest.approx(truth[name], rel=0.02)


def test_a_fit_says_when_the_seebeck_coefficient_leaves_the_type_open(monkeypatch):
    """Two searches of equal χ² with different carrier types: neither is preferred silently."""
    run, start = _nested_run()
    scores = {-1000.0: 1.0, 3000.0: 1.05}

    def nested_fit(nested: _NestedRun) -> tuple[FitResult, float]:
        mu = -1000.0 if nested.one_type else 3000.0
        nested.other_type = not nested.one_type
        result = FitResult(
            parameters=start | {"mu_300_k": mu},
            status="converged",
            parameter_status={"mu_300_k": "estimated"},
        )
        return result, scores[mu]

    monkeypatch.setattr(nested_three_band_fit, "_nested_fit", nested_fit)
    monkeypatch.setattr(
        nested_three_band_fit, "grid_score", lambda fit: scores[fit.parameters["mu_300_k"]]
    )
    result = registry.get("kpb").fit(run.request)
    assert result.parameters["mu_300_k"] == -1000.0
    assert result.status == "not_determined"
    assert result.parameter_status["mu_300_k"] == "not_determined"
    assert nested_three_band_fit.BOTH_TYPES_FIT in result.message


def test_a_band_alone_starts_with_carriers_from_the_potential():
    """μ below a conduction edge still gives it carriers, so each lone band keeps that depth."""
    gap, depth, reach = 3481.0, -802.0, 800.0
    starts = lone_band_starts(
        (-1.0, 1.0), gap + depth, gap, (-2.0 * EV_IN_K, 2.0 * EV_IN_K), (-3e4, 3e4), reach, True
    )
    level, _ = starts[1]
    assert -level == pytest.approx(depth)
    level, edge = starts[2]
    assert level - edge == pytest.approx(depth)


def test_a_start_is_placed_in_the_majority_band():
    """n-type S with μ left in the valence band: it moves past the conduction edge."""
    truth = _by_potential("kpb", FERMI_K[1])
    start = truth | {"mu_300_k": -300.0}
    request = _fit_request("kpb", truth, start)
    assert placed_start(request, "n")["mu_300_k"] > truth["b2.edge_offset_k"]

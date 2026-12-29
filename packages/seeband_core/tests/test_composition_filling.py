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
from seeband_core.both_carrier_types import OutOfTimeError
from seeband_core.bounded_fit import broken_limits, fit_within_bounds
from seeband_core.composition_carrier_types import (
    better_of_types,
    bounds_of_type,
    improved,
    without_cut,
)
from seeband_core.doping_sweep import doping_sweep
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandStructure,
    Bounds,
    CurveRequest,
    EngineReport,
    ExplicitBands,
    FitDiagnostics,
    FitRequest,
    FitResult,
    Measurement,
    NestedGrid,
)
from seeband_core.nested_three_band_fit import _Frame, _NestedRun
from seeband_core.smart_start import placed_start
from seeband_core.zero_kelvin_level import with_zero_kelvin_level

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
    with pytest.raises(ValueError, match="Missing parameter fermi_energy"):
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


def _found(start, mu: float, chi2: float = 1.0, **changes) -> FitResult:
    """A finished nested fit of S + ρ with χ² `chi2` of S, and of all data."""
    diagnostics = FitDiagnostics(
        "",
        True,
        {"seebeck": chi2},
        {},
        1,
        0,
        {},
        (),
        engine=EngineReport(
            error_model="relative",
            errors={},
            relative_floor_fraction=None,
            chi2=chi2,
            dof=16,
            reduced_chi2=chi2 / 16,
            adequacy={},
            seed=0,
            budget_s=1.0,
            elapsed_s=0.0,
            starts_requested=1,
            starts_outside_domain=0,
            starts_refined=1,
            starts_not_reached=0,
            refinements_not_reached=0,
            best_start="start",
            relabelled=False,
            delta_chi2=4.0,
            alternatives=(),
            varies_between_minima=(),
            band_parameters_from="nested",
        ),
    )
    result = FitResult(
        parameters=start | {"mu_300_k": mu},
        status="converged",
        parameter_status=dict.fromkeys(("mu_300_k", "A", "b2.mass_ratio"), "estimated"),
        parameter_errors={"mu_300_k": 5.0, "A": 500.0, "b2.mass_ratio": 0.1},
        diagnostics=diagnostics,
    )
    return replace(result, **changes)


def test_a_search_for_one_carrier_type_is_cut_at_equal_carriers():
    run, start = _nested_run()
    user, request = BOUNDS["mu_300_k"], run.request
    middle = compensated_potential(registry.get("kpb").composition(STRUCTURES["kpb"], start))
    assert bounds_of_type(request, user, start, "p") == Bounds(user.lower, middle)
    assert bounds_of_type(request, user, start, "n") == Bounds(middle, user.upper)
    # Bounds that leave out n = p stay as the user set them.
    narrow = Bounds(-3000.0, middle - 100.0)
    assert bounds_of_type(request, narrow, start, "n") == narrow

    # A stop at n = p is no bound of the user's; one at the user's bound is.
    stopped = without_cut(request, _found(start, middle, at_bounds=("mu_300_k",)))
    assert (stopped.at_bounds, stopped.status) == ((), "not_determined")
    assert stopped.parameter_status["mu_300_k"] == "not_determined"
    at_user = _found(start, user.lower, at_bounds=("mu_300_k",))
    assert without_cut(request, at_user) is at_user


@pytest.mark.parametrize(
    "met_chi2, short_chi2, mu, expected",
    [
        # S shows holes, and no fit with electrons came near.
        (None, None, -1000.0, False),
        (900.0, 900.0, -1000.0, False),
        # The search met electrons, or only the short fit found them.
        (2.0, None, -1000.0, True),
        (900.0, 8.0, -1000.0, True),
        # The search ended on the type that S does not show.
        (None, None, 3000.0, True),
    ],
)
def test_the_other_carrier_type_is_fitted_where_it_competes(met_chi2, short_chi2, mu, expected):
    run, start = _nested_run()
    result = _found(start, mu)
    other = run.other_type(result)
    assert other == ("n" if mu < 0 else "p")
    other_mu = 3000.0 if other == "n" else -1000.0
    if met_chi2 is not None:
        run.note_type(_found(start, other_mu, met_chi2))
    short = None if short_chi2 is None else _found(start, other_mu, short_chi2)
    assert run.may_fit(result, other, short) is expected


@pytest.mark.parametrize("chi2, expected", [(200.0, True), (900.0, False)])
def test_a_short_fit_that_crosses_back_may_still_show_a_poor_result(chi2, expected):
    run, start = _nested_run()
    result = _found(start, -1000.0, 900.0)
    assert run.may_fit(result, "n", _found(start, -900.0, chi2)) is expected


def test_a_fit_in_the_fermi_energy_compares_no_carrier_types():
    run, start = _nested_run("fermi_energy")
    assert run.other_type(_found(start, 3000.0)) is None


def test_a_short_fit_replaces_a_clearly_worse_one_of_its_carrier_type():
    run, start = _nested_run()
    unsure = {"mu_300_k": "estimated", "A": "estimated", "b2.mass_ratio": "not_determined"}
    grid = _found(start, 3000.0, 50.0, status="not_determined", parameter_status=unsure)
    assert improved(run.request, grid, _found(start, 2900.0, 48.0)) is grid
    better = improved(run.request, grid, _found(start, 2900.0, 1.0))
    assert better.parameters["mu_300_k"] == 2900.0
    # What the grid left open does not become certain.
    assert (better.status, better.parameter_status) == ("not_determined", unsure)


def _on_grid(result: FitResult, kept: tuple[int, ...], chi2: float) -> FitResult:
    """`result` with the grid report of a search that kept the bands `kept`."""
    grid = NestedGrid(
        points=45,
        refined=2,
        band_2_kept=bool(kept),
        chi2_far=100.0,
        chi2_chosen=chi2,
        chi2_threshold=9.0,
        searched={},
        window={"b2.mass_ratio": (1.4, 1.6)} if kept else {},
        window_open={"b2.mass_ratio": (False, False)} if kept else {},
        elapsed_s=0.0,
        bands_kept=kept,
    )
    engine = replace(result.diagnostics.engine, nested=grid)
    return replace(result, diagnostics=replace(result.diagnostics, engine=engine))


@pytest.mark.parametrize("chi2, replaced", [(8.0, False), (12.0, True)])
def test_a_fit_with_one_more_band_needs_the_threshold_of_the_search(chi2, replaced):
    run, start = _nested_run()
    without = _on_grid(_found(start, 3000.0, chi2), (), chi2)
    with_band = _on_grid(_found(start, 2900.0, 1.0), (2,), 1.0)
    result = improved(run.request, without, with_band)
    assert result.parameters["mu_300_k"] == (2900.0 if replaced else 3000.0)
    assert result.diagnostics.engine.nested.bands_kept == ((2,) if replaced else ())


def test_a_short_fit_leaves_the_places_of_its_bands_open():
    run, start = _nested_run()
    run.run = lambda values, held, starts, box: _found(dict(values) | {"b2.mass_ratio": 3.0}, 3000)
    short = run.short_fit(_on_grid(_found(start, -1000.0), (2,), 1.0), "n")
    assert (short.status, short.parameter_status["b2.mass_ratio"]) == ("not_determined",) * 2
    assert "A single fit found the bands" in short.message
    assert short.diagnostics.engine.nested.window["b2.mass_ratio"] == (1.4, 3.0)
    # Without a band beside it, the valence band alone gives no electrons.
    alone = _on_grid(_found(start, -1000.0), (), 1.0)
    assert run.short_fit(alone, "p" if run.frame.types[run.anchor] == "cb" else "n") is None


def test_a_fit_held_to_a_carrier_type_follows_the_level_of_equal_carriers():
    run, start = _nested_run()
    composition = registry.get("kpb").composition
    moved = start | {"b2.edge_offset_k": 0.5 * start["b2.edge_offset_k"]}
    middle, middle_moved = (
        compensated_potential(composition(STRUCTURES["kpb"], values)) for values in (start, moved)
    )
    cuts = []

    def fit(values, held, starts, box) -> FitResult:
        cut = box["mu_300_k"].lower
        cuts.append(cut)
        return _found(moved, cut, at_bounds=("mu_300_k",))

    run.run = fit
    box = {"mu_300_k": BOUNDS["mu_300_k"]}
    run.run_of_type(start, set(), 1, box, "n")
    # Once more from the bands it moved, and then the cut stays.
    assert cuts == [pytest.approx(middle), pytest.approx(middle_moved)]


def test_carrier_types_that_fit_equally_well_leave_what_differs_open():
    run, start = _nested_run()
    holes = _found(start, -1000.0, 1.0)
    electrons = _found(start | {"A": 6e4}, 3000.0, 1.1)
    result = better_of_types(run.request, {"p": holes, "n": electrons}, "p")
    assert result.status == "not_determined"
    assert result.parameter_status["mu_300_k"] == result.parameter_status["A"] == "not_determined"
    assert result.parameter_status["b2.mass_ratio"] == "estimated"
    assert set(result.parameter_errors) == {"b2.mass_ratio"}
    alternative = result.diagnostics.engine.alternatives[-1]
    assert alternative.parameters == electrons.parameters
    assert "carrier types apart" in result.message


def test_the_better_carrier_type_wins_against_the_sign_of_the_seebeck_coefficient():
    run, start = _nested_run()
    fits = {"p": _found(start, -1000.0, 50.0), "n": _found(start, 3000.0, 1.0)}
    result = better_of_types(run.request, fits, "p")
    assert result.parameters["mu_300_k"] == 3000.0
    assert result.status == "converged"


def test_a_second_search_out_of_time_leaves_the_first_result_and_says_so(monkeypatch):
    run, start = _nested_run()

    def nested_fit(nested: _NestedRun) -> FitResult:
        if nested.keep_type is not None:
            assert nested.keep_type == "p"
            raise OutOfTimeError
        return _found(start, 3000.0)

    monkeypatch.setattr(nested_three_band_fit, "_nested_fit", nested_fit)
    monkeypatch.setattr(_NestedRun, "short_fit", lambda *_: None)
    result = registry.get("kpb").fit(run.request)
    assert result.parameters["mu_300_k"] == 3000.0
    assert "carrier type p did not finish" in result.message


def test_a_short_fit_is_compared_when_the_second_search_runs_out_of_time(monkeypatch):
    run, start = _nested_run()

    def nested_fit(nested: _NestedRun) -> FitResult:
        if nested.keep_type is not None:
            raise OutOfTimeError
        return _found(start, 3000.0, 500.0)

    short = _found(start, -1000.0, status="not_determined")
    monkeypatch.setattr(nested_three_band_fit, "_nested_fit", nested_fit)
    monkeypatch.setattr(_NestedRun, "short_fit", lambda *_: short)
    result = registry.get("kpb").fit(run.request)
    assert (result.parameters["mu_300_k"], result.status) == (-1000.0, "not_determined")
    assert "only a single fit of it was compared" in result.message


def test_a_second_search_without_a_result_is_said(monkeypatch):
    run, start = _nested_run()

    def nested_fit(nested: _NestedRun) -> FitResult:
        found = _found(start, 3000.0)
        return found if nested.keep_type is None else replace(found, status="failed")

    monkeypatch.setattr(nested_three_band_fit, "_nested_fit", nested_fit)
    monkeypatch.setattr(_NestedRun, "short_fit", lambda *_: None)
    result = registry.get("kpb").fit(run.request)
    assert result.parameters["mu_300_k"] == 3000.0
    assert "carrier type p had no result" in result.message


@pytest.mark.parametrize("side", [-0.005, 0.005])
def test_a_tie_at_equal_carriers_does_not_depend_on_rounding(side):
    run, start = _nested_run()
    middle = compensated_potential(registry.get("kpb").composition(STRUCTURES["kpb"], start))
    fits = {"n": _found(start, 3000.0), "p": _found(start, middle + side, 1.5)}
    result = better_of_types(run.request, fits, "n")
    assert result.status == "not_determined"
    assert len(result.diagnostics.engine.alternatives) == 1


def test_a_second_search_that_leaves_its_carrier_type_may_improve_the_first(monkeypatch):
    run, start = _nested_run()

    def nested_fit(nested: _NestedRun) -> FitResult:
        return _found(start, 3000.0, 1.0 if nested.keep_type is not None else 50.0)

    monkeypatch.setattr(nested_three_band_fit, "_nested_fit", nested_fit)
    monkeypatch.setattr(_NestedRun, "short_fit", lambda *_: None)
    result = registry.get("kpb").fit(run.request)
    assert result.diagnostics.engine.chi2 == 1.0
    assert result.diagnostics.engine.alternatives == ()


# μ(300 K) of n = p is −516 K. With 1 % scatter and few holes, S alone also fits electrons.
@pytest.mark.parametrize("mu, seed", [(-1187.0, None), (-816.2, 4)])
def test_a_nested_fit_finds_holes_whose_seebeck_coefficient_is_negative(mu, seed):
    """Light electrons outweigh heavier holes in S from 300 K up, although p > n."""
    structure = BandStructure(("cb", "vb"), (6, 4), ("parabolic", "kane"))
    truth = {
        "mu_300_k": mu,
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
    rng = np.random.default_rng(seed)
    scatter = 0.0 if seed is None else 0.01
    request = replace(
        _fit_request(
            "kpb", truth, start, held={"b2.weight", "kane_gap_ev"}, band_parameters_from="nested"
        ),
        band_structure=structure,
        measurements={
            q: Measurement(T, curves[name] * (1.0 + scatter * rng.standard_normal(len(T))))
            for q, name in KEYS.items()
        },
        wall_clock_limits=False,
    )
    result = registry.get("kpb").fit(request)
    for name in ("mu_300_k", "b2.edge_offset_k", "b2.mass_ratio"):
        assert result.parameters[name] == pytest.approx(
            truth[name], rel=0.02 if seed is None else 0.05
        )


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


@pytest.mark.parametrize("model_id, gap", [("spb", None), ("skb", 0.2)])
def test_a_one_band_fit_reports_the_level_at_0_k(model_id, gap):
    parameters = {"band_mass": -0.8, "A": 1e4} | ({} if gap is None else {"kane_gap_ev": gap})
    mu = band_filling.potential_at_fermi_energy(-400.0, -0.8, gap)
    request = FitRequest(fit_mode=f"{model_id}_s_rho", start={}, measurements={}, bounds={})
    model = registry.get(model_id)
    found = FitResult(parameters | {"mu_300_k": mu}, "converged")
    level = with_zero_kelvin_level(model, request, found).derived_mu_0_k
    assert level == pytest.approx(-400.0, rel=1e-8)
    failed = replace(found, status="failed")
    assert with_zero_kelvin_level(model, request, failed).derived_mu_0_k is None
    by_fermi = FitResult(parameters | {"fermi_energy": -400.0}, "converged")
    assert with_zero_kelvin_level(model, request, by_fermi).derived_mu_0_k is None


@pytest.mark.parametrize("slope, expected", [(0.0, 1500.0), (1e-4, None)])
def test_an_explicit_dpb_fit_reports_the_level_at_0_k(slope, expected):
    """n = p with a gap of 3000 K: the middle, unless the gap changes with temperature."""
    bands = ExplicitBands(
        "vb_cb",
        uses_chemical_potential=True,
        band_offset_slope_ev_per_k=slope,
    )
    request = FitRequest(
        fit_mode="dpb_s_rho", start={}, measurements={}, bounds={}, explicit_bands=bands
    )
    parameters = {"mass_ratio": 1.5, "band_offset_k": 3000.0, "m1": 1.0, "mu_300_k": 1400.0}
    found = FitResult(parameters, "converged", net_electron_density_per_m3=0.0)
    level = with_zero_kelvin_level(registry.get("dpb"), request, found).derived_mu_0_k
    assert level == (None if expected is None else pytest.approx(expected))


def test_a_level_that_cannot_be_found_does_not_cost_the_fit(caplog):
    request = FitRequest(fit_mode="spb_s_rho", start={}, measurements={}, bounds={})
    found = FitResult({"mu_300_k": -300.0}, "converged")
    assert with_zero_kelvin_level(registry.get("spb"), request, found) is found
    assert "spb_s_rho" in caplog.text

"""Nested TPB fit (`band_parameters_from="nested"`): one band, then bands 2 and 3 on grids."""

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.nested_grid import GAPS_EV, K_PER_EV, adaptive_grid, grid_window
from seeband_core.nested_three_band_fit import (
    NESTED_THREE_BAND_REFUSAL,
    Search,
    _Frame,
    _NestedRun,
)
from seeband_core.three_band_model import ThreeBandModel

MODEL = ThreeBandModel()
T = np.linspace(300.0, 750.0, 10)
# p-type: a light valence band 1 with E_F in it, a conduction band 0.65 eV above it (out of
# sight), and a heavy valence band 3 0.1 eV below band 1 (grid values), as in SnTe or PbSe.
STRUCTURE = BandStructure(("vb", "cb", "vb"), (4, 4, 12))
TRUTH = {
    "fermi_energy": -0.08 * K_PER_EV,
    "b2.edge_offset_k": 0.65 * K_PER_EV,
    "b3.edge_offset_k": -0.1 * K_PER_EV,
    "b1.mass_me": 0.2,
    "b2.mass_ratio": 1.0,
    "b3.mass_ratio": 4.0,
    "b2.weight": 1.0,
    "b3.weight": 1.0,
    "A": 5e4,
}
LIMIT_K = 34813.0
BOUNDS = {
    "fermi_energy": Bounds(-LIMIT_K, LIMIT_K),
    "b2.edge_offset_k": Bounds(-LIMIT_K, LIMIT_K),
    "b3.edge_offset_k": Bounds(-LIMIT_K, LIMIT_K),
    "b2.mass_ratio": Bounds(0.01, 100.0),
    "b3.mass_ratio": Bounds(0.01, 100.0),
    "b2.weight": Bounds(0.1, 10.0),
    "b3.weight": Bounds(0.1, 10.0),
    "A": Bounds(0.1, 1e7),
}
KEYS = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m", "hall": "hall_m3_per_c"}


def _request(truth=TRUTH, structure=STRUCTURE, **changes) -> FitRequest:
    mode = "tpb_s_rho"
    curves = MODEL.calculate(
        CurveRequest(
            mode, truth, float(T[0]), float(T[-1]), len(T), "acPh", band_structure=structure
        )
    ).curves
    data = {q: Measurement(T, curves[KEYS[q]]) for q in ("seebeck", "resistivity")}
    start = truth | {
        "fermi_energy": -100.0,
        "b2.edge_offset_k": 500.0,
        "b3.edge_offset_k": -500.0,
    }
    request = FitRequest(
        mode,
        data,
        start,
        dict(BOUNDS),
        "acPh",
        band_structure=structure,
        algorithm="fit-engine-v1",
        # m₁ is fixed in S + ρ; band 2's ratio and band 3's ratio are held to
        # keep the test's grids short: it is about the offsets and which bands are kept.
        held=frozenset({"b2.mass_ratio", "b3.mass_ratio"}),
        band_parameters_from="nested",
    )
    return dataclasses.replace(request, **changes)


def test_the_grids_find_the_heavy_band_and_leave_the_unseen_one_out():
    updates = []
    result = MODEL.fit(_request(), updates.append)
    assert result.status != "failed", result.message
    assert result.parameters["b3.edge_offset_k"] == pytest.approx(
        TRUTH["b3.edge_offset_k"], rel=1e-3
    )
    grid = result.diagnostics.engine.nested
    assert grid.bands_kept == (3,) and grid.bands == 3 and grid.bands_searched == (2, 3)
    assert grid.band_2_kept
    assert result.diagnostics.engine.band_parameters_from == "nested"
    # Band 2 is out of sight: not kept, so its place is not known and TPB is not needed.
    assert result.message.startswith("Band 2 does not lower the χ² of S")
    assert result.parameter_status["b2.edge_offset_k"] == "not_determined"
    assert result.parameter_status["b2.weight"] == "not_determined"
    assert result.status == "not_determined"
    # The search held the offsets, not the user: they are reported free.
    assert "b3.edge_offset_k" not in result.held and "b2.edge_offset_k" not in result.held
    low, high = grid.window["b3.edge_offset_k"]
    assert low <= TRUTH["b3.edge_offset_k"] <= high
    assert "b3.mass_ratio" not in grid.searched  # held by the user
    # The truth is a grid value, and on noise-free data the refinement stops just above it.
    assert grid.unrefined == ("b3.edge_offset_k",)
    assert updates[0].start.startswith("far ")
    assert all(u.stage is None for u in updates)
    grid_starts = [u.start for u in updates if u.start.startswith("grid ")]
    assert grid_starts[0].startswith("grid 1 ") and len(grid_starts) == grid.points


def test_a_band_left_on_its_grid_point_is_not_determined(monkeypatch):
    monkeypatch.setattr(_NestedRun, "refine", lambda *args: None)
    result = MODEL.fit(_request())
    grid = result.diagnostics.engine.nested
    assert grid.bands_kept == (3,) and grid.unrefined == ("b3.edge_offset_k",)
    assert result.parameter_status["b3.edge_offset_k"] == "not_determined"
    assert result.parameter_status["b3.mass_ratio"] == "held"
    # Both reasons, each for its own band.
    assert result.message.startswith("Band 2 does not lower the χ² of S")
    assert "No refinement confirmed the place of band 3" in result.message
    assert "b3.edge_offset_k" in grid.window


PLACES = {"b2.edge_offset_k", "b2.mass_ratio", "b3.edge_offset_k", "b3.mass_ratio"}


def _fit_at(chi2, held=()):
    objectives = {"seebeck": chi2}
    return SimpleNamespace(
        status="converged", diagnostics=SimpleNamespace(objectives=objectives), held=tuple(held)
    )


def _found(grid, refined=None):
    point = _fit_at(grid, PLACES)
    return Search([(0.0, 1.0, grid, point)], refined, [0.0], [1.0], set(), 1)


@pytest.mark.parametrize(
    ("again", "score", "held"),
    [
        # Band 2 is accepted on a grid point; the next search of band 3 refines both.
        ([_found(20.0, _fit_at(30.0)), _found(19.0, _fit_at(10.0)), _found(15.0)], 10.0, set()),
        # Band 2 is refined, and a later grid point of band 3 is worse: the refinement stays.
        ([_found(20.0, _fit_at(12.0)), _found(14.0)], 12.0, set()),
        # A later grid point is accepted over the refinement: nothing confirms the places.
        ([_found(20.0, _fit_at(12.0)), _found(5.0), _found(6.0)], 5.0, PLACES),
        # Two searches that tie within rounding: the refined fit is taken, whichever came first.
        ([_found(20.0, _fit_at(12.0)), _found(12.0 - 1e-9)], 12.0, set()),
        ([_found(20.0), _found(21.0, _fit_at(20.0 + 1e-9)), _found(22.0)], 20.0 + 1e-9, set()),
        # The last search only confirms the grid point it was given: the bands are settled.
        ([_found(20.0), _found(19.0), _found(21.0, _fit_at(19.0 + 1e-9))], 19.0 + 1e-9, set()),
    ],
)
def test_the_accepted_fit_says_which_places_a_refinement_confirmed(again, score, held):
    run = object.__new__(_NestedRun)
    run.frame, run.n_points = _Frame(("vb", "cb", "vb"), 0, False), 20
    run.structural, run.request = PLACES, SimpleNamespace(held=frozenset())
    later = iter(again)
    run.search = lambda *args: next(later)
    first = {1: _found(600.0), 2: _found(100.0, _fit_at(90.0, PLACES - {"b3.edge_offset_k"}))}
    placed = run.place_bands(first, _fit_at(1000.0, PLACES), 1000.0)
    assert sorted(placed.kept) == [1, 2]
    assert placed.chosen_score == score and set(placed.chosen.held) == held
    assert placed.settled


@pytest.mark.parametrize(
    ("edge", "moves", "stopped"),
    [
        (0.35, 0, False),
        (0.4, 0, True),  # an inner grid value, and no move left to look beyond it
        (0.4, 1, False),
        (0.8, 0, False),  # the end of the grid, a real edge
    ],
)
def test_a_refinement_stopped_on_a_side_of_its_cell_is_no_minimum(edge, moves, stopped):
    run = object.__new__(_NestedRun)
    run.frame, run.on_walls = _Frame(("vb", "cb"), 0, False), []
    ends = iter([(edge, 12.0), (0.45, 11.0)])

    def refine(*args):
        at, chi2 = next(ends)
        fit = _fit_at(chi2)
        fit.parameters = TRUTH | {"b2.edge_offset_k": at, "b2.mass_ratio": 1.5}
        return fit

    run.refine = refine
    centre = (0.8, 1.0) if edge == 0.8 else (0.2, 1.0)
    grids = [0.1, 0.2, 0.4, 0.8], [0.5, 1.0, 2.0]
    best = run.follow(_fit_at(20.0), centre, set(), set(), *grids, 1, None, [moves])
    assert [(fit is best, bands) for fit, bands in run.on_walls] == [(True, {1})] * stopped


def test_an_anchor_other_than_band_1_with_a_held_offset_falls_back_to_the_two_step_fit():
    # n-type data with band 1 a valence band: the conduction band 2 is the anchor, and a held
    # offset of band 3 would tie band 1 and band 3 together.
    structure = BandStructure(("vb", "cb", "cb"), (1, 1, 1))
    truth = TRUTH | {
        "fermi_energy": 0.5 * K_PER_EV,
        "b2.edge_offset_k": 0.4 * K_PER_EV,
        "b3.edge_offset_k": 1.5 * K_PER_EV,
    }
    request = _request(truth, structure)
    request = dataclasses.replace(
        request,
        start=dict(truth),
        held=request.held | {"b3.edge_offset_k"},
        bounds={k: v for k, v in request.bounds.items() if k != "b3.edge_offset_k"},
    )
    result = MODEL.fit(request)
    assert result.status != "failed", result.message
    engine = result.diagnostics.engine
    assert engine.band_parameters_from == "seebeck" and engine.nested is None


def test_s_only_refuses_it():
    request = _request()
    request = dataclasses.replace(
        request,
        fit_mode="tpb_s",
        measurements={"seebeck": request.measurements["seebeck"]},
        bounds={k: v for k, v in request.bounds.items() if not k.endswith("weight") and k != "A"},
        held=frozenset(),
    )
    with pytest.raises(ValueError, match=NESTED_THREE_BAND_REFUSAL[:20]):
        MODEL.fit(request)


def test_a_refined_value_at_a_grid_end_within_rounding_reaches_it():
    grid = [0.1, 1.0, 10.0]
    window, opened, bracketed = grid_window(grid, [1.0, 9.99999999])
    assert window == (0.1, 10.0) and opened == (False, True) and not bracketed
    window, opened, bracketed = grid_window(grid, [1.0, 9.9])
    assert opened == (False, False) and bracketed


def test_a_majority_band_other_than_band_1_anchors_the_grids():
    # n-type data with band 1 a valence band 0.45 eV below the conduction band 2, which holds the
    # electrons, and a second conduction band 0.1 eV above band 2 (grid values from band 2).
    structure = BandStructure(("vb", "cb", "cb"), (1, 1, 1))
    truth = TRUTH | {
        "fermi_energy": 0.5 * K_PER_EV,
        "b2.edge_offset_k": 0.45 * K_PER_EV,
        "b3.edge_offset_k": 0.55 * K_PER_EV,
        "b1.mass_me": 0.5,
        "b2.mass_ratio": 1.0,
        "b3.mass_ratio": 2.0,
    }
    request = _request(truth, structure, held=frozenset())
    # Band 2 is the conduction band nearest the gap at the start, so it anchors the grids.
    start = TRUTH | {
        "b1.mass_me": 0.5,
        "fermi_energy": 0.4 * K_PER_EV,
        "b2.edge_offset_k": 0.3 * K_PER_EV,
        "b3.edge_offset_k": 0.7 * K_PER_EV,
    }
    request = dataclasses.replace(request, start=start)
    result = MODEL.fit(request)
    assert result.status != "failed", result.message
    grid = result.diagnostics.engine.nested
    assert 3 in grid.bands_kept
    # Band 3 is placed from band 2 and reported from band 1. The two conduction bands have one
    # valley each, so which of them anchors is a labelling: the upper band lies 0.1 eV above the
    # lower one with twice its mass, whichever band number it carries (S and ρ do not see m₁).
    p = result.parameters
    lower, upper = sorted(((p["b2.edge_offset_k"], 2), (p["b3.edge_offset_k"], 3)))
    assert upper[0] - lower[0] == pytest.approx(0.1 * K_PER_EV, rel=1e-2)
    assert p[f"b{upper[1]}.mass_ratio"] / p[f"b{lower[1]}.mass_ratio"] == pytest.approx(
        2.0, rel=1e-2
    )
    # Band 1 is not kept, so what TPB measures from band 1 rests on its placeholder.
    assert grid.bands_kept == (3,) and grid.bands_searched == (1, 3)
    for name in ("fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k", "b3.mass_ratio", "A"):
        assert result.parameter_status[name] == "not_determined", name


def test_a_gap_is_measured_from_the_placed_edge_nearest_it():
    # Band 3, a valence band, sits 0.2 eV above the anchor (band 1): the conduction band's gaps
    # start from band 3's edge, so no grid point puts it inside the valence bands.
    frame = _Frame(("vb", "cb", "vb"), 0, False)
    layout = {0: (0.0, 1.0), 1: (2 * K_PER_EV, 1.0), 2: (0.2 * K_PER_EV, 1.0)}
    edges = frame.grid(1, layout, set())
    assert edges[0] == pytest.approx((0.2 + GAPS_EV[0]) * K_PER_EV)
    assert frame.overlap(layout | {1: (0.1 * K_PER_EV, 1.0)}, set())
    assert not frame.overlap(layout | {1: (0.1 * K_PER_EV, 1.0)}, {2})


def test_a_score_that_is_not_finite_counts_as_a_failed_point():
    table = np.array([[3.0, 2.0, 5.0], [4.0, 1.0, 6.0], [7.0, 8.0, 9.0]])

    def with_failure(failure: float):
        return adaptive_grid(3, 3, lambda i, j: failure if (i, j) == (2, 2) else table[i, j], 9)

    assert with_failure(float("nan")) == with_failure(float("inf"))


def test_a_choice_on_a_grid_point_within_rounding_is_bounded_by_its_neighbours():
    grid = [-0.45, -0.3, -0.2, -0.1]
    window, opened, bracketed = grid_window(grid, [-0.3 * (1 + 1e-15)])
    assert window == (-0.45, -0.2) and opened == (False, False) and bracketed

"""Nested TPB fit (`band_parameters_from="nested"`): one band, then bands 2 and 3 on grids."""

import dataclasses
import math

import numpy as np
import pytest
from seeband_core.bounded_fit import broken_limits
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    FitResult,
    Measurement,
)
from seeband_core.nested_grid import K_PER_EV, WIDE_GAPS_EV, adaptive_grid, grid_window
from seeband_core.nested_three_band_fit import (
    HELD_FROM_BAND_1,
    NESTED_THREE_BAND_REFUSAL,
    NOT_INSIDE_BOUNDS,
    Search,
    _cell,
    _connected,
    _cut,
    _Frame,
    _NestedRun,
    _Placed,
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
    assert updates[0].start.startswith("far ")
    assert all(u.stage is None for u in updates)
    grid_starts = [u.start for u in updates if u.start.startswith("grid ")]
    assert grid_starts[0].startswith("grid 1 ") and len(grid_starts) == grid.points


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
    # The change of method is said, with its reason.
    assert HELD_FROM_BAND_1 in result.message
    assert "so the bands were not searched on a grid" in result.message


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
    # Within the default bounds a band 3 with 222 times the mass of band 2 fits S as well.
    ratios = {name: Bounds(0.3, 3.0) for name in ("b2.mass_ratio", "b3.mass_ratio")}
    request = dataclasses.replace(request, start=start, bounds=dict(request.bounds) | ratios)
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
    # start from band 3's edge, and its overlaps are with band 3.
    frame = _Frame(("vb", "cb", "vb"), 0, False)
    layout = {0: (0.0, 1.0), 1: (2 * K_PER_EV, 1.0), 2: (0.2 * K_PER_EV, 1.0)}
    edges = frame.grid(1, layout, set())
    assert edges == pytest.approx([(0.2 + gap) * K_PER_EV for gap in WIDE_GAPS_EV])


def test_a_score_that_is_not_finite_counts_as_a_failed_point():
    table = np.array([[3.0, 2.0, 5.0], [4.0, 1.0, 6.0], [7.0, 8.0, 9.0]])

    def with_failure(failure: float):
        return adaptive_grid(3, 3, lambda i, j: failure if (i, j) == (2, 2) else table[i, j], 9)

    assert with_failure(float("nan")) == with_failure(float("inf"))


def test_a_choice_on_a_grid_point_within_rounding_is_bounded_by_its_neighbours():
    grid = [-0.45, -0.3, -0.2, -0.1]
    window, opened, bracketed = grid_window(grid, [-0.3 * (1 + 1e-15)])
    assert window == (-0.45, -0.2) and opened == (False, False) and bracketed


@pytest.mark.parametrize(
    "limits, expected",
    [
        ((-9.0, 9.0), [9.0, 3.0, 2.0, 1.0, -9.0]),  # bounds past the grid are searched too
        ((1.5, 9.0), [9.0, 3.0, 2.0, 1.5]),
        ((-math.inf, math.inf), [3.0, 2.0, 1.0]),
        ((1.0, 2.0), [2.0, 1.0]),
        ((2.2, 2.4), [2.4, 2.2]),  # no node inside
        ((5.0, 6.0), [6.0, 5.0]),
        ((2.0, 1.0), [3.0]),  # no place at all: one node, which `within_bounds` refuses
    ],
)
def test_the_grid_ends_on_the_users_bounds_and_is_never_empty(limits, expected):
    assert _cut([3.0, 2.0, 1.0], limits) == expected


def _nested(structure, anchor, n_type, **bounds_ev):
    names = {"level": "fermi_energy", "b2": "b2.edge_offset_k", "b3": "b3.edge_offset_k"}
    bounds = dict(BOUNDS) | {
        names[k]: Bounds(low * K_PER_EV, high * K_PER_EV) for k, (low, high) in bounds_ev.items()
    }
    request = _request(structure=structure, held=frozenset(), bounds=bounds)
    structural = {n for n in BOUNDS if n.endswith(("edge_offset_k", "mass_ratio"))}
    frame = _Frame(structure.types, anchor, n_type)
    return _NestedRun(request, lambda *_: None, None, frame, structural)


def test_unneeded_bands_go_as_far_as_the_bounds_let_them():
    run = _nested(STRUCTURE, 0, False, b2=(0.1, 0.4), b3=(-0.3, 0.0))
    far = TRUTH | {"b2.edge_offset_k": 2 * K_PER_EV, "b3.edge_offset_k": -2 * K_PER_EV}
    inside = run.nearest_inside(far, [1, 2])
    assert inside["b2.edge_offset_k"] == pytest.approx(0.4 * K_PER_EV)
    assert inside["b3.edge_offset_k"] == pytest.approx(-0.3 * K_PER_EV)
    assert inside["fermi_energy"] == far["fermi_energy"]
    assert not broken_limits(run.request, inside)


@pytest.mark.parametrize(
    "bounds, gap_ev",
    [
        ({"b2": (0.1, 0.4)}, 0.4),
        # E_F lies 0.05 eV inside band 2, so its bound, less 0.1 eV of room, keeps band 1 nearer.
        ({"level": (-1.0, 1.0)}, 0.85),
        # Band 3 is kept 0.1 eV above band 2, and its bound holds band 1 as well.
        ({"b3": (0.2, 0.7)}, 0.6),
        # No room left for E_F under its bound: band 1 goes as near as band 2's bound allows.
        ({"b2": (0.8, 1.6), "level": (0.0, 0.9)}, 0.8),
    ],
)
def test_an_unneeded_band_1_keeps_what_is_measured_from_it_inside_the_bounds(bounds, gap_ev):
    run = _nested(BandStructure(("vb", "cb", "cb"), (1, 1, 1)), 1, True, **bounds)
    far = TRUTH | {
        "fermi_energy": 2.05 * K_PER_EV,
        "b2.edge_offset_k": 2.0 * K_PER_EV,
        "b3.edge_offset_k": 2.1 * K_PER_EV,
    }
    inside = run.nearest_inside(far, [0])
    assert inside["b2.edge_offset_k"] == pytest.approx(gap_ev * K_PER_EV)
    # The bands the data need and the level keep their places from each other.
    for name, from_band_2 in (("b3.edge_offset_k", 0.1), ("fermi_energy", 0.05)):
        assert inside[name] - inside["b2.edge_offset_k"] == pytest.approx(from_band_2 * K_PER_EV)
    assert not broken_limits(run.request, inside)


@pytest.mark.parametrize("high, b2_ev, b3_ev", [(1.8, 0.9, 1.8), (1.6, 0.8, 1.6), (3.0, 1.5, 3.0)])
def test_two_unneeded_bands_share_the_room_the_bounds_leave(high, b2_ev, b3_ev):
    # Band 1 and band 3 lie on two sides of the majority band 2, and both offsets are measured
    # from band 1: moved alone, band 1 left band 3 on band 2.
    structure = BandStructure(("vb", "cb", "cb"), (1, 1, 1))
    run = _nested(structure, 1, True, b2=(0.1, 3.0), b3=(0.1, high))
    far = TRUTH | {
        "fermi_energy": 2.05 * K_PER_EV,
        "b2.edge_offset_k": 2.0 * K_PER_EV,
        "b3.edge_offset_k": 4.0 * K_PER_EV,
    }
    inside = run.nearest_inside(far, [0, 2])
    assert inside["b2.edge_offset_k"] == pytest.approx(b2_ev * K_PER_EV)
    assert inside["b3.edge_offset_k"] == pytest.approx(b3_ev * K_PER_EV)
    assert not run.in_sight(inside, [0, 2])


def test_a_band_beside_the_majority_band_is_in_sight():
    run = _nested(STRUCTURE, 0, False)
    # 12 valleys against 4; at 750 K a band 20 times as heavy is seen from further away.
    for offset_ev, mass_ratio, seen in (
        (-0.1, 1.0, True),
        (-0.5, 1.0, False),
        (-0.5, 20.0, True),
        (-0.9, 20.0, False),
    ):
        near = TRUTH | {"b3.edge_offset_k": offset_ev * K_PER_EV, "b3.mass_ratio": mass_ratio}
        assert run.in_sight(near, [1, 2]) == seen


def test_bands_that_cannot_be_fitted_inside_the_bounds_fail_there(monkeypatch):
    def refuse(*_):
        raise ValueError("no start")

    run = _nested(STRUCTURE, 0, False, b2=(0.1, 0.4))
    monkeypatch.setattr(run, "run", refuse)
    far = TRUTH | {"b2.edge_offset_k": 2 * K_PER_EV, "b3.edge_offset_k": -2 * K_PER_EV}
    placed = _Placed([], {}, True, FitResult(far, "converged"), 10.0, 5.0)
    run.place_inside(placed, {})
    assert placed.chosen.status == "failed" and placed.chosen.message == NOT_INSIDE_BOUNDS
    assert run.message(placed, []) == NOT_INSIDE_BOUNDS
    assert not broken_limits(run.request, placed.chosen.parameters)


def test_an_unneeded_band_its_bounds_hold_in_sight_is_said_so():
    # Band 2 is not needed (0.65 eV away), but its bounds allow at most 0.2 eV.
    bounds = dict(BOUNDS) | {"b2.edge_offset_k": Bounds(0.1 * K_PER_EV, 0.2 * K_PER_EV)}
    request = _request(bounds=bounds, wall_clock_limits=False)
    request = dataclasses.replace(
        request, start=dict(request.start) | {"b2.edge_offset_k": 0.15 * K_PER_EV}
    )
    result = MODEL.fit(request)
    assert result.status == "not_determined"
    assert result.message.startswith("Band 2 is not needed, but its bounds keep it close enough")
    assert not broken_limits(request, result.parameters)
    reason = result.diagnostics.engine.nested.open_reason
    assert reason.reason == "bounds_hold_band" and reason.bands == (2,)
    # Band 3's place was found beside a band 2 the data do not have.
    assert result.parameter_status["b3.edge_offset_k"] == "not_determined"


def test_a_window_with_a_separate_valley_is_not_one_region():
    edges, ratios = [0.0, 1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 4.0]
    found = Search([], None, edges, ratios, set(), 0)
    cell = _cell(found, (0.5, 1.5))
    assert cell == {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert _cell(found, (1.0, 4.0)) == {(1, 2)}
    assert _connected(set(), cell)
    assert _connected({(1, 1), (2, 2), (3, 2)}, cell)
    assert not _connected({(1, 1), (3, 2)}, cell)


def test_a_missing_ratio_bound_puts_no_zero_on_the_grid():
    # Band 1 placed from band 2: its ratio is the inverse of band 2's, here without bounds.
    structure = BandStructure(("vb", "cb", "cb"), (1, 1, 1))
    run = _nested(structure, 1, True)
    run.request = dataclasses.replace(run.request, bounds={})
    layout = {0: (-2 * K_PER_EV, 1.0), 1: (0.0, 1.0), 2: (2 * K_PER_EV, 1.0)}
    assert min(run.grids(0, layout, {0, 2})[1]) > 0


def test_a_band_behind_a_kept_majority_band_is_out_of_sight():
    # Band 2, kept, lies 2 eV above band 1 and holds the holes; band 3 is 2.2 eV below its edge.
    run = _nested(BandStructure(("vb", "vb", "vb"), (4, 4, 4)), 0, False)
    values = TRUTH | {
        "b2.edge_offset_k": 2.0 * K_PER_EV,
        "b3.edge_offset_k": -0.2 * K_PER_EV,
        "b2.mass_ratio": 1.0,
        "b3.mass_ratio": 1.0,
        "fermi_energy": 2.2 * K_PER_EV,
    }
    assert not run.in_sight(values, [2])

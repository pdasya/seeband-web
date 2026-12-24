"""Nested explicit DPB fit (`band_parameters_from="nested"`): one band, then a band 2 grid."""

import dataclasses
from types import SimpleNamespace

import numpy as np
import pytest
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.nested_band_fit import NESTED_REFUSAL
from seeband_core.nested_grid import K_PER_EV, place_status, refinement_stands

T = np.linspace(300.0, 700.0, 9)
VB_CB = ExplicitBands("vb_cb")
# p-type, the conduction band 0.2 eV above the valence band edge (a grid value), so the hole
# band holds the carriers and the electrons start to count at the top of the window.
TRUTH = {
    "mass_ratio": 2.0,
    "band_offset_k": 0.2 * K_PER_EV,
    "fermi_energy": -300.0,
    "A": 3e4,
    "B": 1.0,
    "m1": 1.0,
    "F": 1000.0,
    "G": 1.0,
}
BOUNDS = {
    "mass_ratio": Bounds(0.01, 100.0),
    "band_offset_k": Bounds(-34813.0, 34813.0),
    "fermi_energy": Bounds(-34813.0, 34813.0),
    "A": Bounds(0.1, 1e7),
    "B": Bounds(0.1, 10.0),
}


def _request(truth: dict, **changes) -> FitRequest:
    mode = "dpb_s_rho_rh"
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest(
                mode, truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
            )
        )
        .curves
    )
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity", "hall")}
    # The ratio is held to keep the grid to one row of offsets: the test is about the offset.
    start = truth | {"band_offset_k": 1000.0, "fermi_energy": -100.0}
    request = FitRequest(
        mode,
        data,
        start,
        dict(BOUNDS),
        "acPh",
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        held=frozenset({"m1", "mass_ratio"}),
        band_parameters_from="nested",
    )
    return dataclasses.replace(request, **changes)


def test_the_grid_finds_the_gap_of_a_known_answer():
    updates = []
    result = registry.get("dpb").fit(_request(TRUTH), updates.append)
    assert result.status != "failed", result.message
    assert result.parameters["band_offset_k"] == pytest.approx(TRUTH["band_offset_k"])
    assert result.parameter_status["band_offset_k"] == "estimated"
    # The grid holds the offset at each point; the answer does not report it held.
    assert "band_offset_k" not in result.held
    assert "band 2 kept" in result.diagnostics.termination
    engine = result.diagnostics.engine
    assert engine.band_parameters_from == "nested"
    assert "band_offset_k" in engine.conditional_on
    grid = engine.nested
    assert grid.band_2_kept and grid.points >= 2 and grid.refined >= 1
    assert grid.chi2_chosen < grid.chi2_far - grid.chi2_threshold
    low, high = grid.window["band_offset_k"]
    assert low <= TRUTH["band_offset_k"] <= high
    assert "mass_ratio" not in grid.searched  # held by the user
    # A refinement that returns to the grid value it started from still confirms it.
    assert grid.unrefined == ()
    # One event for the far fit, then one for each grid point numbered from 1, each naming it.
    assert len(updates) >= 2
    assert all(u.stage is None for u in updates)
    assert updates[0].start.startswith("far ")
    grid_starts = [u.start for u in updates if u.start.startswith("grid ")]
    assert grid_starts[0].startswith("grid 1 ")
    assert len(grid_starts) == grid.points


def test_a_grid_point_no_refinement_confirmed_is_not_determined(monkeypatch):
    import seeband_core.nested_band_fit as nested

    refined = registry.get("dpb").fit(_request(TRUTH))
    monkeypatch.setattr(nested._NestedDpbRun, "refine_once", lambda *args: None)
    result = registry.get("dpb").fit(_request(TRUTH))
    assert refined.status == "converged" and result.status == "not_determined"
    assert result.parameter_status["band_offset_k"] == "not_determined"
    # What the user held stays held, and is no part of the search.
    assert result.parameter_status["mass_ratio"] == "held"
    assert "band_offset_k" not in result.parameter_errors
    grid = result.diagnostics.engine.nested
    assert grid.unrefined == ("band_offset_k",) and grid.refined == 0
    # The window of the grid is kept: it says where the χ² is as low.
    assert grid.window == refined.diagnostics.engine.nested.window
    assert "No refinement confirmed the place of band 2" in result.message
    assert "no refinement confirmed the choice" in result.diagnostics.termination


def test_a_band_2_out_of_reach_is_not_kept():
    far = TRUTH | {"band_offset_k": 1.6 * K_PER_EV}
    result = registry.get("dpb").fit(_request(far))
    assert result.message.startswith("Band 2 does not lower the χ² of S")
    assert result.parameter_status["band_offset_k"] == "not_determined"
    assert result.status != "converged"
    assert "band 2 not needed" in result.diagnostics.termination
    grid = result.diagnostics.engine.nested
    assert not grid.band_2_kept and grid.window == {}
    # The band is not needed, which is another reason than an unconfirmed place.
    assert grid.unrefined == () and "no refinement" not in result.message


def test_the_legacy_algorithm_refuses_it():
    request = dataclasses.replace(_request(TRUTH), algorithm="verified-sequential-v2")
    with pytest.raises(ValueError, match="nested band fit"):
        registry.get("dpb").fit(request)


def test_spb_refuses_it():
    spb = registry.get("spb")
    data = _request(TRUTH).measurements
    request = FitRequest(
        "spb_s_rho",
        {q: data[q] for q in ("seebeck", "resistivity")},
        {"band_mass": -1.0, "fermi_energy": -300.0, "A": 3e4, "F": 1000.0},
        {},
        "acPh",
        algorithm="fit-engine-v1",
        band_parameters_from="nested",
    )
    with pytest.raises(ValueError, match=NESTED_REFUSAL[:20]):
        spb.fit(request)


def test_the_grid_takes_the_carrier_type_the_engine_pins():
    """With the user's carrier type given, the far fit and the grid start on that side too."""
    request = _request(TRUTH, explicit_bands=ExplicitBands("vb_cb", carrier_type="p"))
    result = registry.get("dpb").fit(request)
    grid = result.diagnostics.engine.nested
    assert grid.band_2_kept
    low, high = grid.window["band_offset_k"]
    assert low <= TRUTH["band_offset_k"] <= high


def _demo_request() -> FitRequest:
    from seeband_core.demo_dataset import load_demo_dataset

    demo = load_demo_dataset()
    start = {
        "mass_ratio": 1.0,
        "band_offset_k": 1000.0,
        "fermi_energy": -150.0,
        "A": 4e4,
        "B": 1.0,
        "m1": 1.4,
        "F": 1000.0,
        "G": 1.0,
    }
    bounds = dict(BOUNDS) | {
        "mass_ratio": Bounds(0.01, 5.0),
        "band_offset_k": Bounds(0.0, 0.2 * K_PER_EV),
        "m1": Bounds(0.01, 100.0),
    }
    return FitRequest(
        "dpb_s_rho_rh",
        dict(demo.measurements),
        start,
        bounds,
        "acPh",
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        band_parameters_from="nested",
    )


def test_a_refinement_follows_a_valley_past_its_grid_cell():
    # The demo data: low noise, a gap of 0.069 eV and a ratio of 1.2, between grid values. The
    # χ² valley is narrower than a grid step, so the best grid valley lies in a cell next to the
    # one that holds the minimum, and its refinement stops on a side of that cell.
    from seeband_core.demo_dataset import load_demo_dataset

    truth = load_demo_dataset().true_parameters
    result = registry.get("dpb").fit(_demo_request())
    assert result.status == "converged", result.message
    assert result.parameters["mass_ratio"] == pytest.approx(truth["m_eff"], rel=0.02)
    assert result.parameters["band_offset_k"] == pytest.approx(truth["band_gap"], rel=0.02)
    assert result.parameters["B"] == pytest.approx(truth["B"], rel=0.02)
    assert result.parameters["m1"] == pytest.approx(truth["m1"], rel=0.02)


@pytest.mark.parametrize("level", ["fermi_energy", "mu_300_k"])
def test_a_refinement_that_ends_worse_than_its_grid_point_moves_on_to_the_next_point(level):
    # The demo data, S + ρ with the app's bounds. The best grid point (0.1 eV x 4) rests on B at its
    # bound, and its refinement, which starts at equal weights, ends far above it. From μ(300 K) the
    # fit used to return that point, with a χ² of S of 149; the minimum is next to 0.1 eV x 2.
    from seeband_core.demo_dataset import load_demo_dataset

    demo = load_demo_dataset()
    start = {
        "mass_ratio": 1.2,
        "band_offset_k": 800.0,
        level: {"fermi_energy": -150.0, "mu_300_k": 200.0}[level],
        "A": 6e4,
        "B": 1.0,
        "C": 1.0,
        "D": 1.0,
        "m1": 1.4,
        "F": 1000.0,
        "G": 1.0,
    }
    bounds = dict(BOUNDS)
    bounds[level] = bounds.pop("fermi_energy")
    request = FitRequest(
        "dpb_s_rho",
        {q: demo.measurements[q] for q in ("seebeck", "resistivity")},
        start,
        bounds,
        "acPh",
        explicit_bands=ExplicitBands("vb_cb", uses_chemical_potential=level == "mu_300_k"),
        algorithm="fit-engine-v1",
        band_parameters_from="nested",
        wall_clock_limits=False,
    )
    result = registry.get("dpb").fit(request)
    truth = demo.true_parameters
    if level == "mu_300_k":
        # The first refinement and the next point's: without the second this tests nothing.
        assert result.diagnostics.engine.nested.refined == 2
    assert result.status == "converged", result.message
    assert result.parameters["mass_ratio"] == pytest.approx(truth["m_eff"], rel=0.02)
    assert result.parameters["band_offset_k"] == pytest.approx(truth["band_gap"], rel=0.02)
    assert result.parameters["B"] == pytest.approx(truth["B"], rel=0.02)


def _scored(chi2: float) -> SimpleNamespace:
    objectives = {"seebeck": chi2}
    return SimpleNamespace(
        status="converged", diagnostics=SimpleNamespace(objectives=objectives), parameters={}
    )


@pytest.mark.parametrize(
    ("score", "status", "stands"),
    [
        (99.0, "budget_reached", True),
        (100.0, "converged", True),
        (100.00005, "converged", True),
        (100.00005, "not_determined", True),
        (100.00005, "budget_reached", False),
        (100.01, "converged", False),
    ],
)
def test_a_refinement_stands_where_it_ends_no_higher_than_the_grid(score, status, stands):
    refined = _scored(score)
    refined.status = status
    assert refinement_stands(refined, 100.0) is stands


@pytest.mark.parametrize(
    ("status", "bracketed", "refined", "expected"),
    [
        ("converged", True, True, "estimated"),
        ("not_determined", True, True, "estimated"),
        # A refinement cut short found no minimum, so its place is not assessed.
        ("budget_reached", True, True, "not_assessed"),
        ("stalled", True, True, "not_assessed"),
        ("converged", False, True, "not_determined"),
        ("converged", True, False, "not_determined"),
        ("budget_reached", True, False, "not_determined"),
    ],
)
def test_the_status_of_a_place_needs_a_window_and_a_refinement(
    status, bracketed, refined, expected
):
    result = SimpleNamespace(status=status)
    assert place_status(result, bracketed=bracketed, refined=refined) == expected


@pytest.mark.parametrize(
    ("ends", "tried", "kept"),
    [
        # χ² of S of each point's refinement by its offset, None for one that failed.
        ({2.0: 90.0, 3.0: 5.0, 4.0: 1.0}, [2.0, 3.0], 5.0),
        ({2.0: None, 3.0: 101.0, 4.0: 100.0}, [2.0, 3.0, 4.0], None),
    ],
)
def test_the_next_grid_points_are_refined_best_first_until_one_is_better(ends, tried, kept):
    import seeband_core.nested_band_fit as nested

    run = object.__new__(nested._NestedDpbRun)
    run.moves_left = 0
    refined = []

    def refine(point, offset, ratio):
        assert run.moves_left == nested.REFINE_MOVES
        run.moves_left = 0
        refined.append(offset)
        return None if ends[offset] is None else _scored(ends[offset])

    run.refine, run.report = refine, lambda *args: None
    # The best point, 80, is refined already. Of the rest, 5.0 is past the cap of three points and
    # 6.0 outside the window of 80 + 3·4·(80/20) = 128.
    scores = {1.0: 80.0, 5.0: 120.0, 3.0: 100.0, 2.0: 90.0, 4.0: 110.0, 6.0: 200.0}
    by_point = {(int(offset), 0): score for offset, score in scores.items()}
    others = {
        (int(offset), 0): (offset, 1.0, score, _scored(score))
        for offset, score in scores.items()
        if offset != 1.0
    }
    found, count = run.refine_next_points(by_point, others, 80.0, 20)
    assert refined == tried
    assert count == sum(ends[offset] is not None for offset in tried)
    assert (None if found is None else nested.grid_score(found)) == kept


def test_a_minimum_left_on_a_cell_side_is_not_determined(monkeypatch):
    # With no moves, the demo's refinement stops on the side of its grid cell (0.06 eV x 2):
    # that is not a minimum, so the offset and the ratio are not determined.
    import seeband_core.nested_band_fit as nested

    monkeypatch.setattr(nested, "REFINE_MOVES", 0)
    result = registry.get("dpb").fit(_demo_request())
    assert result.parameter_status["band_offset_k"] == "not_determined"
    assert result.parameter_status["mass_ratio"] == "not_determined"
    assert result.status == "not_determined"


def test_two_conduction_bands_take_n_type_whatever_the_sign_of_s():
    # p-type S (a valence band holds the holes) fitted with two conduction bands: no layout of
    # the model can follow it, and the fit must say so with a poor fit, not fail inside the far
    # fit by putting E_F below both conduction bands.
    # The start keeps E_F = -100 K, below both conduction bands, as a user could leave it.
    request = _request(TRUTH, explicit_bands=ExplicitBands("cb_cb"))
    result = registry.get("dpb").fit(request, None)
    assert result.status != "failed", result.message
    assert result.diagnostics.engine.band_parameters_from == "nested"
    # The far fit and the grid ran: some band 2 layouts were scored.
    assert result.diagnostics.engine.nested.points > 0


# A small-gap p-type semiconductor whose S bends over with bipolar electrons inside the window
# (synthetic set SY_04 of the 2026-12-16 wide check): one band cannot follow S, and its far fit
# ends with E_F on a bound.
BIPOLAR = {
    "mass_ratio": 0.71,
    "band_offset_k": 777.0,
    "fermi_energy": -303.6,
    "A": 33874.8,
    "B": 1.0,
    "m1": 0.3415,
    "F": 1000.0,
    "G": 1.0,
}


def test_a_far_fit_on_a_bound_also_seeds_the_grid_from_the_start():
    t = np.linspace(50.0, 800.0, 16)
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest("dpb_s_rho_rh", BIPOLAR, 50.0, 800.0, len(t), "acPh", explicit_bands=VB_CB)
        )
        .curves
    )
    data = {q: Measurement(t, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity", "hall")}
    start = BIPOLAR | {"band_offset_k": 1000.0, "fermi_energy": -100.0, "A": 4e4, "m1": 1.0}
    request = FitRequest(
        "dpb_s_rho_rh",
        data,
        start,
        dict(BOUNDS) | {"m1": Bounds(0.01, 100.0)},
        "acPh",
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        held=frozenset({"mass_ratio"}),
        band_parameters_from="nested",
    )
    result = registry.get("dpb").fit(request, None)
    assert "grid points also started from the start values" in result.diagnostics.termination
    assert "band 2 kept" in result.diagnostics.termination
    assert result.parameters["band_offset_k"] == pytest.approx(BIPOLAR["band_offset_k"], rel=0.02)
    assert result.parameters["m1"] == pytest.approx(BIPOLAR["m1"], rel=0.02)

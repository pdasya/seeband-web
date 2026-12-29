"""Nested KPB fit (`band_parameters_from="nested"`): the anchor band, then the other on a grid."""

import dataclasses

import numpy as np
import pytest
from seeband_core.bounded_fit import broken_limits, fit_within_bounds
from seeband_core.kane_parabolic_model import KaneParabolicModel
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.nested_grid import K_PER_EV
from seeband_core.nested_three_band_fit import NESTED_KANE_PARABOLIC_REFUSAL

MODEL = KaneParabolicModel()
T = np.linspace(300.0, 750.0, 10)
# p-type: a Kane valence band 1 (L, four valleys) with E_F in it and a heavier parabolic valence
# band 2 (Σ, twelve valleys) 0.1 eV below it, a grid value, as in p-PbTe.
STRUCTURE = BandStructure(("vb", "vb"), (4, 12), ("kane", "parabolic"))
TRUTH = {
    "fermi_energy": -0.05 * K_PER_EV,
    "b2.edge_offset_k": -0.1 * K_PER_EV,
    "b1.mass_me": 0.2,
    "b2.mass_ratio": 4.0,
    "b2.weight": 1.0,
    "A": 5e4,
    "kane_gap_ev": 0.3,
}
LIMIT_K = 34813.0
BOUNDS = {
    "fermi_energy": Bounds(-LIMIT_K, LIMIT_K),
    "b2.edge_offset_k": Bounds(-LIMIT_K, LIMIT_K),
    "b2.mass_ratio": Bounds(0.01, 100.0),
    "b2.weight": Bounds(0.1, 10.0),
    "A": Bounds(1e3, 1e7),
    "kane_gap_ev": Bounds(0.02, 5.0),
}
KEYS = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}


def _request(truth=TRUTH, structure=STRUCTURE, **changes) -> FitRequest:
    mode = "kpb_s_rho"
    curves = MODEL.calculate(
        CurveRequest(
            mode, truth, float(T[0]), float(T[-1]), len(T), "acPh", band_structure=structure
        )
    ).curves
    data = {q: Measurement(T, curves[key]) for q, key in KEYS.items()}
    start = truth | {
        "fermi_energy": 100.0 if truth["fermi_energy"] > 0 else -100.0,
        "b2.edge_offset_k": 500.0,
    }
    request = FitRequest(
        mode,
        data,
        start,
        {k: v for k, v in BOUNDS.items() if k != "kane_gap_ev"},
        "acPh",
        band_structure=structure,
        algorithm="fit-engine-v1",
        # m₁ is fixed in S + ρ and E_K held, as by default; band 2's ratio is held to keep the
        # test's grid short: it is about the offset and whether band 2 is kept.
        held=frozenset({"b2.mass_ratio", "kane_gap_ev"}),
        band_parameters_from="nested",
    )
    return dataclasses.replace(request, **changes)


def test_the_grid_places_the_heavy_band_beside_the_kane_band():
    updates = []
    result = MODEL.fit(_request(), updates.append)
    assert result.status != "failed", result.message
    assert result.parameters["b2.edge_offset_k"] == pytest.approx(
        TRUTH["b2.edge_offset_k"], rel=1e-3
    )
    grid = result.diagnostics.engine.nested
    assert grid.bands == 2 and grid.bands_kept == (2,) and grid.bands_searched == (2,)
    assert grid.band_2_kept
    assert result.diagnostics.engine.band_parameters_from == "nested"
    assert result.parameter_status["b2.edge_offset_k"] == "estimated"
    # E_K stays the researcher's value: it is not on the grid.
    assert result.parameters["kane_gap_ev"] == TRUTH["kane_gap_ev"]
    assert "kane_gap_ev" in result.held
    low, high = grid.window["b2.edge_offset_k"]
    assert low <= TRUTH["b2.edge_offset_k"] <= high
    assert updates[0].start.startswith("far ")
    assert all(u.stage is None for u in updates)


def test_an_unseen_kane_band_is_not_kept_and_its_freed_gap_is_not_known():
    # n-type parabolic conduction band 1 with E_F in it; the Kane valence band lies 1.3 eV below,
    # out of sight. E_K is freed: with the Kane band far away it reaches no curve.
    structure = BandStructure(("cb", "vb"), (4, 4), ("parabolic", "kane"))
    truth = TRUTH | {
        "fermi_energy": 0.05 * K_PER_EV,
        "b2.edge_offset_k": -1.3 * K_PER_EV,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 1.0,
        "kane_gap_ev": 0.5,
    }
    request = _request(truth, structure)
    request = dataclasses.replace(
        request,
        held=frozenset({"b2.mass_ratio"}),
        bounds=dict(request.bounds) | {"kane_gap_ev": BOUNDS["kane_gap_ev"]},
    )
    result = MODEL.fit(request)
    assert result.status == "not_determined", result.message
    assert result.message.startswith("Band 2 does not lower the χ² of S")
    assert result.diagnostics.engine.nested.bands_kept == ()
    for name in ("b2.edge_offset_k", "b2.weight", "kane_gap_ev"):
        assert result.parameter_status[name] == "not_determined", name
    assert result.parameters["fermi_energy"] == pytest.approx(truth["fermi_energy"], rel=1e-3)


def test_s_only_refuses_it():
    request = _request()
    request = dataclasses.replace(
        request,
        fit_mode="kpb_s",
        measurements={"seebeck": request.measurements["seebeck"]},
        bounds={k: v for k, v in request.bounds.items() if k not in ("b2.weight", "A")},
        start={k: v for k, v in request.start.items() if k != "A"},
    )
    with pytest.raises(ValueError, match=NESTED_KANE_PARABOLIC_REFUSAL[:20]):
        MODEL.fit(request)


def test_the_majority_band_2_anchors_and_a_minimum_sharper_than_the_grid_is_estimated():
    # p-type data with band 1 a Kane conduction band 0.3 eV above the parabolic valence band 2:
    # band 2 anchors and band 1 is searched, with its ratio free and off the grid (3). No grid
    # point lies in the χ² window of the exact choice, yet the grid brackets it (as in DPB).
    structure = BandStructure(("cb", "vb"), (4, 4), ("kane", "parabolic"))
    truth = TRUTH | {
        "fermi_energy": -0.33 * K_PER_EV,
        "b2.edge_offset_k": -0.3 * K_PER_EV,
        "b1.mass_me": 0.1,
        "b2.mass_ratio": 3.0,
    }
    request = dataclasses.replace(_request(truth, structure), held=frozenset({"kane_gap_ev"}))
    result = MODEL.fit(request)
    grid = result.diagnostics.engine.nested
    assert grid.bands_searched == (1,) and grid.bands_kept == (1,)
    assert result.status == "converged", result.message
    assert result.parameters["b2.mass_ratio"] == pytest.approx(3.0, rel=1e-3)
    assert result.parameter_status["b2.edge_offset_k"] == "estimated"
    assert result.parameter_status["b2.mass_ratio"] == "estimated"
    low, high = grid.window["b2.mass_ratio"]
    assert low < 3.0 < high


def _n_type_with_the_other_band_1() -> dict[str, float]:
    # n-type data with band 1 the Kane valence band 0.3 eV below the conduction band 2: band 2
    # anchors the grid, and every place is measured from the band that is searched.
    return TRUTH | {
        "fermi_energy": 0.35 * K_PER_EV,
        "b2.edge_offset_k": 0.3 * K_PER_EV,
        "b2.mass_ratio": 1.0,
    }


VB_CB = BandStructure(("vb", "cb"), (4, 4), ("kane", "parabolic"))


@pytest.mark.parametrize(
    "truth, structure, bounds_ev",
    [
        # Between two grid nodes: the grid then had none left, and the fit crashed.
        (TRUTH, STRUCTURE, {"b2.edge_offset_k": (-0.14, -0.11)}),
        # A band that is out of sight was returned 2 eV away, whatever the bounds.
        (
            TRUTH | {"b2.edge_offset_k": -1.3 * K_PER_EV, "b2.mass_ratio": 1.0},
            STRUCTURE,
            {"b2.edge_offset_k": (-0.9, -0.3)},
        ),
        (_n_type_with_the_other_band_1(), VB_CB, {"b2.edge_offset_k": (0.1, 0.4)}),
        # The level's bounds limit where the unneeded band 1 can go too.
        (_n_type_with_the_other_band_1(), VB_CB, {"fermi_energy": (0.2, 1.0)}),
        (
            _n_type_with_the_other_band_1()
            | {"b2.edge_offset_k": 0.83 * K_PER_EV, "fermi_energy": 0.86 * K_PER_EV},
            VB_CB,
            {"b2.edge_offset_k": (0.8, 1.6), "fermi_energy": (0.0, 0.9)},
        ),
    ],
)
def test_a_fit_ends_inside_the_users_bounds(truth, structure, bounds_ev):
    request = _request(truth, structure)
    bounds = dict(request.bounds) | {
        name: Bounds(low * K_PER_EV, high * K_PER_EV) for name, (low, high) in bounds_ev.items()
    }
    start = dict(request.start) | {
        name: (low + high) / 2 * K_PER_EV for name, (low, high) in bounds_ev.items()
    }
    request = dataclasses.replace(request, start=start, bounds=bounds)
    if structure is VB_CB:
        # With another anchor than band 1, a held ratio would send the fit off the grid.
        request = dataclasses.replace(
            request,
            held=frozenset({"kane_gap_ev"}),
            bounds=bounds | {"b2.mass_ratio": Bounds(0.9, 1.2)},
        )
    updates = []
    result = fit_within_bounds(MODEL, request, updates.append)
    assert result.status != "failed", result.message
    assert result.diagnostics.engine.nested is not None
    assert not broken_limits(request, result.parameters)
    assert not any(broken_limits(request, u.parameters) for u in updates)
    # The truth lies inside, so no bound may hold the unneeded band in sight.
    assert result.diagnostics.engine.nested.open_reason is None
    for name, (low, high) in result.diagnostics.engine.nested.searched.items():
        assert request.bounds[name].lower <= low <= high <= request.bounds[name].upper


def test_a_place_that_only_the_bound_of_e_f_limits_is_not_determined():
    # The Kane band 2 lies 0.9 eV above band 1, which no curve sees: only the distance of E_F from
    # band 2 counts, and the grid's next node, 3 eV, is worse only as E_F stops at 1 eV.
    structure = BandStructure(("vb", "vb"), (4, 4), ("parabolic", "kane"))
    truth = TRUTH | {
        "b2.edge_offset_k": 0.9 * K_PER_EV,
        "fermi_energy": 0.7 * K_PER_EV,
        "b2.mass_ratio": 1.0,
        "kane_gap_ev": 0.1,
    }
    request = _request(truth, structure)
    level = {"fermi_energy": Bounds(-K_PER_EV, K_PER_EV)}
    result = MODEL.fit(dataclasses.replace(request, bounds=dict(request.bounds) | level))
    assert result.status != "failed", result.message
    # E_F, measured from band 1, is then no more determined than band 2's place.
    for name in ("b2.edge_offset_k", "fermi_energy"):
        assert result.parameter_status[name] == "not_determined", name

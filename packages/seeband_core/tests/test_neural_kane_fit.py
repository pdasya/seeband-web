"""KPB fit with band 2 placed from the neural net (`neural_kane_fit`)."""

import dataclasses
import math

import numpy as np
import pytest
import seeband_core.neural_kane_fit as neural
from seeband_core.kane_parabolic_model import KaneParabolicModel
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.nested_grid import K_PER_EV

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


def test_the_net_places_the_heavy_band_beside_the_kane_band():
    updates = []
    result = MODEL.fit(_request(), updates.append)
    grid = result.diagnostics.engine.nested
    assert grid.search == "net" and grid.proposals > 0
    assert grid.band_2_kept and grid.bands_kept == (2,)
    assert result.status == "converged", result.message
    assert result.parameters["b2.edge_offset_k"] == pytest.approx(
        TRUTH["b2.edge_offset_k"], rel=1e-3
    )
    assert result.parameter_status["b2.edge_offset_k"] == "estimated"
    low, high = grid.window["b2.edge_offset_k"]
    assert low <= TRUTH["b2.edge_offset_k"] <= high
    assert result.parameters["kane_gap_ev"] == TRUTH["kane_gap_ev"]
    assert updates[0].start.startswith("far ")
    assert any(u.start.startswith("candidate 1 ") for u in updates)
    assert result.diagnostics.termination.startswith("neural net: ")


def test_without_hall_the_mass_ratio_stays_not_determined():
    # S + ρ: b₂ and m₂/m₁ trade off in ρ, and S alone does not fix the ratio here.
    request = dataclasses.replace(_request(), held=frozenset({"kane_gap_ev"}))
    result = MODEL.fit(request)
    assert result.parameter_status["b2.mass_ratio"] == "not_determined"
    assert result.status == "not_determined"


def test_proposals_read_the_kane_gap_and_land_in_the_bounds():
    request = _request()
    proposals, reason = neural.kpb_proposals(request)
    assert reason is None and len(proposals) >= neural.SAMPLES // 2
    for p in proposals:
        for name, b in request.bounds.items():
            if name in p:
                assert b.lower <= p[name] <= b.upper
    # The truth's layout lies among the net's: within 0.05 eV of band 2's true offset.
    nearest = min(abs(p["b2.edge_offset_k"] - TRUTH["b2.edge_offset_k"]) for p in proposals)
    assert nearest < 0.05 * K_PER_EV


def test_a_filling_comes_back_as_the_same_mu_at_300_k():
    request = _request()
    offset, ratio, m1 = TRUTH["b2.edge_offset_k"], 4.0, TRUTH["b1.mass_me"]
    fermi = neural._fermi_for_filling(request, offset, ratio, math.asinh(1.0 / 3.0), False, m1)
    mu = neural._mu300(neural._composition(request, offset, ratio, fermi, m1))
    # One type (VB + VB): f = (innermost edge − μ300) / 300 K = 1.
    assert (max(0.0, offset) - mu) / 300.0 == pytest.approx(1.0, rel=1e-9)


def test_without_proposals_the_fit_starts_from_the_current_values_and_says_so(monkeypatch):
    monkeypatch.setattr(neural, "kpb_proposals", lambda request: ([], "no net"))
    result = MODEL.fit(_request())
    assert result.diagnostics.engine.nested.proposals == 0
    assert result.message.startswith(neural.NO_NET)


def test_an_unseen_kane_band_is_not_kept():
    structure = BandStructure(("cb", "vb"), (4, 4), ("parabolic", "kane"))
    truth = TRUTH | {
        "fermi_energy": 0.05 * K_PER_EV,
        "b2.edge_offset_k": -1.3 * K_PER_EV,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 1.0,
        "kane_gap_ev": 0.5,
    }
    result = MODEL.fit(_request(truth, structure))
    assert not result.diagnostics.engine.nested.band_2_kept
    assert result.message.startswith("Band 2 does not lower the χ² of S")
    assert result.parameter_status["b2.edge_offset_k"] == "not_determined"
    assert result.parameters["fermi_energy"] == pytest.approx(truth["fermi_energy"], rel=1e-3)

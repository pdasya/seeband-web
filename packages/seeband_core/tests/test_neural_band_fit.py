"""Explicit DPB nested fit with band 2 placed from the neural net's proposals."""

import dataclasses

import numpy as np
import pytest
import seeband_core.neural_band_fit as neural
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.nested_grid import K_PER_EV

T = np.linspace(300.0, 700.0, 9)
VB_CB = ExplicitBands("vb_cb")
# p-type, the conduction band 0.2 eV above the valence band edge: the electrons start to count at
# the top of the window.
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


def _request(scattering: str = "acPh", **changes) -> FitRequest:
    mode = "dpb_s_rho_rh"
    calc = CurveRequest(
        mode, TRUTH, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
    )
    curves = registry.get("dpb").calculate(calc).curves
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity", "hall")}
    request = FitRequest(
        mode,
        data,
        TRUTH | {"band_offset_k": 1000.0, "fermi_energy": -100.0},
        dict(BOUNDS),
        scattering,
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        held=frozenset({"m1", "mass_ratio"}),
        band_parameters_from="nested",
    )
    return dataclasses.replace(request, **changes)


def test_the_net_places_band_2_of_a_known_answer():
    result = registry.get("dpb").fit(_request())
    search = result.diagnostics.engine.nested
    assert search.search == "net" and search.band_2_kept and search.points > 1
    assert result.diagnostics.termination.startswith("neural net: ")
    assert result.parameters["band_offset_k"] == pytest.approx(TRUTH["band_offset_k"], rel=0.02)


def test_without_proposals_the_fit_starts_from_the_current_values_and_says_so(monkeypatch):
    monkeypatch.setattr(neural, "net_proposals", lambda request, level: ([], "a reason"))
    result = registry.get("dpb").fit(_request())
    assert result.message.startswith(neural.NO_NET + " (a reason)")
    assert result.diagnostics.engine.nested.points == 1


def test_proposals_keep_the_held_and_bounded_values():
    request = _request(bounds=dict(BOUNDS) | {"B": Bounds(0.5, 2.0)})
    proposals, refused = neural.net_proposals(request, "fermi_energy")
    assert refused is None and proposals
    for p in proposals:
        assert p["m1"] == TRUTH["m1"]
        assert 0.5 <= p["B"] <= 2.0
        assert BOUNDS["fermi_energy"].lower <= p["fermi_energy"] <= BOUNDS["fermi_energy"].upper


def test_proposals_for_the_chemical_potential_give_it_at_300_k():
    bands = ExplicitBands("vb_cb", uses_chemical_potential=True)
    proposals, _ = neural.net_proposals(_request(explicit_bands=bands), "mu_300_k")
    assert proposals and all("mu_300_k" in p and "fermi_energy" not in p for p in proposals)


def test_grain_boundaries_are_read_under_the_base_law():
    proposals, refused = neural.net_proposals(_request("acPhGB"), "fermi_energy")
    assert refused is None and proposals


def test_a_resistivity_that_is_not_positive_gives_no_proposals_and_says_why():
    request = _request()
    rho = request.measurements["resistivity"]
    values = np.array(rho.values, dtype=float)
    values[0] = -values[0]
    measurements = dict(request.measurements) | {"resistivity": Measurement(T, values)}
    proposals, refused = neural.net_proposals(
        dataclasses.replace(request, measurements=measurements), "fermi_energy"
    )
    assert proposals == [] and refused == "The neural net needs positive resistivity"


def test_band_2_that_cannot_be_fitted_inside_its_bounds_is_never_reported_outside_them():
    from types import SimpleNamespace

    far = registry.get("dpb").fit(_request(band_parameters_from="seebeck"))
    far = dataclasses.replace(far, parameters=far.parameters | {"band_offset_k": 2.0 * K_PER_EV})
    request = _request(bounds=dict(BOUNDS) | {"band_offset_k": Bounds(0.0, 0.5 * K_PER_EV)})
    search = SimpleNamespace(request=request, fit_free=lambda start, boxes: None)
    result, _, forced = neural._far_in_bounds(search, far, 10.0, None, 5.0)
    assert not forced
    assert result.status == "failed" and result.message == neural.NOT_INSIDE
    assert result.parameters["band_offset_k"] == 0.5 * K_PER_EV


def _fake(offset_ev: float, ratio: float, chi2: float):
    from types import SimpleNamespace

    return SimpleNamespace(
        status="converged",
        parameters={"band_offset_k": offset_ev * K_PER_EV, "mass_ratio": ratio},
        diagnostics=SimpleNamespace(objectives={"seebeck": chi2}),
    )


def _bowl_search(valleys):
    """A search whose profile fits follow χ² = min over `valleys` of a bowl around each."""
    search = object.__new__(neural._Search)
    search.box = {
        "band_offset_k": Bounds(0.0, 1.0 * K_PER_EV),
        "mass_ratio": Bounds(0.01, 100.0),
    }

    def chi2(offset_ev, ratio):
        return min(
            q + 4000 * (offset_ev - o) ** 2 + 40 * np.log(ratio / r) ** 2 for o, r, q in valleys
        )

    def fit_free(start, boxes):
        o, r = start["band_offset_k"] / K_PER_EV, start["mass_ratio"]
        # The free parameter goes to the bottom of the nearest valley, as a local fit would.
        free = next(iter(boxes))
        o0, r0, _ = min(valleys, key=lambda v: abs(v[0] - o) + abs(np.log(v[1] / r)))
        if free == "band_offset_k":
            o = o0
        else:
            r = r0
        return _fake(o, r, chi2(o, r))

    search.fit_free = fit_free
    return search


def test_a_layout_as_good_in_another_valley_leaves_the_bands_not_determined():
    valleys = [(0.37, 0.5, 54.4), (0.6, 5.0, 57.1)]
    chosen = _fake(0.37, 0.5, 54.4)
    other = _fake(0.6, 5.0, 57.1)
    determined, (ranges, _) = _bowl_search(valleys[:1]).bracketed(chosen, 54.4, 30, [chosen])
    assert determined and ranges["band_offset_k"][0] < chosen.parameters["band_offset_k"]
    determined, (ranges, opened) = _bowl_search(valleys).bracketed(
        chosen, 54.4, 30, [chosen, other]
    )
    # The span of the fits as good as the choice, open at both ends.
    low, high = ranges["mass_ratio"]
    assert not determined and low <= 0.5 and high == 5.0
    assert opened["mass_ratio"] == (True, True)


def test_a_profile_fit_lower_than_the_choice_leaves_the_bands_not_determined():
    lower = [(0.37, 0.5, 54.4), (0.43, 0.5, 40.0)]
    assert not _bowl_search(lower).bracketed(_fake(0.37, 0.5, 54.4), 54.4, 30, [])[0]


@pytest.mark.parametrize(
    "mode, held, statuses",
    [
        ("dpb_s_rho_rh", frozenset({"m1"}), "estimated"),
        # S and ρ alone: another layout fits as well, so the bands are not determined.
        ("dpb_s_rho", frozenset(), "not_determined"),
    ],
)
def test_the_net_fit_result_is_pinned(mode, held, statuses):
    # Pinned results of this path, regenerated with the net or the search: the net's draws are
    # seeded and the fit has no wall-clock limits, so the result depends on the code alone.
    request = _request(fit_mode=mode, held=held, wall_clock_limits=False)
    if mode == "dpb_s_rho":
        data = {q: m for q, m in request.measurements.items() if q != "hall"}
        request = dataclasses.replace(request, measurements=data)
    result = registry.get("dpb").fit(request)
    for name in ("band_offset_k", "mass_ratio", "fermi_energy", "A", "B"):
        assert result.parameters[name] == pytest.approx(TRUTH[name], rel=1e-6), name
    assert result.parameter_status["band_offset_k"] == statuses
    assert result.parameter_status["mass_ratio"] == statuses
    assert result.diagnostics.engine.nested.points == 33


def test_bounds_that_force_band_2_in_say_so(monkeypatch):
    far = _fake(2.0, 1.0, 100.0)
    best = _fake(0.4, 1.0, 130.0)
    request = _request(bounds=dict(BOUNDS) | {"band_offset_k": Bounds(0.0, 0.5 * K_PER_EV)})
    from types import SimpleNamespace

    moved = _fake(0.5, 1.0, 200.0)
    search = SimpleNamespace(request=request, fit_free=lambda start, boxes: moved)
    result, _, forced = neural._far_in_bounds(search, far, 100.0, best, 10.0)
    assert result is best and forced


def test_the_start_on_load_comes_from_the_net_with_rho_setting_only_the_scale(monkeypatch):
    from seeband_core import smart_start as start_module

    def no_prefit(*_args, **_kwargs):
        raise AssertionError("explicit DPB has no pre-fit")

    monkeypatch.setattr(start_module, "prefit", no_prefit)
    request = _request()
    found = start_module.smart_start("dpb", request)
    assert found.source == "net"
    assert found.values["band_offset_k"] == pytest.approx(TRUTH["band_offset_k"], rel=0.05)
    assert found.values["A"] == pytest.approx(TRUTH["A"], rel=0.05)
    assert found.values["mass_ratio"] == request.start["mass_ratio"]
    assert found.values["m1"] == request.start["m1"]
    assert found.chi2 is not None and found.chi2_given is not None
    assert found.chi2 < found.chi2_given


def test_without_net_samples_the_start_on_load_keeps_the_placed_values(monkeypatch):
    from seeband_core import neural_band_fit
    from seeband_core import smart_start as start_module

    monkeypatch.setattr(neural_band_fit, "net_proposals", lambda *_: ([], "no net"))
    found = start_module.smart_start("dpb", _request())
    assert found.source in {"given", "carrier_type"}

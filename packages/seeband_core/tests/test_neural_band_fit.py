"""Explicit DPB nested fit with band 2 placed from the neural net's proposals."""

import dataclasses
import time
from types import SimpleNamespace

import numpy as np
import pytest
import seeband_core.band_2_range as band_2_range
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


def _request(scattering: str = "acPh", truth: dict[str, float] = TRUTH, **changes) -> FitRequest:
    mode = "dpb_s_rho_rh"
    calc = CurveRequest(
        mode, truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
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


def test_each_refinement_and_range_check_is_an_update_of_its_own():
    updates = []
    result = registry.get("dpb").fit(_request(), updates.append)
    names = [u.start.split()[0] for u in updates]
    refining = [i for i, name in enumerate(names) if name == "refining"]
    assert len(refining) >= result.diagnostics.engine.nested.refined >= 1
    # Each says when it starts, not all together at the end.
    assert all(names[i + 1] in ("refined", "refining", "range") for i in refining[:-1])
    ranges = [u for u in updates if u.start.startswith("range ")]
    assert ranges and names[-len(ranges) :] == ["range"] * len(ranges)
    # The values shown stay the chosen ones while its range is checked.
    offsets = {u.parameters["band_offset_k"] for u in ranges}
    assert offsets == {result.parameters["band_offset_k"]}


@pytest.mark.parametrize("gap_ev", [0.012, -0.02])
def test_a_narrow_gap_and_an_overlap_are_found(gap_ev):
    # Such as Bi–Sb: a gap of 0.012 eV, or bands that overlap by 0.02 eV.
    truth = TRUTH | {"band_offset_k": gap_ev * K_PER_EV, "fermi_energy": -50.0}
    result = registry.get("dpb").fit(_request(truth=truth))
    assert result.parameters["band_offset_k"] == pytest.approx(
        gap_ev * K_PER_EV, abs=0.003 * K_PER_EV
    )


def test_an_overlap_outside_the_bounds_ends_on_them_and_says_so():
    truth = TRUTH | {"band_offset_k": -0.02 * K_PER_EV, "fermi_energy": -50.0}
    bounds = BOUNDS | {"band_offset_k": Bounds(0.0, 34813.0)}
    result = registry.get("dpb").fit(_request(truth=truth, bounds=bounds))
    assert result.parameters["band_offset_k"] == pytest.approx(0.0, abs=1e-3)
    assert "band_offset_k" in result.at_bounds
    assert result.status == "not_determined"


def test_a_mass_ratio_past_the_nets_range_is_found():
    truth = TRUTH | {"mass_ratio": 30.0}
    start = TRUTH | {"band_offset_k": 1000.0, "fermi_energy": -100.0}
    result = registry.get("dpb").fit(_request(truth=truth, start=start, held=frozenset({"m1"})))
    assert result.parameters["mass_ratio"] == pytest.approx(30.0, rel=0.05)


@pytest.mark.parametrize("bounds_ev", [(-3.0, 3.0), (-0.1, 0.5), (0.01, 0.02), (1.5, 2.5)])
def test_the_search_range_is_the_users_bounds(bounds_ev):
    offset = Bounds(*(x * K_PER_EV for x in bounds_ev))
    ratio = Bounds(0.02, 50.0)
    request = _request(
        bounds=BOUNDS | {"band_offset_k": offset, "mass_ratio": ratio}, held=frozenset({"m1"})
    )
    run = neural._NestedDpbRun(request, VB_CB, lambda *_: None, None)
    assert neural._Search(run).box == {"band_offset_k": offset, "mass_ratio": ratio}


def test_starts_cover_the_search_range():
    # Every proposal may lie at one end of the bounds; a refinement moves four steps of 0.1 eV.
    assert neural._uncovered([1.5], (1.5, 2.5), 0.4) == pytest.approx([2.3])
    assert neural._uncovered([0.0, 0.3], (-0.4, 0.7), 0.4) == []
    span, places = (-3.0, 3.0), [0.1, 0.9]
    everywhere = places + neural._uncovered(places, span, 0.4)
    for x in np.linspace(*span, 601):
        assert min(abs(x - place) for place in everywhere) <= 0.4 + 1e-9
    assert all(span[0] <= place <= span[1] for place in everywhere)


def test_without_proposals_the_fit_starts_from_the_current_values_and_says_so(monkeypatch):
    monkeypatch.setattr(neural, "net_proposals", lambda request, level: ([], "a reason"))
    result = registry.get("dpb").fit(_request())
    assert result.message.startswith(neural.NO_NET + " (a reason)")
    # The current values and the layouts spread over the bounds of Δ, with m2/m1 held.
    assert result.diagnostics.engine.nested.points == 9


def test_a_held_value_past_the_default_bounds_is_fitted_within_the_users():
    held = 150.0  # past the default upper bound of m2/m1
    request = _request(truth=TRUTH | {"mass_ratio": held})
    result = registry.get("dpb").fit(
        dataclasses.replace(
            request,
            start=dict(request.start) | {"mass_ratio": held},
            bounds=dict(request.bounds) | {"mass_ratio": Bounds(0.01, 1000.0)},
        )
    )
    assert result.parameters["mass_ratio"] == held
    assert result.diagnostics.engine.nested.points > 1


def test_a_zero_lower_bound_of_the_mass_ratio_still_fits():
    request = _request(held=frozenset({"m1"}))
    bounds = dict(request.bounds) | {"mass_ratio": Bounds(0.0, 10.0)}
    result = registry.get("dpb").fit(dataclasses.replace(request, bounds=bounds))
    assert result.parameters["mass_ratio"] == pytest.approx(TRUTH["mass_ratio"], rel=1e-3)
    assert result.diagnostics.engine.nested.searched["mass_ratio"] == (0.0, 10.0)


def test_far_starts_leave_the_nets_proposal_refined(monkeypatch):
    # Before its refinement the proposal fits worse than the layouts with band 2 out of sight.
    proposal = TRUTH | {"band_offset_k": 0.1 * K_PER_EV}
    monkeypatch.setattr(neural, "net_proposals", lambda request, level: ([proposal], None))
    request = _request()
    start = dict(request.start) | {"band_offset_k": -0.5 * K_PER_EV}
    result = registry.get("dpb").fit(dataclasses.replace(request, start=start))
    assert result.parameters["band_offset_k"] == pytest.approx(TRUTH["band_offset_k"], rel=1e-6)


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
    run = SimpleNamespace(level="fermi_energy", configuration="vb_cb", n_type=False)
    search = SimpleNamespace(request=request, run=run, fit_free=lambda start, boxes: None)
    result, _, forced = neural._far_in_bounds(search, far, 10.0, None, 5.0)
    assert not forced
    assert result.status == "failed" and result.message == neural.NOT_INSIDE
    assert result.parameters["band_offset_k"] == 0.5 * K_PER_EV


@pytest.mark.parametrize(
    "bounds_ev, offset_ev, level_ev",
    [
        ({}, 2.0, 2.05),
        # Band 2 holds the electrons, so the level goes with it.
        ({"band_offset_k": (0.0, 0.5)}, 0.5, 0.55),
        # The level's own bound, less 0.1 eV of room, brings band 2 nearer.
        ({"mu_300_k": (-1.0, 1.0)}, 0.85, 0.9),
        ({"mu_300_k": (-1.0, 0.3), "band_offset_k": (0.4, 3.0)}, 0.4, 0.3),
    ],
)
def test_a_far_band_2_with_the_majority_carriers_moves_with_its_level(
    bounds_ev, offset_ev, level_ev
):
    from types import SimpleNamespace

    bounds = {n: Bounds(low * K_PER_EV, high * K_PER_EV) for n, (low, high) in bounds_ev.items()}
    run = SimpleNamespace(level="mu_300_k", configuration="vb_cb", n_type=True)
    search = SimpleNamespace(request=_request(bounds=bounds, held=frozenset()), run=run)
    far = {"band_offset_k": 2.0 * K_PER_EV, "mu_300_k": 2.05 * K_PER_EV, "mass_ratio": 1.0}
    inside = neural._nearest_inside(search, far)
    assert inside["band_offset_k"] == pytest.approx(offset_ev * K_PER_EV)
    assert inside["mu_300_k"] == pytest.approx(level_ev * K_PER_EV)


def _fake(offset_ev: float, ratio: float, chi2: float):
    from types import SimpleNamespace

    return SimpleNamespace(
        status="converged",
        parameters={"band_offset_k": offset_ev * K_PER_EV, "mass_ratio": ratio},
        diagnostics=SimpleNamespace(objectives={"seebeck": chi2}),
    )


def test_a_joint_refit_runs_where_the_bounds_are_wider_than_the_defaults():
    # A held value was checked against the mode's default bounds, m2/m1 from 0.1 to 10.
    bounds = BOUNDS | {"mass_ratio": Bounds(0.001, 1000.0)}
    request = _request(bounds=bounds, held=frozenset({"m1"}))
    run = neural._NestedDpbRun(request, VB_CB, registry.get("dpb").fit, None)
    result = neural._Search(run).fit_joint(TRUTH | {"mass_ratio": 20.0}, "mass_ratio")
    assert result is not None and result.status != "failed"
    assert result.parameters["mass_ratio"] == 20.0


@pytest.mark.parametrize(
    "mode, held, open_reason",
    [
        # Exact curves, but gaps of 0.12 to 0.29 eV give them within the errors assumed.
        ("dpb_s_rho_rh", frozenset({"m1"}), "range_wide"),
        ("dpb_s_rho", frozenset(), "range_to_search_edge"),
    ],
)
def test_the_net_fit_result_is_pinned(mode, held, open_reason, monkeypatch):
    # Pinned results of this path, regenerated with the net or the search: the net's draws are
    # seeded and the fit has no wall-clock limits, so the result depends on the code alone.
    monkeypatch.setattr(band_2_range, "MAX_FITS", 200)
    request = _request(fit_mode=mode, held=held, wall_clock_limits=False)
    if mode == "dpb_s_rho":
        data = {q: m for q, m in request.measurements.items() if q != "hall"}
        request = dataclasses.replace(request, measurements=data)
    result = registry.get("dpb").fit(request)
    for name in ("band_offset_k", "mass_ratio", "fermi_energy", "A", "B"):
        assert result.parameters[name] == pytest.approx(TRUTH[name], rel=1e-6), name
    assert result.parameter_status["band_offset_k"] == "not_determined"
    assert result.parameter_status["mass_ratio"] == "not_determined"
    reason = result.diagnostics.engine.nested.open_reason
    assert (reason and reason.reason) == open_reason
    # 33 from the start and the net, the rest spread over the bounds.
    assert result.diagnostics.engine.nested.points == 42


@pytest.mark.parametrize(
    "truth, held, bounds, open_reason",
    [
        ({"band_offset_k": 1.5}, {"m1"}, None, "band_2_not_needed"),
        # Bounds keep band 2 in the curves, so Δ and m2/m1 do shape them.
        ({"band_offset_k": 1.5}, {"m1"}, (0.03, 0.1), "bounds_hold_band"),
        # Δ held: the far fit is band 2 at that Δ with m2/m1 = 1, here the true answer.
        ({"mass_ratio": 1.0}, {"m1", "band_offset_k"}, None, None),
    ],
)
def test_band_2_is_called_not_needed_only_where_one_band_is_the_answer(
    truth, held, bounds, open_reason, monkeypatch
):
    monkeypatch.setattr(neural, "net_proposals", lambda request, level: ([], None))
    p = TRUTH | {k: v * (K_PER_EV if k == "band_offset_k" else 1.0) for k, v in truth.items()}
    calc = CurveRequest(
        "dpb_s_rho_rh", p, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
    )
    curves = registry.get("dpb").calculate(calc).curves
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity", "hall")}
    limits = dict(BOUNDS)
    if bounds is not None:
        limits["band_offset_k"] = Bounds(*(b * K_PER_EV for b in bounds))
    start = p | {"band_offset_k": p["band_offset_k"] if bounds is None else 0.06 * K_PER_EV}
    result = registry.get("dpb").fit(
        _request(measurements=data, start=start, held=frozenset(held), bounds=limits)
    )
    nested = result.diagnostics.engine.nested
    assert result.status == "not_determined" and not nested.band_2_kept
    assert (nested.open_reason and nested.open_reason.reason) == open_reason


def test_no_fitted_layout_does_not_show_that_band_2_is_not_needed(monkeypatch):
    monkeypatch.setattr(neural, "net_proposals", lambda request, level: ([], None))
    monkeypatch.setattr(neural._Search, "point", lambda self, cand: None)
    nested = registry.get("dpb").fit(_request()).diagnostics.engine.nested
    assert not nested.band_2_kept and nested.open_reason is None


def test_bounds_that_force_band_2_in_say_so(monkeypatch):
    far = _fake(2.0, 1.0, 100.0)
    best = _fake(0.4, 1.0, 130.0)
    request = _request(bounds=dict(BOUNDS) | {"band_offset_k": Bounds(0.0, 0.5 * K_PER_EV)})
    from types import SimpleNamespace

    far.parameters["fermi_energy"] = -300.0
    moved = _fake(0.5, 1.0, 200.0)
    run = SimpleNamespace(level="fermi_energy", configuration="vb_cb", n_type=False)
    search = SimpleNamespace(request=request, run=run, fit_free=lambda start, boxes: moved)
    result, _, forced = neural._far_in_bounds(search, far, 100.0, best, 10.0)
    assert result is best and forced


@pytest.mark.parametrize("bound_ev, forced", [(-0.1, True), (-0.9, False)])
def test_a_second_valence_band_beside_the_first_is_forced_though_chi2_is_the_same(bound_ev, forced):
    from types import SimpleNamespace

    level = {"fermi_energy": -300.0}
    far, moved = _fake(-2.0, 1.0, 100.0), _fake(bound_ev, 1.0, 100.0)
    far.parameters.update(level)
    moved.parameters.update(level)
    bounds = dict(BOUNDS) | {"band_offset_k": Bounds(bound_ev * K_PER_EV, 0.0)}
    run = SimpleNamespace(level="fermi_energy", configuration="vb_vb", n_type=False, n1=1.0, n2=1.0)
    search = SimpleNamespace(
        request=_request(bounds=bounds), run=run, fit_free=lambda start, boxes: moved
    )
    result, _, was_forced = neural._far_in_bounds(search, far, 100.0, None, 10.0)
    assert result is moved and was_forced == forced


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

    monkeypatch.setattr(neural_band_fit, "net_proposals", lambda *_, **__: ([], "no net"))
    found = start_module.smart_start("dpb", _request())
    assert found.source in {"given", "carrier_type"}


MU_VB_CB = ExplicitBands("vb_cb", uses_chemical_potential=True)


def _mu_request(mu_ev: float = -0.02, **changes) -> FitRequest:
    base = _request(explicit_bands=MU_VB_CB, held=frozenset())
    start = {k: v for k, v in base.start.items() if k != "fermi_energy"}
    bounds = {k: v for k, v in BOUNDS.items() if k != "fermi_energy"}
    return dataclasses.replace(
        base,
        start=start | {"mu_300_k": mu_ev * K_PER_EV},
        bounds=bounds
        | {"m1": Bounds(0.01, 100.0), "mu_300_k": Bounds(-3 * K_PER_EV, 3 * K_PER_EV)},
        **changes,
    )


@pytest.mark.parametrize("level", ["mu_300_k", "fermi_energy"])
@pytest.mark.parametrize("window_ev", [(-3.0, -0.15), (0.05, 3.0), (-0.021, -0.019)])
def test_no_start_from_the_net_leaves_the_bounds_of_the_level(level, window_ev):
    from seeband_core.smart_start import chi2_in_range, smart_start

    limits = Bounds(window_ev[0] * K_PER_EV, window_ev[1] * K_PER_EV)
    request = _mu_request() if level == "mu_300_k" else _request(held=frozenset())
    inside = min(max(request.start[level], limits.lower), limits.upper)
    request = dataclasses.replace(
        request,
        start=request.start | {level: inside},
        bounds=dict(request.bounds) | {level: limits},
    )
    proposals, _ = neural.net_proposals(request, level)
    assert proposals and all(limits.lower <= p[level] <= limits.upper for p in proposals)
    found = smart_start("dpb", request)
    for name, b in request.bounds.items():
        assert b.lower <= found.values[name] <= b.upper, name
    assert found.chi2 == chi2_in_range("dpb", request, found.values)


HELD = {
    "band_offset_k": 0.31 * K_PER_EV,
    "mass_ratio": 3.3,
    "mu_300_k": 0.01 * K_PER_EV,
    "B": 2.5,
    "m1": 1.7,
}


@pytest.mark.parametrize(
    "name, scattering",
    # Disorder scattering alone has no B.
    [(n, s) for n in HELD for s in ("acPh", "dis", "acPhDis") if (n, s) != ("B", "dis")],
)
def test_the_mass_from_r_h_is_read_with_the_values_proposed(name, scattering, monkeypatch):
    base = _mu_request(scattering=scattering)
    weights = {"C": 1.5, "D": 0.7, "G": 1.3}
    request = dataclasses.replace(
        base,
        start=base.start | weights | {name: HELD[name]},
        bounds={k: v for k, v in base.bounds.items() if k != name},
        held=frozenset({name}),
    )
    read = []
    scale_from = neural._scale_from

    def spy(request, values, *args):
        read.append(dict(values))
        return scale_from(request, values, *args)

    monkeypatch.setattr(neural, "_scale_from", spy)
    proposals, _ = neural.net_proposals(request, "mu_300_k")
    assert proposals and all(p[name] == HELD[name] for p in proposals)
    if name == "m1":
        assert not read
        return
    shown = [{k: v for k, v in p.items() if k != "m1"} for p in proposals]
    for values in read:
        assert {k: values[k] for k in weights} == weights
        assert {k: v for k, v in values.items() if k in shown[0]} in shown


def test_the_compensated_branch_stays_compensated_in_a_held_layout():
    from seeband_core.explicit_transport import density_at_potential

    held = {"band_offset_k": 0.31 * K_PER_EV, "mass_ratio": 3.3}
    base = _mu_request()
    request = dataclasses.replace(base, start=base.start | held, held=frozenset(held))
    theta = {"offset_ev": 0.1, "log_mass_ratio": -0.5, "filling": 0.4, "log_shape": 0.0}
    p = neural._proposal(request, "mu_300_k", theta, zero_density=True, zero_gap=False)
    assert p is not None and p["band_offset_k"] == held["band_offset_k"]
    density = density_at_potential(
        "vb_cb", p, p["mu_300_k"], 300.0, 1.0, 1.0, resolve_compensation=True
    )
    assert density == 0.0


@pytest.mark.parametrize("scattering, scale, bound", [("acPh", "A", 9030.0), ("dis", "F", 0.0301)])
def test_a_scale_on_its_bound_is_not_a_rounding_step_outside_it(scattering, scale, bound):
    from seeband_core.smart_start import _structure_chi2

    for limits in (Bounds(bound * 1e-6, bound), Bounds(bound, bound * 1e6)):
        # ρ asks for a scale far past the bound on either side.
        factor = 1e8 if limits.upper == bound else 1e-8
        request = _mu_request(scattering=scattering)
        rho = request.measurements["resistivity"]
        data = dict(request.measurements) | {
            "resistivity": Measurement(T, np.asarray(rho.values) / factor)
        }
        request = dataclasses.replace(
            request, measurements=data, bounds=dict(request.bounds) | {scale: limits}
        )
        scored = _structure_chi2("dpb", request, dict(request.start), scale)
        assert scored is not None and limits.lower <= scored[1][scale] <= limits.upper
        assert scored[1][scale] == pytest.approx(bound, rel=1e-12)


def test_an_n_type_start_keeps_its_electrons_under_a_held_higher_gap():
    from seeband_core.explicit_transport import density_at_potential

    held = {"band_offset_k": 0.3 * K_PER_EV, "mass_ratio": 1.0}
    base = _mu_request()
    request = dataclasses.replace(base, start=base.start | held, held=frozenset(held))
    theta = {"offset_ev": 0.1, "log_mass_ratio": 0.0, "filling": 0.4, "log_shape": 0.0}

    def density(refilled):
        p = neural._proposal(request, "mu_300_k", theta, False, False, refilled)
        assert p is not None and p["band_offset_k"] == held["band_offset_k"]
        return density_at_potential("vb_cb", p, p["mu_300_k"], 300.0, 1.0, 1.0)

    own = {"m1": 1.0, "mass_ratio": 1.0, "band_offset_k": 0.1 * K_PER_EV}
    net = neural._filling_density("vb_cb", own, own["band_offset_k"], 0.4, 1.0, 1.0)
    assert net > 0 > density(False)
    # `_mu_request` frees m1 for R_H, so the density scales with m1^1.5: compare at m1 held.
    request = dataclasses.replace(request, held=request.held | {"m1"})
    assert density(True) == pytest.approx(net, rel=1e-9)


def test_layouts_the_request_leaves_alone_are_not_proposed_twice():
    request = _mu_request()
    once, _ = neural.net_proposals(request, "mu_300_k")
    assert neural.net_proposals(request, "mu_300_k", refill=True)[0] == once


def test_a_fixed_density_start_still_takes_its_mass_from_r_h():
    from seeband_core.smart_start import net_start

    # One band dominates, so that R_H at a fixed n − p says almost nothing about m1 itself.
    bands = ExplicitBands("vb_cb", -3e25)
    truth = {k: v for k, v in TRUTH.items() if k != "fermi_energy"}
    truth |= {"m1": 6.0, "band_offset_k": 0.4 * K_PER_EV}
    calc = CurveRequest(
        "dpb_s_rho_rh", truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=bands
    )
    curves = registry.get("dpb").calculate(calc).curves
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity", "hall")}
    bounds = {k: v for k, v in BOUNDS.items() if k != "fermi_energy"}
    request = _request(
        explicit_bands=bands, measurements=data, held=frozenset(), start=truth | {"m1": 1.0}
    )
    request = dataclasses.replace(request, bounds=bounds | {"m1": Bounds(0.01, 100.0)})
    assert net_start("dpb", request, request.start)["m1"] == pytest.approx(6.0, rel=0.1)


def test_the_curve_chi2_of_a_nested_fit_is_that_of_its_returned_curves():
    # A flatter ρ than the bands of S give, so that the fit misses it.
    data = dict(_request().measurements)
    data["resistivity"] = Measurement(T, data["resistivity"].values * (1.1 + 0.4 * T[0] / T))
    result = registry.get("dpb").fit(_request(measurements=data))
    engine = result.diagnostics.engine
    curves = _request(truth=dict(result.parameters)).measurements
    for q, measured in data.items():
        sigma = np.hypot(engine.errors[q] * curves[q].values, engine.error_floors[q])
        expected = float(np.sum(((curves[q].values - measured.values) / sigma) ** 2))
        assert engine.curve_chi2.by_quantity[q] == pytest.approx(expected, rel=1e-8, abs=1e-10)
    assert engine.curve_chi2.chi2 > 1.0


def _two_valence_bands() -> FitRequest:
    """S and ρ of one valence band, fitted with two and the site's default bounds of Δ and μ."""
    bands = ExplicitBands("vb_vb", uses_chemical_potential=True)
    level = {"mu_300_k": 300.0, "mass_ratio": 1.0}
    truth = {k: v for k, v in TRUTH.items() if k != "fermi_energy"} | level
    truth["band_offset_k"] = -2.0 * K_PER_EV
    calc = CurveRequest(
        "dpb_s_rho", truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=bands
    )
    curves = registry.get("dpb").calculate(calc).curves
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in ("seebeck", "resistivity")}
    bounds = {k: v for k, v in BOUNDS.items() if k != "fermi_energy"}
    return FitRequest(
        "dpb_s_rho",
        data,
        truth | {"band_offset_k": -1000.0},
        bounds
        | {
            "mass_ratio": Bounds(0.1, 10.0),
            "mu_300_k": Bounds(-2.0 * K_PER_EV, 2.0 * K_PER_EV),
        },
        "acPh",
        explicit_bands=bands,
        algorithm="fit-engine-v1",
        band_parameters_from="nested",
    )


def test_a_layout_the_level_cannot_reach_is_tried_but_not_refined():
    # With band 2 near 3 eV the holes are in it, and μ would have to be there too, past 2 eV.
    request, updates = _two_valence_bands(), []
    result = registry.get("dpb").fit(request, updates.append)
    top = request.bounds["mu_300_k"].upper

    def at_top(kind: str) -> list[bool]:
        layouts = [u for u in updates if u.start.startswith(f"{kind} ")]
        return [u.parameters["mu_300_k"] == pytest.approx(top, rel=1e-6) for u in layouts]

    assert any(at_top("candidate"))
    assert at_top("refining") and not any(at_top("refining"))
    assert not result.diagnostics.engine.nested.band_2_kept
    assert result.parameters["mu_300_k"] == pytest.approx(300.0, rel=1e-3)


@pytest.mark.parametrize(
    ("offset_ev", "mu_ev", "chi2", "held", "unfillable"),
    [
        (2.5, 2.0, 11.0, False, True),
        (2.5, 2.0, 9.0, False, False),
        (2.5, 1.9, 11.0, False, False),
        # A refinement can still move Δ back to where μ may be, unless Δ is held.
        (2.3, 2.0, 11.0, False, False),
        (2.3, 2.0, 11.0, True, True),
        # The holes are in band 1, at the edge 0.
        (-2.5, 2.0, 11.0, False, False),
    ],
)
def test_a_layout_is_unfillable_only_where_no_refinement_can_bring_it_back(
    offset_ev, mu_ev, chi2, held, unfillable, monkeypatch
):
    request = _two_valence_bands()
    run = SimpleNamespace(level="mu_300_k", configuration="vb_vb", n_type=False)
    box = {} if held else {"band_offset_k": request.bounds["band_offset_k"]}
    search = SimpleNamespace(request=request, run=run, box=box)
    values = {"mu_300_k": mu_ev * K_PER_EV, "band_offset_k": offset_ev * K_PER_EV}
    monkeypatch.setattr(neural, "grid_score", lambda _: chi2)
    point = SimpleNamespace(parameters=values)
    assert neural._unfillable(search, point, far_score=10.0) is unfillable


def _cut(offset_ev: float, chi2: float):
    layout = _fake(offset_ev, 10.0, chi2)
    layout.status = "budget_reached"
    return layout


def _refitting(*results, began: float | None = None):
    """A search whose refits return `results` in turn, and the budgets they were given."""
    budgets, queue = [], list(results)

    class Search(neural._Search):
        def __init__(self) -> None:
            self.box = {"band_offset_k": Bounds(-3.0 * K_PER_EV, 3.0 * K_PER_EV)}
            started = time.perf_counter() if began is None else began
            self.run = SimpleNamespace(point_budget=10.0, report=lambda *_: None, began=started)

        def fit_free(self, start, boxes, budget_s=None):
            budgets.append(budget_s)
            return queue.pop(0)

    return Search(), budgets


def test_a_lead_cut_by_its_time_limit_gives_way_to_its_finished_fit():
    # The finished layout has the higher χ² under the errors of the data, and it is the one kept.
    whole, cut, finished = _fake(-0.06, 0.1, 20.1), _cut(0.06, 17.9), _fake(0.06, 10.0, 20.2)
    search, budgets = _refitting(finished)
    assert neural._finish_lead(search, [whole, cut]) == [whole, finished]
    assert budgets == [pytest.approx(30.0, abs=0.1)]


@pytest.mark.parametrize("again", [None, _cut(0.06, 17.8)])
def test_a_lead_that_cannot_be_finished_is_tried_once(again):
    whole, cut = _fake(-0.06, 0.1, 20.1), _cut(0.06, 17.9)
    search, budgets = _refitting(again)
    assert neural._finish_lead(search, [whole, cut]) == [whole, again or cut]
    assert len(budgets) == 1


def test_two_cut_leads_share_one_time_limit():
    first, second = _fake(0.06, 10.0, 20.2), _fake(-0.06, 0.1, 20.1)
    search, budgets = _refitting(first, second)
    assert neural._finish_lead(search, [_cut(0.06, 17.9), _cut(-0.06, 18.0)]) == [first, second]
    assert budgets[1] < budgets[0]


def test_only_the_lead_is_finished():
    pool = [_fake(-0.06, 0.1, 17.9), _cut(0.06, 20.1)]
    search, budgets = _refitting()
    assert neural._finish_lead(search, pool) == pool and not budgets


def test_a_finished_layout_on_a_side_of_its_box_is_followed():
    # The third fit is cut: the last complete one stands.
    side, end = _fake(0.16, 10.0, 19.0), _fake(0.26, 10.0, 18.5)
    search, budgets = _refitting(side, end, _cut(0.3, 10.0))
    assert neural._finish_lead(search, [_cut(0.06, 17.9)]) == [end]
    assert len(budgets) == 3


def test_a_late_fit_has_no_time_to_finish_its_lead():
    cut = _cut(0.06, 17.9)
    search, budgets = _refitting(began=time.perf_counter() - neural.FIT_AND_RANGE_S)
    assert neural._finish_lead(search, [cut]) == [cut] and not budgets


def test_band_2_is_decided_by_the_finished_layout(monkeypatch):
    # One band made the curves; the half-finished layout only seems to describe them better.
    request = _two_valence_bands()
    noisy = request.measurements["seebeck"]
    ripple = 1 + 0.1 * (-1.0) ** np.arange(len(noisy.temperature_k))
    data = dict(request.measurements) | {
        "seebeck": Measurement(noisy.temperature_k, np.asarray(noisy.values) * ripple)
    }
    request = dataclasses.replace(request, measurements=data)
    cuts = []

    def refine(self, point):
        objectives = dict(point.diagnostics.objectives) | {"seebeck": 0.0}
        diagnostics = dataclasses.replace(point.diagnostics, objectives=objectives)
        cuts.append(dataclasses.replace(point, status="budget_reached", diagnostics=diagnostics))
        return cuts[-1]

    monkeypatch.setattr(neural, "net_proposals", lambda *_: ([], "refused"))
    monkeypatch.setattr(neural._Search, "spread", lambda *_: [])
    monkeypatch.setattr(neural._Search, "refine", refine)
    result = registry.get("dpb").fit(request)
    assert cuts and not result.diagnostics.engine.nested.band_2_kept
    assert result.status != "budget_reached"
    monkeypatch.setattr(neural, "FINISH_POINTS", 0)
    assert registry.get("dpb").fit(request).diagnostics.engine.nested.band_2_kept

from dataclasses import replace

import numpy as np
import pytest
from seeband_core import strict_refine
from seeband_core.explicit_transport import explicit_curves
from seeband_core.model_interface import Bounds, ExplicitBands, Measurement
from seeband_core.strict_refine import (
    Budget,
    Candidate,
    OutsideDomain,
    Problem,
    SearchSettings,
    amplitudes_by_branch,
    b_variants,
    bound_check,
    fit_amplitude,
    minimize,
    profile,
    project_m1,
    refine_structure,
    s_variants,
    sensitivity,
    structure_curves,
)
from seeband_core.structure_view import StructureRefusal, build_structure_view

MU = ExplicitBands("vb_cb", uses_chemical_potential=True)
TRUTH = {
    "band_offset_k": 1200.0,
    "mass_ratio": 2.0,
    "mu_300_k": -150.0,
    "m1": 1.3,
    "B": 1.0,
    "A": 30.0,
}
START = {"band_offset_k": 900.0, "mass_ratio": 1.0, "mu_300_k": -100.0, "m1": 1.0, "B": 1.0}
T = np.linspace(100.0, 600.0, 11)


def _data(settings: ExplicitBands = MU, truth=TRUTH, t=T) -> dict[str, Measurement]:
    c = explicit_curves(settings, "dpb_s_rho_rh", truth, t, "acPh", 1.0, 1.0)
    return {
        "seebeck": Measurement(t, c["seebeck_v_per_k"]),
        "hall": Measurement(t, c["hall_m3_per_c"]),
        "resistivity": Measurement(t, c["resistivity_ohm_m"]),
    }


def _refine(view, candidates=(), start_uses_rho=None, **settings):
    if start_uses_rho is not None:
        view = replace(view, start_uses_rho=start_uses_rho)
    return refine_structure(
        view,
        candidates,
        SearchSettings(**{"evaluations": 6000, "b_starts": False, **settings}),
        profiles=False,
    )


def test_view_never_reads_resistivity():
    data = _data()
    with_rho = build_structure_view(data, MU, "acPh", START)
    scaled = build_structure_view(
        data | {"resistivity": Measurement(T[:4], 7.0 * data["resistivity"].values[:4])},
        MU,
        "acPh",
        START,
    )
    without = build_structure_view({q: data[q] for q in ("seebeck", "hall")}, MU, "acPh", START)
    assert with_rho.fingerprint() == scaled.fingerprint() == without.fingerprint()


def test_structure_is_the_same_with_any_or_no_rho():
    data = _data()
    first = _refine(build_structure_view(data, MU, "acPh", START))
    data["resistivity"] = Measurement(T, 1e3 * data["resistivity"].values[::-1])
    second = _refine(build_structure_view(data, MU, "acPh", START))
    third = _refine(
        build_structure_view({q: data[q] for q in ("seebeck", "hall")}, MU, "acPh", START)
    )
    assert first.values == second.values == third.values
    assert first.q == second.q == third.q
    untimed = [[replace(a, seconds=0.0) for a in r.attempts] for r in (first, second, third)]
    assert untimed[0] == untimed[1] == untimed[2]


def test_recovers_the_structure_from_s_and_rh_and_a_from_rho():
    data = _data()
    view = build_structure_view(data, MU, "acPh", START)
    assert view.projects_m1
    result = _refine(view, candidates=[Candidate("near", TRUTH | {"mass_ratio": 2.3})])
    for name in ("band_offset_k", "mass_ratio", "mu_300_k", "m1", "B"):
        assert result.values[name] == pytest.approx(TRUTH[name], rel=1e-5, abs=1e-5)
    assert result.q < 1e-12
    assert result.statuses["m1"] == "not_assessed"
    rho = fit_amplitude(view, result.values, data["resistivity"], bounds=Bounds(0.1, 1e7))
    assert rho.status == "fitted"
    assert rho.amplitude == pytest.approx(30.0, rel=1e-6)


def test_refined_branch_is_never_worse_than_its_start():
    view = build_structure_view(_data(), MU, "acPh", START)
    result = _refine(view)
    for attempt in result.attempts:
        if attempt.refined and attempt.start_q is not None:
            assert attempt.end_q <= attempt.start_q


def test_without_hall_b_and_m1_are_held_assumptions():
    data = _data()
    view = build_structure_view({"seebeck": data["seebeck"]}, MU, "acPh", START)
    assert view.free == ("band_offset_k", "mass_ratio", "mu_300_k")
    assert {a.name for a in view.assumptions} == {"B", "m1"}
    result = _refine(view)
    assert result.values["B"] == 1.0 and result.values["m1"] == 1.0
    assert result.statuses["B"] == result.statuses["m1"] == "held"


def test_zero_hall_is_not_usable():
    data = _data()
    data["hall"] = Measurement(T, np.zeros_like(T))
    view = build_structure_view(data, MU, "acPh", START)
    assert view.hall is None and "B" not in view.free


def test_fixed_density_searches_m1():
    settings = ExplicitBands("vb_cb", 2e25)
    truth = {k: v for k, v in TRUTH.items() if k != "mu_300_k"}
    data = _data(settings, truth)
    start = {k: v for k, v in START.items() if k != "mu_300_k"}
    view = build_structure_view(data, settings, "acPh", start)
    assert not view.projects_m1 and "m1" in view.free
    result = _refine(view, candidates=[Candidate("near", truth | {"m1": 1.1})])
    assert result.values["m1"] == pytest.approx(1.3, rel=1e-4)


def test_no_window_without_degrees_of_freedom():
    t = np.array([200.0, 400.0])
    data = _data(t=t)
    view = build_structure_view(data, MU, "acPh", START)
    result = refine_structure(view, settings=SearchSettings(evaluations=3000, b_starts=False))
    assert result.nu <= 0 and result.delta is None
    assert result.ranges == {}
    assert result.statuses["band_offset_k"] == "not_assessed"


def test_refuses_what_the_first_version_does_not_cover():
    data = _data()
    with pytest.raises(StructureRefusal) as error:
        build_structure_view(data, MU, "acPhDis", START)
    assert error.value.code == "scattering_not_covered"
    with pytest.raises(StructureRefusal) as error:
        build_structure_view(data, ExplicitBands("vb_cb", carrier_type="p"), "acPh", START)
    assert error.value.code == "filling_not_covered"


def test_structure_curves_survive_huge_hall_at_5_k():
    settings = ExplicitBands("vb_cb", 0.0)
    t = np.array([5.0, 6.0])
    fake = {"seebeck": Measurement(t, np.ones(2) * 1e-4), "hall": Measurement(t, np.ones(2))}
    view = build_structure_view(
        fake, settings, "acPh", {"band_offset_k": 7100.0, "mass_ratio": 2.0, "m1": 1.0}
    )
    s, h = structure_curves(view, {**view.values})
    assert np.isfinite(s).all() and np.isfinite(h).all() and h[0] > 1e300


def test_m1_projection_with_values_beyond_float_squares():
    sigma = np.full(3, 1e-12)
    shape = np.array([1.0, 2.0, 3.0])
    m1, normalised, scale = project_m1(1e300 * shape, 2e-9 * shape, sigma, Bounds(1e-6, 1e250))
    assert np.allclose(normalised * scale, 2e-9 * shape / sigma, rtol=1e-12)
    assert m1 == pytest.approx(np.exp((np.log(1e300) - np.log(2e-9)) / 1.5), rel=1e-12)
    m1, _, _ = project_m1(1e300 * shape, 2e-9 * shape, sigma, Bounds(0.01, 100.0))
    assert m1 == 100.0
    m1, _, _ = project_m1(shape, -shape, sigma, Bounds(0.01, 100.0))
    assert m1 == 100.0
    with pytest.raises(OutsideDomain):
        project_m1(np.zeros(3), shape, sigma, Bounds(0.01, 100.0))


def _box(residual, names=("x", "y")):
    return Problem(tuple(names), lambda u: np.asarray(residual(u), dtype=float), 2)


def _lin(u, lo, hi):
    return lo + u * (hi - lo)


def test_profile_reoptimises_the_other_coordinates():
    # Q = (x − y)² + y²: profile Q_p(x) = x²/2, not the Q of the path through the minimum.
    problem = _box(lambda u: [_lin(u[0], -4, 4) - _lin(u[1], -4, 4), _lin(u[1], -4, 4)])
    walk = profile(problem, [(np.array([0.5, 0.5]), 0.0)], 0, 0.0, 4.0, Budget(20000))
    (iv,) = walk.intervals
    half = 8.0**0.5
    # The outer end of the final bracket: never inside the true edge, its Q_p within 5 % of Δ.
    outer = 8.4**0.5
    assert -outer <= _lin(iv.lower, -4, 4) <= -half
    assert half <= _lin(iv.upper, -4, 4) <= outer
    assert iv.complete and not (iv.open_lower or iv.open_upper)


def test_profile_keeps_two_branches_apart():
    # Q = 100(x² − 1)² + y²: two minima, two intervals around ±1.
    problem = _box(lambda u: [10 * (_lin(u[0], -2, 2) ** 2 - 1), _lin(u[1], -1, 1)])
    centers = [(np.array([0.25, 0.5]), 0.0), (np.array([0.75, 0.5]), 0.0)]
    walk = profile(problem, centers, 0, 0.0, 4.0, Budget(20000))
    assert len(walk.intervals) == 2
    lo, hi = walk.intervals
    assert _lin(lo.upper, -2, 2) < 0 < _lin(hi.lower, -2, 2)


def test_profile_of_a_weak_direction_is_wide():
    # Q = x² + 0.01 y²: |y| ≤ 10·√Δ = 20, inside the box ±30.
    problem = _box(lambda u: [_lin(u[0], -1, 1), 0.1 * _lin(u[1], -30, 30)])
    walk = profile(problem, [(np.array([0.5, 0.5]), 0.0)], 1, 0.0, 4.0, Budget(20000))
    (iv,) = walk.intervals
    assert 20.0 <= _lin(iv.upper, -30, 30) <= 420**0.5


def test_profile_reports_a_better_minimum():
    problem = _box(lambda u: [10 * (_lin(u[0], -2, 2) ** 2 - 1), _lin(u[1], -1, 1)])
    # A center beside the minimum at x = 1, with its Q (0.67) passed as the best.
    walk = profile(problem, [(np.array([0.76, 0.5]), 0.67)], 0, 0.67, 4.0, Budget(20000))
    assert walk.improved is not None and walk.improved.q < 0.5


@pytest.mark.parametrize(
    ("residual", "expected"),
    [
        (lambda u: [u[0], 0.0], "one_sided_sensitivity"),
        (lambda u: [u[0] + 1.0, 0.0], "pushes_past_bound"),
        (lambda u: [1.0, 0.0], "flat"),
    ],
)
def test_bound_check(residual, expected):
    problem = _box(residual, names=("x",))
    q = float(np.sum(np.square(residual(np.zeros(1)))))
    assert bound_check(problem, np.zeros(1), q, 0, Budget(1000))[0] == expected


def test_minimize_stops_on_its_budget():
    problem = _box(lambda u: [u[0] - 0.3, u[1] - 0.6])
    result = minimize(problem, np.array([0.9, 0.9]), Budget(2))
    assert result.status == "budget_reached"


def test_strict_path_leaves_out_starts_made_with_rho():
    view = build_structure_view(_data(), MU, "acPh", START)
    near = Candidate("smart start", TRUTH, uses_rho=True)
    strict = _refine(view, candidates=[near], start_uses_rho=False)
    assert strict.route == "strict"
    assert [a.status for a in strict.attempts if a.source == "smart start"] == ["uses_rho"]
    current = _refine(view, candidates=[near], from_current=True)
    assert current.route == "from_current"
    assert any(a.source == "smart start" and a.refined for a in current.attempts)
    # The start is left out; the B starts are filled from the middle of the bounds, not from it.
    only_b = _refine(view, start_uses_rho=True, refine=1, b_starts=True, refine_evaluations=300)
    assert only_b.attempts[0].status == "uses_rho"
    assert {a.source for a in only_b.attempts if a.start_q is not None} == {
        "B lower bound",
        "B centre",
        "B upper bound",
    }
    with pytest.raises(OutsideDomain):
        _refine(view, start_uses_rho=True, b_starts=False)


def test_a_time_limit_stops_and_says_so(monkeypatch):
    clock = iter(range(10**9))
    monkeypatch.setattr(strict_refine, "perf_counter", lambda: float(next(clock)))
    view = build_structure_view(_data(), MU, "acPh", START)
    result = refine_structure(view, settings=SearchSettings(seconds=200.0, b_starts=False))
    assert result.stopped_by == "time_limit" and not result.complete


def test_amplitude_for_every_branch_leaves_their_order():
    data = _data()
    view = build_structure_view(data, MU, "acPh", START)
    result = _refine(view)
    order = [b.values for b in result.branches]
    steps = amplitudes_by_branch(view, result, data["resistivity"], bounds=Bounds(0.1, 1e7))
    assert len(steps) == len(result.branches)
    assert steps[0].amplitude == pytest.approx(30.0, rel=1e-6) and steps[0].at_bound is None
    assert [b.values for b in result.branches] == order
    clipped = amplitudes_by_branch(view, result, data["resistivity"], bounds=Bounds(0.1, 10.0))
    assert clipped[0].amplitude == 10.0 and clipped[0].at_bound == "upper"
    with pytest.raises(ValueError):
        fit_amplitude(view, result.values, data["resistivity"], bounds=Bounds(0.1, 10.0), held=0.0)


def test_b_without_hall_is_refit_at_half_and_double():
    data = _data()
    view = build_structure_view({"seebeck": data["seebeck"]}, MU, "acPh", START)
    variants = b_variants(view, Bounds(0.1, 10.0))
    assert [v.value for v in variants] == [0.5, 2.0]
    assert [v.value for v in b_variants(view, Bounds(0.1, 1.5))] == [0.5, 1.5]
    rows = sensitivity(variants, settings=SearchSettings(evaluations=3000))
    assert all(r.values is not None and r.values["B"] == r.value for r in rows)
    with_hall = build_structure_view(data, MU, "acPh", START)
    assert b_variants(with_hall, Bounds(0.1, 10.0)) == []


def test_s_variants_change_only_s():
    view = build_structure_view(_data(), MU, "acPh", START)
    variants = s_variants(view)
    assert len(variants) == 4
    for v in variants:
        assert v.view.hall is view.hall
        assert np.array_equal(v.view.seebeck.sigma, view.seebeck.sigma)
    assert np.allclose(variants[0].view.seebeck.values, 1.03 * view.seebeck.values)


def test_bound_check_returns_the_better_point():
    problem = _box(lambda u: [u[0] - 0.5, 0.0], names=("x",))
    check, better = bound_check(problem, np.zeros(1), 0.25, 0, Budget(1000))
    assert check == "improvement_found" and better is not None and better.q < 0.25


def test_hall_of_the_wrong_sign_puts_m1_on_its_bound():
    data = _data()
    data["hall"] = Measurement(T, -data["hall"].values)
    view = build_structure_view(data, MU, "acPh", START)
    result = _refine(view)
    assert result.values["m1"] in (0.01, 100.0)


def test_route_held_b_and_m1_are_not_taken_from_a_start_made_with_rho():
    data = _data()
    start = START | {"B": 3.0, "m1": 2.0}
    view = build_structure_view(
        {"seebeck": data["seebeck"]}, MU, "acPh", start, start_uses_rho=True
    )
    assert view.values["B"] == 1.0 and view.values["m1"] == 1.0
    held = build_structure_view(
        {"seebeck": data["seebeck"]}, MU, "acPh", start, held=frozenset({"B"}), start_uses_rho=True
    )
    assert held.values["B"] == 3.0


def test_near_starts_keep_the_better_scored_one():
    view = build_structure_view(_data(), MU, "acPh", START)
    far = Candidate("worse", START | {"band_offset_k": 900.0 + 1e-3})
    near = Candidate("better", TRUTH)
    same = Candidate("better twin", TRUTH | {"band_offset_k": TRUTH["band_offset_k"] + 1e-3})
    result = _refine(view, [far, same, near], b_starts=False)
    sources = [a.source for a in result.attempts]
    by = dict(zip(sources, result.attempts, strict=True))
    assert by["better"].duplicate_of is None
    assert by["better twin"].duplicate_of == sources.index("better")
    assert (by["worse"].duplicate_of is None) != (by["start"].duplicate_of is None)


def test_zero_hall_with_an_absolute_error_is_used():
    data = _data()
    data["hall"] = Measurement(T, np.zeros_like(T))
    view = build_structure_view(
        data, MU, "acPh", START, absolute_errors={"seebeck": 1e-6, "hall": 1e-9}
    )
    assert view.hall is not None and "B" in view.free


def test_a_held_value_outside_its_bounds_is_refused():
    with pytest.raises(StructureRefusal) as error:
        build_structure_view(
            _data(),
            MU,
            "acPh",
            START | {"B": 20.0},
            held=frozenset({"B"}),
            bounds={"B": Bounds(0.1, 10.0)},
        )
    assert error.value.code == "held_outside_bounds"


def test_a_competitor_gives_no_interval_of_its_own():
    # Minima at x = −1 (Q = 0) and x = +1 (Q = 18): only the first is in the window.
    def residual(u):
        x = _lin(u[0], -2, 2)
        return [10 * (x * x - 1), 18**0.5 * (x > 0)]

    problem = _box(residual, names=("x",))
    centers = [(np.array([0.25]), 0.0), (np.array([0.75]), 18.0)]
    walk = profile(problem, centers, 0, 0.0, 4.0, Budget(20000))
    assert len(walk.intervals) == 1 and _lin(walk.intervals[0].upper, -2, 2) < 0


def test_running_out_of_budget_while_refining_is_reported():
    view = build_structure_view(_data(), MU, "acPh", START)
    result = _refine(view, [Candidate("near", TRUTH)], evaluations=20)
    assert not result.complete and result.stopped_by == "evaluations"


def test_an_unusable_start_is_recorded_not_used():
    view = build_structure_view(_data(), MU, "acPh", START)
    result = _refine(view, [Candidate("bad", START | {"mass_ratio": -1.0})])
    assert [a.status for a in result.attempts if a.source == "bad"] == ["invalid"]

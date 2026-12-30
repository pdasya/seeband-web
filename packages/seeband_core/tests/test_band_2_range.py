"""The range of Δ and m2/m1 that S (+ R_H) allows, on χ² surfaces of a known shape."""

import time
from types import SimpleNamespace

import numpy as np
import pytest
import seeband_core.band_2_range as band_2_range
import seeband_core.neural_band_fit as neural
from seeband_core.band_2_range import RangeCheck
from seeband_core.model_interface import Bounds
from seeband_core.nested_grid import K_PER_EV

DOF = 30
BEST = 54.4
# score_window(54.4, 30): 4 · χ²/ν above the best.
WIDTH = 4 * BEST / DOF
CURVATURE_EV, CURVATURE_LOG = 40000.0, 400.0


@pytest.fixture
def short_range_check():
    """The check is tested whole here."""


def _result(offset_ev, ratio, chi2):
    return SimpleNamespace(
        status="converged",
        parameters={"band_offset_k": offset_ev * K_PER_EV, "mass_ratio": ratio},
        diagnostics=SimpleNamespace(objectives={"seebeck": chi2}),
    )


def _bowls(*valleys):
    def chi2(offset_ev, ratio):
        return min(
            q + CURVATURE_EV * (offset_ev - o) ** 2 + CURVATURE_LOG * np.log(ratio / r) ** 2
            for o, r, q in valleys
        )

    return chi2


class _Surface(neural._Search):
    """A search whose refits read χ² from a surface. The free one of Δ and m2/m1 stays where it
    starts, as a refit that finds no better place; `joint` and `layout` can see another surface."""

    def __init__(self, chi2, joint=None, layout=None, free=None, box=None):
        self.box = box or {
            "band_offset_k": Bounds(0.0, 1.0 * K_PER_EV),
            "mass_ratio": Bounds(0.01, 100.0),
        }
        self.free, self.joint, self.layout = free or chi2, joint or chi2, layout or chi2
        self.shown = []
        self.run = SimpleNamespace(
            report=lambda *args: self.shown.append(args), began=time.perf_counter()
        )
        self.request = SimpleNamespace(wall_clock_limits=False, explicit_bands=None)

    def _at(self, surface, offset_k, ratio):
        value = surface(offset_k / K_PER_EV, ratio)
        return None if value is None else _result(offset_k / K_PER_EV, ratio, value)

    def fit_free(self, start, boxes):
        return self._at(self.free, start["band_offset_k"], start["mass_ratio"])

    def fit_joint(self, start, held):
        return self._at(self.joint, start["band_offset_k"], start["mass_ratio"])

    def fit_layout(self, near, offset_k, ratio):
        return self._at(self.layout, offset_k, ratio)


def _bracketed(search, offset_ev=0.37, ratio=0.5, fitted=()):
    return search.bracketed(_result(offset_ev, ratio, BEST), BEST, DOF, list(fitted))


def test_the_ends_are_the_last_values_inside_the_window():
    determined, (ranges, opened), reason = _bracketed(_Surface(_bowls((0.37, 0.5, BEST))))
    assert determined and reason is None
    assert opened == {"band_offset_k": (False, False), "mass_ratio": (False, False)}
    half_ev = (WIDTH / CURVATURE_EV) ** 0.5
    low, high = (v / K_PER_EV for v in ranges["band_offset_k"])
    assert 0.37 - half_ev <= low <= 0.37 - half_ev + 0.005
    assert 0.37 + half_ev - 0.005 <= high <= 0.37 + half_ev
    half_log = (WIDTH / CURVATURE_LOG) ** 0.5
    low, high = np.log(np.array(ranges["mass_ratio"]) / 0.5)
    assert -half_log <= low <= -half_log + np.log(1.05)
    assert half_log - np.log(1.05) <= high <= half_log


def test_each_open_end_is_told_apart_from_the_closed_ones():
    # Flat towards small m2/m1 only.
    def chi2(offset_ev, ratio):
        return _bowls((0.37, 0.5, BEST))(offset_ev, max(ratio, 0.5))

    determined, (ranges, opened), reason = _bracketed(_Surface(chi2))
    assert not determined
    assert opened == {"band_offset_k": (False, False), "mass_ratio": (True, False)}
    assert ranges["mass_ratio"][0] == pytest.approx(0.01)
    assert (reason.reason, reason.parameter) == ("range_to_search_edge", "mass_ratio")


def test_a_choice_on_a_bound_is_open_there_only():
    _, (_, opened), reason = _bracketed(_Surface(_bowls((0.0, 0.5, BEST))), offset_ev=0.0)
    assert opened["band_offset_k"] == (True, False)
    assert (reason.reason, reason.parameter) == ("range_to_search_edge", "band_offset_k")


@pytest.mark.parametrize("way", ["free", "joint", "layout"])
def test_a_value_is_outside_only_where_every_way_of_fitting_it_says_so(way):
    narrow, wide = (
        _bowls((0.37, 0.5, BEST)),
        lambda o, r: _bowls((0.37, 0.5, BEST))(0.37 + (o - 0.37) / 3, r),
    )
    _, (alone, _), _ = _bracketed(_Surface(narrow))
    _, (both, _), _ = _bracketed(_Surface(narrow, **{way: wide}))
    half_ev = 3 * (WIDTH / CURVATURE_EV) ** 0.5
    assert alone["band_offset_k"][1] < both["band_offset_k"][1]
    assert both["band_offset_k"][1] / K_PER_EV == pytest.approx(0.37 + half_ev, abs=0.006)


def test_a_valley_past_a_gap_is_found_and_named_but_not_joined_to_the_range():
    # No fit of the search lies in it: only the look past the ends finds it, which can miss a
    # valley narrower than its steps.
    valley, second = _bowls((0.37, 0.5, BEST)), (0.67, 0.12, BEST + 1.0)

    def two(offset_ev, ratio):
        o, half_width, chi2 = second
        far = max(abs(offset_ev - o) - half_width, 0.0)
        return min(valley(offset_ev, ratio), _bowls((0.0, 0.5, chi2))(far, ratio))

    determined, (ranges, opened), reason = _bracketed(_Surface(two))
    assert not determined and reason.reason == "equal_fit_elsewhere"
    assert reason.layout["band_offset_k"] / K_PER_EV == pytest.approx(0.67, abs=0.14)
    assert ranges["band_offset_k"][1] / K_PER_EV < 0.4 and not any(opened["band_offset_k"])


def test_a_lower_fit_is_the_reason_whatever_the_ends_are():
    lower = _Surface(_bowls((0.37, 0.5, BEST), (0.40, 0.5, 40.0)))
    determined, _, reason = _bracketed(lower)
    assert not determined and reason.reason == "lower_fit_found"
    assert reason.layout["band_offset_k"] / K_PER_EV == pytest.approx(0.40, abs=0.01)


def test_a_closed_but_wide_range_does_not_determine_the_answer():
    wide = _Surface(lambda o, r: _bowls((0.37, 0.5, BEST))(0.37 + (o - 0.37) / 4, r))
    determined, (_, opened), reason = _bracketed(wide)
    assert not determined and not any(opened["band_offset_k"])
    assert (reason.reason, reason.parameter) == ("range_wide", "band_offset_k")


def test_a_refit_without_a_result_is_no_end():
    def fails_above(offset_ev, ratio):
        return None if offset_ev > 0.375 else _bowls((0.37, 0.5, BEST))(offset_ev, ratio)

    _, (_, opened), reason = _bracketed(_Surface(fails_above))
    assert opened["band_offset_k"] == (False, True)
    assert (reason.reason, reason.parameter) == ("profile_fit_failed", "band_offset_k")


def test_a_poor_fit_beside_a_refit_without_a_result_is_no_end():
    # Past 0.371 eV nothing can be fitted near the answer's m2/m1; its neighbours can, but poorly.
    def fails_near(offset_ev, ratio):
        lost = offset_ev > 0.371 and abs(np.log(ratio / 0.5)) < 0.1
        return None if lost else _bowls((0.37, 0.5, BEST))(offset_ev, ratio)

    determined, _, reason = _bracketed(_Surface(fails_near))
    assert not determined
    assert (reason.reason, reason.parameter) == ("profile_fit_failed", "band_offset_k")


def test_the_check_stops_at_its_limit_of_refits_and_says_so(monkeypatch):
    monkeypatch.setattr(band_2_range, "MAX_FITS", 3)
    _, (ranges, opened), reason = _bracketed(_Surface(_bowls((0.37, 0.5, BEST))))
    assert opened["mass_ratio"] == (True, True)
    # Nothing was looked at on that side.
    assert ranges["mass_ratio"] == (0.5, 0.5) and reason.reason == "range_check_cut_short"


def test_a_stop_says_how_far_the_check_came_only_where_it_looked_at_both_sides(monkeypatch):
    def flat(offset_ev, ratio):
        return BEST if ratio > 0.3 else BEST + 100.0

    box = {"mass_ratio": Bounds(1e-9, 1e9)}
    whole = _Surface(flat, box=box)
    _, (_, opened), reason = _bracketed(whole)
    assert opened["mass_ratio"] == (False, True) and reason.reason == "range_to_search_edge"
    monkeypatch.setattr(band_2_range, "MAX_FITS", len(whole.shown) - 1)
    _, (ranges, _), reason = _bracketed(_Surface(flat, box=box))
    assert reason.reason == "range_past_steps" and reason.checked == ranges["mass_ratio"]
    monkeypatch.setattr(band_2_range, "MAX_FITS", 3)
    _, _, reason = _bracketed(_Surface(flat, box=box))
    assert reason.reason == "range_check_cut_short"


def test_a_stop_past_the_ends_leaves_them_closed_but_nothing_determined(monkeypatch):
    whole = _Surface(_bowls((0.37, 0.5, BEST)))
    _, expected, _ = _bracketed(whole)
    monkeypatch.setattr(band_2_range, "MAX_FITS", len(whole.shown) - 5)
    determined, found, reason = _bracketed(_Surface(_bowls((0.37, 0.5, BEST))))
    assert not determined and reason.reason == "range_check_cut_short"
    assert found == expected


def test_a_stop_within_the_third_way_is_no_end(monkeypatch):
    monkeypatch.setattr(band_2_range, "MAX_FITS", 9)
    _, (_, opened), _ = _bracketed(_Surface(_bowls((0.37, 0.5, BEST))))
    assert opened["band_offset_k"][0]


@pytest.mark.parametrize("upper_ev", [0.6, 0.7, 0.8, 0.9, 1.0])
def test_a_valley_at_the_bound_is_found(upper_ev):
    box = {"band_offset_k": Bounds(0.0, upper_ev * K_PER_EV), "mass_ratio": Bounds(0.01, 100.0)}
    two = _bowls((0.37, 0.5, BEST), (upper_ev, 0.5, BEST))
    determined, _, reason = _bracketed(_Surface(two, box=box))
    assert not determined and reason.reason == "equal_fit_elsewhere"


def test_a_fit_as_good_past_a_closed_end_is_named_though_another_end_is_open():
    # Flat towards small Δ; the refits along m2/m1 miss the fit at 2.0 that the search had made.
    def chi2(offset_ev, ratio):
        return _bowls((0.37, 0.5, BEST))(max(offset_ev, 0.37), ratio)

    _, (_, opened), reason = _bracketed(_Surface(chi2), fitted=[_result(0.37, 2.0, BEST)])
    assert opened["band_offset_k"][0] and not any(opened["mass_ratio"])
    assert reason.reason == "equal_fit_elsewhere" and reason.layout["mass_ratio"] == 2.0


def test_a_slightly_lower_fit_beside_the_answer_is_the_same_answer():
    beside = _result(0.372, 0.51, BEST - 0.1)
    determined, _, reason = _bracketed(_Surface(_bowls((0.37, 0.5, BEST))), fitted=[beside])
    assert determined and reason is None


def test_the_check_stops_at_its_time():
    check = RangeCheck(
        _Surface(_bowls((0.37, 0.5, BEST))), _result(0.37, 0.5, BEST), BEST + WIDTH, budget_s=-1.0
    )
    assert {end.kind for pair in check.run().values() for end in pair} == {"stopped"}
    assert check.fits == 0


def test_the_values_shown_stay_the_chosen_ones():
    search = _Surface(_bowls((0.37, 0.5, BEST)))
    _bracketed(search)
    assert search.shown and all(
        shown[0].parameters["band_offset_k"] == 0.37 * K_PER_EV for shown in search.shown
    )
    assert [shown[2] for shown in search.shown] == [
        f"range {n + 1}" for n in range(len(search.shown))
    ]


def test_refits_that_fail_within_the_range_are_no_end():
    def gap_in_the_fits(offset_ev, ratio):
        return None if 0.372 < offset_ev < 0.3995 else _bowls((0.37, 0.5, BEST))(offset_ev, ratio)

    determined, (_, opened), reason = _bracketed(_Surface(gap_in_the_fits))
    assert not determined and opened["band_offset_k"] == (False, True)
    assert reason.reason == "profile_fit_failed"


def test_a_mass_ratio_bound_of_zero_is_searched_to_a_floor():
    box = {"mass_ratio": Bounds(0.0, 10.0)}
    flat = _Surface(lambda o, r: BEST, box=box)
    _, (ranges, opened), _ = _bracketed(flat)
    assert ranges["mass_ratio"] == pytest.approx((0.01, 10.0)) and opened["mass_ratio"] == (
        True,
        True,
    )

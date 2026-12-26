import numpy as np
import pytest
from seeband_core.explicit_transport import explicit_curves
from seeband_core.model_interface import Bounds, ExplicitBands, Measurement
from seeband_core.strict_refine import Candidate, SearchSettings, fit_structure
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
T_S = np.linspace(100.0, 600.0, 11)


def _curves(t, truth=TRUTH):
    return explicit_curves(MU, "dpb_s_rho_rh", truth, np.asarray(t, float), "acPh", 1.0, 1.0)


def _data(hall_t):
    s = _curves(T_S)
    out = {
        "seebeck": Measurement(T_S, s["seebeck_v_per_k"]),
        "resistivity": Measurement(T_S, s["resistivity_ohm_m"]),
    }
    if len(hall_t):
        out["hall"] = Measurement(np.asarray(hall_t, float), _curves(hall_t)["hall_m3_per_c"])
    return out


@pytest.mark.parametrize(
    ("hall_t", "rule", "b_free"),
    [
        ([], "no_hall", False),
        ([300.0], "one_temperature", False),
        ([300.0, 300.0], "one_temperature", False),
        ([300.0, 310.0], "data", True),
        ([150.0, 550.0], "data", True),
        ([150.0, 350.0, 550.0], "data", True),
        (np.linspace(100.0, 600.0, 10), "data", True),
    ],
)
def test_the_rule_for_b_follows_distinct_hall_temperatures(hall_t, rule, b_free):
    view = build_structure_view(_data(hall_t), MU, "acPh", START)
    assert view.b_rule == rule
    assert ("B" in view.free) == b_free
    assert view.hall_temperatures == len(set(np.asarray(hall_t, float).tolist()))


def test_one_hall_temperature_holds_b_but_keeps_the_point_for_m1():
    view = build_structure_view(_data([300.0]), MU, "acPh", START)
    assert view.hall is not None and view.projects_m1
    assert {a.name: a.reason for a in view.assumptions}["B"] == "R_H at one temperature only"


def test_a_user_hold_of_b_wins():
    view = build_structure_view(
        _data(np.linspace(100.0, 600.0, 10)), MU, "acPh", START, held=frozenset({"B"})
    )
    assert view.b_rule == "user" and "B" not in view.free


def test_zero_hall_counts_only_with_an_absolute_error():
    data = _data([150.0, 550.0])
    data["hall"] = Measurement(data["hall"].temperature_k, np.zeros(2))
    assert build_structure_view(data, MU, "acPh", START).b_rule == "no_hall"
    view = build_structure_view(
        data, MU, "acPh", START, absolute_errors={"seebeck": 1e-6, "hall": 1e-9}
    )
    assert view.b_rule == "data"


def test_fixed_density_follows_the_same_rule():
    settings = ExplicitBands("vb_cb", 2e25)
    start = {k: v for k, v in START.items() if k != "mu_300_k"}
    data = _data([300.0])
    view = build_structure_view(data, settings, "acPh", start)
    assert view.b_rule == "one_temperature" and "m1" in view.free


def test_b0_outside_the_bounds_of_b_is_a_conflict():
    with pytest.raises(StructureRefusal) as error:
        build_structure_view(_data([300.0]), MU, "acPh", START, bounds={"B": Bounds(2.0, 10.0)})
    assert error.value.code == "b0_outside_bounds"


def test_rho_does_not_change_the_decision():
    data = _data([150.0, 350.0, 550.0])
    first = build_structure_view(data, MU, "acPh", START)
    data["resistivity"] = Measurement(T_S[:3], np.ones(3))
    second = build_structure_view(data, MU, "acPh", START)
    del data["resistivity"]
    third = build_structure_view(data, MU, "acPh", START)
    assert first.b_rule == second.b_rule == third.b_rule
    assert first.fingerprint() == second.fingerprint() == third.fingerprint()


def test_held_b_is_refit_at_half_and_double():
    view = build_structure_view(_data([300.0]), MU, "acPh", START)
    fit = fit_structure(view, [Candidate("near", TRUTH)], SearchSettings(b_starts=False))
    assert not fit.b.free and fit.b.reason == "R_H at one temperature"
    assert fit.result.values["m1"] == pytest.approx(1.3, rel=1e-4)
    assert [r.value for r in fit.b_sensitivity] == [0.5, 2.0]


@pytest.mark.parametrize("cap", [3000, None])
def test_b_is_kept_free_only_on_a_closed_profile(cap):
    view = build_structure_view(_data(np.linspace(100.0, 600.0, 10)), MU, "acPh", START)
    settings = SearchSettings(b_starts=False, b_profile_evaluations=cap)
    fit = fit_structure(view, [Candidate("near", TRUTH)], settings)
    assert fit.b.rule == "data" and fit.b.b_range is not None
    closed = fit.b.b_range.complete and not any(
        lo or hi for _, _, lo, hi in fit.b.b_range.intervals
    )
    assert fit.b.free == closed
    assert ("B" in fit.result.free) == fit.b.free
    assert bool(fit.b_sensitivity) != fit.b.free


def test_a_capped_b_profile_is_incomplete_and_keeps_b0():
    view = build_structure_view(_data(np.linspace(100.0, 600.0, 10)), MU, "acPh", START)
    near = [Candidate("near", TRUTH)]
    fit = fit_structure(view, near, SearchSettings(b_starts=False, b_profile_evaluations=5))
    assert not fit.b.free and fit.b.reason == "B profile incomplete"
    assert fit.result.values["B"] == START["B"]
    assert [r.value for r in fit.b_sensitivity] == [0.5, 2.0]

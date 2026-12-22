"""Independent scoring of the fit check (plan v3.3): fixed σ, measured temperatures."""

import numpy as np
from neural_start import evaluation
from neural_start.fitcheck import (
    Window,
    _fit,
    _project,
    arm_alpha,
    to_fermi_energy,
    to_reference_potential,
    truth_start,
)
from neural_start.priors import K_PER_EV
from seeband_core.explicit_transport import density_settings, explicit_curves
from seeband_core.model_interface import ExplicitBands

TRUTH = {
    "m1": 1.2,
    "mass_ratio": 2.0,
    "band_offset_k": 0.2 * K_PER_EV,
    "fermi_energy": -0.03 * K_PER_EV,
    "A": 4.0e4,
    "B": 1.0,
}


def _window() -> Window:
    t = np.array([300.0, 400.0, 500.0, 600.0, 700.0])
    settings = density_settings(ExplicitBands("vb_cb", carrier_type=None), TRUTH, 1.0, 1.0)
    curves = explicit_curves(settings, "dpb_s_rho_rh", TRUTH, t, "acPh", 1.0, 1.0, kind="measured")
    meas = {
        "seebeck": (t.tolist(), list(curves["seebeck_v_per_k"])),
        "resistivity": (t.tolist(), list(curves["resistivity_ohm_m"])),
        "hall": (t.tolist(), list(curves["hall_m3_per_c"])),
    }
    return Window(0, 0, "vb_cb", 1, 1, "acPh", "dpb_s_rho_rh", meas, dict(TRUTH))


def test_truth_scores_zero_at_measured_temperatures() -> None:
    w = _window()
    s = evaluation.score(w, TRUTH, evaluation.sigma(w.measurements))
    assert all(v < 1e-18 for v in s["channels"].values())


def test_sigma_does_not_depend_on_the_candidate() -> None:
    w = _window()
    sig = evaluation.sigma(w.measurements)
    low = TRUTH | {"fermi_energy": TRUTH["fermi_energy"] - 0.01 * K_PER_EV}
    high = TRUTH | {"fermi_energy": TRUTH["fermi_energy"] + 0.01 * K_PER_EV}
    a = evaluation.score(w, low, sig)
    b = evaluation.score(w, high, sig)
    # Same σ for both: the S channel scores are sums of squared residuals over the same σ.
    for cand, s in ((low, a), (high, b)):
        settings = density_settings(ExplicitBands("vb_cb", carrier_type=None), cand, 1.0, 1.0)
        t = np.array(w.measurements["seebeck"][0])
        c = explicit_curves(settings, w.mode, cand, t, "acPh", 1.0, 1.0, kind="measured")
        r = (np.asarray(c["seebeck_v_per_k"]) - np.array(w.measurements["seebeck"][1])) / sig[
            "seebeck"
        ]
        assert np.isclose(s["channels"]["seebeck"], float(np.sum(r * r)), rtol=1e-12)


def test_dof_counts_shape_and_keeps_raw() -> None:
    w = _window()  # 5 points per channel, S+ρ+R_H, acPh
    nu = evaluation.dof(w, 6)
    assert nu["s"] == 5 - 4 and nu["s_hall"] == 10 - 5
    few = Window(0, 0, "vb_cb", 1, 1, "acPhDis", "dpb_s_rho_rh", w.measurements, {})
    nu = evaluation.dof(few, 8)
    assert nu["s_raw"] == 5 - 6 and nu["s"] == 1


def test_starts_differing_only_in_shape_are_distinct() -> None:
    from neural_start.fitcheck import _distinct

    a = dict(TRUTH)
    assert not _distinct(a, dict(a))
    assert _distinct(a, a | {"B": 3.0})
    assert not _distinct(a, a | {"B": 1.1})


def test_start_outside_bounds_is_logged_with_its_parameter() -> None:
    # Review 21.12: the core's "Start values outside bounds" ended as a bare failure.
    from neural_start import fitcheck

    w = _window()
    start = fitcheck.truth_start(w) | {"mass_ratio": 1.0e-6}
    record = fitcheck._fit(w, start, "joint", 0)
    assert record["failed"]
    names = [v["parameter"] for v in record["bound_violations"]]
    assert "mass_ratio" in names


ALPHA = -3.0e-4


def _sloped_window() -> Window:
    t = np.array([300.0, 400.0, 500.0, 600.0, 700.0])
    plain = density_settings(ExplicitBands("vb_cb", carrier_type=None), TRUTH, 1.0, 1.0)
    settings = ExplicitBands(
        "vb_cb", plain.net_electron_density_per_m3, band_offset_slope_ev_per_k=ALPHA
    )
    curves = explicit_curves(settings, "dpb_s_rho_rh", TRUTH, t, "acPh", 1.0, 1.0, kind="measured")
    meas = {
        "seebeck": (t.tolist(), list(curves["seebeck_v_per_k"])),
        "resistivity": (t.tolist(), list(curves["resistivity_ohm_m"])),
        "hall": (t.tolist(), list(curves["hall_m3_per_c"])),
    }
    return Window(
        0, 0, "vb_cb", 1, 1, "acPh", "dpb_s_rho_rh", meas, dict(TRUTH), alpha=ALPHA, held=True
    )


def test_a_vector_is_scored_under_the_slope_it_was_fitted_with() -> None:
    w = _sloped_window()
    sig = evaluation.sigma(w.measurements)
    held = evaluation.score(w, TRUTH, sig, ALPHA)["channels"]
    constant = evaluation.score(w, TRUTH, sig)["channels"]
    assert all(v < 1e-18 for v in held.values())
    assert constant["seebeck"] > 1.0


def test_reference_potential_round_trip_keeps_the_excess() -> None:
    w = _sloped_window()
    mu = to_reference_potential(w, TRUTH)
    assert "fermi_energy" not in mu
    back = to_fermi_energy(w, mu)
    assert abs(back["fermi_energy"] - TRUTH["fermi_energy"]) < 1e-6 * K_PER_EV


def test_held_slope_truth_refine_stays_at_the_truth() -> None:
    w = _sloped_window()
    a = _fit(w, truth_start(w), "joint", 0, held=True)
    assert not a.get("failed"), a["status"]
    assert a["alpha"] == ALPHA
    score = evaluation.score(w, a["values"], evaluation.sigma(w.measurements), ALPHA)
    assert score["metrics"]["all"] < 1e-6


def test_scale_projection_uses_the_arm_slope() -> None:
    w = _sloped_window()
    start = truth_start(w) | {"A": 1.0e4, "m1": 0.5}
    held = _project(w, _project(w, start, "m1", "hall", ALPHA), "A", "resistivity", ALPHA)
    assert abs(held["m1"] / TRUTH["m1"] - 1) < 1e-3
    assert abs(held["A"] / TRUTH["A"] - 1) < 1e-3
    constant = _project(w, start, "m1", "hall")
    assert abs(constant["m1"] / TRUTH["m1"] - 1) > 1e-3


def test_unknown_slope_arm_never_sees_the_true_slope() -> None:
    w = _sloped_window()
    assert arm_alpha(w, "flow_c") == ALPHA
    assert arm_alpha(w, "flow_c_unknown") == 0.0
    assert arm_alpha(Window(**(w.__dict__ | {"held": False})), "flow_c") == 0.0

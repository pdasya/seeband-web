"""P23 (#180): profiles and fit-range stability of a converged verified fit."""

import math

import numpy as np
import pytest
from seeband_core import fit_stability as fs
from seeband_core import math_module as mm
from seeband_core.demo_dataset import load_demo_dataset
from seeband_core.model_catalog import registry
from seeband_core.model_interface import Bounds, FitRequest, Measurement
from seeband_core.model_scales import default_start
from seeband_core.neural_nets import predict_band_parameters, start_values

WIDE = Bounds(-1e6, 1e6)


def _linear_objective(design: np.ndarray, data: np.ndarray, names: list[str], sigma: float):
    def predict(values):
        return {"seebeck": design @ np.array([values[n] for n in names])}

    return fs._JointObjective(predict, {"seebeck": data}, {"seebeck": sigma}, ())


def test_a_linear_profile_crosses_at_1_96_standard_errors():
    """For linear least squares with known noise, delta chi^2 = ((a - a_hat) / se)^2 exactly."""
    rng = np.random.default_rng(4)
    x = np.linspace(0.0, 1.0, 25)
    design = np.column_stack((np.ones_like(x), x))
    sigma = 0.05
    data = design @ np.array([1.0, 2.0]) + sigma * rng.standard_normal(x.size)
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)
    se = np.sqrt(np.diag(sigma**2 * np.linalg.inv(design.T @ design)))
    names = ["a", "b"]
    centre = dict(zip(names, map(float, theta), strict=True))
    objective = _linear_objective(design, data, names, sigma)

    profile, ended_early = fs._profile(
        objective,
        fs._Budget(60.0),
        centre,
        "b",
        ["a"],
        {"a": 1.0, "b": 2.0},
        {"a": WIDE, "b": WIDE},
        float(se[1]),
        lambda: None,
    )

    assert not ended_early
    assert profile.lower_end == profile.upper_end == "crossed"
    half_width = math.sqrt(fs.PROFILE_THRESHOLD) * se[1]
    assert profile.lower == pytest.approx(theta[1] - half_width, rel=1e-6)
    assert profile.upper == pytest.approx(theta[1] + half_width, rel=1e-6)
    assert profile.lowest_delta_chi_square == pytest.approx(0.0, abs=1e-9)
    assert profile.better_start is None
    for point in profile.points:
        expected = ((point.value - theta[1]) / se[1]) ** 2
        assert point.delta_chi_square == pytest.approx(expected, rel=1e-6, abs=1e-9)


def test_a_profile_that_reaches_a_bound_says_so():
    x = np.linspace(0.0, 1.0, 10)
    design = np.ones((10, 1))
    data = 0.5 + 0.0 * x
    data[::2] += 0.3
    data[1::2] -= 0.3
    profile, _ = fs._profile(
        _linear_objective(design, data, ["a"], 1.0),
        fs._Budget(60.0),
        {"a": 0.5},
        "a",
        [],
        {"a": 1.0},
        {"a": Bounds(0.4, 0.7)},
        0.05,
        lambda: None,
    )
    assert profile.lower_end == profile.upper_end == "bound"
    assert profile.lower is None and profile.upper is None
    assert [p.value for p in profile.points][0] == 0.4
    assert [p.value for p in profile.points][-1] == 0.7


def test_a_profile_finds_a_better_point_away_from_the_centre():
    x = np.linspace(0.0, 1.0, 20)
    design = np.column_stack((np.ones_like(x), x))
    data = design @ np.array([1.0, 2.0])
    names = ["a", "b"]
    profile, _ = fs._profile(
        _linear_objective(design, data, names, 0.01),
        fs._Budget(60.0),
        {"a": 1.3, "b": 2.0},
        "a",
        ["b"],
        {"a": 1.0, "b": 2.0},
        {"a": WIDE, "b": WIDE},
        0.1,
        lambda: None,
    )
    # The others are refitted at the centre, so the increase is measured from that profile point.
    assert profile.centre_excess is not None and profile.centre_excess > 0
    assert profile.lowest_delta_chi_square is not None
    assert profile.lowest_delta_chi_square < -fs.PROFILE_THRESHOLD
    assert profile.better_start is not None
    assert abs(profile.better_start["a"] - 1.0) < abs(1.3 - 1.0)


def test_the_budget_ends_a_profile_and_says_so():
    x = np.linspace(0.0, 1.0, 10)
    design = np.column_stack((np.ones_like(x), x))
    data = design @ np.array([1.0, 2.0]) + 0.01 * np.cos(9 * x)
    budget = fs._Budget(0.0)
    profile, ended_early = fs._profile(
        _linear_objective(design, data, ["a", "b"], 0.01),
        budget,
        {"a": 1.0, "b": 2.0},
        "a",
        ["b"],
        {"a": 1.0, "b": 2.0},
        {"a": WIDE, "b": WIDE},
        0.01,
        lambda: None,
    )
    assert ended_early
    assert profile.lower_end == profile.upper_end == "budget"


def test_sub_ranges_hold_two_thirds_of_the_temperatures_each():
    t = np.arange(100.0, 400.0, 20.0)  # 15 temperatures
    mode = registry.get("dpb").describe().fit_mode("dpb_s")
    request = FitRequest("dpb_s", {"seebeck": Measurement(t, np.ones_like(t))}, {})
    ranges = fs._sub_ranges(request, mode)
    assert ranges == {"lower": (100.0, 280.0), "upper": (200.0, 380.0)}


def _dpb_s_rho_demo():
    demo = load_demo_dataset().measurements
    model = registry.get("dpb")
    mode = model.describe().fit_mode("dpb_s_rho")
    request = FitRequest(
        "dpb_s_rho", {q: demo[q] for q in mode.quantities}, default_start(mode), scattering="acPh"
    )
    return model, request, model.fit(request)


@pytest.mark.extended
def test_inv1_profiles_of_the_correlated_pair_cover_the_truth():
    """Demo data (synthetic, B = 1, m_eff = 1.2): the weakly determined pair gets profiles."""
    model, request, result = _dpb_s_rho_demo()
    found = model.stability(request, result.parameters, time_budget_s=600.0)

    assert found.complete and found.centre_status == "converged"
    profiled = {p.parameter: p for p in found.profiles}
    assert set(profiled) == {"m_eff", "B"}
    for name, truth in (("m_eff", 1.2), ("B", 1.0)):
        profile = profiled[name]
        assert profile.lower_end == profile.upper_end == "crossed"
        assert profile.lower < result.parameters[name] < profile.upper
        assert profile.lower < truth < profile.upper
    # B over its physical 0.1–10 (D33) no longer ends at the old 1.1 bound on the upper
    # sub-range, so both sub-ranges agree with the full fit, not only conditionally.
    for sub_range in found.sub_ranges:
        assert {c.finding for c in sub_range.by_parameter.values()} == {"consistent"}
    assert found.range_dependent == ()
    assert result.parameters == model.fit(request).parameters


def _s13b(draws: int) -> list[tuple]:
    """The review's s13b: near bipolar onset the net start puts E_F inside the gap."""
    temperature_k = np.linspace(100.0, 800.0, 15)
    clean = mm.dpb_see_vs_temp(temperature_k, 1.2, 1500.0, -50.0, 1.0)
    rng = np.random.default_rng(13)
    model = registry.get("dpb")
    mode = model.describe().fit_mode("dpb_s")
    found = []
    for _ in range(draws):
        data = clean * (1 + 0.01 * rng.standard_normal(clean.size))
        start = default_start(mode) | start_values(
            predict_band_parameters(temperature_k, data), mode
        )
        request = FitRequest(
            "dpb_s", {"seebeck": Measurement(temperature_k, data)}, start, scattering="acPh"
        )
        found.append((model, request, model.fit(request), None))
    return found


def _recovered(values) -> bool:
    return all(
        abs(values[name] - truth) <= 0.05 * abs(truth)
        for name, truth in (("m_eff", 1.2), ("band_gap", 1500.0), ("fermi_energy", -50.0))
    )


def _check_s13b(cases: list[tuple]) -> int:
    """How many land within 5 %, and that no other one claims a determined band 2.

    Before D33 the legacy gap was bounded to ±3000 K and a trapped fit was recovered from the E_F
    profile's better start (38 of 40); none of 40 is now. With the gap at ±12000 K (Illia,
    2026-12-07) the sequential S fit from the net start pushes band 2 out to about 10000 K instead,
    where it changes no curve:
    that is not a recovery, and the result must say the gap and E_F are not determined.
    """
    recovered = 0
    for _, _, result, _ in cases:
        if _recovered(result.parameters):
            recovered += 1
            continue
        assert result.parameters["band_gap"] > 3000.0
        # Converged with the gap not determined, or stopped at the iteration limit unassessed.
        expected = "not_determined" if result.status == "converged" else "not_assessed"
        assert result.parameter_status["band_gap"] == expected
        assert result.parameter_status["fermi_energy"] == "not_determined"
        assert "band_gap" not in result.parameter_errors
    return recovered


def test_s13b_a_trapped_fit_pushes_band_2_away_and_says_so():
    # Both draws are trapped and not recovered with the wider gap (recorded, D33).
    assert _check_s13b(_s13b(2)) == 0


@pytest.mark.extended
def test_s13b_all_40_trapped_fits_claim_no_determined_band_2():
    # Recorded 2026-12-07: none of 40 recovered; 32 converge with the gap not determined, 8 stop
    # at the iteration limit.
    assert _check_s13b(_s13b(40)) == 0


def test_a_sub_range_refit_keeps_its_share_of_the_measured_points():
    # 30 interpolated points from 12 measured ones: a sub-range of 20 counts as 8 measured points,
    # not 12, so its errors are not smaller than the full range's.
    mode = registry.get("dpb").describe().fit_mode("dpb_s_rho")
    t = np.linspace(100.0, 400.0, 30)
    data = {q: Measurement(t, np.full(30, 1e-4)) for q in mode.quantities}
    request = FitRequest(
        "dpb_s_rho",
        data,
        default_start(mode),
        scattering="acPh",
        measured_points={"seebeck": 12, "resistivity": 12},
    )
    sent = []

    class Budget:
        def allows_another(self):
            return True

        def fit(self, fit, request):
            sent.append(request)
            raise _Stop

    class _Stop(Exception):
        pass

    with pytest.raises(_Stop):
        fs._fit_sub_range(None, Budget(), request, mode, None, [], "lower", 100.0, t[19])
    assert {q: m.temperature_k.size for q, m in sent[0].measurements.items()} == {
        "seebeck": 20,
        "resistivity": 20,
    }
    assert sent[0].measured_points == {"seebeck": 8, "resistivity": 8}

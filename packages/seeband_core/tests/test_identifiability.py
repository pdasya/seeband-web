"""P23 (#180): local identifiability of a fit result, and the statuses it feeds."""

import numpy as np
import pytest
from seeband_core import math_module as mm
from seeband_core.demo_dataset import load_demo_dataset
from seeband_core.identifiability import RELATIVE_STEP, assess, range_edges
from seeband_core.known_issues import fermi_energy_in_gap
from seeband_core.model_catalog import registry
from seeband_core.model_interface import Bounds, FitRequest, FitStopped, Measurement
from seeband_core.model_scales import default_start
from seeband_core.neural_nets import predict_band_parameters, start_values

WIDE = Bounds(-1e6, 1e6)


def _linear(design: np.ndarray, data: np.ndarray, names: list[str]):
    def residuals(values):
        theta = np.array([values[name] for name in names])
        return {"seebeck": design @ theta - data}

    return residuals


def test_standard_errors_match_the_linear_least_squares_covariance():
    rng = np.random.default_rng(1)
    design = np.column_stack((np.ones(30), np.linspace(0.0, 1.0, 30)))
    data = design @ np.array([2.0, -3.0]) + 0.05 * rng.standard_normal(30)
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)
    names = ["a", "b"]
    values = dict(zip(names, theta, strict=True))

    found = assess(
        _linear(design, data, names), values, names, dict.fromkeys(names, WIDE), {"seebeck": data}
    )

    residual = design @ theta - data
    variance = float(residual @ residual) / (30 - 2)
    covariance = variance * np.linalg.inv(design.T @ design)
    expected = np.sqrt(np.diag(covariance))
    assert found.errors_assessed
    assert not found.rank_deficient
    for i, name in enumerate(names):
        assert found.by_parameter[name].standard_error == pytest.approx(expected[i], rel=1e-5)
    expected_correlation = covariance[0, 1] / (expected[0] * expected[1])
    assert found.correlations[0][1] == pytest.approx(expected_correlation, rel=1e-5)
    assert values == dict(zip(names, theta, strict=True))


def test_by_temperature_matches_least_squares_without_each_range():
    """A step that only the high temperatures see: without them its parameter is undetermined."""
    rng = np.random.default_rng(2)
    temperature = np.geomspace(5.0, 600.0, 60)
    design = np.column_stack((np.ones(60), np.log(temperature), temperature > 400.0))
    data = design @ np.array([1.0, 0.3, 2.0]) + 0.05 * rng.standard_normal(60)
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)
    names = ["a", "b", "c"]
    values = dict(zip(names, theta, strict=True))

    found = assess(
        _linear(design, data, names),
        values,
        names,
        dict.fromkeys(names, WIDE),
        {"seebeck": data},
        temperatures={"seebeck": temperature},
    )

    ranges = found.by_temperature
    assert [(r.lower_k, r.upper_k) for r in ranges] == list(
        zip(range_edges(5.0, 600.0)[:-1], range_edges(5.0, 600.0)[1:], strict=True)
    )
    assert sum(r.points for r in ranges) == 60
    assert sum(r.information_share for r in ranges) == pytest.approx(1.0)
    full = np.sqrt(np.diag(np.linalg.inv(design.T @ design)))
    for r in ranges:
        last = r is ranges[-1]
        inside = (temperature >= r.lower_k) & (
            (temperature <= r.upper_k) if last else (temperature < r.upper_k)
        )
        rest = design[~inside]
        if np.linalg.matrix_rank(rest) < 3:
            # Only c is lost: the rest still sets a and b, with c's column out.
            assert r.error_growth["c"] is None
            reduced = rest[:, :2]
            without = np.sqrt(np.diag(np.linalg.inv(reduced.T @ reduced)))
            for i, name in enumerate(names[:2]):
                assert r.error_growth[name] == pytest.approx(without[i] / full[i], rel=1e-6)
            continue
        without = np.sqrt(np.diag(np.linalg.inv(rest.T @ rest)))
        for i, name in enumerate(names):
            assert r.error_growth[name] == pytest.approx(without[i] / full[i], rel=1e-4)
    # The top range holds every point the step c is seen in.
    assert ranges[-1].error_growth["c"] is None


def test_by_temperature_merges_sparse_ranges_and_caps_unresolved_growth():
    """A range of two points joins its neighbour; a growth past the ceiling reads as lost."""
    temperature = np.concatenate([[5.0, 9.0], np.linspace(100.0, 600.0, 30)])
    almost = np.log(temperature) + 1e-6 * temperature
    design = np.column_stack((np.ones(32), np.log(temperature), almost))
    data = design @ np.array([1.0, 0.3, 0.0]) + 0.01 * np.sin(np.arange(32.0))
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)
    names = ["a", "b", "c"]
    found = assess(
        _linear(design, data, names),
        dict(zip(names, theta, strict=True)),
        names,
        dict.fromkeys(names, WIDE),
        {"seebeck": data},
        temperatures={"seebeck": temperature},
    )
    assert all(r.points >= 3 for r in found.by_temperature)
    assert sum(r.points for r in found.by_temperature) == 32
    for r in found.by_temperature:
        for growth in r.error_growth.values():
            assert growth is None or 1.0 - 1e-9 <= growth <= 1e3


def test_range_edges_round_and_stay_apart():
    assert range_edges(2.0, 600.0) == [2.0, 6.3, 20.0, 61.0, 190.0, 600.0]
    assert range_edges(300.0, 320.0) == [300.0, 304.0, 308.0, 312.0, 316.0, 320.0]
    assert range_edges(0.0, 500.0) == [0.0, 100.0, 200.0, 300.0, 400.0, 500.0]
    assert range_edges(300.0, 300.0) == [300.0, 300.0]


def test_a_direction_without_effect_is_rank_deficient_and_not_determined():
    x = np.linspace(0.0, 1.0, 20)
    # a and b enter only as their sum.
    design = np.column_stack((x, x, np.ones(20)))
    data = 1.5 * x + 0.3 + 0.01 * np.cos(17 * x)
    names = ["a", "b", "c"]
    values = {"a": 1.0, "b": 0.5, "c": 0.3}

    found = assess(
        _linear(design, data, names), values, names, dict.fromkeys(names, WIDE), {"seebeck": data}
    )

    assert found.rank_deficient
    flagged = found.not_determined
    assert len(flagged) == 1 and flagged[0] in ("a", "b")
    assert found.by_parameter[flagged[0]].reasons == ("rank_deficient",)
    assert found.by_parameter["c"].identification != "not_determined"


def test_strongly_correlated_parameters_are_weakly_identified():
    x = np.linspace(1.0, 1.01, 25)
    design = np.column_stack((np.ones(25), x))
    data = 1.0 + 2.0 * x + 1e-4 * np.sin(40 * x)
    names = ["a", "b"]
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)

    found = assess(
        _linear(design, data, names),
        dict(zip(names, theta, strict=True)),
        names,
        dict.fromkeys(names, WIDE),
        {"seebeck": data},
    )

    assert abs(found.correlations[0][1]) > 0.99
    for name in names:
        assert "correlation_above_0_99" in found.by_parameter[name].reasons
        assert found.by_parameter[name].identification == "weakly_identified"


def test_an_error_above_half_the_bound_width_is_weak():
    rng = np.random.default_rng(2)
    design = np.ones((10, 1))
    data = 5.0 + rng.standard_normal(10)
    found = assess(
        _linear(design, data, ["a"]),
        {"a": float(np.mean(data))},
        ["a"],
        {"a": Bounds(4.9, 5.4)},
        {"seebeck": data},
    )
    assert "error_above_half_bound_width" in found.by_parameter["a"].reasons


def test_an_exact_fit_keeps_rank_and_correlations_but_not_errors():
    design = np.column_stack((np.ones(10), np.arange(10.0)))
    data = design @ np.array([1.0, 2.0])
    found = assess(
        _linear(design, data, ["a", "b"]),
        {"a": 1.0, "b": 2.0},
        ["a", "b"],
        dict.fromkeys(["a", "b"], WIDE),
        {"seebeck": data},
    )
    assert not found.errors_assessed
    assert found.by_parameter["a"].standard_error is None
    assert len(found.correlations) == 2


def test_a_parameter_at_its_bound_is_differenced_one_sided():
    design = np.column_stack((np.ones(10), np.arange(10.0)))
    data = design @ np.array([1.0, 2.0]) + 0.01 * np.cos(np.arange(10.0))
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)
    tight = Bounds(theta[1], theta[1] + 1.0)
    found = assess(
        _linear(design, data, ["a", "b"]),
        {"a": theta[0], "b": theta[1]},
        ["a", "b"],
        {"a": WIDE, "b": tight},
        {"seebeck": data},
    )
    central = assess(
        _linear(design, data, ["a", "b"]),
        {"a": theta[0], "b": theta[1]},
        ["a", "b"],
        dict.fromkeys(["a", "b"], WIDE),
        {"seebeck": data},
    )
    for name in ("a", "b"):
        assert found.by_parameter[name].standard_error == pytest.approx(
            central.by_parameter[name].standard_error, rel=10 * RELATIVE_STEP
        )


def _dpb_fit(mode_id, measurements, start, **fields):
    model = registry.get("dpb")
    return model.fit(FitRequest(mode_id, measurements, start, scattering="acPh", **fields))


def test_s13_a_free_in_gap_fermi_energy_has_an_exact_zero_direction():
    """The review's s13: in the gap the Jacobian has an exact zero singular value along E_F."""
    temperature_k = np.linspace(100.0, 800.0, 15)
    values = mm.dpb_see_vs_temp(temperature_k, 1.0, 1500.0, 700.0, 1.0)
    noisy = values * (1 + 0.01 * np.random.default_rng(13).standard_normal(values.size))
    mode = registry.get("dpb").describe().fit_mode("dpb_s")
    start = default_start(mode) | {"m_eff": 1.0, "band_gap": 1500.0, "fermi_energy": 700.0}

    result = _dpb_fit("dpb_s", {"seebeck": Measurement(temperature_k, noisy)}, start)

    assert result.status == "converged"
    found = result.diagnostics.identifiability
    assert fermi_energy_in_gap(result.parameters)
    assert found.rank_deficient
    assert found.by_parameter["fermi_energy"].identification == "not_determined"
    assert found.by_parameter["fermi_energy"].reasons == ("rank_deficient",)
    assert result.parameter_status["fermi_energy"] == "not_determined"


def test_inv1_m_eff_and_b_correlate_above_0_99_on_the_demo_data():
    """The review's INV-1: with S and rho under acPh, m_eff and B correlate at 0.995-0.998."""
    demo = load_demo_dataset().measurements
    mode = registry.get("dpb").describe().fit_mode("dpb_s_rho")
    result = _dpb_fit("dpb_s_rho", {q: demo[q] for q in mode.quantities}, default_start(mode))

    assert result.status == "converged"
    found = result.diagnostics.identifiability
    pair = [found.assessed.index("m_eff"), found.assessed.index("B")]
    assert abs(found.correlations[pair[0]][pair[1]]) > 0.99
    assert result.parameter_status["m_eff"] == "weakly_identified"
    assert result.parameter_status["B"] == "weakly_identified"
    assert result.parameter_status["band_gap"] == "estimated"


def test_a_well_determined_seebeck_fit_is_left_estimated():
    demo = load_demo_dataset().measurements
    mode = registry.get("dpb").describe().fit_mode("dpb_s")
    result = _dpb_fit("dpb_s", {"seebeck": demo["seebeck"]}, default_start(mode))
    found = result.diagnostics.identifiability
    assert found.errors_assessed and not found.rank_deficient
    assert set(found.by_parameter) == {"m_eff", "band_gap", "fermi_energy"}
    assert all(f.identification == "identified" for f in found.by_parameter.values())
    # Under the documented 5 % errors (D33), not the demo's own 1 µV/K noise, so the errors are
    # the conservative ones a sample of unknown noise gets: E_g about 2.6 %, the others below 1 %.
    assert found.noise_model == "stated_errors_scaled_by_residuals"
    assert found.by_parameter["band_gap"].relative_error == pytest.approx(0.026, abs=0.003)
    assert found.by_parameter["m_eff"].relative_error < 0.01
    assert found.by_parameter["fermi_energy"].relative_error < 0.01
    assert set(result.parameter_status.values()) == {"estimated"}


def test_a_stopped_fit_has_no_assessment():
    demo = load_demo_dataset().measurements
    mode = registry.get("dpb").describe().fit_mode("dpb_s_rho")

    def stop(update: object) -> None:
        raise FitStopped

    result = registry.get("dpb").fit(
        FitRequest(
            "dpb_s_rho",
            {q: demo[q] for q in mode.quantities},
            default_start(mode),
            scattering="acPh",
        ),
        stop,
    )
    assert result.status == "stopped"
    assert result.diagnostics.identifiability is None


def _s13b(draws: int) -> list:
    """The review's s13b: near bipolar onset the net start puts E_F inside the gap."""
    temperature_k = np.linspace(100.0, 800.0, 15)
    clean = mm.dpb_see_vs_temp(temperature_k, 1.2, 1500.0, -50.0, 1.0)
    rng = np.random.default_rng(13)
    mode = registry.get("dpb").describe().fit_mode("dpb_s")
    results = []
    for _ in range(draws):
        data = clean * (1 + 0.01 * rng.standard_normal(clean.size))
        guess = predict_band_parameters(temperature_k, data)
        start = default_start(mode) | start_values(guess, mode)
        assert fermi_energy_in_gap(start)
        results.append(_dpb_fit("dpb_s", {"seebeck": Measurement(temperature_k, data)}, start))
    return results


def _check_s13b(results: list) -> None:
    for result in results:
        values = result.parameters
        recovered = all(
            abs(values[name] - truth) <= 0.05 * abs(truth)
            for name, truth in (("m_eff", 1.2), ("band_gap", 1500.0), ("fermi_energy", -50.0))
        )
        if recovered:
            continue
        # Every trapped fit is flagged: E_F not determined, and nothing reads as estimated.
        assert fermi_energy_in_gap(values) or result.status != "converged"
        assert result.parameter_status["fermi_energy"] in ("not_determined", "not_assessed")
        assert "estimated" not in {
            result.parameter_status[name] for name in ("band_gap", "fermi_energy")
        }


def test_s13b_trapped_fits_are_flagged():
    _check_s13b(_s13b(3))


@pytest.mark.extended
def test_s13b_all_40_draws_are_recovered_or_flagged():
    _check_s13b(_s13b(40))


def test_an_energy_near_its_origin_is_scaled_by_the_floor():
    """An energy of 1e-6 K must not get a step below roundoff or a relative error over 100 %."""
    rng = np.random.default_rng(3)
    x = np.linspace(100.0, 800.0, 20)
    design = np.column_stack((np.exp(-x / 300.0), np.ones(20)))
    data = design @ np.array([1e-6, 0.5]) + 1e-3 * rng.standard_normal(20)
    theta, *_ = np.linalg.lstsq(design, data, rcond=None)
    values = {"fermi_energy": 1e-6, "c": float(theta[1])}
    names = ["fermi_energy", "c"]
    found = assess(
        _linear(design, data, names),
        values,
        names,
        dict.fromkeys(names, WIDE),
        {"seebeck": data},
        scale_floors={"fermi_energy": 800.0},
    )
    energy = found.by_parameter["fermi_energy"]
    assert not found.rank_deficient
    assert energy.relative_error == pytest.approx(energy.standard_error / 800.0)
    assert energy.identification == "identified"

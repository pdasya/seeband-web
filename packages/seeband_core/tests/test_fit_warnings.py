"""Cautions on converged engine fits (`fit_warnings`) and the fitted-E_K bipolar caution.

Each check is tested on hand-made residuals and data, and through the engine on SPB and SKB fits
of exact or noisy model data, where none may fire, and of data they must flag.
"""

import numpy as np
import pytest
from seeband_core import fit_warnings as fw
from seeband_core.kane_model import (
    GAP_BELOW_BIPOLAR_LIMIT,
    GAP_FITTED_BELOW_BIPOLAR_LIMIT,
    SkbModel,
)
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest, FitRequest, Measurement
from seeband_core.model_scales import default_start

T = np.linspace(300.0, 600.0, 16)
KEYS = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m", "hall": "hall_m3_per_c"}


def _issues(
    residuals: dict,
    chi2: dict,
    runs_z: dict,
    counted: dict | None = None,
    data=None,
    at_minimum: bool = True,
) -> tuple[str, ...]:
    data = data or {q: (T[: r.size], np.ones(r.size)) for q, r in residuals.items()}
    return fw.quality_issues(
        data,
        residuals,
        {q: np.full(r.size, 0.05) for q, r in residuals.items()},
        chi2,
        runs_z,
        counted or {q: r.size for q, r in residuals.items()},
        {q: False for q in residuals},
        single_band=False,
        at_minimum=at_minimum,
    )


def test_one_or_two_points_are_few() -> None:
    issues = _issues(
        {"hall": np.zeros(1), "resistivity": np.zeros(2), "seebeck": np.zeros(3)},
        {"hall": 0.0, "resistivity": 0.0, "seebeck": 0.0},
        {"hall": None, "resistivity": None, "seebeck": None},
    )
    assert issues == (fw.few_points_id("hall"), fw.few_points_id("resistivity"))


def test_interpolated_points_count_as_the_measured_ones() -> None:
    issues = _issues({"hall": np.zeros(16)}, {"hall": 0.0}, {"hall": None}, counted={"hall": 1})
    assert issues == (fw.few_points_id("hall"),)


@pytest.mark.parametrize(
    ("chi2", "z", "fires"),
    [(40.0, -2.5, True), (40.0, -1.5, False), (30.0, -3.0, False), (100.0, None, False)],
)
def test_a_trend_needs_both_a_large_chi2_and_long_runs(
    chi2: float, z: float | None, fires: bool
) -> None:
    residuals = np.where(np.arange(16) % 2 == 0, 1.0, -1.0)  # mixed signs: z alone decides
    issues = _issues({"seebeck": residuals}, {"seebeck": chi2}, {"seebeck": z})
    assert (fw.misses_trend_id("seebeck") in issues) is fires


def test_a_trend_is_not_judged_on_a_search_cut_short() -> None:
    residuals = np.ones(16)
    issues = _issues({"hall": residuals}, {"hall": 160.0}, {"hall": None}, at_minimum=False)
    assert issues == ()


@pytest.mark.parametrize(("points", "fires"), [(5, False), (6, True)])
def test_one_sign_on_every_point_is_a_trend_from_six_points(points: int, fires: bool) -> None:
    # The runs test has no score with one sign only; 2^(1−n) is 3 % at 6 points.
    residuals = np.ones(points)
    issues = _issues({"hall": residuals}, {"hall": 10.0 * points}, {"hall": None})
    assert (fw.misses_trend_id("hall") in issues) is fires


def _added(seebeck=None, hall=None) -> bool:
    data, sigma = {}, {}
    for q, y in (("seebeck", seebeck), ("hall", hall)):
        if y is not None:
            y = np.asarray(y, dtype=float)
            t = np.linspace(300, 600, y.size)
            data[q] = (t, y)
            sigma[q] = 0.05 * np.abs(y)
    return fw.carriers_added(data, sigma)


def test_a_hall_coefficient_that_falls_twofold_adds_carriers() -> None:
    assert _added(hall=np.linspace(-1e-5, -2.6e-6, 7))
    # r_H alone, at most 3π/8 for acoustic scattering, cannot halve it.
    assert not _added(hall=np.linspace(-1.18e-6, -1.0e-6, 7))


def test_a_seebeck_that_turns_over_adds_carriers() -> None:
    rising = 200 + 100 * np.sin(np.linspace(0, np.pi / 2, 20))
    turning = 200 + 100 * np.sin(np.linspace(0, np.pi, 20))
    assert not _added(seebeck=-rising)
    assert _added(seebeck=-turning)


def _peaked_seebeck() -> tuple[np.ndarray, np.ndarray]:
    """A smooth |S| that peaks at 771 K and falls 12 % by 930 K, as Pb0.98Na0.02Te
    (Zhao et al. 2013, Starrydata 7974/161): 26 points from 300 K."""
    t = np.linspace(300, 930, 26)
    rise = 75e-6 + (258e-6 - 75e-6) * np.sin(np.pi / 2 * np.minimum(t - 300, 471) / 471)
    fall = np.where(t > 771, 258e-6 * 0.12 * ((t - 771) / 159) ** 2, 0.0)
    return t, rise - fall


def test_a_turnover_hidden_by_a_shared_stated_error_is_found_from_the_scatter() -> None:
    t, s = _peaked_seebeck()
    stated = 0.05 * s
    # The stated 5 % alone does not separate the hottest quarter from the one before it.
    assert not fw._turns_over(s, stated)
    assert fw.carriers_added({"seebeck": (t, -s)}, {"seebeck": stated})


def test_point_scatter_reads_the_noise_of_single_points() -> None:
    rng = np.random.default_rng(3)
    t = np.linspace(300, 900, 40)
    smooth = 100e-6 + 0.2e-6 * (t - 300)
    estimates = [
        fw.point_scatter(t, smooth + 2e-6 * rng.standard_normal(t.size)) for _ in range(200)
    ]
    assert np.median(estimates) == pytest.approx(2e-6, rel=0.15)
    # Unequal steps: each distance is scaled by its own variance factor, so no bias.
    uneven = np.sort(rng.uniform(300, 900, 40))
    estimates = [
        fw.point_scatter(uneven, 100e-6 + 2e-6 * rng.standard_normal(uneven.size))
        for _ in range(400)
    ]
    assert np.median(estimates) == pytest.approx(2e-6, rel=0.1)
    assert fw.point_scatter(t[:4], smooth[:4]) is None
    assert fw.point_scatter(np.repeat(t[:10], 2), np.repeat(smooth[:10], 2)) is None
    assert fw.point_scatter(t, np.where(t > 600, np.nan, smooth)) is None


def test_the_scatter_test_reads_unsorted_points_in_temperature_order() -> None:
    t, s = _peaked_seebeck()
    shuffled = np.random.default_rng(4).permutation(t.size)
    assert fw.carriers_added({"seebeck": (t[shuffled], -s[shuffled])}, {"seebeck": 0.05 * s})


def test_one_rounding_step_of_a_seebeck_near_zero_is_no_turnover() -> None:
    # 1e-9 V/K stepping down by 1 % at the hot end, with no scatter: below the 1 µV/K floor.
    t = np.linspace(300, 900, 24)
    s = np.where(t > 750, 0.99e-9, 1e-9)
    assert not fw.carriers_added({"seebeck": (t, s)}, {"seebeck": 0.05 * s})


def test_a_flat_noisy_seebeck_rarely_reads_as_a_turnover() -> None:
    # No turnover at all: the scatter test then fires near its one-sided 2.3 % level, more on
    # short files, whose scatter estimate is itself noisy (about 5 % at 12 points).
    rng = np.random.default_rng(5)
    t = np.linspace(300, 900, 25)
    flat = np.full(t.size, 200e-6)
    fired = sum(
        fw.carriers_added(
            {"seebeck": (t, flat * (1 + 0.01 * rng.standard_normal(t.size)))},
            {"seebeck": 0.05 * flat},
        )
        for _ in range(1000)
    )
    assert fired <= 60


def test_a_phonon_drag_peak_at_low_temperature_is_not_a_turnover() -> None:
    # A peak in the coldest quarter, then a diffusion S rising to the hot end.
    t = np.linspace(10, 300, 40)
    drag = 400 * np.exp(-(((t - 30) / 15) ** 2)) + 0.5 * t
    assert not _added(seebeck=drag * 1e-6)


def test_a_sign_change_beyond_the_errors_adds_carriers() -> None:
    assert _added(seebeck=np.linspace(-50e-6, 80e-6, 9))
    assert not _added(seebeck=np.linspace(1e-6, 80e-6, 9))


def test_noise_around_a_small_seebeck_is_no_sign_change() -> None:
    # S → 0 at low temperature with a 1 µV/K floor: single points cross 0 by noise alone.
    rng = np.random.default_rng(7)
    t = np.linspace(2, 100, 50)
    true = 0.05e-6 * t
    sigma = np.hypot(0.05 * true, 1e-6)
    fired = sum(
        fw.carriers_added(
            {"seebeck": (t, true + sigma * rng.standard_normal(t.size))}, {"seebeck": sigma}
        )
        for _ in range(500)
    )
    assert fired <= 10


def test_short_series_are_not_judged() -> None:
    assert not _added(seebeck=[-300e-6, -200e-6], hall=[-1e-5, -1e-6])


def _model_data(model_id: str, mode: str, truth: dict, noise: float, seed: int) -> dict:
    model = registry.get(model_id)
    curves = model.calculate(CurveRequest(mode, truth, T[0], T[-1], T.size, "acPh")).curves
    rng = np.random.default_rng(seed)
    fit_mode = model.describe().fit_mode(mode)
    return {
        q: Measurement(T, curves[KEYS[q]] * (1 + noise * rng.standard_normal(T.size)))
        for q in fit_mode.quantities
    }


@pytest.mark.parametrize("seed", range(4))
def test_noisy_spb_data_fitted_with_spb_carry_no_caution(seed: int) -> None:
    model = registry.get("spb")
    fit_mode = model.describe().fit_mode("spb_s_rho_rh")
    truth = default_start(fit_mode)
    data = _model_data("spb", "spb_s_rho_rh", truth, 0.03, seed)
    result = model.fit(
        FitRequest("spb_s_rho_rh", data, dict(truth), {}, "acPh", algorithm="fit-engine-v1")
    )
    assert result.status == "converged"
    assert not set(result.known_issues) & {
        i.id for i in fit_mode.known_issues if i.condition == "fit_result"
    }


def test_one_hall_point_and_bipolar_data_are_flagged_on_spb() -> None:
    model = registry.get("spb")
    fit_mode = model.describe().fit_mode("spb_s_rho_rh")
    truth = default_start(fit_mode)
    data = _model_data("spb", "spb_s_rho_rh", truth, 0.0, 0)
    one_point = data | {"hall": Measurement(T[:1], data["hall"].values[:1])}
    result = model.fit(
        FitRequest("spb_s_rho_rh", one_point, dict(truth), {}, "acPh", algorithm="fit-engine-v1")
    )
    assert fw.few_points_id("hall") in result.known_issues
    falling = data | {"hall": Measurement(T, data["hall"].values * np.linspace(1, 0.3, T.size))}
    result = model.fit(
        FitRequest("spb_s_rho_rh", falling, dict(truth), {}, "acPh", algorithm="fit-engine-v1")
    )
    assert fw.DATA_SUGGEST_BIPOLAR in result.known_issues
    assert fw.misses_trend_id("hall") in result.known_issues


def test_every_engine_mode_declares_the_cautions_it_can_carry() -> None:
    for description in registry.descriptions():
        for fit_mode in description.fit_modes:
            ids = {i.id for i in fit_mode.known_issues}
            for q in fit_mode.quantities:
                assert {fw.few_points_id(q), fw.misses_trend_id(q)} <= ids, fit_mode.id
            # Two bands of one type can halve R_H or turn S over by themselves.
            single = description.id in ("spb", "skb")
            assert (fw.DATA_SUGGEST_BIPOLAR in ids) is single, fit_mode.id


def test_a_curve_never_carries_a_fit_caution() -> None:
    model = registry.get("spb")
    fit_mode = model.describe().fit_mode("spb_s_rho_rh")
    curves = model.calculate(
        CurveRequest("spb_s_rho_rh", default_start(fit_mode), 300, 600, 20, "acPh", "measured")
    )
    assert not set(curves.known_issues) & {
        i.id for i in fit_mode.known_issues if i.condition == "fit_result"
    }


SKB_TRUE = {"band_mass": 0.22, "fermi_energy": 450.0, "kane_gap_ev": 0.18, "A": 26000.0}


def _skb_fit(mode: str, held: frozenset[str]):
    model = SkbModel()
    data = {
        q: Measurement(T, v)
        for q, v in model.measured_values(
            mode, SKB_TRUE, T, "acPh", None, model.describe().fit_mode(mode).quantities
        ).items()
    }
    start = SKB_TRUE | {"band_mass": 0.35, "fermi_energy": 250.0, "A": 40000.0}
    names = {p.name for p in model.describe().fit_mode(mode).parameters}
    return model.fit(
        FitRequest(
            mode,
            data,
            {k: v for k, v in start.items() if k in names},
            {},
            "acPh",
            held=held,
            algorithm="fit-engine-v1",
        )
    )


@pytest.mark.parametrize("mode", ["skb_s", "skb_s_rho"])
def test_a_fitted_kane_gap_below_the_bipolar_limit_says_it_was_fitted(mode: str) -> None:
    # 0.18 eV is 3.5 k_B·T at 600 K. skb_s fits in one step, skb_s_rho in two, where the second
    # step holds E_K although the first fitted it.
    held = _skb_fit(mode, frozenset({"kane_gap_ev"}))
    assert GAP_BELOW_BIPOLAR_LIMIT in held.known_issues
    assert GAP_FITTED_BELOW_BIPOLAR_LIMIT not in held.known_issues
    fitted = _skb_fit(mode, frozenset())
    assert GAP_FITTED_BELOW_BIPOLAR_LIMIT in fitted.known_issues
    assert GAP_BELOW_BIPOLAR_LIMIT not in fitted.known_issues


def test_explicit_dpb_keeps_the_per_quantity_cautions_and_not_the_bipolar_one() -> None:
    from seeband_core.model_descriptions import explicit_dpb_description

    for fermi in (False, True):
        for fit_mode in explicit_dpb_description(fermi).fit_modes:
            ids = {i.id for i in fit_mode.known_issues}
            for q in fit_mode.quantities:
                assert {fw.few_points_id(q), fw.misses_trend_id(q)} <= ids, fit_mode.id
            assert fw.DATA_SUGGEST_BIPOLAR not in ids


@pytest.mark.parametrize(
    ("s_status", "kept"), [("converged", True), ("not_determined", True), ("budget_reached", False)]
)
def test_a_two_step_fit_judges_no_trend_after_an_s_step_cut_short(
    s_status: str, kept: bool
) -> None:
    from seeband_core.model_interface import FitResult
    from seeband_core.two_step_fit import _two_step_result

    start = {"fermi_energy": 100.0, "A": 4e4}
    request = FitRequest("spb_s_rho", {}, start, {}, "acPh", algorithm="fit-engine-v1")
    s_step = FitResult(dict(start), s_status, algorithm="fit-engine-v1")  # type: ignore[arg-type]
    other = FitResult(
        dict(start),
        "converged",
        known_issues=(fw.misses_trend_id("seebeck"), fw.few_points_id("hall")),
        algorithm="fit-engine-v1",
    )
    issues = _two_step_result(request, s_step, other, ["fermi_energy"]).known_issues
    assert (fw.misses_trend_id("seebeck") in issues) is kept
    assert fw.few_points_id("hall") in issues


@pytest.mark.parametrize(
    ("fitted", "missed"),
    [
        ([-1.0, -2.0, -3.0, 1.0], True),
        ([-1.0, -2.0, 3.0, 1.0], False),
        ([1.0, 2.0, 3.0, 4.0], False),
    ],
)
def test_the_hall_sign_is_missed_at_more_than_half_the_points(
    fitted: list[float], missed: bool
) -> None:
    assert fw.hall_sign_missed(np.array([1.0, 2.0, 3.0, 4.0]), np.array(fitted)) is missed

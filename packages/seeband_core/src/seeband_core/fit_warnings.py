"""Cautions on a converged engine fit that the fit's own status cannot give.

A fit converges when its search stops, which says nothing about whether the data test the model or
whether the model can describe them. These checks read the result against the data:

- `few_points_<q>`: a quantity with `FEW_POINTS` points or fewer. A fit can match one or two
  values exactly, so they do not test the model, and the uncertainty of what they set rests on
  them alone (as one Hall point sets the carrier density).
- `misses_trend_<q>`: a quantity the model misses systematically. χ² per point is above
  `TREND_CHI2_PER_POINT`, the χ²/dof the results read as above the stated errors, and its
  residuals keep one sign over long runs in temperature: a runs score at or below `TREND_RUNS_Z`
  (2–5 % for independent signs, depending on the count), or one sign on all of at least
  `ONE_SIGN_POINTS` points (probability 2^(1−n), 3 % at 6). A large χ² alone can be errors stated
  too small; runs of one sign show a shape the model does not have. Judged only on a converged
  (or not determined) result: residuals of a search cut short say where it stopped, not what the
  model misses.
- `data_suggest_bipolar`: in a single-band model (SPB, SKB), the data show carriers added with
  temperature, which one band at fixed doping cannot give. |R_H| falls by more than `HALL_FALL`
  between the lowest and the highest temperature (at fixed density r_H, between 1 and 3π/8 for
  acoustic scattering of a parabolic band and below 2 for ionized impurities, rises with T, in
  SKB too), |S| over the hottest quarter of the points is below the quarter before it by more
  than `TURNOVER_ERRORS` standard errors of the difference, or S or R_H changes sign, with at
  least `SIGN_RUN` consecutive points beyond `SIGN_ERRORS` errors on each side. σ here is the
  stated (or default) error at the measured values, not at the model's, so every model reads the
  same data alike. The turnover is also judged with the scatter of the S points themselves
  (`point_scatter`, at least `SCATTER_FLOOR` of |S| and the engine's 1 µV/K floor), and either
  judgement suffices: a stated
  error such as the default 5 % is mostly a scale error that every point shares, which cannot
  bend the curve, so it hid a 12 % fall of S past 771 K on 930 K data (Pb0.98Na0.02Te). The
  scatter alone would miss a few turnovers on noisy files, so it adds to the stated errors' test
  and replaces nothing. Two bands of one type are left out: carriers moving between them change R_H
  as Σσᵢ²Rᵢ/σ² and can halve it, and band-dependent crossovers can turn S over (physics review,
  PR 381). Dopants that ionize with temperature also add carriers, so the text names both causes
  as possible.

None is a known error of a formula: each says what the data and the result show, so none has a
fix. Text a user sees comes from `message_key`, through i18n.
"""

from collections.abc import Mapping

import numpy as np

from seeband_core.fit_engine import ABSOLUTE_FLOORS
from seeband_core.model_interface import KnownIssue, Quantity

FEW_POINTS = 2
TREND_CHI2_PER_POINT = 2.0
TREND_RUNS_Z = -2.0
ONE_SIGN_POINTS = 6
HALL_FALL = 2.0
TURNOVER_POINTS = 3
TURNOVER_BLOCKS = 4
TURNOVER_ERRORS = 2.0
# The fewest S points whose scatter is estimated (the turnover itself needs TURNOVER_BLOCKS ×
# TURNOVER_POINTS = 12), and its floor as a fraction of |S|: a reading limit for digitized curves,
# whose points lie on a smooth line. The engine's absolute S error floor (1 µV/K) also bounds it,
# so a rounded or digitized S near 0 cannot turn over by one step of its last digit.
SCATTER_POINTS = 5
SCATTER_FLOOR = 0.005
SIGN_RUN = 3
SIGN_ERRORS = 2.0
DATA_SUGGEST_BIPOLAR = "data_suggest_bipolar"
# The issue that introduced these checks: they describe the data and the result, so nothing fixes
# them.
CHECKS_ISSUE = "#380"
_COLUMNS: Mapping[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}


def few_points_id(quantity: Quantity) -> str:
    return f"few_points_{quantity}"


def misses_trend_id(quantity: Quantity) -> str:
    return f"misses_trend_{quantity}"


def declared(
    mode_ids: tuple[str, ...], quantities: tuple[Quantity, ...], single_band: bool
) -> tuple[KnownIssue, ...]:
    """The cautions a fit in `mode_ids` can carry, for each of its `quantities`; the bipolar one
    only in a single-band model."""
    issues = []
    for q in quantities:
        issues.append(
            KnownIssue(
                id=few_points_id(q),
                severity="caution",
                fixed_by=CHECKS_ISSUE,
                fit_modes=mode_ids,
                curve_kinds=("measured",),
                columns=(_COLUMNS[q],),
                affects_fit=True,
                condition="fit_result",
                explanation=f"{q} has at most {FEW_POINTS} points, which a fit can match exactly.",
            )
        )
        issues.append(
            KnownIssue(
                id=misses_trend_id(q),
                severity="caution",
                fixed_by=CHECKS_ISSUE,
                fit_modes=mode_ids,
                curve_kinds=("measured",),
                columns=(_COLUMNS[q],),
                affects_fit=True,
                condition="fit_result",
                explanation=f"χ² per point of {q} is above {TREND_CHI2_PER_POINT} and its "
                "residuals keep one sign over long runs in temperature.",
            )
        )
    if single_band:
        issues.append(
            KnownIssue(
                id=DATA_SUGGEST_BIPOLAR,
                severity="caution",
                fixed_by=CHECKS_ISSUE,
                fit_modes=mode_ids,
                curve_kinds=("measured",),
                affects_fit=True,
                condition="fit_result",
                explanation="One band, and |R_H| falls more than twofold, |S| turns over, or S or "
                "R_H changes sign: carriers may be added with temperature.",
            )
        )
    return tuple(issues)


def _trend(residuals: np.ndarray, runs_z: float | None, chi2: float, counted: int) -> bool:
    n = residuals.size
    if n == 0 or chi2 <= TREND_CHI2_PER_POINT * counted:
        return False
    if runs_z is not None:
        return runs_z <= TREND_RUNS_Z
    signs = np.sign(residuals[residuals != 0])
    return signs.size >= ONE_SIGN_POINTS and bool(np.all(signs == signs[0]))


def _run_beyond(beyond: np.ndarray) -> bool:
    """Whether `beyond` holds `SIGN_RUN` consecutive true values."""
    run = 0
    for flag in beyond:
        run = run + 1 if flag else 0
        if run >= SIGN_RUN:
            return True
    return False


def _changes_sign(values: np.ndarray, sigma: np.ndarray) -> bool:
    """A sign change that noise near 0 cannot make: runs of `SIGN_RUN` points beyond
    `SIGN_ERRORS`·σ on each side."""
    return _run_beyond(values > SIGN_ERRORS * sigma) and _run_beyond(values < -SIGN_ERRORS * sigma)


def _turns_over(size: np.ndarray, sigma: np.ndarray) -> bool:
    """Whether |S| falls at the top of the range beyond its errors: the points, in temperature
    order, are cut into `TURNOVER_BLOCKS` blocks of equal size from the hot end, each of at least
    `TURNOVER_POINTS` points, and the mean of the hottest is below that of the block before it by
    more than `TURNOVER_ERRORS` standard errors of the difference (2.3 % one-sided). Fixed blocks,
    not the measured peak, so that a high point from noise cannot select itself; the neighbouring
    block only, so that a phonon-drag peak at low temperature is not read as a turnover."""
    width = size.size // TURNOVER_BLOCKS
    if width < TURNOVER_POINTS:
        return False
    hot, before = slice(size.size - width, None), slice(size.size - 2 * width, size.size - width)
    difference = np.mean(size[before]) - np.mean(size[hot])
    error = np.sqrt(np.sum(sigma[before] ** 2) + np.sum(sigma[hot] ** 2)) / width
    return bool(difference > TURNOVER_ERRORS * error)


def point_scatter(temperature: np.ndarray, values: np.ndarray) -> float | None:
    """The scatter of single points, from each point's distance to the straight line through its
    two neighbours, in temperature order. With equal independent errors σ that distance has
    variance σ²(1 + w² + (1 − w)²), w the point's fraction of the way between its neighbours
    (1.5σ² at equal spacing), so each distance is divided by that factor's root; then 1.4826 ×
    their median absolute deviation. Constant curvature shifts every distance alike and cancels.
    None below `SCATTER_POINTS` points, with repeated temperatures or with values that are not
    finite."""
    t, y = np.asarray(temperature, dtype=float), np.asarray(values, dtype=float)
    if (
        y.size < SCATTER_POINTS
        or not (np.all(np.isfinite(t)) and np.all(np.isfinite(y)))
        or np.any(np.diff(t) <= 0)
    ):
        return None
    w = (t[1:-1] - t[:-2]) / (t[2:] - t[:-2])
    off = (y[1:-1] - (y[:-2] + (y[2:] - y[:-2]) * w)) / np.sqrt(1.0 + w**2 + (1.0 - w) ** 2)
    return float(1.4826 * np.median(np.abs(off - np.median(off))))


def carriers_added(
    data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    sigma: Mapping[Quantity, np.ndarray],
) -> bool:
    """Whether S or R_H show carriers added with temperature (`data_suggest_bipolar`), with
    `sigma` the stated errors of the data."""
    for q in ("seebeck", "hall"):
        if q not in data:
            continue
        t, y = (np.asarray(a, dtype=float) for a in data[q])
        order = np.argsort(t, kind="stable")
        y, s = y[order], np.asarray(sigma[q], dtype=float)[order]
        if y.size < 3:
            continue
        if _changes_sign(y, s):
            return True
        size = np.abs(y)
        if q == "hall" and size[-1] > 0 and size[0] / size[-1] > HALL_FALL:
            return True
        if q == "seebeck" and _turns_over(size, s):
            return True
        scatter = point_scatter(t[order], size) if q == "seebeck" else None
        floor = np.maximum(SCATTER_FLOOR * size, ABSOLUTE_FLOORS["seebeck"])
        if scatter is not None and _turns_over(size, np.maximum(scatter, floor)):
            return True
    return False


def quality_issues(
    data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    residuals: Mapping[Quantity, np.ndarray],
    data_sigma: Mapping[Quantity, np.ndarray],
    chi2: Mapping[Quantity, float],
    runs_z: Mapping[Quantity, float | None],
    counted: Mapping[Quantity, int],
    interpolated: Mapping[Quantity, bool],
    single_band: bool,
    at_minimum: bool,
) -> tuple[str, ...]:
    """The cautions that apply to a result: per quantity, then the bipolar one.

    `data_sigma` holds the stated errors of the data. `counted` is the number of measured points
    of each quantity, which interpolation can make fewer than those fitted; the trend is not judged
    on interpolated points, whose residual signs are not independent, nor unless `at_minimum`, a
    converged or not-determined result."""
    issues: list[str] = []
    for q, d in residuals.items():
        if counted[q] <= FEW_POINTS:
            issues.append(few_points_id(q))
        elif (
            at_minimum
            and not interpolated[q]
            and _trend(np.asarray(d, dtype=float), runs_z[q], chi2[q], counted[q])
        ):
            issues.append(misses_trend_id(q))
    if single_band and carriers_added(data, data_sigma):
        issues.append(DATA_SUGGEST_BIPOLAR)
    return tuple(issues)


__all__ = [
    "CHECKS_ISSUE",
    "DATA_SUGGEST_BIPOLAR",
    "FEW_POINTS",
    "HALL_FALL",
    "SCATTER_FLOOR",
    "SCATTER_POINTS",
    "ONE_SIGN_POINTS",
    "SIGN_ERRORS",
    "SIGN_RUN",
    "TREND_CHI2_PER_POINT",
    "TURNOVER_POINTS",
    "TURNOVER_BLOCKS",
    "TURNOVER_ERRORS",
    "TREND_RUNS_Z",
    "carriers_added",
    "point_scatter",
    "declared",
    "few_points_id",
    "misses_trend_id",
    "quality_issues",
]

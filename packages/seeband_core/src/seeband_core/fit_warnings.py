"""Cautions on a converged engine fit that the fit's own status cannot give.

A fit converges when its search stops, which says nothing about whether the data test the model.

- `few_points_<q>`: `FEW_POINTS` points or fewer can be matched exactly and do not test the model.
- `misses_trend_<q>`: χ² per point above `TREND_CHI2_PER_POINT` and residuals that keep one sign
  over long runs (a runs score at or below `TREND_RUNS_Z`, or one sign on at least
  `ONE_SIGN_POINTS` points, probability 2^(1−n)). A large χ² alone can be errors stated too small.
  Judged only on a converged or not-determined result.
- `data_suggest_bipolar`: in a single-band model, carriers added with temperature. |R_H| falls by
  more than `HALL_FALL` (at fixed density r_H rises with T), |S| turns over at the hot end, or S or
  R_H changes sign beyond the errors. σ is the stated error at the measured values, so every model
  reads the same data alike. The turnover is also judged against the scatter of the S points
  themselves, as a shared scale error such as the default 5 % cannot bend the curve: it hid a 12 %
  fall of S past 771 K on 930 K data (Pb0.98Na0.02Te). Two bands of one type are left out:
  carriers moving between them can halve R_H, and band-dependent crossovers can turn S over.
  Dopants that ionize with temperature also add carriers, so the text names both causes.
- `hall_sign_missed`: bands of both types, and the fitted R_H has the other sign than the measured
  R_H at more than half its points. Such bands can give S and R_H opposite signs, but so does a
  file that holds |R_H| or another sign convention; bands of one type are checked on data load.

None is a known error of a formula, so none has a fix.
"""

from collections.abc import Mapping

import numpy as np

from seeband_core.engine_search import ABSOLUTE_FLOORS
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
HALL_SIGN_MISSED = "hall_sign_missed"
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
    mode_ids: tuple[str, ...],
    quantities: tuple[Quantity, ...],
    single_band: bool,
    mixed_types: bool = False,
) -> tuple[KnownIssue, ...]:
    """The cautions a fit in `mode_ids` can carry, for each of its `quantities`; the bipolar one
    only in a single-band model, the R_H sign one only where bands can be of both types."""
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
    if mixed_types and "hall" in quantities:
        issues.append(
            KnownIssue(
                id=HALL_SIGN_MISSED,
                severity="caution",
                fixed_by=CHECKS_ISSUE,
                fit_modes=mode_ids,
                curve_kinds=("measured",),
                columns=(_COLUMNS["hall"],),
                affects_fit=True,
                condition="fit_result",
                explanation="Bands of both types, and the fitted R_H has the other sign than the "
                "measured R_H at most points: the file may hold |R_H| or another sign convention.",
            )
        )
    return tuple(issues)


def hall_sign_missed(measured: np.ndarray, fitted: np.ndarray) -> bool:
    """Whether the fitted R_H has the other sign than the measured R_H at more than half the points
    where both have a sign (`HALL_SIGN_MISSED`)."""
    m, f = np.sign(np.asarray(measured, dtype=float)), np.sign(np.asarray(fitted, dtype=float))
    signed = (m != 0) & (f != 0)
    return bool(np.count_nonzero(signed & (m != f)) * 2 > np.count_nonzero(signed))


def _trend(residuals: np.ndarray, runs_z: float | None, chi2: float, counted: int) -> bool:
    n = residuals.size
    if n == 0 or chi2 <= TREND_CHI2_PER_POINT * counted:
        return False
    if runs_z is not None:
        return runs_z <= TREND_RUNS_Z
    signs = np.sign(residuals[residuals != 0])
    return signs.size >= ONE_SIGN_POINTS and bool(np.all(signs == signs[0]))


def _run_beyond(beyond: np.ndarray) -> bool:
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
    """Whether |S| falls at the top of the range beyond its errors: the hottest of `TURNOVER_BLOCKS`
    equal blocks is below the block before it by more than `TURNOVER_ERRORS` standard errors. Fixed
    blocks, so a high point from noise cannot select itself; the neighbouring block only, so a
    phonon-drag peak at low temperature is not read as a turnover."""
    width = size.size // TURNOVER_BLOCKS
    if width < TURNOVER_POINTS:
        return False
    hot, before = slice(size.size - width, None), slice(size.size - 2 * width, size.size - width)
    difference = np.mean(size[before]) - np.mean(size[hot])
    error = np.sqrt(np.sum(sigma[before] ** 2) + np.sum(sigma[hot] ** 2)) / width
    return bool(difference > TURNOVER_ERRORS * error)


def point_scatter(temperature: np.ndarray, values: np.ndarray) -> float | None:
    """The scatter of single points from the line through their neighbours. With equal errors σ that
    distance has variance σ²(1 + w² + (1 − w)²), so each is divided by that factor's root; then
    1.4826 × their median absolute deviation. Constant curvature cancels."""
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
    fitted_hall: np.ndarray | None = None,
) -> tuple[str, ...]:
    """The cautions that apply to a result: per quantity, the bipolar one, then the R_H sign one
    where `fitted_hall` (R_H of a fit with bands of both types, at the measured points) is given.

    The trend is not judged on interpolated points, whose residual signs are not independent, nor
    unless `at_minimum`."""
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
    hall = data.get("hall")
    if fitted_hall is not None and hall is not None and hall_sign_missed(hall[1], fitted_hall):
        issues.append(HALL_SIGN_MISSED)
    return tuple(issues)


__all__ = [
    "CHECKS_ISSUE",
    "DATA_SUGGEST_BIPOLAR",
    "FEW_POINTS",
    "HALL_SIGN_MISSED",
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
    "hall_sign_missed",
    "misses_trend_id",
    "quality_issues",
]

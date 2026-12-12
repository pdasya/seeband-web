"""Cautions on a converged engine fit that the fit's own status cannot give.

A fit converges when its search stops, which says nothing about whether the data test the model or
whether the model can describe them. These checks read the result against the data:

- `few_points_<q>`: a quantity with `FEW_POINTS` points or fewer. A fit can match one or two
  values exactly, so they do not test the model, and the uncertainty of what they set rests on
  them alone (as one Hall point sets the carrier density).
- `misses_trend_<q>`: a quantity the model misses systematically. χ² per point is above
  `TREND_CHI2_PER_POINT`, the χ²/dof the results read as above the stated errors, and its
  residuals keep one sign over long runs in temperature: a runs score at or below `TREND_RUNS_Z`
  (about 2.3 % one-sided for independent signs), or one sign on all of at least
  `ONE_SIGN_POINTS` points (probability 2^(1−n), 3 % at 6). A large χ² alone can be errors stated
  too small; runs of one sign show a shape the model does not have.
- `data_suggest_bipolar`: in a model whose bands are all of one type, the data show carriers
  being added with temperature, which one carrier type at fixed doping cannot give. |R_H| falls
  by more than `HALL_FALL` between the lowest and the highest temperature (one band at fixed
  density changes R_H only through r_H, between 1 and 3π/8 for acoustic scattering of a parabolic
  band and below 2 for ionized impurities), |S| is lower over the hottest quarter of the points
  than over an earlier quarter by more than `TURNOVER_ERRORS` standard errors of the difference
  under the stated errors, or S or R_H changes sign by more than its stated error. Dopants that
  ionize with temperature can also add carriers, so the text names both.

None is a known error of a formula: each says what the data and the result show, so none has a
fix. Text a user sees comes from `message_key`, through i18n.
"""

from collections.abc import Mapping

import numpy as np

from seeband_core.model_interface import KnownIssue, Quantity

FEW_POINTS = 2
TREND_CHI2_PER_POINT = 2.0
TREND_RUNS_Z = -2.0
ONE_SIGN_POINTS = 6
HALL_FALL = 2.0
TURNOVER_POINTS = 3
TURNOVER_BLOCKS = 4
TURNOVER_ERRORS = 2.5
DATA_SUGGEST_BIPOLAR = "data_suggest_bipolar"
# The issue that brings carriers across the gap into the models.
_BIPOLAR_ISSUE = "#312"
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
    mode_ids: tuple[str, ...], quantities: tuple[Quantity, ...], one_type_possible: bool
) -> tuple[KnownIssue, ...]:
    """The cautions a fit in `mode_ids` can carry, for each of its `quantities`; the bipolar one
    only where the model can have bands of one type alone."""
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
    if one_type_possible:
        issues.append(
            KnownIssue(
                id=DATA_SUGGEST_BIPOLAR,
                severity="caution",
                fixed_by=_BIPOLAR_ISSUE,
                fit_modes=mode_ids,
                curve_kinds=("measured",),
                affects_fit=True,
                condition="fit_result",
                explanation="The bands are all of one type, and |R_H| falls more than twofold, |S| "
                "turns over, or S or R_H changes sign: carriers are added with temperature.",
            )
        )
    return tuple(issues)


def _trend(residuals: np.ndarray, runs_z: float | None, chi2: float) -> bool:
    n = residuals.size
    if n == 0 or chi2 <= TREND_CHI2_PER_POINT * n:
        return False
    if runs_z is not None:
        return runs_z <= TREND_RUNS_Z
    signs = np.sign(residuals[residuals != 0])
    return signs.size >= ONE_SIGN_POINTS and bool(np.all(signs == signs[0]))


def _changes_sign(values: np.ndarray, sigma: np.ndarray) -> bool:
    clear = np.abs(values) > sigma
    return bool(np.any(values[clear] > 0) and np.any(values[clear] < 0))


def _turns_over(size: np.ndarray, sigma: np.ndarray) -> bool:
    """Whether |S| falls at the top of the range beyond its errors. The points, in temperature
    order, are cut into `TURNOVER_BLOCKS` blocks of equal size from the hot end, each of at least
    `TURNOVER_POINTS` points; |S| turns over when the mean of the hottest block is below that of
    an earlier one by more than `TURNOVER_ERRORS` standard errors of the difference. Fixed blocks,
    not the measured peak, so that a high point from noise cannot select itself; the threshold
    allows for the comparisons with each earlier block (Bonferroni, about 2 % one-sided)."""
    width = size.size // TURNOVER_BLOCKS
    if width < TURNOVER_POINTS:
        return False
    blocks = [
        slice(size.size - (k + 1) * width, size.size - k * width) for k in range(TURNOVER_BLOCKS)
    ]
    hot = blocks[0]
    for block in blocks[1:]:
        difference = np.mean(size[block]) - np.mean(size[hot])
        error = np.sqrt(np.sum(sigma[block] ** 2) + np.sum(sigma[hot] ** 2)) / width
        if difference > TURNOVER_ERRORS * error:
            return True
    return False


def carriers_added(
    data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    sigma: Mapping[Quantity, np.ndarray],
) -> bool:
    """Whether S or R_H show carriers added with temperature (`data_suggest_bipolar`)."""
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
    return False


def quality_issues(
    data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    residuals: Mapping[Quantity, np.ndarray],
    sigma: Mapping[Quantity, np.ndarray],
    chi2: Mapping[Quantity, float],
    runs_z: Mapping[Quantity, float | None],
    counted: Mapping[Quantity, int],
    interpolated: Mapping[Quantity, bool],
    one_type: bool,
) -> tuple[str, ...]:
    """The cautions that apply to a result: per quantity, then the bipolar one.

    `counted` is the number of measured points of each quantity, which interpolation can make
    fewer than those fitted; the trend is not judged on interpolated points, as the signs of
    their residuals are not independent."""
    issues: list[str] = []
    for q, d in residuals.items():
        if counted[q] <= FEW_POINTS:
            issues.append(few_points_id(q))
        elif not interpolated[q] and _trend(np.asarray(d, dtype=float), runs_z[q], chi2[q]):
            issues.append(misses_trend_id(q))
    if one_type and carriers_added(data, sigma):
        issues.append(DATA_SUGGEST_BIPOLAR)
    return tuple(issues)


__all__ = [
    "CHECKS_ISSUE",
    "DATA_SUGGEST_BIPOLAR",
    "FEW_POINTS",
    "HALL_FALL",
    "ONE_SIGN_POINTS",
    "TREND_CHI2_PER_POINT",
    "TURNOVER_POINTS",
    "TURNOVER_BLOCKS",
    "TURNOVER_ERRORS",
    "TREND_RUNS_Z",
    "carriers_added",
    "declared",
    "few_points_id",
    "misses_trend_id",
    "quality_issues",
]

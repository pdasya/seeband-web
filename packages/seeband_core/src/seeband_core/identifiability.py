"""Whether the data determine each fitted parameter at a fit result (P23, #180).

This looks only at the local shape of the fit's data around the returned values. It says nothing
about whether the model describes the sample, and a converged fit at a poor local minimum can look
well determined here.

The joint residual vector holds every point of every quantity the fit mode fits, each divided by a
noise level for its quantity. Until per-quantity uncertainties exist (#179), the stated noise model
is: independent errors with one constant absolute standard deviation per quantity, estimated from
the fit's own residuals of that quantity, with the degrees of freedom of the whole fit,
sigma_q^2 = RSS_q / n_q * n / (n - p). The estimate therefore includes any model error, and the
standard errors below are conditional on that model and on every other assumption of the fit.

The Jacobian is taken in relative coordinates, d r / d(theta / s), by central differences with a
relative step of `RELATIVE_STEP`, one-sided where a bound or the model's domain is in the way. The
scale is s = |theta| (or 1 at 0), except that an energy measured from an arbitrary origin, such as
a Fermi energy or a band offset in K, takes s = max(|theta|, floor) with a floor in the same unit,
the highest measured temperature: otherwise an energy near its origin would get a step below
roundoff, and an error of a few K would read as above 100 % of a value near 0 K. The relative
error of the rules is the standard error over s.

A parameter that ended at a bound is left out, because a bound and not the data set it; its status
says so already. Every error and correlation is then conditional on the parameters left out (at a
bound, held, or removed by the rank test) staying where they are, so it can be too small.

Rules, in this order:

- `rank_deficient` when s_min / s_max < `RANK_RATIO`. The parameter with the largest component in
  the weakest direction is `not_determined` and left out, and the test repeats.
- `not_determined` when the relative standard error is above `UNDETERMINED_RELATIVE_ERROR`.
  The rank test catches an exactly flat direction; with this step, a nearly flat one can stay above
  `RANK_RATIO` and is caught by the error and correlation rules instead.
- `weakly_identified` when it is above `WEAK_RELATIVE_ERROR`, when the standard error is above half
  the width of the bounds, or when |correlation| with another parameter is above
  `WEAK_CORRELATION`.

When a quantity fits exactly, its noise level is 0, so standard errors are not assessed. The rank
and correlation rules still apply, with each quantity divided by the root mean square of its data.
"""

from collections.abc import Callable, Mapping, Sequence

import numpy as np

from seeband_core.model_interface import (
    Bounds,
    Identifiability,
    Identification,
    IdentificationReason,
    NoiseModel,
    ParameterIdentifiability,
    Quantity,
    TemperatureRange,
)

RELATIVE_STEP = 1e-7
RANK_RATIO = 1e-8
WEAK_RELATIVE_ERROR = 0.10
UNDETERMINED_RELATIVE_ERROR = 1.0
WEAK_CORRELATION = 0.99
# Temperature ranges of `by_temperature`: geometric between the lowest and highest temperature, as
# the data of a transport measurement often crowd at low temperature on a linear scale.
TEMPERATURE_RANGES = 5
# A null-space component of a column above this makes its parameter not estimable.
NULL_COMPONENT = 1e-6
# Past this growth of a standard error, the central differences cannot tell it from none left:
# with RELATIVE_STEP its smallest resolved singular value is about RANK_RATIO of the largest.
GROWTH_CEILING = 1e3


class _NoDerivative(Exception):
    pass


def assess(
    residuals: Callable[[Mapping[str, float]], Mapping[Quantity, np.ndarray]],
    values: Mapping[str, float],
    names: Sequence[str],
    bounds: Mapping[str, Bounds],
    data: Mapping[Quantity, np.ndarray],
    *,
    domain_errors: tuple[type[Exception], ...] = (),
    scale_floors: Mapping[str, float] | None = None,
    noise_floor: float | None = None,
    counts: Mapping[Quantity, int] | None = None,
    temperatures: Mapping[Quantity, np.ndarray] | None = None,
) -> Identifiability:
    """Assess `names` at `values`. `residuals` returns model minus data for each quantity.

    `data` holds the measured values of each quantity, in the same order as its residuals, and
    `bounds` the bounds of each name. `values` is not changed. An exception in `domain_errors`
    marks a trial point outside the model's domain, so the difference goes the other way.
    `scale_floors` gives the smallest scale of a parameter whose origin is arbitrary.

    `noise_floor` is for residuals already divided by their stated errors (`fit_engine`): each
    quantity's noise is then at least that floor, so the errors are the stated ones scaled up by
    the residuals where those are larger, never scaled down, and noise-free data still get them.

    `counts` gives the number of points each quantity counts as, where that is fewer than its
    residuals (interpolated data, weighted by the caller to that count).

    `temperatures` gives the temperature of each residual, in the same order; with it the result
    says which temperature ranges determine each assessed parameter (`by_temperature`).
    """
    base = dict(values)
    at_values = residuals(base)
    quantities = tuple(at_values)
    counts = {
        q: min(len(at_values[q]), (counts or {}).get(q, len(at_values[q]))) for q in quantities
    }
    total = sum(counts.values())
    names = list(names)
    dof = total - len(names)
    noise: dict[Quantity, float] = {}
    for q in quantities:
        rss = float(np.dot(at_values[q], at_values[q]))
        noise[q] = float(np.sqrt(rss / counts[q] * total / dof)) if dof > 0 else 0.0
    errors_assessed = dof > 0 and all(noise[q] > 0 for q in quantities)
    noise_model: NoiseModel = "residual_rms_per_quantity"
    if noise_floor is not None:
        noise = {q: max(noise[q], noise_floor) for q in quantities}
        errors_assessed = dof > 0
        noise_model = "stated_errors_scaled_by_residuals"
    weights = {
        q: noise[q]
        if errors_assessed
        else float(np.sqrt(np.mean(np.asarray(data[q], dtype=float) ** 2))) or 1.0
        for q in quantities
    }

    def standardised(parameters: Mapping[str, float]) -> np.ndarray:
        found = residuals(parameters)
        return np.concatenate([np.asarray(found[q]) / weights[q] for q in quantities])

    by_parameter: dict[str, ParameterIdentifiability] = {}
    floors = scale_floors or {}
    scales = {name: max(abs(float(base[name])), floors.get(name, 0.0)) or 1.0 for name in names}
    columns: list[np.ndarray] = []
    kept: list[str] = []
    for name in names:
        try:
            columns.append(
                _column(standardised, base, name, scales[name], bounds[name], domain_errors)
            )
            kept.append(name)
        except _NoDerivative:
            by_parameter[name] = ParameterIdentifiability("not_assessed", ("no_derivative",))
    if not kept:
        return Identifiability(
            (), (), False, noise_model, noise, errors_assessed, (), (), by_parameter
        )
    jacobian = np.column_stack(columns)
    singular = np.linalg.svd(jacobian, compute_uv=False)
    rank_deficient = bool(singular[-1] <= RANK_RATIO * singular[0]) if singular[0] > 0 else True

    assessed = list(kept)
    while assessed:
        matrix = jacobian[:, [kept.index(name) for name in assessed]]
        _, s, vt = np.linalg.svd(matrix, full_matrices=False)
        if s[0] > 0 and s[-1] > RANK_RATIO * s[0]:
            break
        weakest = assessed[int(np.argmax(np.abs(vt[-1])))]
        by_parameter[weakest] = ParameterIdentifiability("not_determined", ("rank_deficient",))
        assessed.remove(weakest)

    correlations: tuple[tuple[float, ...], ...] = ()
    by_temperature: tuple[TemperatureRange, ...] = ()
    if assessed and temperatures is not None and errors_assessed:
        by_temperature = _by_temperature(
            jacobian[:, [kept.index(name) for name in assessed]],
            np.concatenate([np.asarray(temperatures[q], dtype=float) for q in quantities]),
            assessed,
        )
    if assessed:
        matrix = jacobian[:, [kept.index(name) for name in assessed]]
        _, s, vt = np.linalg.svd(matrix, full_matrices=False)
        covariance = (vt.T / s**2) @ vt
        spread = np.sqrt(np.diag(covariance))
        correlation = covariance / np.outer(spread, spread)
        if len(assessed) > 1:
            correlations = tuple(tuple(float(v) for v in row) for row in correlation)
        for i, name in enumerate(assessed):
            reasons: list[IdentificationReason] = []
            error = relative = None
            if errors_assessed:
                error = float(spread[i] * scales[name])
                relative = error / scales[name]
                width = bounds[name].upper - bounds[name].lower
                if relative is not None and relative > UNDETERMINED_RELATIVE_ERROR:
                    reasons.append("error_above_100_percent")
                elif relative is not None and relative > WEAK_RELATIVE_ERROR:
                    reasons.append("error_above_10_percent")
                if np.isfinite(width) and error > width / 2:
                    reasons.append("error_above_half_bound_width")
            others = np.delete(np.abs(correlation[i]), i)
            if others.size and float(np.max(others)) > WEAK_CORRELATION:
                reasons.append("correlation_above_0_99")
            identification: Identification = (
                "not_determined"
                if "error_above_100_percent" in reasons
                else "weakly_identified"
                if reasons
                else "identified"
            )
            by_parameter[name] = ParameterIdentifiability(
                identification, tuple(reasons), error, relative
            )
    order = {name: i for i, name in enumerate(names)}
    return Identifiability(
        tuple(kept),
        tuple(float(v) for v in singular),
        rank_deficient,
        noise_model,
        noise,
        errors_assessed,
        tuple(assessed),
        correlations,
        dict(sorted(by_parameter.items(), key=lambda item: order[item[0]])),
        by_temperature,
    )


def with_standard_error(
    found: ParameterIdentifiability, standard_error: float, scale: float, width: float
) -> ParameterIdentifiability:
    """`found` for the same parameter in another coordinate, whose standard error is
    `standard_error` and whose scale is `scale` (as `assess` takes it), with bounds `width` wide:
    the error rules again, the correlation rule as assessed."""
    relative = standard_error / scale
    reasons: list[IdentificationReason] = []
    if relative > UNDETERMINED_RELATIVE_ERROR:
        reasons.append("error_above_100_percent")
    elif relative > WEAK_RELATIVE_ERROR:
        reasons.append("error_above_10_percent")
    if np.isfinite(width) and standard_error > width / 2:
        reasons.append("error_above_half_bound_width")
    if "correlation_above_0_99" in found.reasons:
        reasons.append("correlation_above_0_99")
    identification: Identification = (
        "not_determined"
        if "error_above_100_percent" in reasons
        else "weakly_identified"
        if reasons
        else "identified"
    )
    return ParameterIdentifiability(identification, tuple(reasons), standard_error, relative)


def range_edges(lowest: float, highest: float, ranges: int = TEMPERATURE_RANGES) -> list[float]:
    """Edges of `ranges` ranges from `lowest` to `highest`, geometric where both are positive.

    Inner edges take the fewest significant figures, from two, that keep them apart, so a range
    reads 50–100 K rather than 47.3–98.1 K.
    """
    if not highest > lowest:
        return [lowest, highest]
    inner = (
        np.geomspace(lowest, highest, ranges + 1)[1:-1]
        if lowest > 0
        else np.linspace(lowest, highest, ranges + 1)[1:-1]
    )
    for digits in range(2, 8):
        rounded = sorted({float(f"{float(e):.{digits}g}") for e in inner})
        if len(rounded) == len(inner) and lowest < rounded[0] and rounded[-1] < highest:
            return [lowest, *rounded, highest]
    return [lowest, *(float(e) for e in inner), highest]


def _errors(matrix: np.ndarray) -> np.ndarray | None:
    """Each column's standard error of least squares on `matrix`, inf for one not estimable.

    A column is estimable when the null space of `matrix` leaves it out; the others keep their
    errors in the remaining directions, as a parameter the rest still sets is not lost with it.
    None when `matrix` has no rank at all.
    """
    if matrix.shape[0] == 0:
        return None
    _, s, vt = np.linalg.svd(matrix, full_matrices=True)
    if s[0] <= 0:
        return None
    rank = int(np.sum(s > RANK_RATIO * s[0]))
    errors = np.sqrt(np.sum((vt[:rank] / s[:rank, None]) ** 2, axis=0))
    null = vt[rank:]
    if null.shape[0]:
        errors[np.linalg.norm(null, axis=0) > NULL_COMPONENT] = np.inf
    return np.asarray(errors)


def _by_temperature(
    jacobian: np.ndarray, temperature: np.ndarray, names: Sequence[str]
) -> tuple[TemperatureRange, ...]:
    """Each range's share of the information, and each parameter's standard error without it.

    The ratio is that of standard errors under the same noise levels of every quantity: a common
    factor cancels, but with several quantities it depends on their relative noise levels (#179).
    A range with fewer points than the larger of the parameters and 3 joins its higher neighbour,
    or the last its lower one, so no column rests on a point or two.
    """
    if jacobian.shape[0] != temperature.shape[0]:
        raise ValueError("Every residual needs its temperature")
    full = _errors(jacobian)
    if full is None or not np.all(np.isfinite(full)):
        return ()
    u, _, _ = np.linalg.svd(jacobian, full_matrices=False)
    leverage = np.sum(u**2, axis=1)
    edges = range_edges(float(np.min(temperature)), float(np.max(temperature)))
    least = max(len(names), 3)

    def inside(lower: float, upper: float, last: bool) -> np.ndarray:
        return np.asarray(
            (temperature >= lower) & ((temperature <= upper) if last else (temperature < upper))
        )

    spans: list[list[float]] = [[lo, hi] for lo, hi in zip(edges[:-1], edges[1:], strict=True)]
    merged = True
    while merged and len(spans) > 1:
        merged = False
        for i, (lo, hi) in enumerate(spans):
            if int(inside(lo, hi, i == len(spans) - 1).sum()) < least:
                j = i + 1 if i + 1 < len(spans) else i - 1
                spans[min(i, j)] = [spans[min(i, j)][0], spans[max(i, j)][1]]
                del spans[max(i, j)]
                merged = True
                break
    found: list[TemperatureRange] = []
    for i, (lower, upper) in enumerate(spans):
        mask = inside(lower, upper, i == len(spans) - 1)
        without = _errors(jacobian[~mask])
        growth: dict[str, float | None] = {
            n: None
            if without is None
            or not np.isfinite(without[k])
            or without[k] / full[k] > GROWTH_CEILING
            else float(without[k] / full[k])
            for k, n in enumerate(names)
        }
        found.append(
            TemperatureRange(
                lower,
                upper,
                int(mask.sum()),
                float(np.sum(leverage[mask]) / len(names)),
                growth,
            )
        )
    return tuple(found)


def _column(
    standardised: Callable[[Mapping[str, float]], np.ndarray],
    base: Mapping[str, float],
    name: str,
    scale: float,
    bound: Bounds,
    domain_errors: tuple[type[Exception], ...],
) -> np.ndarray:
    """d r / d(theta / scale): central where both sides are admissible, else one-sided."""
    step = RELATIVE_STEP * scale

    def at(sign: float) -> np.ndarray | None:
        trial = base[name] + sign * step
        if not bound.lower <= trial <= bound.upper:
            return None
        try:
            values = standardised(dict(base) | {name: trial})
        except domain_errors:
            return None
        return values if np.all(np.isfinite(values)) else None

    plus, minus = at(1.0), at(-1.0)
    if plus is not None and minus is not None:
        return np.asarray((plus - minus) / 2 / RELATIVE_STEP)
    centre = standardised(base)
    if plus is not None:
        return np.asarray((plus - centre) / RELATIVE_STEP)
    if minus is not None:
        return np.asarray((centre - minus) / RELATIVE_STEP)
    raise _NoDerivative


def scaled_rise(
    here: Mapping[Quantity, np.ndarray],
    there: Mapping[Quantity, np.ndarray],
    noise: Mapping[Quantity, float],
) -> float:
    """The rise of χ² from `here` to `there`, each quantity's part divided by the square of its
    noise factor, as the assessment scales that quantity's errors (`noise_floor` of 1)."""
    return float(
        sum(
            (np.dot(there[q], there[q]) - np.dot(here[q], here[q])) / max(noise[q], 1.0) ** 2
            for q in here
        )
    )

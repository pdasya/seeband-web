"""Profiles and fit-range stability of a converged verified fit (P23, #180).

The Jacobian assessment of `seeband_core.identifiability` looks only at the local shape of the data
around the result. This module looks further, on request, within a time budget:

- **Centre.** The fit is first repeated from the values it returned, so that every later number is
  measured from a point the verified estimator itself certifies, with its assessment. If that refit
  does not converge, nothing else is assessed.
- **Fit-range stability.** The verified fit is repeated on a lower and an upper sub-range of the
  temperatures, each holding the lowest or highest `SUB_RANGE_FRACTION` of the distinct measured
  temperatures, from the centre's values, with the request's own bounds, held parameters and
  settings. For each fitted parameter not at a bound, the change from the centre is compared with
  the sub-range fit's own local standard error. For nested data and an efficient estimator,
  Var(theta_sub - theta) = Var(theta_sub) - Var(theta) <= Var(theta_sub), so a change above
  `RANGE_DEPENDENT_RATIO` such errors is unlikely under the stated noise model, and the parameter
  is `range_dependent`. The staged estimator is not the joint maximum-likelihood one, so this is
  approximate. Model error that changes with temperature shows up here even when every fit
  converges. When a sub-range fit ends with a parameter at a bound that the centre has inside its
  bounds, that parameter is `at_bound` there, and the others are `conditional`: their errors hold
  it at the bound, so they can be far too small, and no `range_dependent` is drawn from them.
- **Profiles.** For each parameter the assessment found weakly identified or not determined, the
  parameter is held at values stepped away from the centre on each side, and the joint chi^2 of
  every fitted quantity, each divided by the centre's noise level (the assessment's stated noise
  model, sigma_q fixed), is minimised over every other free parameter within its bounds. This is the
  likelihood profile under that noise model, so it uses a joint least-squares solve, not the staged
  estimator, and it never changes a fitted value. The increase is measured from the profile's own
  value at the centre. A side ends where the increase passes `PROFILE_THRESHOLD`, 3.84, the 95 %
  point of chi^2 with one degree of freedom; at a bound ("bounded by the range"); when a solve does
  not converge; after `MAX_PROFILE_STEPS`; or when the time budget runs out. The crossing is
  interpolated linearly in sqrt(delta chi^2), which is exact for a quadratic profile, after up to
  `MAX_REFINEMENTS` extra solves while the bracket is coarse. With an estimated noise level and a
  staged centre, the range shows how far the data hold the parameter; it is not a confidence
  interval with tested coverage (#182 owns those). `lowest_delta_chi_square` below 0 means the
  joint objective falls away from the centre, and `centre_excess` is how far the staged centre lies
  above the joint profile at its own value. When the profile finds a point better than the centre
  by more than the threshold, `better_start` holds every parameter there. It is a start for the
  user to fit again from, through the same estimator and settings, not a result: in the review's
  s13b case, where the fit stays with E_F in the gap, the E_F profile finds the way out.

Fitted values of the fit itself never change here.
"""

import dataclasses
import functools
import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.optimize import least_squares

from seeband_core.model_interface import (
    Bounds,
    FitMode,
    FitRequest,
    FitResult,
    FitStatus,
    FitStopped,
    Identifiability,
    IterationUpdate,
    Measurement,
    NoiseModel,
    Quantity,
)

PROFILE_THRESHOLD = 3.84
RANGE_DEPENDENT_RATIO = 3.0
MAX_PROFILE_STEPS = 6
MAX_REFINEMENTS = 2
# A refinement is taken while the first point past the threshold is above this increase.
REFINE_ABOVE = 2 * PROFILE_THRESHOLD
SUB_RANGE_FRACTION = 2 / 3
# The first profile step is the parameter's standard error, clipped to these fractions of its
# scale, or `DEFAULT_STEP` of it when there is no standard error. Each next step doubles.
DEFAULT_STEP = 0.1
MIN_STEP = 0.01
MAX_STEP = 0.5
PROFILE_TOLERANCE = 1e-10
# Evaluations of a profile solve, per parameter it solves for plus one.
PROFILE_EVALUATIONS = 40

ProfileEnd = Literal["crossed", "bound", "not_reached", "solve_not_converged", "budget"]
RangeFinding = Literal["consistent", "range_dependent", "at_bound", "conditional", "not_assessed"]
SubRangeName = Literal["lower", "upper"]
SubRangeSkip = Literal["too_few_points", "not_converged", "budget"]
StabilityStep = Literal["centre", "sub_range", "profile"]

Fit = Callable[[FitRequest, Callable[[IterationUpdate], None]], FitResult]
Predict = Callable[[Mapping[str, float]], Mapping[Quantity, np.ndarray]]


@dataclass(frozen=True)
class ProfilePoint:
    """The profiled parameter's `value`, in its core unit, and the chi^2 increase there.

    `delta_chi_square` is None where the solve did not converge.
    """

    value: float
    delta_chi_square: float | None


@dataclass(frozen=True)
class ParameterProfile:
    """The profile of one parameter. `points` are sorted by value and include the centre.

    `lower` and `upper` are where the increase passes the threshold, None unless that side ended
    `crossed`. See the module docstring for `lowest_delta_chi_square`, `centre_excess` and
    `better_start`; the first two are None when the solve at the centre did not converge.
    """

    parameter: str
    points: tuple[ProfilePoint, ...]
    lower: float | None
    upper: float | None
    lower_end: ProfileEnd
    upper_end: ProfileEnd
    lowest_delta_chi_square: float | None
    centre_excess: float | None
    better_start: Mapping[str, float] | None = None


@dataclass(frozen=True)
class RangeComparison:
    """How one parameter changed on a sub-range, in its core unit.

    `ratio` is |change| over the sub-range fit's local standard error, None where that is not
    assessed.
    """

    finding: RangeFinding
    value: float | None = None
    change: float | None = None
    standard_error: float | None = None
    ratio: float | None = None


@dataclass(frozen=True)
class SubRangeFit:
    """A refit on `min_temperature_k` to `max_temperature_k`. `skipped` says why it has no fit.

    `points` is the number of points of each quantity in the sub-range.
    """

    name: SubRangeName
    min_temperature_k: float
    max_temperature_k: float
    points: Mapping[Quantity, int]
    status: FitStatus | None
    skipped: SubRangeSkip | None
    by_parameter: Mapping[str, RangeComparison]


@dataclass(frozen=True)
class FitStability:
    """Profiles and fit-range stability around a converged fit; see the module docstring.

    `centre_status` is that of the refit from the given values, and `centre` its values; nothing
    else is assessed unless it is `converged`. `noise` is each quantity's standard deviation, in
    its core unit, under `noise_model`, or under the stated errors the factor on them (each
    point's σ is that factor times its documented error); None when the centre fits exactly or
    did not converge, and then no profile is drawn. `complete` is False when the time budget ended
    the work early.
    """

    centre_status: FitStatus
    centre: Mapping[str, float]
    noise_model: NoiseModel
    noise: Mapping[Quantity, float] | None
    profile_threshold: float
    range_dependent_ratio: float
    profiles: tuple[ParameterProfile, ...]
    sub_ranges: tuple[SubRangeFit, ...]
    range_dependent: tuple[str, ...]
    complete: bool


@dataclass(frozen=True)
class StabilityProgress:
    """Sent before each refit or profile solve, with how many have ended so far."""

    step: StabilityStep
    parameter: str | None
    done: int


class _Budget:
    """Wall-clock budget. A step starts only if one as long as the longest so far still fits."""

    def __init__(self, seconds: float) -> None:
        self.deadline = time.monotonic() + seconds
        self.longest = 0.0
        self.done = 0

    def allows_another(self) -> bool:
        return time.monotonic() + self.longest <= self.deadline

    def fit(self, fit: Fit, request: FitRequest) -> FitResult:
        def stop_when_late(_update: IterationUpdate) -> None:
            if time.monotonic() > self.deadline:
                raise FitStopped

        return self.call(lambda: fit(request, stop_when_late))

    def call[T](self, step: Callable[[], T]) -> T:
        started = time.monotonic()
        try:
            return step()
        finally:
            self.longest = max(self.longest, time.monotonic() - started)
            self.done += 1


def assess_stability(
    fit: Fit,
    predict: Callable[[FitRequest], Predict],
    effective_bounds: Callable[[FitRequest], Mapping[str, Bounds]],
    request: FitRequest,
    mode: FitMode,
    values: Mapping[str, float],
    *,
    time_budget_s: float,
    domain_errors: tuple[type[Exception], ...] = (),
    scale_floor_names: tuple[str, ...] = ("fermi_energy", "band_gap", "band_offset_k"),
    on_progress: Callable[[StabilityProgress], None] | None = None,
) -> FitStability:
    """Profiles and sub-range refits around `values`, which the verified fit `request` returned.

    `fit` runs one fit with an iteration callback, as a model's `fit` does. `predict` gives, for a
    request, the model's value of each fitted quantity at its measured temperatures, in order, and
    raises an error in `domain_errors` outside the model's domain. `effective_bounds` gives the
    bounds each fitted parameter of a request can take, after any carrier-branch limit. `values`
    holds every parameter of the mode; neither it nor `request` is changed. Energies named in
    `scale_floor_names` are scaled by at least the highest measured temperature, as in
    `seeband_core.identifiability`.
    """
    if request.algorithm != "verified-sequential-v2":
        raise ValueError("Stability diagnostics need the verified fitting algorithm")
    budget = _Budget(time_budget_s)

    def progress(step: StabilityStep, parameter: str | None = None) -> None:
        if on_progress is not None:
            on_progress(StabilityProgress(step, parameter, budget.done))

    progress("centre")
    centre_request = dataclasses.replace(request, start=dict(values))
    centre = budget.fit(fit, centre_request)
    found = centre.diagnostics.identifiability if centre.diagnostics is not None else None
    if centre.status != "converged" or found is None:
        return FitStability(
            centre.status,
            dict(centre.parameters),
            "residual_rms_per_quantity",
            None,
            PROFILE_THRESHOLD,
            RANGE_DEPENDENT_RATIO,
            (),
            (),
            (),
            centre.status != "stopped",
        )
    bounds = effective_bounds(centre_request)
    free = [n for n in sorted(bounds) if n not in request.held]
    interior = [n for n in free if n not in centre.at_bounds]
    top_temperature = max(
        float(np.max(request.measurements[q].temperature_k)) for q in mode.quantities
    )
    floors = dict.fromkeys(scale_floor_names, top_temperature)
    scales = {n: max(abs(float(centre.parameters[n])), floors.get(n, 0.0)) or 1.0 for n in free}

    complete = True
    sub_ranges: list[SubRangeFit] = []
    for name, (low, high) in _sub_ranges(request, mode).items():
        progress("sub_range")
        sub = _fit_sub_range(fit, budget, centre_request, mode, centre, interior, name, low, high)
        complete &= sub.skipped != "budget"
        sub_ranges.append(sub)
    range_dependent = tuple(
        n
        for n in interior
        if any(
            (s.by_parameter.get(n) or _NOT_ASSESSED).finding == "range_dependent"
            for s in sub_ranges
        )
    )

    profiles: list[ParameterProfile] = []
    noise = dict(found.noise) if found.errors_assessed else None
    if noise is not None:
        model = predict(centre_request)
        data = {q: np.asarray(centre_request.measurements[q].values, dtype=float) for q in noise}
        # Each residual of n interpolated points from m measured ones weighs m/n, as in the fit's
        # own assessment, so profile ranges and its standard errors are on one scale.
        weight = {
            q: np.sqrt(min(v.size, (centre_request.measured_points or {}).get(q, v.size)) / v.size)
            for q, v in data.items()
        }
        point_noise = _point_noise(found.noise_model, noise, model(centre.parameters), data)
        objective = _JointObjective(
            model, data, {q: point_noise[q] / weight[q] for q in data}, domain_errors
        )
        flagged = [
            n
            for n, p in found.by_parameter.items()
            if p.identification in ("weakly_identified", "not_determined") and n in interior
        ]
        for parameter in flagged:
            profile, ended_early = _profile(
                objective,
                budget,
                centre.parameters,
                parameter,
                [n for n in free if n != parameter],
                scales,
                bounds,
                _first_step(found, parameter, scales[parameter]),
                functools.partial(progress, "profile", parameter),
            )
            complete &= not ended_early
            profiles.append(profile)
    return FitStability(
        centre.status,
        dict(centre.parameters),
        found.noise_model,
        noise,
        PROFILE_THRESHOLD,
        RANGE_DEPENDENT_RATIO,
        tuple(profiles),
        tuple(sub_ranges),
        range_dependent,
        complete,
    )


_NOT_ASSESSED = RangeComparison("not_assessed")


def _point_noise(
    noise_model: NoiseModel,
    noise: Mapping[Quantity, float],
    centre: Mapping[Quantity, np.ndarray],
    data: Mapping[Quantity, np.ndarray],
) -> dict[Quantity, float | np.ndarray]:
    """The standard deviation of each point, in its core unit. Under the stated errors the
    assessment's noise is the dimensionless factor on them, so each point's σ is that factor times
    its documented error, taken from the centre's curves (`fit_engine.error_model`)."""
    if noise_model != "stated_errors_scaled_by_residuals":
        return dict(noise)
    from seeband_core.fit_engine import error_model

    errors = error_model(tuple(data))
    return {
        q: noise[q] * errors.sigma(q, np.asarray(centre[q], dtype=float), data[q]) for q in data
    }


def _first_step(found: Identifiability, name: str, scale: float) -> float:
    error = found.by_parameter[name].standard_error
    if error is None or not math.isfinite(error) or error <= 0:
        return DEFAULT_STEP * scale
    return min(max(error, MIN_STEP * scale), MAX_STEP * scale)


def _sub_ranges(request: FitRequest, mode: FitMode) -> dict[SubRangeName, tuple[float, float]]:
    temperatures = np.unique(
        np.concatenate([request.measurements[q].temperature_k for q in mode.quantities])
    )
    n = temperatures.size
    keep = max(1, math.ceil(SUB_RANGE_FRACTION * n))
    return {
        "lower": (float(temperatures[0]), float(temperatures[keep - 1])),
        "upper": (float(temperatures[n - keep]), float(temperatures[-1])),
    }


def _fit_sub_range(
    fit: Fit,
    budget: _Budget,
    centre_request: FitRequest,
    mode: FitMode,
    centre: FitResult,
    interior: list[str],
    name: SubRangeName,
    low: float,
    high: float,
) -> SubRangeFit:
    measurements: dict[Quantity, Measurement] = {}
    for q in mode.quantities:
        m = centre_request.measurements[q]
        inside = (m.temperature_k >= low) & (m.temperature_k <= high)
        measurements[q] = Measurement(m.temperature_k[inside], m.values[inside])
    points = {q: int(m.temperature_k.size) for q, m in measurements.items()}

    def skipped(reason: SubRangeSkip, status: FitStatus | None = None) -> SubRangeFit:
        return SubRangeFit(name, low, high, points, status, reason, {})

    # As a fit's own status rule: a stage needs more points than the parameters it fits.
    fitted = {stage.quantity: sum(p in interior for p in stage.parameters) for stage in mode.stages}
    if any(points[q] <= max(fitted.get(q, 0), 2) for q in mode.quantities):
        return skipped("too_few_points")
    if not budget.allows_another():
        return skipped("budget")
    # Interpolated data count as their measured points: a sub-range keeps its share of them, in
    # proportion to its interpolated points, which assumes the measurements are about evenly
    # spaced in temperature.
    measured = {
        q: max(1, math.ceil(count * points[q] / centre_request.measurements[q].temperature_k.size))
        for q, count in (centre_request.measured_points or {}).items()
        if q in points
    }
    result = budget.fit(
        fit,
        dataclasses.replace(
            centre_request, measurements=measurements, measured_points=measured or None
        ),
    )
    if result.status == "stopped":
        return skipped("budget", result.status)
    found = result.diagnostics.identifiability if result.diagnostics is not None else None
    if result.status != "converged" or found is None:
        return skipped("not_converged", result.status)
    newly_at_bounds = [n for n in interior if n in result.at_bounds]
    comparisons: dict[str, RangeComparison] = {}
    for n in interior:
        value = float(result.parameters[n])
        change = value - float(centre.parameters[n])
        if n in newly_at_bounds:
            comparisons[n] = RangeComparison("at_bound", value, change)
            continue
        assessed = found.by_parameter.get(n)
        error = assessed.standard_error if assessed is not None else None
        if error is None or not math.isfinite(error) or error <= 0:
            comparisons[n] = RangeComparison("not_assessed", value, change)
            continue
        ratio = abs(change) / error
        finding: RangeFinding = (
            "conditional"
            if newly_at_bounds
            else "range_dependent"
            if ratio > RANGE_DEPENDENT_RATIO
            else "consistent"
        )
        comparisons[n] = RangeComparison(finding, value, change, error, ratio)
    return SubRangeFit(name, low, high, points, result.status, None, comparisons)


class _JointObjective:
    """The standardised residuals of every fitted quantity together, under fixed noise levels.

    `minimise` works in the coordinates theta / scale, as the Jacobian assessment does. A trial
    outside the model's domain gets a large constant residual, which the trust region rejects.
    """

    def __init__(
        self,
        predict: Predict,
        data: Mapping[Quantity, np.ndarray],
        noise: Mapping[Quantity, float | np.ndarray],
        domain_errors: tuple[type[Exception], ...],
    ) -> None:
        self.predict, self.data, self.noise = predict, data, noise
        self.domain_errors = domain_errors
        self.size = sum(v.size for v in data.values())

    def residuals(self, parameters: Mapping[str, float]) -> np.ndarray:
        found = self.predict(parameters)
        return np.concatenate(
            [(np.asarray(found[q]) - self.data[q]) / self.noise[q] for q in self.data]
        )

    def chi_square(self, parameters: Mapping[str, float]) -> float:
        r = self.residuals(parameters)
        return float(np.dot(r, r))

    def minimise(
        self,
        values: Mapping[str, float],
        names: list[str],
        scales: Mapping[str, float],
        bounds: Mapping[str, Bounds],
    ) -> tuple[dict[str, float], float] | None:
        """Minimise over `names` from `values`; None when the solver ends without converging."""
        base = dict(values)
        if not names:
            try:
                return base, self.chi_square(base)
            except self.domain_errors:
                return None
        s = np.array([scales[n] for n in names])
        lower = np.array([bounds[n].lower for n in names]) / s
        upper = np.array([bounds[n].upper for n in names]) / s
        z0 = np.clip(np.array([base[n] for n in names]) / s, lower, upper)
        penalty = np.full(self.size, 1e6)

        def fun(z: np.ndarray) -> np.ndarray:
            trial = base | {n: float(v) for n, v in zip(names, z * s, strict=True)}
            try:
                r = self.residuals(trial)
            except self.domain_errors:
                return penalty
            return r if np.all(np.isfinite(r)) else penalty

        try:
            solution = least_squares(
                fun,
                z0,
                bounds=(lower, upper),
                method="trf",
                ftol=PROFILE_TOLERANCE,
                xtol=PROFILE_TOLERANCE,
                gtol=PROFILE_TOLERANCE,
                max_nfev=PROFILE_EVALUATIONS * (len(names) + 1),
            )
        except ValueError:
            # The start itself is outside the domain, or the solver cannot proceed.
            return None
        cost = float(np.dot(solution.fun, solution.fun))
        if solution.status <= 0 or not np.all(np.isfinite(solution.fun)) or cost >= 1e12:
            return None
        found = base | {n: float(v) for n, v in zip(names, solution.x * s, strict=True)}
        return found, cost


def _profile(
    objective: _JointObjective,
    budget: _Budget,
    centre: Mapping[str, float],
    name: str,
    others: list[str],
    scales: Mapping[str, float],
    bounds: Mapping[str, Bounds],
    step: float,
    progress: Callable[[], None],
) -> tuple[ParameterProfile, bool]:
    origin = float(centre[name])
    progress()
    at_origin = budget.call(lambda: objective.minimise(centre, others, scales, bounds))
    if at_origin is None:
        return (
            ParameterProfile(
                name,
                (ProfilePoint(origin, None),),
                None,
                None,
                "solve_not_converged",
                "solve_not_converged",
                None,
                None,
            ),
            False,
        )
    origin_values, base = at_origin
    excess = max(0.0, objective.chi_square(centre) - base)
    points = [ProfilePoint(origin, 0.0)]
    lowest: tuple[float, dict[str, float]] | None = None
    ends: dict[float, ProfileEnd] = {}
    crossings: dict[float, float | None] = {}
    ended_early = False
    for sign in (-1.0, 1.0):
        edge = bounds[name].lower if sign < 0 else bounds[name].upper
        inside = (origin, 0.0)
        start = origin_values
        outside: tuple[float, float] | None = None
        end: ProfileEnd = "not_reached"
        steps = refinements = 0
        while True:
            if outside is None:
                if inside[0] == edge:
                    end = "bound"
                    break
                if steps == MAX_PROFILE_STEPS:
                    break
                value = (
                    min(origin + step * 2**steps, edge)
                    if sign > 0
                    else max(origin - step * 2**steps, edge)
                )
                steps += 1
            else:
                if outside[1] <= REFINE_ABOVE or refinements == MAX_REFINEMENTS:
                    end = "crossed"
                    break
                value = _crossing(inside, outside)
                refinements += 1
            if not budget.allows_another():
                end, ended_early = "budget", True
                break
            progress()
            solved = budget.call(
                functools.partial(objective.minimise, start | {name: value}, others, scales, bounds)
            )
            if solved is None:
                points.append(ProfilePoint(value, None))
                end = "solve_not_converged"
                break
            values, chi_square = solved
            delta = chi_square - base
            points.append(ProfilePoint(value, delta))
            if lowest is None or delta < lowest[0]:
                lowest = (delta, values)
            if delta >= PROFILE_THRESHOLD:
                outside = (value, delta)
            else:
                inside, start = (value, delta), values
        ends[sign] = end
        crossings[sign] = (
            _crossing(inside, outside) if end == "crossed" and outside is not None else None
        )
    points.sort(key=lambda p: p.value)
    deltas = [p.delta_chi_square for p in points if p.delta_chi_square is not None]
    return (
        ParameterProfile(
            name,
            tuple(points),
            crossings[-1.0],
            crossings[1.0],
            ends[-1.0],
            ends[1.0],
            float(min(deltas)),
            float(excess),
            lowest[1] if lowest is not None and lowest[0] < -PROFILE_THRESHOLD else None,
        ),
        ended_early,
    )


def _crossing(inside: tuple[float, float], outside: tuple[float, float]) -> float:
    """Where sqrt(delta chi^2) reaches sqrt(threshold), linearly between two profile points."""
    a, b = math.sqrt(max(inside[1], 0.0)), math.sqrt(outside[1])
    target = math.sqrt(PROFILE_THRESHOLD)
    if b <= a:
        return outside[0]
    fraction = min(max((target - a) / (b - a), 0.0), 1.0)
    return inside[0] + fraction * (outside[0] - inside[0])

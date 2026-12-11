"""One fit engine for every band model, `fit-engine-v1` (fit redesign, phase 1).

A model describes only its physics through a `FitProblem`: its free parameters and bounds, a
forward calculation that raises `OutsideDomain` where the model has no result, optional start
hints, and optional exact relabellings. The engine owns every fitting decision.

**Error model.** Each point gets an uncertainty σ. With a relative model,
σ² = (ε_q·ŷ)² + a_q² for quantity q, where ŷ is the model's value and a_q an absolute floor:
the largest of ε_q·f·max|y_q| (f = `RELATIVE_FLOOR_FRACTION`), `ABSOLUTE_FLOORS` (1 µV/K for S,
of the order of thermocouple offsets) and `FLOOR_FRACTIONS`·max|y_q| (2 % for R_H, of the order of
a Hall misalignment voltage). The floor keeps a value near zero, such as S or R_H at a sign change,
from weighing like a point with almost no error. σ is taken from the model rather than the data,
which would favour low measured values: the search runs with ŷ = y, and the best solution is then
reweighted once with σ from its own curves, every solution rescored and the best refined again.
The defaults ε are 5 % for S and ρ and 10 % for R_H: the ranges of round-robin measurements
(Naithani et al., Phys. Rev. Applied 24, 044085, 2025), not values from any sample here.
An absolute model takes σ_q as given. χ² is then Σ((model − data)/σ)², and χ²/dof near 1
means the residuals match the stated errors.

**Starts.** The researcher's start, then the model's hints, then `starts` Latin-hypercube points in
the solver's unit coordinates with a fixed, recorded seed. Every start is screened with one forward
calculation on a coarse subset of the points; starts where the model has no result are counted and
skipped, and the others are refined on that subset in order, the Latin-hypercube points by their
screened χ², with loose tolerances and at most `_COARSE_EVALUATIONS` evaluations: this pass only
ranks basins, so every start gets one within its share of the budget. Each distinct coarse
minimum is then evaluated once on every point, and the best few by that χ², one per basin (a
midpoint no higher than the higher end is one basin), are refined on every point.

**Solver and budget.** Each start is refined by bounded trust-region least squares on the whitened
residuals, in unit coordinates (logarithmic for a positive interval over more than a decade). One
time budget is shared by all starts. A refinement the budget interrupts returns the best point it
had reached. The fit's status is `budget_reached` only when the budget cut the best solution
itself; starts and refinements the budget did not reach are counted, never silently dropped, and
`budget_reached` on the outcome says that some were.

**Choosing the result.** The lowest χ² wins. Other distinct minima within
Δχ² = `ALTERNATIVE_DELTA_CHI2`·max(1, χ²/dof) are kept as alternatives. Each solution is first
mapped to the model's canonical labelling when that twin lies inside the bounds, so an exact twin is
one solution, not an alternative; a twin outside the bounds, or of a solution held by a bound, keeps
the original labels. A coarse minimum not refined is still a witness, `not_refined`, because
refining only lowers χ²: within the window it is an alternative.
Active bounds come from the solver's active set. A converged best solution's bound is limiting
(#325) when its descent direction points through that bound by more than the stationarity
tolerance, measured as in `verified_fit`, by one-sided differences on every point, and a step past
it would lower χ² by at least `BOUND_LIMITED_DELTA_CHI2` to first order.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import isfinite
from typing import Literal

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import qmc

from seeband_core.model_interface import Bounds, Quantity
from seeband_core.verified_fit import _STATIONARITY_TOL, _bound_binds, _projected_optimality

ENGINE = "fit-engine-v1"
DEFAULT_RELATIVE_ERRORS: Mapping[Quantity, float] = {
    "seebeck": 0.05,
    "resistivity": 0.05,
    "hall": 0.10,
}
# The relative error of a point is taken of at least this fraction of the quantity's largest |y|.
RELATIVE_FLOOR_FRACTION = 0.01
ABSOLUTE_FLOORS: Mapping[Quantity, float] = {"seebeck": 1e-6}
FLOOR_FRACTIONS: Mapping[Quantity, float] = {"hall": 0.02}
DEFAULT_BUDGET_S = 150.0
DEFAULT_STARTS = 8
DEFAULT_SEED = 1
ALTERNATIVE_DELTA_CHI2 = 4.0
# An iteration that does not lower its stage's best χ² is sent at most this often (about 20 a
# second, what a client's charts follow); one that does is always sent.
REPORT_INTERVAL_S = 0.05
BOUND_LIMITED_DELTA_CHI2 = 1.0
# The coarse pass uses this many points of each quantity (at least the free parameters + 2), takes
# at most this share of the budget, and hands this many distinct minima to the fine pass.
COARSE_POINTS = 8
COARSE_BUDGET_SHARE = 0.6
FINE_REFINEMENTS = 3
# Two solutions closer than this in every unit coordinate are one minimum.
_SAME_MINIMUM_UNIT = 1e-3
# A coordinate this close to 0 or 1 is at its bound, where the solver gives no active set.
_AT_BOUND_UNIT = 1e-6
_BOUND_STEP = 1e-7
# Solver evaluations of one refinement, besides the finite-difference Jacobian's.
_LOCAL_EVALUATIONS = 400
# The first pass only ranks basins for the second, which refines and certifies on every point.
_COARSE_EVALUATIONS = 40
_COARSE_TOLERANCE = 1e-6
# The refinement on every point stops at this relative change, unless the problem sets its own
# (`FitProblem.fine_tolerance`): a problem whose forward model is only accurate to some 1e-10
# stops above that rounding instead of chasing it.
_FINE_TOLERANCE = 1e-12
# A trial outside the domain gets a residual whose cost is this many times the start's at least.
_OUTSIDE_DOMAIN_COST_FACTOR = 100.0
_OUTSIDE_DOMAIN_FLOOR = 1e6
# Whitened residuals at or above this are treated as outside the domain (see `whitened_on`).
_RESIDUAL_LIMIT = 1e100

ErrorKind = Literal["relative", "absolute"]
SolutionStatus = Literal[
    "converged", "stalled", "iteration_limit", "budget_reached", "not_refined", "exact_twin"
]


class OutsideDomain(Exception):
    """The forward model has no result at these parameters."""


class _Deadline(Exception):
    pass


@dataclass(frozen=True)
class ErrorModel:
    """`values` holds ε_q (relative) or σ_q in the SI unit of q (absolute)."""

    kind: ErrorKind
    values: Mapping[Quantity, float]

    def sigma(
        self, quantity: Quantity, reference: np.ndarray, data: np.ndarray | None = None
    ) -> np.ndarray:
        """σ at each point for values `reference` (the model's, or the data's), with the floor
        from the measured `data` (the reference itself when not given)."""
        value = float(self.values[quantity])
        if self.kind == "absolute":
            return np.full(reference.shape, value)
        floor = self.floor(quantity, reference if data is None else data)
        return np.sqrt((value * reference) ** 2 + floor**2)

    def floor(self, quantity: Quantity, data: np.ndarray) -> float:
        """The absolute floor a_q of a relative model, in the SI unit of q; 0 for absolute."""
        if self.kind == "absolute":
            return 0.0
        scale = float(np.max(np.abs(data))) if np.size(data) else 0.0
        return max(
            float(self.values[quantity]) * RELATIVE_FLOOR_FRACTION * scale,
            ABSOLUTE_FLOORS.get(quantity, 0.0),
            FLOOR_FRACTIONS.get(quantity, 0.0) * scale,
        )


def error_model(
    quantities: Sequence[Quantity],
    relative: Mapping[Quantity, float] | None = None,
    absolute: Mapping[Quantity, float] | None = None,
) -> ErrorModel:
    """The request's error model: absolute when it gives absolute errors, else relative."""
    if relative and absolute:
        raise ValueError("Give relative or absolute errors, not both")
    given = absolute or relative or {}
    for quantity, value in given.items():
        if quantity not in quantities:
            raise ValueError(f"This mode does not fit {quantity}")
        if not (isfinite(value) and value > 0):
            raise ValueError(f"The error of {quantity} must be finite and positive")
    if absolute:
        missing = [q for q in quantities if q not in absolute]
        if missing:
            raise ValueError(f"Give an absolute error for {missing}")
        return ErrorModel("absolute", {q: float(absolute[q]) for q in quantities})
    return ErrorModel(
        "relative", {q: float({**DEFAULT_RELATIVE_ERRORS, **given}[q]) for q in quantities}
    )


@dataclass(frozen=True)
class FitProblem:
    """What a model gives the engine. `start` holds every parameter, free or not.

    `predict(values, subset)` returns each quantity at its own measured temperatures, only at the
    indices in `subset` where that is given, or raises `OutsideDomain`. `canonical(values)`
    returns the same parameters in the model's canonical labelling, or `values` unchanged where
    there is none.
    """

    free: tuple[str, ...]
    bounds: Mapping[str, Bounds]
    start: Mapping[str, float]
    data: Mapping[Quantity, np.ndarray]
    temperatures: Mapping[Quantity, np.ndarray]
    predict: Callable[
        [Mapping[str, float], Mapping[Quantity, np.ndarray] | None],
        Mapping[Quantity, np.ndarray],
    ]
    hints: tuple[Mapping[str, float], ...] = ()
    canonical: Callable[[Mapping[str, float]], Mapping[str, float]] | None = None
    # Interpolated data: the measured point count of a quantity, which it then counts as.
    measured: Mapping[Quantity, int] | None = None
    # The fine refinements' relative stop; the forward model must be accurate well below it.
    fine_tolerance: float = _FINE_TOLERANCE


@dataclass(frozen=True)
class Progress:
    """One iteration of the solver, of whichever start it refines (`_Reporter` says which are sent).

    `stage` is "quick" (the coarse pass, on a subset of each quantity's points), "all" (the fine
    refinements on every point) or "final" (the best refined again with σ from its own curves).
    χ² compares only within a stage: each has its own points or errors, and a start refined after a
    better one reports χ² above that one's. `iteration` counts every solver iteration of the fit, so
    it skips those that were not sent.
    """

    iteration: int
    stage: str
    start: str
    chi2: float
    values: Mapping[str, float]
    elapsed_s: float


ProgressCallback = Callable[[Progress], None]


class _Reporter:
    """Counts the solver's iterations and passes on each one that lowers its stage's best χ², and
    any other at most every `REPORT_INTERVAL_S`, so that a client sees every start move, the ones
    refined after a better start too, without being sent more than it can draw."""

    def __init__(self, callback: ProgressCallback | None, began: float) -> None:
        self.callback, self.began = callback, began
        self.iterations = 0
        self.best: dict[str, float] = {}
        self.sent_at = -np.inf

    def stepper(
        self, stage: str, start: str, full: Callable[[np.ndarray], dict[str, float]]
    ) -> Callable[[float, np.ndarray], None]:
        """What one refinement calls with each iteration's χ² and unit coordinates."""

        def step(chi2: float, x: np.ndarray) -> None:
            self.step(stage, start, chi2, x, full)

        return step

    def step(
        self,
        stage: str,
        start: str,
        chi2: float,
        x: np.ndarray,
        full: Callable[[np.ndarray], dict[str, float]],
    ) -> None:
        self.iterations += 1
        if self.callback is None or not np.isfinite(chi2):
            return
        now = time.monotonic()
        lowers = chi2 < self.best.get(stage, np.inf)
        if not lowers and now - self.sent_at < REPORT_INTERVAL_S:
            return
        if lowers:
            self.best[stage] = chi2
        self.sent_at = now
        try:
            self.callback(Progress(self.iterations, stage, start, chi2, full(x), now - self.began))
        except StopIteration as error:
            # The solver takes a StopIteration from its callback for a halt and carries on.
            raise RuntimeError("The progress callback raised StopIteration") from error


@dataclass(frozen=True)
class EngineOptions:
    error_model: ErrorModel
    budget_s: float = DEFAULT_BUDGET_S
    starts: int = DEFAULT_STARTS
    seed: int = DEFAULT_SEED


@dataclass(frozen=True)
class Solution:
    """One refined start. `chi2` is under the error model; `active` names the bounds holding it."""

    values: Mapping[str, float]
    chi2: float
    status: SolutionStatus
    stationarity: float | None
    active: tuple[str, ...]
    evaluations: int
    start: str
    relabelled: bool = False


@dataclass(frozen=True)
class StartCount:
    """Counts of starts: `requested` = `outside_domain` + `refined` + `not_reached`.

    `refined` counts starts refined in the first pass, `not_reached` the starts the budget left
    unrefined, and `refinements_not_reached` the fine refinements of first-pass minima it cut or
    left out. `refinements_outside_domain` counts first-pass minima where the model has no result on
    every point.
    """

    requested: int
    outside_domain: int
    refined: int
    not_reached: int
    refinements_not_reached: int = 0
    refinements_outside_domain: int = 0


@dataclass(frozen=True)
class EngineOutcome:
    """`budget_reached`: the budget cut some work, the best solution's own status says if it was
    cut. `bound_limited`: the limiting bounds of a converged best solution."""

    best: Solution | None
    alternatives: tuple[Solution, ...]
    solutions: tuple[Solution, ...]
    starts: StartCount
    budget_reached: bool
    elapsed_s: float
    points: int
    free: int
    sigma: Mapping[Quantity, np.ndarray] = field(default_factory=dict)
    bound_limited: tuple[str, ...] = ()
    point_weight: Mapping[Quantity, float] = field(default_factory=dict)

    @property
    def dof(self) -> int:
        return self.points - self.free


def log_scaled(bound: Bounds) -> bool:
    """Whether a parameter is searched in its logarithm: an interval of one sign over a decade.

    A negative interval, such as a p-type mass branch, is searched in log|v| as its positive
    mirror is, so that mirrored data get the same search.
    """
    lo, hi = bound.lower, bound.upper
    return (lo > 0 and hi / lo > 10) or (hi < 0 and lo / hi > 10)


def to_unit_coordinate(bound: Bounds, value: float, log: bool) -> float:
    """`value` on [0, 1] over `bound`, 0 at the lower bound, in log|v| where `log`."""
    lo, hi = bound.lower, bound.upper
    if not log:
        return float((value - lo) / (hi - lo))
    if lo > 0:
        return float((np.log(value) - np.log(lo)) / (np.log(hi) - np.log(lo)))
    return float((np.log(-lo) - np.log(-value)) / (np.log(-lo) - np.log(-hi)))


def from_unit_coordinate(bound: Bounds, unit: float, log: bool) -> float:
    """The inverse of `to_unit_coordinate`, kept inside `bound`."""
    lo, hi = bound.lower, bound.upper
    if not log:
        value = float(lo + unit * (hi - lo))
    elif lo > 0:
        value = float(np.exp(np.log(lo) + unit * (np.log(hi) - np.log(lo))))
    else:
        value = -float(np.exp(np.log(-lo) - unit * (np.log(-lo) - np.log(-hi))))
    return min(max(value, lo), hi)


class _Coordinates:
    """Each free parameter on [0, 1], in its logarithm for an interval of one sign over a decade."""

    def __init__(self, free: Sequence[str], bounds: Mapping[str, Bounds]) -> None:
        self.free, self.bounds = tuple(free), bounds
        self.log = {n: log_scaled(bounds[n]) for n in free}

    def to_unit(self, values: Mapping[str, float]) -> np.ndarray:
        out = [to_unit_coordinate(self.bounds[n], float(values[n]), self.log[n]) for n in self.free]
        unit: np.ndarray = np.clip(np.array(out, dtype=float), 0.0, 1.0)
        return unit

    def from_unit(self, x: np.ndarray) -> dict[str, float]:
        return {
            name: from_unit_coordinate(self.bounds[name], float(unit), self.log[name])
            for name, unit in zip(self.free, np.clip(x, 0.0, 1.0), strict=True)
        }

    def inside(self, values: Mapping[str, float]) -> bool:
        return all(
            self.bounds[n].lower <= float(values[n]) <= self.bounds[n].upper for n in self.free
        )


def run(
    problem: FitProblem, options: EngineOptions, progress: ProgressCallback | None = None
) -> EngineOutcome:
    """Fit `problem`. Never raises for the model's domain; an invalid problem raises ValueError.

    `progress` hears of each solver iteration that lowers its stage's best χ², and of the others at
    most every `REPORT_INTERVAL_S` (`Progress`); an exception it raises ends the fit and propagates.

    Two passes share the budget. The coarse pass screens and refines every start on a subset of
    each quantity's points, spread evenly over temperature; the fine pass refines the best
    `FINE_REFINEMENTS` distinct coarse minima on every point. Only fine solutions are results.
    """
    began = time.monotonic()
    reporter = _Reporter(progress, began)
    deadline = began + options.budget_s
    coarse_deadline = began + COARSE_BUDGET_SHARE * options.budget_s
    coordinates = _Coordinates(problem.free, problem.bounds)
    quantities = tuple(problem.data)
    sigma = {q: options.error_model.sigma(q, np.asarray(problem.data[q])) for q in quantities}
    counts = {
        q: min(len(problem.data[q]), int((problem.measured or {}).get(q, len(problem.data[q]))))
        for q in quantities
    }
    # A quantity of n interpolated points from m measured ones counts as m points: each residual
    # weighs m/n in χ², so neither χ²/dof nor the standard errors gain from interpolating.
    point_weight = {q: float(np.sqrt(counts[q] / len(problem.data[q]))) for q in quantities}
    points = sum(counts.values())
    every = {q: np.arange(len(problem.data[q])) for q in quantities}
    coarse = _coarse_subset(problem, len(problem.free))

    def whitened_on(
        subset: Mapping[Quantity, np.ndarray],
    ) -> Callable[[Mapping[str, float]], np.ndarray]:
        partial = subset is not every

        def whitened(values: Mapping[str, float]) -> np.ndarray:
            predicted = problem.predict(values, subset if partial else None)
            parts = []
            for q in quantities:
                index = subset[q]
                r = (
                    (np.asarray(predicted[q], dtype=float) - problem.data[q][index])
                    / sigma[q][index]
                    * point_weight[q]
                )
                # A residual near the float limit would overflow the finite-difference Jacobian
                # into inf, which the solver cannot take: there the model is outside its domain.
                if not (np.isfinite(r).all() and np.max(np.abs(r), initial=0.0) < _RESIDUAL_LIMIT):
                    raise OutsideDomain
                parts.append(r)
            return np.concatenate(parts)

        return whitened

    fine_whitened = whitened_on(every)
    coarse_whitened = whitened_on(coarse) if coarse is not None else fine_whitened

    def full(x: np.ndarray) -> dict[str, float]:
        return dict(problem.start) | coordinates.from_unit(x)

    # Starts, in order: the researcher's, the hints, then Latin-hypercube points by screened χ².
    named: list[tuple[str, np.ndarray]] = [("start", coordinates.to_unit(problem.start))]
    for i, hint in enumerate(problem.hints):
        named.append((f"hint[{i}]", coordinates.to_unit(dict(problem.start) | dict(hint))))
    sampled: list[tuple[str, np.ndarray]] = []
    if options.starts > 0 and problem.free:
        sampler = qmc.LatinHypercube(d=len(problem.free), seed=options.seed)
        sampled = [(f"lhs[{i}]", x) for i, x in enumerate(sampler.random(options.starts))]
    screened: list[tuple[str, np.ndarray, float]] = []
    outside = 0
    for label, x in named + sampled:
        try:
            r = coarse_whitened(full(x))
        except OutsideDomain:
            outside += 1
            continue
        screened.append((label, x, float(r @ r)))
    fixed = [s for s in screened if not s[0].startswith("lhs")]
    ranked = sorted((s for s in screened if s[0].startswith("lhs")), key=lambda s: s[2])
    queue = fixed + ranked

    budget_reached = False
    not_reached = 0
    cut_refinements = 0
    outside_fine = 0
    witnesses: list[Solution] = []
    if coarse is None:
        # Too few points to thin: every start is refined on every point.
        candidates = [(label, x0) for label, x0, _ in queue]
        refined = len(candidates)
    else:
        first_pass: list[Solution] = []
        for index, (label, x0, cost0) in enumerate(queue):
            if time.monotonic() >= coarse_deadline:
                not_reached = len(queue) - index
                break
            first_pass.append(
                _refine(
                    label,
                    x0,
                    cost0,
                    coarse_whitened,
                    full,
                    coordinates,
                    coarse_deadline,
                    screening=True,
                    on_step=reporter.stepper("quick", label, full),
                )
            )
        if any(s.status == "budget_reached" for s in first_pass):
            budget_reached = True
        first_pass = [_canonical(s, problem, coordinates, coarse_whitened) for s in first_pass]
        distinct = _distinct(sorted(first_pass, key=lambda s: s.chi2), coordinates)
        # Each distinct coarse minimum once on every point, so the fine slots go by full χ².
        on_all: list[Solution] = []
        for s in distinct:
            try:
                r = fine_whitened(s.values)
            except OutsideDomain:
                outside_fine += 1
                continue
            on_all.append(replace(s, chi2=float(r @ r)))
        on_all.sort(key=lambda s: s.chi2)
        chosen: list[Solution] = []
        for s in on_all:
            if len(chosen) == FINE_REFINEMENTS:
                # Refining only lowers χ², so an unrefined minimum is still a witness.
                witnesses.append(replace(s, status="not_refined"))
                continue
            if any(_same_basin(s, c, fine_whitened, coordinates) for c in chosen):
                # One basin needs one refinement, but a far point of a flat valley within Δχ² still
                # shows what the data leave open.
                witnesses.append(replace(s, status="not_refined"))
                continue
            chosen.append(s)
        candidates = [(s.start, coordinates.to_unit(s.values)) for s in chosen]
        refined = len(first_pass)
        if not_reached:
            budget_reached = True
    solutions: list[Solution] = []
    for index, (label, x0) in enumerate(candidates):
        if time.monotonic() >= deadline:
            budget_reached = True
            cut_refinements += len(candidates) - index
            break
        try:
            r0 = fine_whitened(full(x0))
        except OutsideDomain:
            outside_fine += 1
            continue
        solution = _refine(
            label,
            x0,
            float(r0 @ r0),
            fine_whitened,
            full,
            coordinates,
            deadline,
            tolerance=problem.fine_tolerance,
            on_step=reporter.stepper("all", label, full),
        )
        solutions.append(_canonical(solution, problem, coordinates, fine_whitened))
        if solution.status == "budget_reached":
            budget_reached = True
            cut_refinements += len(candidates) - index - 1
            break

    if not solutions and screened and budget_reached:
        # The budget ran out before any refinement ended: the best screened start, on every point,
        # is the best point reached.
        for label, x0, _ in sorted(screened, key=lambda item: item[2]):
            try:
                r0 = fine_whitened(full(x0))
            except OutsideDomain:
                continue
            screened_best = Solution(
                full(x0),
                float(r0 @ r0),
                "budget_reached",
                None,
                _near_bounds(x0, coordinates),
                0,
                label,
            )
            solutions.append(_canonical(screened_best, problem, coordinates, fine_whitened))
            budget_reached = True
            break
    if solutions and options.error_model.kind == "relative":
        solutions, witnesses, cut = _reweight(
            solutions,
            witnesses,
            problem,
            options.error_model,
            sigma,
            fine_whitened,
            full,
            coordinates,
            deadline,
            on_step=lambda label: reporter.stepper("final", label, full),
        )
        budget_reached = budget_reached or cut
    if coarse is None:
        # Without a first pass the fine refinements are the starts themselves.
        refined = len(candidates) - cut_refinements
        not_reached, cut_refinements = cut_refinements, 0
    distinct = _distinct(sorted(solutions, key=lambda s: s.chi2), coordinates)
    best = distinct[0] if distinct else None
    alternatives: tuple[Solution, ...] = ()
    if best is not None:
        dof = max(points - len(problem.free), 1)
        window = ALTERNATIVE_DELTA_CHI2 * max(1.0, best.chi2 / dof)
        alternatives = tuple(s for s in distinct[1:] if s.chi2 - best.chi2 <= window)
        alternatives += tuple(
            w
            for w in _distinct(sorted(witnesses, key=lambda s: s.chi2), coordinates)
            if w.chi2 - best.chi2 <= window
            and all(
                np.max(np.abs(coordinates.to_unit(w.values) - coordinates.to_unit(s.values)))
                >= _SAME_MINIMUM_UNIT
                for s in distinct
            )
        )
    bound_limited: tuple[str, ...] = ()
    if best is not None and best.status == "converged" and best.active:
        bound_limited = _bound_limited(best, fine_whitened, full, coordinates)
    return EngineOutcome(
        best=best,
        alternatives=alternatives,
        solutions=tuple(solutions),
        starts=StartCount(
            len(named) + len(sampled), outside, refined, not_reached, cut_refinements, outside_fine
        ),
        budget_reached=budget_reached,
        elapsed_s=time.monotonic() - began,
        points=points,
        free=len(problem.free),
        sigma=sigma,
        bound_limited=bound_limited,
        point_weight=point_weight,
    )


def _coarse_subset(problem: FitProblem, free: int) -> dict[Quantity, np.ndarray] | None:
    """Evenly spread points of each quantity, enough for the free parameters, or None."""
    subset: dict[Quantity, np.ndarray] = {}
    for q, y in problem.data.items():
        n = len(y)
        k = min(n, max(COARSE_POINTS, free + 2))
        order = np.argsort(problem.temperatures[q], kind="stable")
        subset[q] = np.sort(order[np.unique(np.round(np.linspace(0, n - 1, k)).astype(int))])
    if all(len(subset[q]) == len(problem.data[q]) for q in subset):
        return None
    return subset


def _refine(
    label: str,
    x0: np.ndarray,
    cost0: float,
    whitened: Callable[[Mapping[str, float]], np.ndarray],
    full: Callable[[np.ndarray], dict[str, float]],
    coordinates: _Coordinates,
    deadline: float,
    *,
    screening: bool = False,
    tolerance: float = _FINE_TOLERANCE,
    on_step: Callable[[float, np.ndarray], None] | None = None,
) -> Solution:
    size = None
    penalty = max(_OUTSIDE_DOMAIN_FLOOR, 0.0)
    best: list[tuple[float, np.ndarray]] = [(cost0, x0.copy())]
    evaluations = [0]

    def residual(x: np.ndarray) -> np.ndarray:
        if time.monotonic() >= deadline:
            raise _Deadline
        evaluations[0] += 1
        try:
            r = whitened(full(x))
        except OutsideDomain:
            assert size is not None
            return np.full(size, penalty)
        cost = float(r @ r)
        if cost < best[0][0]:
            best[0] = (cost, x.copy())
        return r

    first = whitened(full(x0))
    size = first.size
    penalty = max(
        _OUTSIDE_DOMAIN_FLOOR,
        float(np.sqrt(_OUTSIDE_DOMAIN_COST_FACTOR / size) * np.linalg.norm(first)),
    )
    try:
        result = least_squares(
            residual,
            x0,
            bounds=(0.0, 1.0),
            method="trf",
            x_scale=1.0,
            ftol=_COARSE_TOLERANCE if screening else tolerance,
            xtol=_COARSE_TOLERANCE if screening else tolerance,
            gtol=_COARSE_TOLERANCE if screening else tolerance,
            max_nfev=_COARSE_EVALUATIONS if screening else _LOCAL_EVALUATIONS,
            # The solver's cost is half the sum of squares, so χ² is twice it.
            callback=None
            if on_step is None
            else (
                lambda intermediate_result: on_step(
                    2.0 * float(intermediate_result.cost), intermediate_result.x
                )
            ),
        )
    except _Deadline:
        cost, x = best[0]
        return Solution(
            full(x),
            cost,
            "budget_reached",
            None,
            _near_bounds(x, coordinates),
            evaluations[0],
            label,
        )
    status: SolutionStatus = "converged" if result.status > 0 else "iteration_limit"
    zeros, ones = np.zeros_like(result.x), np.ones_like(result.x)
    stationarity = _projected_optimality(result.jac, result.fun, result.x, zeros, ones)
    if status == "converged" and not stationarity <= _STATIONARITY_TOL:
        status = "stalled"
    active = tuple(
        name
        for name, flag, x in zip(coordinates.free, result.active_mask, result.x, strict=True)
        if flag != 0 or x <= _AT_BOUND_UNIT or x >= 1.0 - _AT_BOUND_UNIT
    )
    return Solution(
        full(result.x),
        float(result.fun @ result.fun),
        status,
        stationarity,
        active,
        evaluations[0],
        label,
    )


def refine_held(
    free: Sequence[str],
    bounds: Mapping[str, Bounds],
    start: Mapping[str, float],
    whitened: Callable[[Mapping[str, float]], np.ndarray],
    deadline: float,
    tolerance: float = _FINE_TOLERANCE,
    label: str = "profile",
) -> Solution:
    """One fine refinement of `free` from `start`, every other parameter kept at its value there,
    such as a profile point with one parameter held (`engine_fit`). `whitened` gives the residuals
    divided by their errors and raises `OutsideDomain` where the model has no result, as the
    search's own; the start must be inside the domain. A deadline the refinement reaches returns
    the best point so far as `budget_reached`."""
    coordinates = _Coordinates(free, bounds)

    def full(x: np.ndarray) -> dict[str, float]:
        return dict(start) | coordinates.from_unit(x)

    x0 = coordinates.to_unit(start)
    first = whitened(full(x0))
    return _refine(
        label, x0, float(first @ first), whitened, full, coordinates, deadline, tolerance=tolerance
    )


def _bound_limited(
    solution: Solution,
    whitened: Callable[[Mapping[str, float]], np.ndarray],
    full: Callable[[np.ndarray], dict[str, float]],
    coordinates: _Coordinates,
) -> tuple[str, ...]:
    """The active bounds of `solution` that hold it away from a χ² lower by at least
    `BOUND_LIMITED_DELTA_CHI2` (#325).

    The Jacobian in unit coordinates is taken by one-sided differences into the box, which is the
    only side a coordinate at its bound has.
    """
    x = coordinates.to_unit(solution.values)
    try:
        r = whitened(full(x))
    except OutsideDomain:
        return ()
    columns = []
    for i in range(x.size):
        step = _BOUND_STEP if x[i] < 0.5 else -_BOUND_STEP
        trial = x.copy()
        trial[i] += step
        try:
            columns.append((whitened(full(trial)) - r) / step)
        except OutsideDomain:
            columns.append(np.zeros_like(r))
    jac = np.column_stack(columns)
    binds = _bound_binds(jac, r, x, np.zeros_like(x), np.ones_like(x))
    gradient = jac.T @ r
    norms = np.sum(jac**2, axis=0)
    # The χ² a step along this column alone would gain past the bound, to first order; freeing the
    # others too can only gain more.
    gain = np.divide(gradient**2, norms, out=np.zeros_like(gradient), where=norms > 0)
    return tuple(
        name
        for name, flag, g in zip(coordinates.free, binds, gain, strict=True)
        if flag and g >= BOUND_LIMITED_DELTA_CHI2 and name in solution.active
    )


def _near_bounds(x: np.ndarray, coordinates: _Coordinates) -> tuple[str, ...]:
    return tuple(
        name
        for name, u in zip(coordinates.free, x, strict=True)
        if u <= _AT_BOUND_UNIT or u >= 1.0 - _AT_BOUND_UNIT
    )


def _canonical(
    solution: Solution,
    problem: FitProblem,
    coordinates: _Coordinates,
    whitened: Callable[[Mapping[str, float]], np.ndarray],
) -> Solution:
    """The solution in the model's canonical labelling, if that is inside the bounds."""
    if problem.canonical is None or solution.active:
        # A bound on one labelling is a bound on a combination in another: the mapped point would
        # carry a status and stationarity it was never certified for.
        return solution
    mapped = dict(problem.canonical(solution.values))
    if mapped == dict(solution.values) or not coordinates.inside(mapped):
        return solution
    try:
        r = whitened(mapped)
    except OutsideDomain:
        return solution
    return Solution(
        mapped,
        float(r @ r),
        solution.status,
        solution.stationarity,
        _near_bounds(coordinates.to_unit(mapped), coordinates),
        solution.evaluations,
        solution.start,
        relabelled=True,
    )


def _reweight(
    solutions: list[Solution],
    witnesses: list[Solution],
    problem: FitProblem,
    model: ErrorModel,
    sigma: dict[Quantity, np.ndarray],
    whitened: Callable[[Mapping[str, float]], np.ndarray],
    full: Callable[[np.ndarray], dict[str, float]],
    coordinates: _Coordinates,
    deadline: float,
    on_step: Callable[[str], Callable[[float, np.ndarray], None]] | None = None,
) -> tuple[list[Solution], list[Solution], bool]:
    """σ from the best solution's curves, in place in `sigma`; every solution rescored with it, and
    the best refined again from where it was, while the budget lasts.

    Only the best is certified under the new σ. The others keep the status their refinement under
    the search's σ ended with; they serve as alternatives by their rescored χ². When the budget
    leaves no time to refine the best again, or cuts that refinement, the best is `budget_reached`
    and the third value is True.
    """
    lead = min(solutions, key=lambda s: s.chi2)
    try:
        predicted = problem.predict(lead.values, None)
    except OutsideDomain:
        return solutions, witnesses, False
    for q in sigma:
        sigma[q] = model.sigma(q, np.asarray(predicted[q], dtype=float), problem.data[q])

    def rescored(items: list[Solution]) -> list[Solution]:
        kept = []
        for s in items:
            try:
                r = whitened(s.values)
            except OutsideDomain:
                continue
            kept.append(replace(s, chi2=float(r @ r)))
        return kept

    solutions, witnesses = rescored(solutions), rescored(witnesses)
    if not solutions:
        return solutions, witnesses, False
    lead = min(solutions, key=lambda s: s.chi2)
    if lead.status == "budget_reached" or time.monotonic() >= deadline:
        # Not certified under the σ it is now scored with.
        cut = replace(lead, status="budget_reached", stationarity=None)
        return [cut if s is lead else s for s in solutions], witnesses, True
    again = _refine(
        lead.start,
        coordinates.to_unit(lead.values),
        lead.chi2,
        whitened,
        full,
        coordinates,
        deadline,
        tolerance=problem.fine_tolerance,
        on_step=None if on_step is None else on_step(lead.start),
    )
    again = replace(
        _canonical(again, problem, coordinates, whitened),
        evaluations=again.evaluations + lead.evaluations,
        relabelled=again.relabelled or lead.relabelled,
    )
    # Refining starts from the lead and keeps the best point, so it can come out higher only by
    # the forward model's rounding: re-evaluating the lead need not repeat its χ² to the bit (the
    # TPB fit model warm-starts μ(T) from its last solve). Allow the fine tolerance, relative, and
    # as much again absolute, so an exact fit (χ² near 0) is never stalled by that rounding; both
    # are far below a statistically meaningful Δχ².
    if again.chi2 <= lead.chi2 + problem.fine_tolerance * (1.0 + lead.chi2):
        solutions = [again if s is lead else s for s in solutions]
    else:
        # Only a guard: a higher refinement than that is not the lead's certificate.
        again = replace(lead, status="stalled", stationarity=None)
        solutions = [again if s is lead else s for s in solutions]
    return solutions, witnesses, again.status == "budget_reached"


def _same_basin(
    a: Solution,
    b: Solution,
    whitened: Callable[[Mapping[str, float]], np.ndarray],
    coordinates: _Coordinates,
) -> bool:
    """Whether the midpoint, in unit coordinates, is no higher than the higher end: one basin."""
    middle = (coordinates.to_unit(a.values) + coordinates.to_unit(b.values)) / 2
    try:
        r = whitened(dict(a.values) | coordinates.from_unit(middle))
    except OutsideDomain:
        return False
    return float(r @ r) <= max(a.chi2, b.chi2)


def _distinct(ordered: Sequence[Solution], coordinates: _Coordinates) -> list[Solution]:
    kept: list[Solution] = []
    units: list[np.ndarray] = []
    for solution in ordered:
        if not isfinite(solution.chi2):
            continue
        x = coordinates.to_unit(solution.values)
        if any(np.max(np.abs(x - u)) < _SAME_MINIMUM_UNIT for u in units):
            continue
        kept.append(solution)
        units.append(x)
    return kept


def runs_test(residuals: np.ndarray) -> tuple[int, float, float | None]:
    """Sign runs of residuals in temperature order: (runs, expected runs, z-score)."""
    signs = np.sign(residuals[residuals != 0])
    n = signs.size
    if n < 2:
        return int(n), float(n), None
    positive = int(np.sum(signs > 0))
    negative = n - positive
    runs = 1 + int(np.sum(signs[1:] != signs[:-1]))
    if positive == 0 or negative == 0:
        return runs, 1.0, None
    expected = 1 + 2 * positive * negative / n
    variance = (expected - 1) * (expected - 2) / (n - 1)
    z = (runs - expected) / np.sqrt(variance) if variance > 0 else None
    return runs, float(expected), None if z is None else float(z)


__all__ = [
    "from_unit_coordinate",
    "log_scaled",
    "to_unit_coordinate",
    "ALTERNATIVE_DELTA_CHI2",
    "BOUND_LIMITED_DELTA_CHI2",
    "DEFAULT_BUDGET_S",
    "DEFAULT_RELATIVE_ERRORS",
    "DEFAULT_SEED",
    "DEFAULT_STARTS",
    "ENGINE",
    "EngineOptions",
    "EngineOutcome",
    "ErrorModel",
    "FitProblem",
    "OutsideDomain",
    "ABSOLUTE_FLOORS",
    "FLOOR_FRACTIONS",
    "RELATIVE_FLOOR_FRACTION",
    "Solution",
    "StartCount",
    "error_model",
    "refine_held",
    "run",
    "runs_test",
]

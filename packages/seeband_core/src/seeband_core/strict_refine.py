"""Strict structure step of explicit DPB, offline prototype (design v3.2, owner 22.12.2026).

The band structure (band offset, mass ratio, filling, m1 and B) comes from S and R_H alone
(`structure_view.StructureView`); ρ then sets only the amplitude A, which leaves S and R_H
unchanged (R_H = Σ fᵢ²Rᵢ with fᵢ = σᵢ/Σσⱼ, so a factor common to every band cancels).

One objective throughout: Q = Σ((model − data)/σ)² over the measured S and R_H points, σ fixed
from the data by the documented error model. Starts are ranked, refined, compared and profiled
on this Q and no other, so a range is the set the window admits under the Q that defines it.

* Starts: the candidates given (a network's samples, the current values, simple physical ones)
  and the view's own values, each placed inside the bounds. Distinct starts (unit coordinates
  apart by more than `SAME_POINT_UNIT`, B included) are ranked by Q and the best `refine` of them
  refined locally (trust-region least squares in unit coordinates: linear for energies, log for
  m1, the mass ratio and B).
* At a fitted μ(300 K) a common mass scale leaves S unchanged and scales R_H as m1^(−3/2); m1 is
  then solved in closed form at each trial (variable projection), with its bound applied:
  t = m1^(−3/2) minimises |t·a − b|² with a = R_H(m1 = 1)/σ and b = R_H,data/σ, computed after
  scaling a, so that R_H values beyond the float range of their squares stay usable.
* The window: Δ = 4·max(1, Q_min/ν), ν = points − free coordinates (m1 counted where projected),
  the engine's heuristic, not a confidence level. ν ≤ 0 gives no window and no ranges.
* Branches: refined ends closer than `SAME_POINT_UNIT` are one. Branches within Δ are
  alternatives, the rest competitors; ρ never chooses between them.
* Ranges: for each free parameter, its profile Q_p(u) = min Q at p = u over every other free
  coordinate, walked outward from each branch within the window, the crossing of Q_min + Δ
  bisected. Several branches give several intervals, kept apart where they do not overlap. A
  profile point below Q_min restarts the search from it. A range is the set compatible with the
  heuristic window, not a confidence interval.
* Work is counted in model evaluations (`Budget`), so a repeated run does the same work; when it
  runs out the result says so instead of claiming a range or that no alternative exists.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import exp, inf, log
from time import perf_counter

import numpy as np
from scipy.optimize import least_squares

from seeband_core import math_module as mm
from seeband_core.engine_search import error_model
from seeband_core.explicit_transport import explicit_curves, fast_explicit_curves
from seeband_core.model_interface import Bounds, Measurement
from seeband_core.structure_view import LOG_PARAMETERS, Assumption, StructureView

WINDOW_FACTOR = 4.0
SAME_POINT_UNIT = 1e-3
# A profile or refit point lower than the best by more than this (relative, on 1 + Q) is a
# better minimum, not rounding.
IMPROVEMENT_TOLERANCE = 1e-7
_OUTSIDE_RESIDUAL = 1e6
_FIRST_STEP_UNIT = 0.01
_BISECTIONS = 7
_MAX_RESTARTS = 3
_PROFILE_EVALUATIONS = 150
_BOUND_STEPS = (1e-2, 1e-3, 1e-4)
_AT_BOUND_UNIT = 1e-6
_LOG_FLOAT_MAX = log(np.finfo(float).max)


class OutsideDomain(Exception):
    """The model has no S or R_H at these parameters."""


class BudgetSpent(Exception):
    pass


@dataclass
class Budget:
    """Model evaluations allowed, counted, so that repeated runs do the same work; `seconds` is
    only an emergency stop, and a run it stops says so (`stopped_by`)."""

    evaluations: int
    seconds: float | None = None
    used: int = 0
    stopped_by: str | None = None
    _started: float = field(default_factory=perf_counter, repr=False)

    def spend(self) -> None:
        if self.used >= self.evaluations:
            self.stopped_by = "evaluations"
            raise BudgetSpent
        if self.seconds is not None and perf_counter() - self._started > self.seconds:
            self.stopped_by = "time_limit"
            raise BudgetSpent
        self.used += 1


# --- a problem in unit coordinates -------------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    """Free coordinates in [0, 1] and whitened residuals at them."""

    names: tuple[str, ...]
    residual: Callable[[np.ndarray], np.ndarray]  # raises OutsideDomain
    size: int  # residual length


@dataclass(frozen=True)
class Solution:
    u: np.ndarray
    q: float
    status: str  # converged | iteration_limit | budget_reached | evaluated
    evaluations: int


def _q(problem: Problem, u: np.ndarray, budget: Budget) -> float:
    budget.spend()
    r = problem.residual(u)
    return float(r @ r)


def minimize(
    problem: Problem,
    u0: np.ndarray,
    budget: Budget,
    *,
    fixed: Mapping[int, float] | None = None,
    max_evaluations: int = 400,
) -> Solution:
    """Local least squares from `u0` with the coordinates in `fixed` held; raises OutsideDomain
    where `u0` itself has no result."""
    fixed = dict(fixed or {})
    u0 = np.clip(np.asarray(u0, dtype=float), 0.0, 1.0)
    for i, v in fixed.items():
        u0[i] = v
    free = [i for i in range(len(problem.names)) if i not in fixed]
    start_used = budget.used
    q0 = _q(problem, u0, budget)
    if not free:
        return Solution(u0, q0, "evaluated", budget.used - start_used)

    def full(z: np.ndarray) -> np.ndarray:
        u = u0.copy()
        u[free] = z
        return u

    best_u, best_q = u0, q0

    def fun(z: np.ndarray) -> np.ndarray:
        budget.spend()
        try:
            r = problem.residual(full(z))
        except OutsideDomain:
            return np.full(problem.size, _OUTSIDE_RESIDUAL)
        nonlocal best_u, best_q
        q = float(r @ r)
        if q < best_q:
            best_u, best_q = full(z), q
        return np.asarray(np.clip(r, -1e150, 1e150), dtype=float)

    status = "converged"
    try:
        res = least_squares(
            fun,
            u0[free],
            bounds=(0.0, 1.0),
            method="trf",
            diff_step=1e-7,
            xtol=1e-12,
            ftol=1e-12,
            gtol=1e-12,
            max_nfev=max_evaluations,
        )
        z = res.x
        if res.status == 0:
            status = "iteration_limit"
    except BudgetSpent:
        return Solution(best_u, best_q, "budget_reached", budget.used - start_used)
    u = full(z)
    try:
        q = _q(problem, u, budget)
    except (OutsideDomain, BudgetSpent):
        return Solution(best_u, best_q, "budget_reached", budget.used - start_used)
    if q > best_q:
        # The best probe, not the end, is kept; it gets no claim of convergence.
        return Solution(best_u, best_q, "best_probe", budget.used - start_used)
    return Solution(u, q, status, budget.used - start_used)


@dataclass(frozen=True)
class Interval:
    """A range of one coordinate compatible with the window, in unit coordinates."""

    lower: float
    upper: float
    open_lower: bool  # reaches the search bound inside the window
    open_upper: bool
    complete: bool  # both ends found (bisected or at the bound) within the budget


@dataclass(frozen=True)
class ProfileWalk:
    intervals: tuple[Interval, ...]
    improved: Solution | None


def _walk(
    problem: Problem,
    center: np.ndarray,
    index: int,
    q_min: float,
    delta: float,
    budget: Budget,
    direction: int,
) -> tuple[float, bool, bool, Solution | None]:
    """How far from `center` along `index` (sign `direction`) Q_p stays within q_min + delta:
    (edge, open, complete, improvement)."""
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    inside_u, inside_x = float(center[index]), center.copy()
    step = _FIRST_STEP_UNIT
    try:
        while True:
            target = min(1.0, max(0.0, inside_u + direction * step))
            if target == inside_u:
                return inside_u, True, True, None
            s = minimize(
                problem,
                inside_x,
                budget,
                fixed={index: target},
                max_evaluations=_PROFILE_EVALUATIONS,
            )
            if s.status == "budget_reached":
                return inside_u, False, False, None
            if s.q < q_min - tolerance:
                return inside_u, False, True, s
            if s.q > q_min + delta:
                return _bisect(problem, index, q_min, delta, budget, inside_u, inside_x, target)
            inside_u, inside_x = target, s.u
            if s.q - q_min < 0.25 * delta:
                step *= 2.0
    except (BudgetSpent, OutsideDomain):
        return inside_u, False, False, None


def _bisect(
    problem: Problem,
    index: int,
    q_min: float,
    delta: float,
    budget: Budget,
    lo_u: float,
    lo_x: np.ndarray,
    hi_u: float,
) -> tuple[float, bool, bool, Solution | None]:
    """The crossing of q_min + delta between `lo_u` (inside, reached at `lo_x`) and `hi_u`."""
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    for _ in range(_BISECTIONS):
        mid = 0.5 * (lo_u + hi_u)
        m = minimize(
            problem, lo_x, budget, fixed={index: mid}, max_evaluations=_PROFILE_EVALUATIONS
        )
        if m.status == "budget_reached":
            return lo_u, False, False, None
        if m.q < q_min - tolerance:
            return lo_u, False, True, m
        if m.q > q_min + delta:
            hi_u = mid
        else:
            lo_u, lo_x = mid, m.u
    return 0.5 * (lo_u + hi_u), False, True, None


def profile(
    problem: Problem,
    centers: Sequence[np.ndarray],
    index: int,
    q_min: float,
    delta: float,
    budget: Budget,
) -> ProfileWalk:
    """The intervals of coordinate `index` within the window, walked from each of `centers`."""
    found: list[Interval] = []
    for center in centers:
        lower, open_lo, done_lo, better = _walk(problem, center, index, q_min, delta, budget, -1)
        if better is not None:
            return ProfileWalk(tuple(found), better)
        upper, open_hi, done_hi, better = _walk(problem, center, index, q_min, delta, budget, 1)
        if better is not None:
            return ProfileWalk(tuple(found), better)
        found.append(Interval(lower, upper, open_lo, open_hi, done_lo and done_hi))
    return ProfileWalk(_merge(found), None)


def _merge(intervals: Sequence[Interval]) -> tuple[Interval, ...]:
    merged: list[Interval] = []
    for iv in sorted(intervals, key=lambda i: (i.lower, i.upper)):
        if merged and iv.lower <= merged[-1].upper:
            last = merged[-1]
            hi = iv if iv.upper > last.upper else last
            merged[-1] = Interval(
                last.lower,
                max(last.upper, iv.upper),
                last.open_lower,
                hi.open_upper,
                last.complete and iv.complete,
            )
        else:
            merged.append(iv)
    return tuple(merged)


def bound_check(
    problem: Problem, center: np.ndarray, q_min: float, index: int, budget: Budget
) -> str:
    """How Q_p rises from a coordinate on its bound into the box, on shrinking steps:
    `pushes_past_bound` (a steady positive slope: the data pull past the bound, locally),
    `one_sided_sensitivity` (Q rises, the slope fading to 0), `flat`, `improvement_found` or
    `unchecked`."""
    u = float(center[index])
    inward = 1.0 if u <= _AT_BOUND_UNIT else -1.0 if u >= 1.0 - _AT_BOUND_UNIT else 0.0
    if inward == 0.0:
        return "interior"
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    slopes = []
    try:
        for h in _BOUND_STEPS:
            s = minimize(problem, center, budget, fixed={index: u + inward * h})
            if s.status == "budget_reached":
                return "unchecked"
            if s.q < q_min - tolerance:
                return "improvement_found"
            slopes.append((s.q - q_min) / h)
    except (BudgetSpent, OutsideDomain):
        return "unchecked"
    if max(abs(x) for x in slopes) * _BOUND_STEPS[0] <= tolerance:
        return "flat"
    if min(slopes) > 0 and slopes[-1] >= 0.5 * slopes[0]:
        return "pushes_past_bound"
    if min(slopes) >= 0:
        return "one_sided_sensitivity"
    return "unchecked"


# --- explicit DPB structure -------------------------------------------------------------------


class _Coordinates:
    def __init__(self, view: StructureView, project: bool) -> None:
        self.view = view
        self.project = project
        self.names = tuple(n for n in view.free if not (n == "m1" and project))

    def _span(self, name: str) -> tuple[float, float]:
        b = self.view.bounds[name]
        if name in LOG_PARAMETERS:
            return log(b.lower), log(b.upper)
        return b.lower, b.upper

    def to_unit(self, values: Mapping[str, float]) -> tuple[np.ndarray, bool]:
        """The unit point of `values`, placed inside the bounds; whether placing moved it."""
        u = np.empty(len(self.names))
        moved = False
        for i, n in enumerate(self.names):
            lo, hi = self._span(n)
            v = float(values[n])
            x = log(v) if n in LOG_PARAMETERS and v > 0 else (lo if n in LOG_PARAMETERS else v)
            raw = (x - lo) / (hi - lo)
            u[i] = min(1.0, max(0.0, raw))
            moved |= abs(u[i] - raw) > 1e-12
        return u, moved

    def to_values(self, u: np.ndarray) -> dict[str, float]:
        out = dict(self.view.values)
        for i, n in enumerate(self.names):
            lo, hi = self._span(n)
            x = lo + float(u[i]) * (hi - lo)
            out[n] = exp(x) if n in LOG_PARAMETERS else x
        return out


_ERRORS = (
    mm.ChemicalPotentialError,
    mm.NoCarriersError,
    mm.NoFiniteChemicalPotentialError,
    ValueError,
    ArithmeticError,
)


def structure_curves(
    view: StructureView, values: Mapping[str, float], *, exact: bool = False
) -> tuple[np.ndarray, np.ndarray | None]:
    """S at the S temperatures and R_H at the R_H temperatures of `view`, from the bands' shares
    (`explicit_transport`, kind "seebeck_hall"): no amplitude, no σ, no ρ."""
    temps = [view.seebeck.temperature_k]
    if view.hall is not None:
        temps.append(view.hall.temperature_k)
    t = np.unique(np.concatenate(temps))
    parameters = {**values, "A": 1.0}
    try:
        if exact:
            curves = explicit_curves(
                view.settings,
                "dpb_s_rho_rh",
                parameters,
                t,
                view.scattering,
                view.n1,
                view.n2,
                kind="seebeck_hall",
            )
        else:
            curves, _ = fast_explicit_curves(
                view.settings,
                "dpb_s_rho_rh",
                parameters,
                t,
                view.scattering,
                view.n1,
                view.n2,
                kind="seebeck_hall",
            )
    except _ERRORS as error:
        raise OutsideDomain(str(error)) from error
    s = curves["seebeck_v_per_k"][np.searchsorted(t, view.seebeck.temperature_k)]
    if not np.isfinite(s).all():
        raise OutsideDomain("S is not finite")
    if view.hall is None:
        return s, None
    h = curves["hall_m3_per_c"][np.searchsorted(t, view.hall.temperature_k)]
    if not np.isfinite(h).all():
        raise OutsideDomain("R_H is not finite")
    return s, h


def project_m1(
    hall_at_unit_mass: np.ndarray, data: np.ndarray, sigma: np.ndarray, bounds: Bounds
) -> tuple[float, np.ndarray, float]:
    """(m1, â, c) minimising |m1^(−3/2)·a − b|² within `bounds`, a = R_H(m1 = 1)/σ, b = data/σ;
    â = a/max|a| and c = m1^(−3/2)·max|a|, so the model is c·â. R_H is normalised before the
    division by σ and the scale kept as a logarithm, so values whose squares (or ratios to σ)
    leave the float range still give a usable projection. Without sensitivity (a = 0) the
    projection is undefined: OutsideDomain."""
    h = np.asarray(hall_at_unit_mass, dtype=float)
    peak = float(np.max(np.abs(h))) if h.size else 0.0
    if not np.isfinite(peak):
        raise OutsideDomain("R_H at unit mass is not finite")
    if peak == 0.0:
        raise OutsideDomain("R_H does not depend on m1 here")
    a = (h / peak) / sigma
    s = float(np.max(np.abs(a)))
    an = a / s
    b = np.asarray(data, dtype=float) / sigma
    log_scale = log(peak) + log(s)
    t_scaled = float(an @ b) / float(an @ an)  # = t·max|a|
    log_t_lo = -1.5 * log(bounds.upper)
    log_t_hi = -1.5 * log(bounds.lower)
    log_t = log_t_lo if t_scaled <= 0 else min(log_t_hi, max(log_t_lo, log(t_scaled) - log_scale))
    # At a clipped m1 the model itself can leave the float range: an infinite residual, which
    # ranks the point last, rather than an error.
    log_c = log_t + log_scale
    m1 = (
        bounds.upper
        if log_t == log_t_lo
        else bounds.lower
        if log_t == log_t_hi
        else exp(-log_t / 1.5)
    )
    return m1, an, exp(log_c) if log_c < _LOG_FLOAT_MAX else inf


def _problem(view: StructureView, coords: _Coordinates) -> Problem:
    def residual(u: np.ndarray) -> np.ndarray:
        return _residuals(view, coords.to_values(u), project=coords.project)[0]

    return Problem(coords.names, residual, view.points)


def _residuals(
    view: StructureView, values: Mapping[str, float], *, project: bool, exact: bool = False
) -> tuple[np.ndarray, dict[str, float]]:
    values = dict(values)
    if project:
        assert view.hall is not None
        s, h = structure_curves(view, {**values, "m1": 1.0}, exact=exact)
        assert h is not None
        sigma = view.hall.sigma
        m1, shape, scale = project_m1(h, view.hall.values, sigma, view.bounds["m1"])
        r_hall = shape * scale - view.hall.values / sigma
        values["m1"] = m1
    else:
        s, h = structure_curves(view, values, exact=exact)
        r_hall = (
            np.empty(0)
            if view.hall is None or h is None
            else (h - view.hall.values) / view.hall.sigma
        )
    r_s = (s - view.seebeck.values) / view.seebeck.sigma
    return np.concatenate([r_s, r_hall]), values


# --- the step ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attempt:
    source: str
    start_q: float | None  # None: no result at the start
    placed: bool  # the start was moved inside the bounds
    duplicate_of: int | None
    refined: bool
    end_q: float | None = None
    status: str | None = None
    evaluations: int = 0
    seconds: float = 0.0
    branch: int | None = None


@dataclass(frozen=True)
class Branch:
    values: Mapping[str, float]
    q: float
    role: str  # best | alternative | competitor
    sources: tuple[int, ...]
    status: str


@dataclass(frozen=True)
class Range:
    """A parameter's range compatible with the window, in its own unit, by interval."""

    intervals: tuple[tuple[float, float, bool, bool], ...]  # lower, upper, open_lower, open_upper
    complete: bool


@dataclass(frozen=True)
class RhoStep:
    status: str  # fitted | evaluated | failed | not_measured
    amplitude: float | None = None
    chi2: float | None = None
    points: int = 0
    reason: str | None = None


@dataclass(frozen=True)
class StrictResult:
    route: str
    view_fingerprint: str
    values: Mapping[str, float]
    q: float
    points: int
    free: tuple[str, ...]
    nu: int
    delta: float | None
    statuses: Mapping[str, str]
    ranges: Mapping[str, Range]
    bounds_checks: Mapping[str, str]
    branches: tuple[Branch, ...]
    attempts: tuple[Attempt, ...]
    assumptions: tuple[Assumption, ...]
    complete: bool
    evaluations: int
    restarts: int
    notes: tuple[str, ...] = field(default=())
    stopped_by: str | None = None


@dataclass(frozen=True)
class Candidate:
    """A start: its label, values, and whether ρ took part in making it (Smart start, an earlier
    fit with ρ, the current values after such a fit). The strict path leaves those out."""

    label: str
    values: Mapping[str, float]
    uses_rho: bool = False


@dataclass
class _Search:
    view: StructureView
    coords: "_Coordinates"
    problem: Problem
    budget: Budget
    attempts: list[Attempt] = field(default_factory=list)
    ends: list[tuple[int, Solution]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    complete: bool = True


@dataclass(frozen=True)
class _Assessment:
    branches: list["_End"]
    q_min: float
    delta: float | None
    ranges: dict[str, Range]
    checks: dict[str, str]


def refine_structure(
    view: StructureView,
    candidates: Sequence[Candidate] = (),
    *,
    start_uses_rho: bool = False,
    from_current: bool = False,
    refine: int = 3,
    evaluations: int = 60_000,
    seconds: float | None = None,
    refine_evaluations: int = 400,
    profiles: bool = True,
) -> StrictResult:
    """The structure step from the view's own values (the start) and `candidates`; every
    structural value a candidate lacks is the view's. See the module docstring.

    The strict path (default) leaves out every start that ρ took part in, so that ρ cannot reach
    the structure through a start. `from_current` is the separate Refine from the user's current
    values: such starts are used, and the result says so (route "from_current")."""
    coords = _Coordinates(view, view.projects_m1)
    search = _Search(view, coords, _problem(view, coords), Budget(evaluations, seconds))
    starts = [Candidate("start", view.values, start_uses_rho), *candidates]
    pool = _screen(search, starts, from_current)
    _refine_pool(search, pool[:refine], refine_evaluations)
    nu = view.points - len(view.free)
    restarts = 0
    while True:
        assessment, improved = _assess(search, nu, profiles)
        if improved is None or restarts >= _MAX_RESTARTS:
            break
        restarts += 1
        search.notes.append("a profile found a lower Q; the search restarted from it")
        search.ends.append((-1, minimize(search.problem, improved.u, search.budget)))
    if assessment.delta is None:
        search.notes.append("no window: fewer points than free parameters")
    if search.budget.stopped_by is not None:
        search.complete = False
    return replace(
        _result(search, assessment, nu, restarts),
        route="from_current" if from_current else "strict",
        stopped_by=search.budget.stopped_by,
    )


def _screen(
    search: _Search, starts: Sequence[Candidate], from_current: bool
) -> list[tuple[int, float, np.ndarray]]:
    """Each start placed in the bounds, a repeat marked as such, the rest scored, by Q."""
    names = search.coords.names
    pool: list[tuple[int, float, np.ndarray]] = []
    for start in starts:
        label, cand = start.label, start.values
        if start.uses_rho and not from_current:
            search.attempts.append(Attempt(label, None, False, None, False, status="uses_rho"))
            continue
        values = {**search.view.values, **{k: v for k, v in cand.items() if k in names}}
        u, placed = search.coords.to_unit(values)
        dup = next((j for j, _, w in pool if _same(w, u)), None)
        q0: float | None = None
        if dup is None:
            try:
                q0 = _q(search.problem, u, search.budget)
            except OutsideDomain:
                q0 = None
            except BudgetSpent:
                search.complete = False
                break
        search.attempts.append(Attempt(label, q0, placed, dup, False))
        if dup is None and q0 is not None:
            pool.append((len(search.attempts) - 1, q0, u))
    if not pool:
        raise OutsideDomain("No usable start: none has S and R_H, or every one used ρ")
    return sorted(pool, key=lambda item: (item[1], item[0]))


def _refine_pool(
    search: _Search, pool: Sequence[tuple[int, float, np.ndarray]], max_evaluations: int
) -> None:
    for idx, _, u in pool:
        began = perf_counter()
        sol = minimize(search.problem, u, search.budget, max_evaluations=max_evaluations)
        search.attempts[idx] = replace(
            search.attempts[idx],
            refined=True,
            end_q=sol.q,
            status=sol.status,
            evaluations=sol.evaluations,
            seconds=perf_counter() - began,
        )
        search.ends.append((idx, sol))
        if sol.status == "budget_reached":
            search.complete = False
            return


def _assess(search: _Search, nu: int, profiles: bool) -> tuple[_Assessment, Solution | None]:
    """The window and, within it, every free parameter's profile and bound check; or a lower Q
    found on the way."""
    branches = _branches(search.ends)
    q_min = branches[0].q
    delta = WINDOW_FACTOR * max(1.0, q_min / nu) if nu > 0 else None
    assessment = _Assessment(branches, q_min, delta, {}, {})
    if delta is None or not profiles or not search.complete:
        return assessment, None
    centers = [b.u for b in branches if b.q <= q_min + delta]
    best_u = branches[0].u
    for i, name in enumerate(search.coords.names):
        walk = profile(search.problem, centers, i, q_min, delta, search.budget)
        if walk.improved is not None:
            return assessment, walk.improved
        assessment.ranges[name] = _natural_range(search.coords, name, walk.intervals)
        check = bound_check(search.problem, best_u, q_min, i, search.budget)
        if check == "improvement_found":
            return assessment, minimize(search.problem, best_u, search.budget)
        assessment.checks[name] = check
    if not search.coords.project:
        return assessment, None
    return assessment, _profile_projected_m1(
        search.view,
        search.coords,
        centers,
        best_u,
        q_min,
        delta,
        search.budget,
        assessment.ranges,
        assessment.checks,
    )


def _result(search: _Search, assessment: _Assessment, nu: int, restarts: int) -> StrictResult:
    view, coords, delta = search.view, search.coords, assessment.delta
    branch_list: list[Branch] = []
    for k, end in enumerate(assessment.branches):
        _, values = _residuals(view, coords.to_values(end.u), project=coords.project)
        if k == 0:
            role = "best"
        elif delta is not None and end.q <= assessment.q_min + delta:
            role = "alternative"
        else:
            role = "competitor"
        branch_list.append(Branch(values, end.q, role, tuple(end.sources), end.status))
        for idx in end.sources:
            if idx >= 0:
                search.attempts[idx] = replace(search.attempts[idx], branch=k)
    statuses = _statuses(view, assessment, branch_list, search.complete)
    _, exact_values = _residuals(view, branch_list[0].values, project=coords.project, exact=True)
    r_exact, _ = _residuals(view, exact_values, project=False, exact=True)
    return StrictResult(
        route="strict",
        view_fingerprint=view.fingerprint(),
        values=exact_values,
        q=float(r_exact @ r_exact),
        points=view.points,
        free=view.free,
        nu=nu,
        delta=delta,
        statuses=statuses,
        ranges=assessment.ranges,
        bounds_checks=assessment.checks,
        branches=tuple(branch_list),
        attempts=tuple(search.attempts),
        assumptions=view.assumptions,
        complete=search.complete,
        evaluations=search.budget.used,
        restarts=restarts,
        notes=tuple(search.notes),
    )


def _profile_projected_m1(
    view: StructureView,
    coords: _Coordinates,
    centers: Sequence[np.ndarray],
    best_u: np.ndarray,
    q_min: float,
    delta: float,
    budget: Budget,
    ranges: dict[str, Range],
    checks: dict[str, str],
) -> Solution | None:
    """m1's profile where it is projected: on the same Q with m1 a coordinate (its projection
    is the exact minimum over m1, so both Q agree at every point). A lower Q found here is
    returned in the projected coordinates."""
    full = _Coordinates(view, False)
    problem = _problem(view, full)
    index = full.names.index("m1")

    def lift(u: np.ndarray) -> np.ndarray:
        return full.to_unit(_residuals(view, coords.to_values(u), project=True)[1])[0]

    walk = profile(problem, [lift(u) for u in centers], index, q_min, delta, budget)
    better = walk.improved
    if better is None:
        ranges["m1"] = _natural_range(full, "m1", walk.intervals)
        check = bound_check(problem, lift(best_u), q_min, index, budget)
        if check != "improvement_found":
            checks["m1"] = check
            return None
        better = minimize(problem, lift(best_u), budget)
    u, _ = coords.to_unit(full.to_values(better.u))
    return Solution(u, better.q, better.status, better.evaluations)


@dataclass
class _End:
    u: np.ndarray
    q: float
    sources: list[int]
    status: str


def _same(u: np.ndarray, w: np.ndarray) -> bool:
    return float(np.max(np.abs(u - w), initial=0.0)) < SAME_POINT_UNIT


def _branches(ends: Sequence[tuple[int, Solution]]) -> list[_End]:
    """Refined ends merged where they are the same point, best Q first (ties by first source)."""
    out: list[_End] = []
    for idx, sol in ends:
        same = next((b for b in out if _same(b.u, sol.u)), None)
        if same is None:
            out.append(_End(sol.u, sol.q, [idx], sol.status))
        else:
            same.sources.append(idx)
            if sol.q < same.q:
                same.u, same.q, same.status = sol.u, sol.q, sol.status
    return sorted(out, key=lambda b: (b.q, b.sources[0]))


def _natural_range(coords: _Coordinates, name: str, intervals: Sequence[Interval]) -> Range:
    i = coords.names.index(name)
    out = []
    for iv in intervals:
        lo = coords.to_values(_unit_at(coords, i, iv.lower))[name]
        hi = coords.to_values(_unit_at(coords, i, iv.upper))[name]
        out.append((lo, hi, iv.open_lower, iv.open_upper))
    return Range(tuple(out), all(iv.complete for iv in intervals) and bool(intervals))


def _unit_at(coords: _Coordinates, i: int, x: float) -> np.ndarray:
    u = np.zeros(len(coords.names))
    u[i] = x
    return u


def _statuses(
    view: StructureView,
    assessment: _Assessment,
    branches: Sequence[Branch],
    complete: bool,
) -> dict[str, str]:
    """Per structural parameter: held, not_assessed (no window or no profile), incomplete,
    open (the window reaches a search bound), split (disjoint intervals, or one that leaves out a
    branch within the window), or bounded (one closed interval holding every such branch)."""
    out: dict[str, str] = {}
    held = {a.name for a in view.assumptions}
    in_window = [b for b in branches if b.role in ("best", "alternative")]
    for name in view.values:
        if name in held or name not in view.free:
            out[name] = "held"
        elif name not in assessment.ranges:
            out[name] = "not_assessed" if complete else "incomplete"
        else:
            out[name] = _range_status(assessment.ranges[name], [b.values[name] for b in in_window])
    return out


def _range_status(r: Range, in_window: Sequence[float]) -> str:
    if not r.complete:
        return "incomplete"
    if any(iv[2] or iv[3] for iv in r.intervals):
        return "open"
    lower, upper = r.intervals[0][:2]
    if len(r.intervals) == 1 and all(lower <= v <= upper for v in in_window):
        return "bounded"
    return "split"


# --- ρ: only the amplitude ---------------------------------------------------------------------


def fit_amplitude(
    view: StructureView,
    structure: Mapping[str, float],
    resistivity: Measurement | None,
    *,
    bounds: Bounds,
    held: float | None = None,
    relative_error: float | None = None,
) -> RhoStep:
    """A from ρ with the structure frozen: ρ = h/A with h = ρ(A = 1), so x = 1/A minimises
    Σ((x·h − ρ)/σ)² at x = Σ(h/σ)(ρ/σ)/Σ(h/σ)², placed within the bounds. σ is fixed from the
    measured ρ. A held is only evaluated. S and R_H do not change; a failure here leaves the
    structure as it is."""
    if resistivity is None:
        return RhoStep("not_measured")
    t = np.asarray(resistivity.temperature_k, dtype=float)
    y = np.asarray(resistivity.values, dtype=float)
    keep = np.isfinite(t) & np.isfinite(y) & (t > 0)
    t, y = t[keep], y[keep]
    if y.size == 0:
        return RhoStep("not_measured")
    errors = error_model(
        ["resistivity"], {"resistivity": relative_error} if relative_error else None
    )
    sigma = errors.sigma("resistivity", y, y)
    try:
        curves = explicit_curves(
            view.settings,
            "dpb_s_rho",
            {**structure, "A": 1.0},
            t,
            view.scattering,
            view.n1,
            view.n2,
            kind="measured",
        )
    except _ERRORS as error:
        return RhoStep("failed", reason=str(error), points=int(y.size))
    h = np.asarray(curves["resistivity_ohm_m"], dtype=float)
    a, b = h / sigma, y / sigma
    if held is not None:
        r = a / held - b
        return RhoStep("evaluated", held, float(r @ r), int(y.size))
    s = float(np.max(np.abs(a)))
    if not (np.isfinite(s) and s > 0):
        return RhoStep("failed", reason="ρ at A = 1 is not usable", points=int(y.size))
    an = a / s
    x_scaled = float(an @ b) / float(an @ an)
    x_lo, x_hi = 1.0 / bounds.upper, 1.0 / bounds.lower
    x = min(x_hi, max(x_lo, x_scaled / s)) if x_scaled > 0 else x_lo
    r = an * (x * s) - b
    return RhoStep("fitted", 1.0 / x, float(r @ r), int(y.size))


def amplitudes_by_branch(
    view: StructureView,
    result: StrictResult,
    resistivity: Measurement | None,
    *,
    bounds: Bounds,
    held: float | None = None,
    relative_error: float | None = None,
) -> tuple[RhoStep, ...]:
    """A and χ²(ρ) for each branch with its structure frozen, for information: ρ never reorders
    the branches."""
    return tuple(
        fit_amplitude(
            view,
            branch.values,
            resistivity,
            bounds=bounds,
            held=held,
            relative_error=relative_error,
        )
        for branch in result.branches
    )


# --- sensitivity to what the structure is conditional on --------------------------------------


@dataclass(frozen=True)
class Variant:
    """The same request under one changed assumption: a held value (B without R_H, later α) or
    the measured S shifted or scaled. Each is refit on its own; none widens a range."""

    label: str
    view: StructureView
    assumption: str  # what was changed
    value: float


@dataclass(frozen=True)
class SensitivityRow:
    label: str
    assumption: str
    value: float
    values: Mapping[str, float] | None
    q: float | None
    complete: bool
    reason: str | None = None


def b_variants(
    view: StructureView, b_bounds: Bounds, factors: Sequence[float] = (0.5, 2.0)
) -> list[Variant]:
    """B₀·factor for a B the structure holds (no usable R_H, or held by the user), placed within
    `b_bounds`; a value equal to B₀ after placing is left out."""
    if "B" in view.free:
        return []
    b0 = view.values["B"]
    out = []
    for factor in factors:
        b = min(b_bounds.upper, max(b_bounds.lower, b0 * factor))
        if b == b0:
            continue
        out.append(Variant(f"B = {b:g}", _with_held(view, "B", b), "B", b))
    return out


def s_variants(
    view: StructureView, scale: float = 0.03, shift_v_per_k: float = 2e-6
) -> list[Variant]:
    """S scaled by 1 ± `scale` and shifted by ± `shift_v_per_k`, its σ unchanged: errors common
    to the whole curve, which Q's independent point errors do not hold. The default shift is a
    placeholder until it is calibrated."""
    s = view.seebeck
    rows = [
        ("S × (1 + scale)", "seebeck_scale", 1.0 + scale, s.values * (1.0 + scale)),
        ("S × (1 − scale)", "seebeck_scale", 1.0 - scale, s.values * (1.0 - scale)),
        ("S + shift", "seebeck_shift_v_per_k", shift_v_per_k, s.values + shift_v_per_k),
        ("S − shift", "seebeck_shift_v_per_k", -shift_v_per_k, s.values - shift_v_per_k),
    ]
    return [
        Variant(label, replace(view, seebeck=replace(s, values=values)), name, value)
        for label, name, value, values in rows
    ]


def sensitivity(
    variants: Sequence[Variant],
    candidates_for: Callable[[StructureView], Sequence[Candidate]] | None = None,
    *,
    evaluations: int = 20_000,
    seconds: float | None = None,
) -> tuple[SensitivityRow, ...]:
    """Each variant refit from its own starts (`candidates_for`, so that a network sees the
    changed condition) without profiles: how far the best structure moves."""
    rows = []
    for variant in variants:
        cands = list(candidates_for(variant.view)) if candidates_for else []
        try:
            r = refine_structure(
                variant.view, cands, profiles=False, evaluations=evaluations, seconds=seconds
            )
        except OutsideDomain as error:
            rows.append(
                SensitivityRow(
                    variant.label, variant.assumption, variant.value, None, None, False, str(error)
                )
            )
            continue
        rows.append(
            SensitivityRow(
                variant.label, variant.assumption, variant.value, r.values, r.q, r.complete
            )
        )
    return tuple(rows)


def _with_held(view: StructureView, name: str, value: float) -> StructureView:
    values = {**view.values, name: value}
    assumptions = tuple(
        replace(a, value=value, reason=f"{a.reason}; sensitivity variant") if a.name == name else a
        for a in view.assumptions
    )
    return replace(view, values=values, assumptions=assumptions)

"""Strict structure step of explicit DPB (acPh, no grain boundaries), offline.

The band structure (band offset, mass ratio, filling, m1 and B) comes from S and R_H alone
(`structure_view.StructureView`); ρ then sets only the amplitude A, which leaves S and R_H
unchanged (R_H = Σ fᵢ²Rᵢ with fᵢ = σᵢ/Σσⱼ, so a factor common to every band cancels).

One objective throughout: Q = Σ((model − data)/σ)² over the measured S and R_H points, σ fixed
from the data by the documented error model. Starts are ranked, refined, compared and profiled
on this Q and no other, so a range is the set the window admits under the Q that defines it.

* Starts: the view's own values and the candidates given (a network's samples, simple physical
  ones; with B free, B at its bounds and their geometric centre), each placed inside the bounds
  and scored. Sorted by Q, a start within `SAME_ENERGY_K` and `SAME_LOG` of a better one in every
  coordinate, B included, is its repeat. The best `SearchSettings.refine` distinct starts are
  refined locally (trust-region least squares in unit coordinates: linear for energies, log for
  m1, the mass ratio and B). Starts that ρ took part in are left out of the strict path.
* At a fitted μ(300 K) a common mass scale leaves S unchanged and scales R_H as m1^(−3/2); m1 is
  then solved in closed form at each trial (variable projection), with its bound applied:
  t = m1^(−3/2) minimises |t·a − b|² with a = R_H(m1 = 1)/σ and b = R_H,data/σ, computed after
  scaling a, so that R_H values beyond the float range of their squares stay usable.
* The window: Δ = 4·max(1, Q_min/ν), ν = points − free coordinates (m1 counted where projected),
  the engine's heuristic, not a confidence level. ν ≤ 0 gives no window and no ranges.
* Branches: refined ends within the same tolerances are one. Branches within Δ are
  alternatives, the rest competitors; ρ never chooses between them.
* Ranges: for each free parameter, its profile Q_p(u) = min Q at p = u over every other free
  coordinate, walked outward from every branch within the window, the crossing of Q_min + Δ
  bisected to a share of Δ; from a competitor the profile only seeks a lower Q or a way into
  the window. Several branches give several intervals, kept apart where they do not overlap. A
  profile point below Q_min restarts the search from it. A range is the set compatible with the
  heuristic window, not a confidence interval.
* Work is counted in model evaluations (`Budget`), so a repeated run does the same work; a time
  limit is only an emergency stop. When either stops the step, the result says so instead of
  claiming a range or that no alternative exists.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import exp, inf, isfinite, log
from time import perf_counter

import numpy as np
from scipy.optimize import least_squares

from seeband_core import math_module as mm
from seeband_core.engine_search import error_model
from seeband_core.explicit_transport import explicit_curves, fast_explicit_curves
from seeband_core.model_interface import Bounds, Measurement
from seeband_core.structure_view import LOG_PARAMETERS, Assumption, StructureView

WINDOW_FACTOR = 4.0
# Two points are the same where every coordinate is within these, in physical units: energies
# (K = energy / k_B; 11.6 K ≈ 1 meV) and relative change of positive magnitudes. Prototype
# values, to be set on the pilot before the K/M confirmation.
SAME_ENERGY_K = 11.6
SAME_LOG = 0.01
# A profile or refit point lower than the best by more than this (relative, on 1 + Q) is a
# better minimum, not rounding.
IMPROVEMENT_TOLERANCE = 1e-7
_FIRST_STEP_UNIT = 0.01
_MAX_BISECTIONS = 40
# A profile edge is found when the bracket's Q is within this share of Δ of the window's edge,
# or the bracket narrower than `_EDGE_UNIT`.
_EDGE_Q_SHARE = 0.05
_EDGE_UNIT = 1e-7
_MAX_STEP_UNIT = 0.05
_MAX_RESTARTS = 3
_CONVERGED_SPREAD = 1e-4
_PROFILE_EVALUATIONS = 800
# A profile point needs Q_p to a small share of Δ (≥ 4), not to rounding.
_PROFILE_TOLERANCE = 1e-6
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
    _started: float = field(default_factory=lambda: perf_counter(), repr=False)

    def spend(self) -> None:
        if self.used >= self.evaluations:
            self.stopped_by = "evaluations"
            raise BudgetSpent
        if self.seconds is not None and perf_counter() - self._started > self.seconds:
            self.stopped_by = "time_limit"
            raise BudgetSpent
        self.used += 1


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


def _start_point(
    u0: np.ndarray, fixed: Mapping[int, float], size: int
) -> tuple[np.ndarray, list[int]]:
    u = np.clip(np.asarray(u0, dtype=float), 0.0, 1.0)
    for i, v in fixed.items():
        u[i] = v
    return u, [i for i in range(size) if i not in fixed]


def minimize(
    problem: Problem,
    u0: np.ndarray,
    budget: Budget,
    *,
    fixed: Mapping[int, float] | None = None,
    max_evaluations: int = 2000,
    tolerance: float = 1e-12,
    method: str = "trf",
) -> Solution:
    """Local least squares from `u0` with the coordinates in `fixed` held; raises OutsideDomain
    where `u0` itself has no result."""
    u0, free = _start_point(u0, fixed or {}, len(problem.names))
    start_used = budget.used
    q0 = _q(problem, u0, budget)
    if not free:
        return Solution(u0, q0, "evaluated", budget.used - start_used)

    def full(z: np.ndarray) -> np.ndarray:
        u = u0.copy()
        u[free] = z
        return u

    best_u, best_q = u0, q0
    # Outside the domain: worse than the start by far, whatever the start's scale.
    outside = 1e3 * max(1.0, (q0 / problem.size) ** 0.5) if np.isfinite(q0) else 1e100

    def fun(z: np.ndarray) -> np.ndarray:
        budget.spend()
        try:
            r = problem.residual(full(z))
        except OutsideDomain:
            return np.full(problem.size, outside)
        nonlocal best_u, best_q
        q = float(r @ r)
        if q < best_q:
            best_u, best_q = full(z), q
        return np.asarray(np.clip(r, -1e100, 1e100), dtype=float)

    status = "converged"
    try:
        res = least_squares(
            fun,
            u0[free],
            bounds=(0.0, 1.0),
            method=method,
            diff_step=1e-7,
            xtol=tolerance,
            ftol=tolerance,
            gtol=tolerance,
            # max_nfev leaves out the finite-difference Jacobian's evaluations.
            max_nfev=max(1, max_evaluations // (1 + len(free))),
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
    return _settle(Solution(u, q, status, budget.used - start_used), best_u, best_q)


def _settle(end: Solution, best_u: np.ndarray, best_q: float) -> Solution:
    """The end of a solve, or the best probe where that is lower. An end above it by more than
    finite-difference noise did not converge to it: no claim of convergence then."""
    if end.q <= best_q:
        return end
    status = end.status
    if end.q > best_q + _CONVERGED_SPREAD * (1.0 + best_q):
        status = "best_probe"
    return Solution(best_u, best_q, status, end.evaluations)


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
    center_q: float,
) -> tuple[float, bool, bool, Solution | None]:
    """How far from `center` (inside the window, Q_p = `center_q`) along `index` (sign
    `direction`) Q_p stays within q_min + delta: (edge, open, complete, improvement)."""
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    inside_u, inside_x, inside_q = float(center[index]), center.copy(), center_q
    step = _FIRST_STEP_UNIT
    try:
        while True:
            target = min(1.0, max(0.0, inside_u + direction * step))
            if target == inside_u:
                return inside_u, True, True, None
            s = _profile_point(problem, inside_x, index, target, budget)
            if _unreliable(s, q_min + delta):
                return inside_u, False, False, None
            if s.q < q_min - tolerance:
                return inside_u, False, True, s
            if s.q > q_min + delta:
                return _bisect(
                    problem,
                    index,
                    q_min,
                    delta,
                    budget,
                    (inside_u, inside_q),
                    inside_x,
                    (target, s.q),
                )
            inside_u, inside_x, inside_q = target, s.u, s.q
            if s.q - q_min < 0.25 * delta:
                step = min(_MAX_STEP_UNIT, 2.0 * step)
    except (BudgetSpent, OutsideDomain):
        return inside_u, False, False, None


def _profile_point(
    problem: Problem, start: np.ndarray, index: int, target: float, budget: Budget
) -> Solution:
    """Q_p at `target`, re-minimised once with a larger allowance if the first solve stopped on
    its own limit; a solve that still does not converge is not trusted for an edge."""
    fixed, tol = {index: target}, _PROFILE_TOLERANCE
    s = minimize(
        problem, start, budget, fixed=fixed, max_evaluations=_PROFILE_EVALUATIONS, tolerance=tol
    )
    if s.status in ("iteration_limit", "best_probe"):
        # trf crawls along a coordinate held on its bound; dogbox takes such steps directly.
        s = minimize(
            problem,
            s.u,
            budget,
            fixed=fixed,
            max_evaluations=4 * _PROFILE_EVALUATIONS,
            tolerance=tol,
            method="dogbox",
        )
    return s


def _unreliable(s: Solution, limit: float) -> bool:
    """An unconverged solve can only overstate Q_p: it still proves a point inside the window,
    but not one outside it."""
    unconverged = s.status in ("iteration_limit", "best_probe")
    return s.status == "budget_reached" or (unconverged and s.q > limit)


def _bisect(
    problem: Problem,
    index: int,
    q_min: float,
    delta: float,
    budget: Budget,
    inside: tuple[float, float],
    lo_x: np.ndarray,
    outside: tuple[float, float],
) -> tuple[float, bool, bool, Solution | None]:
    """The crossing of q_min + delta between `inside` (u, Q_p ≤ limit, reached at `lo_x`) and
    `outside` (u, Q_p > limit). Returns the outer end of the final bracket, so that an interval
    is never narrower than the set it stands for by more than the bracket."""
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    limit = q_min + delta
    (lo_u, lo_q), (hi_u, hi_q) = inside, outside
    for _ in range(_MAX_BISECTIONS):
        close = limit - lo_q <= _EDGE_Q_SHARE * delta and hi_q - limit <= _EDGE_Q_SHARE * delta
        if close or abs(hi_u - lo_u) <= _EDGE_UNIT:
            return hi_u, False, True, None
        mid = 0.5 * (lo_u + hi_u)
        m = _profile_point(problem, lo_x, index, mid, budget)
        if _unreliable(m, limit):
            return hi_u, False, False, None
        if m.q < q_min - tolerance:
            return lo_u, False, True, m
        if m.q > limit:
            hi_u, hi_q = mid, m.q
        else:
            lo_u, lo_x, lo_q = mid, m.u, m.q
    return hi_u, False, False, None


def profile(
    problem: Problem,
    centers: Sequence[tuple[np.ndarray, float]],
    index: int,
    q_min: float,
    delta: float,
    budget: Budget,
) -> ProfileWalk:
    """The intervals of coordinate `index` within the window, walked from each of `centers`
    (point, Q). A center outside the window (a competitor) gives no interval of its own: from it
    the profile only looks for a lower Q or a way into the window, and walks from there."""
    found: list[Interval] = []
    for center, center_q in centers:
        if center_q > q_min + delta:
            entry = _seek(problem, center, index, q_min, delta, budget)
            if isinstance(entry, Solution):
                return ProfileWalk(tuple(found), entry)
            if entry is None:
                continue
            center, center_q = entry
        walks = []
        for direction in (-1, 1):
            edge, is_open, done, better = _walk(
                problem, center, index, q_min, delta, budget, direction, center_q
            )
            if better is not None:
                return ProfileWalk(tuple(found), better)
            walks.append((edge, is_open, done))
        (lower, open_lo, done_lo), (upper, open_hi, done_hi) = walks
        found.append(Interval(lower, upper, open_lo, open_hi, done_lo and done_hi))
    return ProfileWalk(_merge(found), None)


def _seek(
    problem: Problem,
    center: np.ndarray,
    index: int,
    q_min: float,
    delta: float,
    budget: Budget,
) -> Solution | tuple[np.ndarray, float] | None:
    """From a center outside the window, along `index` both ways: a profile point below q_min
    (an improvement), else the first one inside the window (point, Q), else None."""
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    for direction in (-1, 1):
        u, x = float(center[index]), center.copy()
        try:
            while (u > 0.0) if direction < 0 else (u < 1.0):
                u = min(1.0, max(0.0, u + direction * _MAX_STEP_UNIT))
                s = _profile_point(problem, x, index, u, budget)
                if s.status == "budget_reached":
                    return None
                if s.q < q_min - tolerance:
                    return s
                if s.q <= q_min + delta:
                    return s.u, s.q
                x = s.u
        except (BudgetSpent, OutsideDomain):
            return None
    return None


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
) -> tuple[str, Solution | None]:
    """How Q_p rises from a coordinate on its bound into the box, on shrinking steps:
    `pushes_past_bound` (a steady positive slope: the data pull past the bound, locally),
    `one_sided_sensitivity` (Q rises, the slope fading to 0), `flat`, `improvement_found` (with
    the better point) or `unchecked`. The thresholds are not yet calibrated against Δ."""
    u = float(center[index])
    inward = 1.0 if u <= _AT_BOUND_UNIT else -1.0 if u >= 1.0 - _AT_BOUND_UNIT else 0.0
    if inward == 0.0:
        return "interior", None
    tolerance = IMPROVEMENT_TOLERANCE * (1.0 + q_min)
    slopes = []
    try:
        for h in _BOUND_STEPS:
            s = minimize(problem, center, budget, fixed={index: u + inward * h})
            if s.status == "budget_reached":
                return "unchecked", None
            if s.q < q_min - tolerance:
                return "improvement_found", s
            slopes.append((s.q - q_min) / h)
    except (BudgetSpent, OutsideDomain):
        return "unchecked", None
    return _slope_kind(slopes, tolerance), None


def _slope_kind(slopes: Sequence[float], tolerance: float) -> str:
    if max(abs(x) for x in slopes) * _BOUND_STEPS[0] <= tolerance:
        return "flat"
    if min(slopes) > 0 and slopes[-1] >= 0.5 * slopes[0]:
        return "pushes_past_bound"
    if min(slopes) >= 0:
        return "one_sided_sensitivity"
    return "unchecked"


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
            if not isfinite(v) or (n in LOG_PARAMETERS and v <= 0):
                raise ValueError(f"{n} = {v} is not a usable start")
            x = log(v) if n in LOG_PARAMETERS else v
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
    RuntimeError,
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
    amplitude: float | None = None  # A in the model's normalisation
    chi2: float | None = None
    points: int = 0
    reason: str | None = None
    at_bound: str | None = None  # "lower" or "upper" where A was placed on its bound
    dropped: int = 0  # points not finite or at T ≤ 0


@dataclass(frozen=True)
class StrictResult:
    route: str
    view_fingerprint: str
    values: Mapping[str, float]
    q: float | None  # with the exact curves; None where they failed
    q_search: float  # with the fast curves the search used, which set the window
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


@dataclass(frozen=True)
class SearchSettings:
    """How a structure step searches; scenarios that are compared share one.

    `refine` is M, the most distinct starts refined. The strict path (default) leaves out every
    start that ρ took part in (the view's own start where `StructureView.start_uses_rho`), and
    fills what a partial start lacks from the middle of the
    bounds rather than from such a start. `from_current` is the separate Refine from the user's
    current values: those starts are used, and the result says so (route "from_current")."""

    refine: int = 3
    evaluations: int = 60_000
    seconds: float | None = None
    refine_evaluations: int = 2000
    from_current: bool = False
    b_starts: bool = True  # B at its lower bound, geometric centre and upper bound, where free
    # Model evaluations allowed to the profiles and bound checks of one assessment; None leaves
    # them only the run's budget. A profile cut short is incomplete, so B is not kept free.
    profile_evaluations: int | None = None
    # The same cap for the B profile of `fit_structure`; None turns it off. 3000 brought the
    # p95 of 138 real fits from 154 s to 78 s and changed no B decision and no result.
    b_profile_evaluations: int | None = 3000


DEFAULT_SETTINGS = SearchSettings()


def refine_structure(
    view: StructureView,
    candidates: Sequence[Candidate] = (),
    settings: SearchSettings = DEFAULT_SETTINGS,
    *,
    profiles: bool | Collection[str] = True,
) -> StrictResult:
    """The structure step from the view's own values (the start) and `candidates`.
    See the module docstring and `SearchSettings`."""
    coords = _Coordinates(view, view.projects_m1)
    search = _Search(
        view, coords, _problem(view, coords), Budget(settings.evaluations, settings.seconds)
    )
    trusted = not view.start_uses_rho or settings.from_current
    fill = dict(view.values) if trusted else coords.to_values(np.full(len(coords.names), 0.5))
    starts = [Candidate("start", view.values, view.start_uses_rho), *candidates]
    if settings.b_starts and "B" in coords.names:
        b = view.bounds["B"]
        for label, value in (
            ("B lower bound", b.lower),
            ("B centre", (b.lower * b.upper) ** 0.5),
            ("B upper bound", b.upper),
        ):
            starts.append(Candidate(label, {**fill, "B": value}))
    pool = _screen(search, starts, settings.from_current, fill)
    _refine_pool(search, pool[: settings.refine], settings.refine_evaluations)
    nu = view.points - len(view.free)
    restarts = 0
    while True:
        assessment, improved = _assess(search, nu, profiles, settings.profile_evaluations)
        if improved is None:
            break
        try:
            search.ends.append((-1, minimize(search.problem, improved.u, search.budget)))
        except BudgetSpent:
            search.ends.append((-1, improved))
        if restarts >= _MAX_RESTARTS:
            # The ranges were found against a Q_min now known to be too high.
            search.notes.append("restarts_exhausted: a lower Q was found after the last restart")
            search.complete = False
            assessment = _assess(search, nu, False)[0]
            break
        restarts += 1
        search.notes.append("a profile found a lower Q; the search restarted from it")
    if assessment.delta is None:
        search.notes.append("no window: fewer points than free parameters")
    if search.budget.stopped_by is not None:
        search.complete = False
    return replace(
        _result(search, assessment, nu, restarts),
        route="from_current" if settings.from_current else "strict",
        stopped_by=search.budget.stopped_by,
    )


def _screen(
    search: _Search,
    starts: Sequence[Candidate],
    from_current: bool,
    fill: Mapping[str, float],
) -> list[tuple[int, float, np.ndarray]]:
    """Every start placed in the bounds and scored, then sorted by Q; of starts at the same
    point only the best-scored one is kept, the others are marked as its repeats."""
    names = search.coords.names
    scored: list[tuple[int, float, np.ndarray]] = []
    for start in starts:
        if start.uses_rho and not from_current:
            search.attempts.append(
                Attempt(start.label, None, False, None, False, status="uses_rho")
            )
            continue
        values = {**fill, **{k: v for k, v in start.values.items() if k in names}}
        try:
            u, placed = search.coords.to_unit(values)
        except ValueError:
            search.attempts.append(Attempt(start.label, None, False, None, False, status="invalid"))
            continue
        try:
            q0: float | None = _q(search.problem, u, search.budget)
        except OutsideDomain:
            q0 = None
        except BudgetSpent:
            search.complete = False
            break
        search.attempts.append(Attempt(start.label, q0, bool(placed), None, False))
        if q0 is not None:
            scored.append((len(search.attempts) - 1, q0, u))
    pool: list[tuple[int, float, np.ndarray]] = []
    for idx, q0, u in sorted(scored, key=lambda item: (item[1], item[0])):
        kept = next((j for j, _, w in pool if _same(search.coords, w, u)), None)
        if kept is None:
            pool.append((idx, q0, u))
        else:
            search.attempts[idx] = replace(search.attempts[idx], duplicate_of=kept)
    if not pool:
        raise OutsideDomain("No usable start: none has S and R_H, or every one used ρ")
    return pool


def _refine_pool(
    search: _Search, pool: Sequence[tuple[int, float, np.ndarray]], max_evaluations: int
) -> None:
    for idx, _, u in pool:
        began = perf_counter()
        try:
            sol = minimize(search.problem, u, search.budget, max_evaluations=max_evaluations)
        except BudgetSpent:
            search.complete = False
            return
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


def _assess(
    search: _Search, nu: int, profiles: bool | Collection[str], cap: int | None = None
) -> tuple[_Assessment, Solution | None]:
    """The window and, within it, the profile and bound check of every free parameter (or of
    those named in `profiles`), within `cap` evaluations if given; or a lower Q found on the
    way."""
    if cap is None or not profiles:
        return _assess_in(search, nu, profiles, search.budget)
    run = search.budget
    elapsed = perf_counter() - run._started
    left_s = None if run.seconds is None else max(run.seconds - elapsed, 0.0)
    capped = Budget(min(cap, max(run.evaluations - run.used, 0)), left_s)
    try:
        return _assess_in(search, nu, profiles, capped)
    finally:
        run.used += capped.used
        if capped.stopped_by == "time_limit":
            run.stopped_by = "time_limit"


def _assess_in(
    search: _Search, nu: int, profiles: bool | Collection[str], budget: Budget
) -> tuple[_Assessment, Solution | None]:
    branches = _branches(search.coords, search.ends)
    q_min = branches[0].q
    delta = WINDOW_FACTOR * max(1.0, q_min / nu) if nu > 0 else None
    assessment = _Assessment(branches, q_min, delta, {}, {})
    if delta is None or not profiles or not search.complete:
        return assessment, None
    # From every distinct minimum, competitors too: a valley between them can hold a part of
    # the range that no in-window branch reaches.
    centers = [(b.u, b.q) for b in branches]
    best_u = branches[0].u
    wanted = set(search.view.free) if profiles is True else set(profiles)
    for i, name in enumerate(search.coords.names):
        if name not in wanted:
            continue
        walk = profile(search.problem, centers, i, q_min, delta, budget)
        if walk.improved is not None:
            return assessment, walk.improved
        assessment.ranges[name] = _natural_range(search.coords, name, walk.intervals)
        check, better = bound_check(search.problem, best_u, q_min, i, budget)
        if better is not None:
            return assessment, better
        assessment.checks[name] = check
    if not search.coords.project or "m1" not in wanted:
        return assessment, None
    return assessment, _profile_projected_m1(
        search.view,
        search.coords,
        centers,
        best_u,
        q_min,
        delta,
        budget,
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
    try:
        _, exact_values = _residuals(
            view, branch_list[0].values, project=coords.project, exact=True
        )
        r_exact, _ = _residuals(view, exact_values, project=False, exact=True)
        q_exact: float | None = float(r_exact @ r_exact)
    except OutsideDomain as error:
        exact_values, q_exact = dict(branch_list[0].values), None
        search.notes.append(f"exact curves failed at the best point: {error}")
    return StrictResult(
        route="strict",
        view_fingerprint=view.fingerprint(),
        values=exact_values,
        q=q_exact,
        q_search=assessment.q_min,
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
    centers: Sequence[tuple[np.ndarray, float]],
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

    walk = profile(problem, [(lift(u), q) for u, q in centers], index, q_min, delta, budget)
    better = walk.improved
    if better is None:
        ranges["m1"] = _natural_range(full, "m1", walk.intervals)
        check, better = bound_check(problem, lift(best_u), q_min, index, budget)
        if better is None:
            checks["m1"] = check
            return None
    u, _ = coords.to_unit(full.to_values(better.u))
    return Solution(u, better.q, better.status, better.evaluations)


@dataclass
class _End:
    u: np.ndarray
    q: float
    sources: list[int]
    status: str


def _same(coords: "_Coordinates", u: np.ndarray, w: np.ndarray) -> bool:
    a, b = coords.to_values(u), coords.to_values(w)
    for name in coords.names:
        if name in LOG_PARAMETERS:
            if abs(log(a[name]) - log(b[name])) >= SAME_LOG:
                return False
        elif abs(a[name] - b[name]) >= SAME_ENERGY_K:
            return False
    return True


def _branches(coords: "_Coordinates", ends: Sequence[tuple[int, Solution]]) -> list[_End]:
    """Refined ends merged where they are the same point, best Q first (ties by first source)."""
    out: list[_End] = []
    for idx, sol in ends:
        same = next((b for b in out if _same(coords, b.u, sol.u)), None)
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


def fit_amplitude(
    view: StructureView,
    structure: Mapping[str, float],
    resistivity: Measurement | None,
    *,
    bounds: Bounds,
    held: float | None = None,
    relative_error: float | None = None,
    absolute_error_ohm_m: float | None = None,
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
    dropped = int(keep.size - np.count_nonzero(keep))
    t, y = t[keep], y[keep]
    if y.size == 0:
        return RhoStep("not_measured", dropped=dropped)
    if held is not None and not (np.isfinite(held) and held > 0):
        raise ValueError("A held must be finite and positive")
    errors = error_model(
        ["resistivity"],
        {"resistivity": relative_error} if relative_error is not None else None,
        {"resistivity": absolute_error_ohm_m} if absolute_error_ohm_m is not None else None,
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
        return RhoStep("failed", reason=str(error), points=int(y.size), dropped=dropped)
    h = np.asarray(curves["resistivity_ohm_m"], dtype=float)
    a, b = h / sigma, y / sigma
    if held is not None:
        r = a / held - b
        return RhoStep("evaluated", held, float(r @ r), int(y.size), dropped=dropped)
    s = float(np.max(np.abs(a)))
    if not (np.isfinite(s) and s > 0):
        return RhoStep(
            "failed", reason="ρ at A = 1 is not usable", points=int(y.size), dropped=dropped
        )
    an = a / s
    x_scaled = float(an @ b) / float(an @ an)
    x_lo, x_hi = 1.0 / bounds.upper, 1.0 / bounds.lower
    x = min(x_hi, max(x_lo, x_scaled / s)) if x_scaled > 0 else x_lo
    r = an * (x * s) - b
    # x = 1/A: its lower end is A's upper bound.
    at_bound = "upper" if x == x_lo else "lower" if x == x_hi else None
    return RhoStep("fitted", 1.0 / x, float(r @ r), int(y.size), None, at_bound, dropped)


def amplitudes_by_branch(
    view: StructureView,
    result: StrictResult,
    resistivity: Measurement | None,
    *,
    bounds: Bounds,
    held: float | None = None,
    relative_error: float | None = None,
    absolute_error_ohm_m: float | None = None,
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
            absolute_error_ohm_m=absolute_error_ohm_m,
        )
        for branch in result.branches
    )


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
    settings: SearchSettings = DEFAULT_SETTINGS,
) -> tuple[SensitivityRow, ...]:
    """Each variant refit from its own starts (`candidates_for`, so that a network sees the
    changed condition) under the same `settings` as the main step, without profiles: how far
    the best structure moves."""
    rows = []
    for variant in variants:
        cands = list(candidates_for(variant.view)) if candidates_for else []
        try:
            r = refine_structure(variant.view, cands, settings, profiles=False)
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


def _with_held(
    view: StructureView, name: str, value: float, reason: str = "sensitivity variant"
) -> StructureView:
    """The view with `name` held at `value`: an assumption of the route, out of the search."""
    values = {**view.values, name: value}
    if name in view.free:
        assumptions = (*view.assumptions, Assumption(name, value, "", "route", reason))
        free = tuple(n for n in view.free if n != name)
        bounds = {n: b for n, b in view.bounds.items() if n != name}
        return replace(view, values=values, free=free, bounds=bounds, assumptions=assumptions)
    assumptions = tuple(
        replace(a, value=value, reason=f"{a.reason}; {reason}") if a.name == name else a
        for a in view.assumptions
    )
    return replace(view, values=values, assumptions=assumptions)


@dataclass(frozen=True)
class BDecision:
    """How B was set for this step, and why (`structure_view.B_RULES`)."""

    rule: str
    free: bool
    reason: str
    hall_temperatures: int
    b_range: Range | None = None  # the profile the decision rested on, where one was made


@dataclass(frozen=True)
class StructureFit:
    result: StrictResult
    b: BDecision
    b_sensitivity: tuple[SensitivityRow, ...] = ()


def fit_structure(
    view: StructureView,
    candidates: Sequence[Candidate] = (),
    settings: SearchSettings = DEFAULT_SETTINGS,
) -> StructureFit:
    """The main structure result under the rule for B, without the other profiles.

    With R_H at two or more distinct temperatures B is fitted and profiled on S + R_H; it stays
    free only if that profile is complete and closed on both sides inside the bounds. Otherwise,
    and where the route holds B (no R_H, one temperature), the result is at B₀, refit at B₀/2
    and 2B₀ within the bounds of B and kept apart from it. A user's hold always wins."""
    n_hall = view.hall_temperatures
    if view.b_rule == "user":
        result = refine_structure(view, candidates, settings, profiles=False)
        return StructureFit(result, BDecision("user", False, "held by the request", n_hall))
    if view.b_rule == "data":
        capped = replace(settings, profile_evaluations=settings.b_profile_evaluations)
        free = refine_structure(view, candidates, capped, profiles=("B",))
        b_range = free.ranges.get("B")
        reason = _b_closed(free, b_range)
        if reason is None:
            return StructureFit(
                free, BDecision("data", True, "B profile closed in the bounds", n_hall, b_range)
            )
        view = _with_held(view, "B", view.values["B"], f"B profile {reason}")
        decision = BDecision("data", False, f"B profile {reason}", n_hall, b_range)
    else:
        reason = "no usable R_H" if view.b_rule == "no_hall" else "R_H at one temperature"
        decision = BDecision(view.b_rule, False, reason, n_hall)
    result = refine_structure(view, candidates, settings, profiles=False)
    rows: tuple[SensitivityRow, ...] = ()
    if view.b_bounds is not None:
        rows = sensitivity(b_variants(view, view.b_bounds), lambda v: candidates, settings)
    return StructureFit(result, decision, rows)


def _b_closed(result: StrictResult, b_range: Range | None) -> str | None:
    """Why a B profile does not keep B free, or None where it does."""
    if result.delta is None:
        return "not assessed: ν ≤ 0"
    if b_range is None or not b_range.complete or not result.complete:
        return "incomplete"
    if any(lo_open or hi_open for _, _, lo_open, hi_open in b_range.intervals):
        return "open at a bound"
    return None

"""The grids, χ² scores and windows the nested band fits share (`nested_band_fit`, three bands).

A grid point's score is the χ² of S (+ R_H); the window of a score is its best plus one width,
4·max(1, χ²/ν); `adaptive_grid` visits the points near the window, `grid_valleys` gives the
refinement starts and `grid_window` the range a grid parameter's window covers. A request that holds
its filling level is not searched (`held_level`, `fit_off_grid`).
"""

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from seeband_core import math_module as mm
from seeband_core.model_interface import (
    FitRequest,
    FitResult,
    IterationCallback,
    ParameterStatus,
    Quantity,
)

# Band 2's distance in the single-band (far) fit, eV: past any band a fit window sees, inside the
# default E_F bounds with room for E_F beyond the far majority edge.
FAR_EV = 2.0
# Gap between a valence and a conduction band, eV (no overlap).
GAPS_EV = (0.03, 0.06, 0.1, 0.15, 0.2, 0.3, 0.45, 0.65, 0.9, 1.3)
# How much deeper band 2 lies than band 1 for two bands of one type, eV (negative: band 2 above).
SHIFTS_EV = (-0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.45, 0.7)
# Mass ratio m2/m1 of single-valley masses.
RATIOS = (0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 10.0)
# Starts and budget of the fit at each grid point (its start comes from the far fit).
POINT_STARTS = 0
# Starts of the refinement of each grid valley (step 3), and how many valleys are refined.
REFINE_STARTS = 2
REFINED_VALLEYS = 3
# How many times a refinement whose minimum sits on an inner side of its grid cell moves on to the
# next cell: in all for the grid valleys, and again for each next point (`refine_next_points`).
REFINE_MOVES = 3
POINT_BUDGET_S = 10.0
# The adaptive grid tries every neighbour of a point within this many window widths of the best.
EXPLORE_WIDTHS = 3.0
# Scores closer than this, relative to the larger of the score and 1, are equal within rounding.
ROUNDING = 1e-6
_FINISHED = ("converged", "not_determined")
K_PER_EV = mm.e / mm.kB
# The parameters that set the filling, each measured from band 1's edge.
_LEVELS = {"fermi_energy": "E_F(0)", "mu_300_k": "The chemical potential at 300 K"}


class BandFit(Protocol):
    """A model's own fit, which the nested fits run at each grid point."""

    def __call__(
        self, request: FitRequest, on_iteration: IterationCallback | None = None, /
    ) -> FitResult: ...


def held_level(request: FitRequest) -> str | None:
    """That the request holds its filling level, in words, or None. The far fit and every grid point
    place the level at the majority band's edge, which moves with the grid, so it cannot be held."""
    return next((f"{text} is held" for name, text in _LEVELS.items() if name in request.held), None)


def fit_off_grid(
    request: FitRequest, reason: str, fit: BandFit, on_iteration: IterationCallback | None
) -> FitResult:
    """The request fitted without the grid, for a `reason` the message gives: in two steps, or in
    one where the two-step fit has nothing left for one of them. The message says which."""
    result = fit(dataclasses.replace(request, band_parameters_from="seebeck"), on_iteration)
    engine = None if result.diagnostics is None else result.diagnostics.engine
    if result.status == "failed" or engine is None:
        return result
    how = (
        "one fit of all the data"
        if engine.band_parameters_from == "joint"
        else "a two-step fit, its band parameters from S with equal band weights"
    )
    note = f"{reason}, so the bands were not searched on a grid: {how}"
    message = f"{result.message}. {note}" if result.message else note
    return dataclasses.replace(result, message=message)


def grid_score(result: FitResult) -> float:
    if result.diagnostics is None or result.status == "failed":
        return math.inf
    o = result.diagnostics.objectives
    return float(o.get("seebeck", math.inf)) + float(o.get("hall", 0.0))


def refinement_stands(refined: FitResult | None, best_score: float) -> bool:
    """Whether a refinement ended no higher than the best grid point, whose score is `best_score`.
    One that returned to that point ends above it by rounding only, and stands if it finished."""
    if refined is None:
        return False
    score = grid_score(refined)
    if score <= best_score:
        return True
    tied = score <= best_score + ROUNDING * max(1.0, best_score)
    return tied and refined.status in _FINISHED


def place_status(result: FitResult, *, bracketed: bool, refined: bool) -> ParameterStatus:
    """The status of a band's offset or ratio in the accepted `result`: known only where the grid
    brackets its window and a refinement that finished had it free (`refined`)."""
    if not (bracketed and refined):
        return "not_determined"
    return "estimated" if result.status in _FINISHED else "not_assessed"


def with_grid_note(message: str | None, bands: Sequence[int]) -> str | None:
    """`message`, with the kept `bands` (by number) whose place no refinement confirmed."""
    if not bands:
        return message
    which = " and ".join(str(b) for b in bands)
    note = (
        f"No refinement confirmed the place of band{'s' if len(bands) > 1 else ''} {which}:"
        " the best solution found on the grid was kept"
    )
    return f"{message}. {note}" if message else note


def points_of(request: FitRequest, quantities: tuple[Quantity, ...]) -> int:
    counted = request.measured_points or {}
    return sum(
        int(counted.get(q, len(request.measurements[q].temperature_k)))
        for q in quantities
        if q in request.measurements
    )


def score_window(best: float, dof: int, widths: float = 1.0) -> float:
    """The χ² of S (+ R_H) up to which a grid point is as good as the best (one width)."""
    return best + widths * 4 * max(1.0, best / dof)


def _coarse(n_offsets: int, n_ratios: int) -> list[tuple[int, int]]:

    def every_other(n: int) -> list[int]:
        return sorted(set(range(0, n, 2)) | {n - 1})

    return [(i, j) for i in every_other(n_offsets) for j in every_other(n_ratios)]


def adaptive_grid(
    n_offsets: int,
    n_ratios: int,
    evaluate: Callable[[int, int], float],
    dof: int,
    full: bool = False,
) -> dict[tuple[int, int], float]:
    """The χ² of S (+ R_H) at the grid points an adaptive search visits, inf where a point failed.

    Where the window is one connected region, this finds the same choice and window as the full grid
    at about half its cost."""
    by_point: dict[tuple[int, int], float] = {}
    if full:
        for i in range(n_offsets):
            for j in range(n_ratios):
                score = evaluate(i, j)
                by_point[(i, j)] = score if math.isfinite(score) else math.inf
        return by_point

    def visit(i: int, j: int) -> None:
        # A score that is not finite is a failed point.
        score = evaluate(i, j)
        by_point[(i, j)] = score if math.isfinite(score) else math.inf

    for i, j in _coarse(n_offsets, n_ratios):
        visit(i, j)
    while True:
        finite = [score for score in by_point.values() if math.isfinite(score)]
        if not finite:
            break
        # Wider than the window, so that a second valley the coarse pass only grazed is found.
        window = score_window(min(finite), dof, EXPLORE_WIDTHS)
        todo = sorted(
            {
                (i + di, j + dj)
                for (i, j), score in by_point.items()
                if score <= window
                for di in (-1, 0, 1)
                for dj in (-1, 0, 1)
                if 0 <= i + di < n_offsets and 0 <= j + dj < n_ratios
            }
            - by_point.keys()
        )
        if not todo:
            break
        for i, j in todo:
            visit(i, j)
    return by_point


def grid_valleys(
    by_point: Mapping[tuple[int, int], float], dof: int, limit: int = REFINED_VALLEYS
) -> list[tuple[int, int]]:
    """The best `limit` grid valleys: points no worse than any evaluated neighbour, within
    `EXPLORE_WIDTHS` window widths of the best, best first."""
    finite = [score for score in by_point.values() if math.isfinite(score)]
    if not finite:
        return []
    explore = score_window(min(finite), dof, EXPLORE_WIDTHS)
    return sorted(
        (
            (i, j)
            for (i, j), score in by_point.items()
            if math.isfinite(score)
            and score <= explore
            and all(
                by_point.get((i + di, j + dj), math.inf) >= score
                for di in (-1, 0, 1)
                for dj in (-1, 0, 1)
            )
        ),
        key=lambda point: by_point[point],
    )[:limit]


def grid_window(
    grid: list[float], values: list[float]
) -> tuple[tuple[float, float], tuple[bool, bool], bool]:
    """The range, open ends and bracketing of one grid parameter's χ² window.

    The window can reach one grid step past the values inside it, so the range goes out to their
    grid neighbours and is open at an end of the searched grid."""
    values = sorted(set(values))
    edges = (min(grid), max(grid))
    # A refined value that stops at a grid end, within rounding, has reached it: the refinement's
    # bounds there are the grid's, so its minimum may lie beyond.
    span = edges[1] - edges[0]

    def at(value: float, edge: float) -> bool:
        return abs(value - edge) <= 1e-6 * (abs(edge) or span or 1.0)

    values = [edges[0] if at(v, edges[0]) else edges[1] if at(v, edges[1]) else v for v in values]
    # A choice on a grid point, within rounding, is that point: its neighbours bound the window.
    below = [g for g in grid if g < values[0] and not at(values[0], g)]
    above = [g for g in grid if g > values[-1] and not at(values[-1], g)]
    window = (
        float(max(below)) if below else float(values[0]),
        float(min(above)) if above else float(values[-1]),
    )
    opened = (values[0] <= edges[0], values[-1] >= edges[1])
    bracketed = len(grid) > 1 and values[0] > edges[0] and values[-1] < edges[1]
    return window, opened, bracketed

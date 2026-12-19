"""Nested explicit DPB fit: one band first, then a grid over the second band (experimental).

The two-step fit (`two_step_fit`) lets a multistart find band 2's offset, mass ratio and E_F from
S alone. On published samples (fit-physics benchmark, 2026-12-15) that search often ends at a mass
ratio bound, or with the bands of a semiconductor overlapping, while reporting the band layout as
determined. This fit replaces that search, and nothing else:

1. Band 2 is put far away (`FAR_EV` from band 1), which is the single-band model inside DPB, and
   the two-step fit finds E_F, m1 and the scattering for it.
2. Band 2's offset and mass ratio are set on a grid (`GAPS_EV` for a valence and a conduction band,
   which may not overlap; `SHIFTS_EV` for two bands of one type, which may cross; `RATIOS`), and at
   each point the two-step fit finds the rest with those two held, from the far fit's majority
   band mass and Fermi level, with no further starts. A far fit that ends on a bound of E_F or
   m1 (one band cannot follow S, e.g. where it bends with bipolar carriers) says nothing about
   either, so each point then also starts from the request's own Fermi level depth (on the side
   of the majority carriers) and mass, keeps the lower χ² of S (+ R_H), and every grid point is
   visited, as no point yet says where band 2 lies. Otherwise every other grid value (both ends
   included) is tried first; then every neighbour of a point within `EXPLORE_WIDTHS` widths of
   the χ² window of step 5, until none is left. Each point solves its
   own μ(T), so its result does not depend on the points before it.
3. The best `REFINED_VALLEYS` grid valleys (points no worse than any evaluated neighbour, within
   that explored range) are refined: the two-step fit runs again with `REFINE_STARTS` starts and
   the offset and the ratio free between the valley's grid neighbours. A refined minimum on an
   inner side of that cell moves the cell on to the grid value it reached (at most
   `REFINE_MOVES` moves in one fit), since a valley can be narrower than a grid step; the grid
   corners around a refined choice that the search never visited are then visited too.
4. The lowest χ² of S (and R_H), grid point or refined, is chosen: S (and R_H) set the band layout,
   ρ only the scattering (project owner, 2026-12-11 and 2026-12-15). Band 2 is kept only if it
   lowers that χ² below the far fit's by more than 3 ln N (BIC for the offset, the ratio and B),
   times max(1, χ²/ν) of the choice, the same scale as the window of step 5.
   Otherwise the answer is the far fit, with band 2 reported not determined.
5. The offset and the ratio are `estimated` when every grid value within the χ² window of the
   choice lies inside the grid, and both are `not_determined` when that window reaches an edge of
   the grid in either of them: the minimum is then not bracketed, and the other value is only
   conditional.

Grid values outside the request's bounds are skipped; a parameter the user holds keeps its value.
"""

import dataclasses
import math
import time
from collections.abc import Callable, Mapping

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_engine_fit import carrier_type_from_seebeck
from seeband_core.explicit_transport import independent_explicit_potentials
from seeband_core.model_interface import (
    Bounds,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    NestedGrid,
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
# Starts of the refinement of each grid valley (step 5), and how many valleys are refined.
REFINE_STARTS = 2
REFINED_VALLEYS = 3
# How many times, in one fit, a refinement whose minimum sits on an inner side of its grid cell
# moves on to the next cell.
REFINE_MOVES = 3
POINT_BUDGET_S = 10.0
# The adaptive grid tries every neighbour of a point within this many window widths of the best.
EXPLORE_WIDTHS = 3.0
NESTED_MODES = ("dpb_s_rho", "dpb_s_rho_rh")
NESTED_REFUSAL = (
    "A nested band fit needs an explicit DPB S + ρ or S + ρ + R_H fit with the Fermi energy on"
    " fit-engine-v1"
)


def _chosen_by(quantities: tuple[Quantity, ...]) -> str:
    """The quantities whose χ² chooses band 2: S, and R_H when it was measured."""
    return "S and R_H" if "hall" in quantities else "S"


def _band_2_not_needed(quantities: tuple[Quantity, ...]) -> str:
    return f"Band 2 does not lower the χ² of {_chosen_by(quantities)} enough to be kept"


K_PER_EV = mm.e / mm.kB
TwoStepFit = Callable[[FitRequest], FitResult]


def _points(configuration: str) -> tuple[list[float], float]:
    """Band 2 offsets on the grid and the far offset, K, in the explicit parameterization."""
    if configuration == "vb_cb":
        return [g * K_PER_EV for g in GAPS_EV], FAR_EV * K_PER_EV
    deeper = -1.0 if configuration == "vb_vb" else 1.0
    return [deeper * d * K_PER_EV for d in SHIFTS_EV], deeper * FAR_EV * K_PER_EV


def _majority(configuration: str, n_type: bool, offset: float) -> tuple[bool, float]:
    """Whether band 2 holds the majority carriers, and the majority band edge, K."""
    if configuration == "vb_cb":
        return n_type, offset if n_type else 0.0
    if configuration == "cb_cb":
        return offset < 0, min(0.0, offset)
    return offset > 0, max(0.0, offset)


def _inside(request: FitRequest, name: str, value: float) -> bool:
    b = request.bounds.get(name)
    return b is None or b.lower <= value <= b.upper


def _score(result: FitResult) -> float:
    if result.diagnostics is None or result.status == "failed":
        return math.inf
    o = result.diagnostics.objectives
    return float(o.get("seebeck", math.inf)) + float(o.get("hall", 0.0))


def _points_of(request: FitRequest, quantities: tuple[Quantity, ...]) -> int:
    counted = request.measured_points or {}
    return sum(
        int(counted.get(q, len(request.measurements[q].temperature_k)))
        for q in quantities
        if q in request.measurements
    )


def _window(best: float, dof: int, widths: float = 1.0) -> float:
    """The χ² of S (+ R_H) up to which a grid point is as good as the best (one width)."""
    return best + widths * 4 * max(1.0, best / dof)


def _coarse(n_offsets: int, n_ratios: int) -> list[tuple[int, int]]:
    """Every other offset and every other ratio, both ends of each included."""

    def every_other(n: int) -> list[int]:
        return sorted(set(range(0, n, 2)) | {n - 1})

    return [(i, j) for i in every_other(n_offsets) for j in every_other(n_ratios)]


def _bracket(grid: list[float], value: float) -> list[int]:
    """Indices of the grid values next to `value` on each side, and its own if it is one."""
    tolerance = 1e-6 * max(abs(value), 1.0)
    below = [k for k, g in enumerate(grid) if g < value - tolerance]
    above = [k for k, g in enumerate(grid) if g > value + tolerance]
    on = [k for k, g in enumerate(grid) if abs(g - value) <= tolerance]
    picks = on
    if below:
        picks = [max(below, key=lambda k: grid[k]), *picks]
    if above:
        picks = [*picks, min(above, key=lambda k: grid[k])]
    return picks


def adaptive_grid(
    n_offsets: int,
    n_ratios: int,
    evaluate: Callable[[int, int], float],
    dof: int,
    full: bool = False,
) -> dict[tuple[int, int], float]:
    """The χ² of S (+ R_H) at the grid points an adaptive search visits, inf where a point failed.

    A coarse pass (`_coarse`), then every neighbour of a point within `EXPLORE_WIDTHS` window
    widths of the best, until none is left. Where the window is one connected region, that finds
    the same choice and window as the full grid at about half its cost. `full` visits every
    point instead."""
    by_point: dict[tuple[int, int], float] = {}
    if full:
        for i in range(n_offsets):
            for j in range(n_ratios):
                score = evaluate(i, j)
                by_point[(i, j)] = score if math.isfinite(score) else math.inf
        return by_point

    def visit(i: int, j: int) -> None:
        # A score that is not finite is a failed point, as before the search was shared.
        score = evaluate(i, j)
        by_point[(i, j)] = score if math.isfinite(score) else math.inf

    for i, j in _coarse(n_offsets, n_ratios):
        visit(i, j)
    while True:
        finite = [score for score in by_point.values() if math.isfinite(score)]
        if not finite:
            break
        # Wider than the window, so that a second valley the coarse pass only grazed is found.
        window = _window(min(finite), dof, EXPLORE_WIDTHS)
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
    explore = _window(min(finite), dof, EXPLORE_WIDTHS)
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

    `values` are the parameter's values (grid points and the choice) within the window. The χ²
    window can reach up to one grid step past them: the range goes out to the grid neighbours
    that bracket them, and is open at an end of the searched grid. Bracketed when the window
    lies strictly inside the grid."""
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


def fit_nested(
    request: FitRequest,
    mode_id: str,
    two_step: TwoStepFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """Fit an explicit DPB S + ρ (+ R_H) request as described in the module docstring.

    `two_step` runs one two-step fit (`band_parameters_from` "seebeck") of a request."""
    bands = request.explicit_bands
    if (
        mode_id not in NESTED_MODES
        or request.algorithm != "fit-engine-v1"
        or bands is None
        or not bands.uses_fermi_energy
    ):
        raise ValueError(NESTED_REFUSAL)
    configuration = bands.band_configuration
    # The majority carrier type as the engine pins it: the user's, else the coolest lobe of S
    # (`carrier_type_from_seebeck`, not for interpolated S), else the median sign of S.
    measured = request.measurements["seebeck"]
    carrier = bands.carrier_type
    counted = (request.measured_points or {}).get("seebeck")
    if carrier is None and (counted is None or counted >= len(measured.values)):
        carrier = carrier_type_from_seebeck(measured.temperature_k, measured.values)
    if carrier is None:
        n_type = float(np.median(np.asarray(measured.values, float))) < 0
    else:
        n_type = carrier == "n"
    # Two bands of one type hold carriers of that type only, whatever the sign of S: a start on
    # the other side would leave both bands empty, which the model refuses.
    if configuration in ("cb_cb", "vb_vb"):
        n_type = configuration == "cb_cb"
    n1, n2 = request.band_1_degeneracy, request.band_2_degeneracy
    held_offset = "band_offset_k" in request.held
    held_ratio = "mass_ratio" in request.held
    offsets, far = _points(configuration)
    if held_offset:
        offsets = [request.start["band_offset_k"]]
    ratios = [request.start["mass_ratio"]] if held_ratio else list(RATIOS)
    offsets = [o for o in offsets if _inside(request, "band_offset_k", o)]
    ratios = [r for r in ratios if _inside(request, "mass_ratio", r)]
    fitted_m1 = "m1" in request.start and "m1" not in request.held and "m1" in request.bounds
    point_held = request.held | {"band_offset_k", "mass_ratio"}
    point_budget = min(request.budget_s or POINT_BUDGET_S, POINT_BUDGET_S)

    def run(start: Mapping[str, float], starts: int | None) -> FitResult:
        step = dataclasses.replace(
            request,
            start=dict(start),
            held=frozenset(point_held),
            bounds={k: v for k, v in request.bounds.items() if k not in point_held},
            band_parameters_from="seebeck",
            nested_step=True,
            starts=starts,
            budget_s=point_budget,
        )
        # Each point solves its own μ(T) roots, so no point depends on the ones before it.
        with mm.independent_chemical_potential(), independent_explicit_potentials():
            return two_step(step)

    def refine_once(
        point: FitResult, offset: float, ratio: float
    ) -> tuple[FitResult, dict[str, Bounds]] | None:
        """The two-step fit from `point`, its offset and ratio free between the grid neighbours
        of the grid values `offset` and `ratio`, with the bounds it had."""
        free = {n for n in ("band_offset_k", "mass_ratio") if n not in request.held}
        bounds = dict(request.bounds)
        boxes: dict[str, Bounds] = {}
        axes = (("band_offset_k", offsets, offset), ("mass_ratio", ratios, ratio))
        for name, grid, value in axes:
            if name not in free:
                continue
            k = grid.index(value)
            lo, hi = sorted((grid[max(k - 1, 0)], grid[min(k + 1, len(grid) - 1)]))
            if lo == hi:
                free.discard(name)
                continue
            outer = request.bounds.get(name)
            if outer is not None:
                lo, hi = max(lo, outer.lower), min(hi, outer.upper)
            bounds[name] = Bounds(lo, hi)
            boxes[name] = Bounds(lo, hi)
        if not free:
            return None
        held = request.held | ({"band_offset_k", "mass_ratio"} - free)
        step = dataclasses.replace(
            request,
            start=dict(point.parameters),
            held=frozenset(held),
            bounds={k: v for k, v in bounds.items() if k not in held},
            band_parameters_from="seebeck",
            nested_step=True,
            starts=REFINE_STARTS,
            budget_s=point_budget,
        )
        try:
            with mm.independent_chemical_potential(), independent_explicit_potentials():
                return two_step(step), boxes
        except ValueError:
            return None

    moves_left = REFINE_MOVES
    pinned: set[int] = set()

    def refine(point: FitResult, offset: float, ratio: float) -> FitResult | None:
        """`refine_once` from a grid valley, followed while its minimum sits on an inner side of
        its box: the box is a grid cell, not a bound of the model, so a minimum there only says
        that the valley goes on into the next cell. The box then moves to the grid value it
        reached (the other parameter keeps its box), at most `REFINE_MOVES` times in one fit,
        and the lowest χ² of S (+ R_H) is kept."""
        nonlocal moves_left
        centre = (offset, ratio)
        seen = {centre}
        found = refine_once(point, offset, ratio)
        best = found if found is not None and math.isfinite(_score(found[0])) else None
        while moves_left > 0 and found is not None and math.isfinite(_score(found[0])):
            result, boxes = found
            moved = {"band_offset_k": centre[0], "mass_ratio": centre[1]}
            for name, grid in (("band_offset_k", offsets), ("mass_ratio", ratios)):
                box = boxes.get(name)
                if box is None:
                    continue
                value = result.parameters[name]
                tolerance = 1e-6 * max(abs(box.lower), abs(box.upper), 1.0)
                inner = [g for g in grid if g not in (min(grid), max(grid))]
                for side in (box.lower, box.upper):
                    # An end of the grid (the request's bounds cut it) is a real edge: stay.
                    if abs(value - side) <= tolerance and side in inner:
                        moved[name] = side
            key = (moved["band_offset_k"], moved["mass_ratio"])
            if key in seen:
                break
            seen.add(key)
            centre = key
            moves_left -= 1
            found = refine_once(result, *key)
            if found is not None and math.isfinite(_score(found[0])):
                if best is None or _score(found[0]) < _score(best[0]):
                    best = found
        if best is None:
            return None
        # Out of moves (or the next cell failed) with the minimum still on an inner side of its
        # cell: that minimum is not found, so the offset and the ratio are not determined.
        if on_inner_wall(*best):
            pinned.add(id(best[0]))
        return best[0]

    def on_inner_wall(result: FitResult, boxes: Mapping[str, Bounds]) -> bool:
        for name, grid in (("band_offset_k", offsets), ("mass_ratio", ratios)):
            box = boxes.get(name)
            if box is None:
                continue
            value = result.parameters[name]
            tolerance = 1e-6 * max(abs(box.lower), abs(box.upper), 1.0)
            inner = [g for g in grid if g not in (min(grid), max(grid))]
            if any(
                abs(value - side) <= tolerance and side in inner for side in (box.lower, box.upper)
            ):
                return True
        return False

    iteration = 0
    began = time.perf_counter()

    grid_points = 0

    def report(result: FitResult, score: float, kind: str = "grid") -> None:
        nonlocal iteration, grid_points
        iteration += 1
        if kind == "grid":
            grid_points += 1
            kind = f"grid {grid_points}"
        if on_iteration is not None:
            # One event per fit (band 2 far away, each grid point, each refined minimum), with
            # the S (+ R_H) score that chooses band 2. It has no solver stage, and `start` names
            # the fit ("far", "grid <n>" or "refined"), so each event is a jump, not a step.
            point = (
                f"{kind} {result.parameters['band_offset_k'] / K_PER_EV:.3f} eV"
                f" x {result.parameters['mass_ratio']:.3g}"
            )
            on_iteration(
                IterationUpdate(
                    iteration,
                    dict(result.parameters),
                    score,
                    None,
                    time.perf_counter() - began,
                    point,
                )
            )

    # 1. Band 2 far away: the one-band model inside DPB.
    far_offset = request.start["band_offset_k"] if held_offset else far
    far_ratio = request.start["mass_ratio"] if held_ratio else 1.0
    band2_major, edge = _majority(configuration, n_type, far_offset)
    start = dict(request.start) | {"band_offset_k": far_offset, "mass_ratio": far_ratio}
    step_e = abs(request.start.get("fermi_energy", 100.0)) or 100.0
    start["fermi_energy"] = edge + (step_e if n_type else -step_e)
    far_fit = run(start, None)
    far_score = _score(far_fit)
    report(far_fit, far_score, "far")
    depth = far_fit.parameters["fermi_energy"] - edge
    mass_dos = far_fit.parameters.get("m1", 1.0) * (
        (n2 ** (2 / 3)) * far_ratio if band2_major else n1 ** (2 / 3)
    )
    # Each grid point starts from the far fit's E_F depth and majority mass. A far fit that ends
    # on a bound of E_F or m1 (one band cannot follow S, e.g. bipolar S) may say nothing about
    # either, so the points then also start from the request's own E_F depth and majority mass,
    # and each point keeps the lower χ² of S (+ R_H). The far fit still competes as "band 2 not
    # needed".
    seeds: list[tuple[Mapping[str, float], float, float]] = [(far_fit.parameters, depth, mass_dos)]
    far_on_bound = bool({"fermi_energy", "m1"} & set(far_fit.at_bounds))
    if far_on_bound:
        own_offset = request.start.get("band_offset_k", far_offset)
        own_ratio = request.start.get("mass_ratio", far_ratio)
        own_major, own_edge = _majority(configuration, n_type, own_offset)
        # The start's own depth past the majority edge; a start on the other side (which would
        # leave the majority band empty at every grid point) takes the far fit's start depth.
        side = 1.0 if n_type else -1.0
        own_depth = side * (request.start.get("fermi_energy", own_edge + side * step_e) - own_edge)
        seeds.append(
            (
                dict(far_fit.parameters) | dict(request.start),
                side * (own_depth if own_depth > 0 else step_e),
                request.start.get("m1", 1.0)
                * ((n2 ** (2 / 3)) * own_ratio if own_major else n1 ** (2 / 3)),
            )
        )

    # 2. The grid: a coarse pass, then every neighbour of a point inside the χ² window, until
    # no point inside it has a neighbour left to try. Where the window is one connected region,
    # that finds the same choice and window as the full grid at about half its cost. With the
    # far fit on a bound, the whole grid (below).
    quantities: tuple[Quantity, ...] = tuple(
        q for q in ("seebeck", "hall") if q in request.measurements
    )
    dof = max(_points_of(request, quantities) - 4, 1)
    rows: list[tuple[float, float, float, FitResult]] = []

    def evaluate(i: int, j: int) -> float:
        offset, ratio = offsets[i], ratios[j]
        band2_major, edge = _majority(configuration, n_type, offset)
        found: FitResult | None = None
        for base, seed_depth, seed_mass in seeds:
            start = dict(base) | {"band_offset_k": offset, "mass_ratio": ratio}
            start["fermi_energy"] = edge + seed_depth
            if fitted_m1:
                m1 = seed_mass / (n2 ** (2 / 3) * ratio if band2_major else n1 ** (2 / 3))
                lo, hi = request.bounds["m1"].lower, request.bounds["m1"].upper
                start["m1"] = float(np.clip(m1, lo * 1.01, hi * 0.99))
            fb = request.bounds.get("fermi_energy")
            if fb is not None:
                start["fermi_energy"] = float(
                    np.clip(start["fermi_energy"], fb.lower + 1.0, fb.upper - 1.0)
                )
            try:
                result = run(start, POINT_STARTS)
            except ValueError:  # a start the model refuses, e.g. same-type bands left empty
                continue
            if found is None or _score(result) < _score(found):
                found = result
        if found is None:
            return math.inf
        score = _score(found)
        if math.isfinite(score):
            report(found, score)
            rows.append((offset, ratio, score, found))
        return score

    # With the far fit on a bound, one band is far from S, and no grid point's χ² says yet where
    # a narrow band 2 valley between the coarse points lies: the whole grid is visited (a rule
    # of thumb, fixed before the data are seen).
    by_point = adaptive_grid(len(offsets), len(ratios), evaluate, dof, full=far_on_bound)

    # 3. Refine the best grid valleys (local minima among their evaluated neighbours, within the
    # explored window) between their grid neighbours, with the offset and the ratio free and more
    # starts; the lowest χ² of S (+ R_H), grid point or refined, is the choice.
    best = min(rows, key=lambda r: r[2]) if rows else None
    refined_best: FitResult | None = None
    refined_count = 0
    if best is not None:
        index = {(offsets.index(r[0]), ratios.index(r[1])): r for r in rows}
        valleys = [index[point] for point in grid_valleys(by_point, dof)]
        for valley in valleys:
            refined = refine(valley[3], valley[0], valley[1])
            if refined is None or not math.isfinite(_score(refined)):
                continue
            refined_count += 1
            report(refined, _score(refined), "refined")
            if refined_best is None or _score(refined) < _score(refined_best):
                refined_best = refined
        # A refined minimum below every grid point may lie in a cell whose grid corners the
        # search never visited (after a move): visit them, so that the χ² window of step 5 is
        # bracketed by evaluated points, not assumed.
        if refined_best is not None and _score(refined_best) <= best[2]:
            corners = [
                (i, j)
                for i in _bracket(offsets, refined_best.parameters["band_offset_k"])
                for j in _bracket(ratios, refined_best.parameters["mass_ratio"])
                if (i, j) not in by_point
            ]
            for i, j in corners:
                score = evaluate(i, j)
                by_point[(i, j)] = score if math.isfinite(score) else math.inf
            best = min(rows, key=lambda r: r[2])
    # 4. Keep band 2 only if it pays for itself.
    best_score = best[2] if best is not None else math.inf
    if refined_best is not None and _score(refined_best) <= best_score:
        best_fit, best_score = refined_best, _score(refined_best)
    else:
        best_fit = best[3] if best is not None else far_fit
    # BIC's 3 ln N, on the same χ² scale as the window: when χ²/ν > 1 the misfit inflates every
    # Δχ², so the threshold grows with it (quasi-likelihood), as the window of step 5 does. With
    # N ≥ 4 points the threshold is then wider than the window, so a far fit as good as the
    # choice can never be called worse.
    scale = max(1.0, best_score / dof) if math.isfinite(best_score) else 1.0
    threshold = 3 * math.log(max(_points_of(request, quantities), 2)) * scale
    keep = best is not None and best_score < far_score - threshold
    chosen = best_fit if keep else far_fit
    chosen_score = best_score if keep else far_score
    held_out = {n for n in ("band_offset_k", "mass_ratio") if n not in request.held}
    window_ranges: dict[str, tuple[float, float]] = {}
    window_open: dict[str, tuple[bool, bool]] = {}
    if keep and best is not None:
        window = _window(chosen_score, dof)
        near = [r for r in rows if r[2] <= window]
        # The choice itself counts too: a refined point can lie below every grid point's window.
        found = {
            "band_offset_k": [r[0] for r in near] + [chosen.parameters["band_offset_k"]],
            "mass_ratio": [r[1] for r in near] + [chosen.parameters["mass_ratio"]],
        }
        bracketed = True
        for name, grid in (("band_offset_k", offsets), ("mass_ratio", ratios)):
            if name not in held_out:
                continue
            window_ranges[name], window_open[name], inside = grid_window(grid, found[name])
            bracketed &= inside
        statuses = dict(chosen.parameter_status)
        # A window that reaches an edge of the grid in either parameter leaves the minimum
        # unbracketed, and the other parameter's value is then only conditional on the edge.
        bracketed &= id(chosen) not in pinned
        for name in held_out:
            statuses[name] = "estimated" if bracketed else "not_determined"
        message = chosen.message
    else:
        statuses = dict(chosen.parameter_status)
        # The grid held the offset and the ratio, not the user: neither is known.
        for name in held_out:
            statuses[name] = "not_determined"
        for name in ("B", "G"):
            if name in statuses and statuses[name] not in ("fixed", "held"):
                statuses[name] = "not_determined"
        message = _band_2_not_needed(quantities)
    determined = keep and all(statuses.get(n) == "estimated" for n in held_out)
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    diagnostics = chosen.diagnostics
    if diagnostics is not None:
        nested_grid = NestedGrid(
            points=len(rows),
            refined=refined_count,
            band_2_kept=keep,
            chi2_far=far_score,
            chi2_chosen=chosen_score,
            chi2_threshold=threshold,
            searched={
                name: (float(min(values)), float(max(values)))
                for name, values in (("band_offset_k", offsets), ("mass_ratio", ratios))
                if name in held_out
            },
            window=window_ranges,
            window_open=window_open,
            elapsed_s=time.perf_counter() - began,
        )
        engine = diagnostics.engine
        if engine is not None:
            engine = dataclasses.replace(
                engine,
                band_parameters_from="nested",
                conditional_on=tuple(dict.fromkeys((*sorted(held_out), *engine.conditional_on))),
                nested=nested_grid,
            )
        diagnostics = dataclasses.replace(
            diagnostics,
            engine=engine,
            termination=(
                f"nested grid of {len(rows)} band 2 layouts, chosen by the χ² of"
                f" {_chosen_by(quantities)}"
                f" ({'band 2 kept' if keep else 'band 2 not needed'})"
                + (
                    "; grid points also started from the start values, as the far fit ended"
                    " on a bound of E_F or m1"
                    if far_on_bound
                    else ""
                )
                + "; at the choice: "
                + diagnostics.termination
            ),
        )
    return dataclasses.replace(
        chosen,
        status=status,
        message=message,
        held=tuple(h for h in chosen.held if h not in held_out),
        at_bounds=tuple(a for a in chosen.at_bounds if a not in held_out),
        parameter_status=statuses,
        diagnostics=diagnostics,
    )


__all__ = ["NESTED_MODES", "NESTED_REFUSAL", "fit_nested"]

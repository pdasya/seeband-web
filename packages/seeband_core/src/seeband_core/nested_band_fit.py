"""Nested explicit DPB fit: one band first, then a grid over the second band (experimental).

On published samples the two-step multistart often ends at a mass ratio bound, or with the bands
of a semiconductor overlapping, while reporting the band layout as determined. This replaces that
search only: band 2 is first put `FAR_EV` away (the single-band model inside DPB), then its offset
and mass ratio are set on a grid with the two-step fit at each point and the best valleys refined.
A far fit at a bound of E_F or m1 says nothing about either, so the points then also start from
the request's own E_F depth and mass, and the whole grid is visited.

S (and R_H) choose the band layout, ρ only the scattering. Band 2 is kept only if it lowers that χ²
below the far fit's by more than 3 ln N (BIC for the offset, the ratio and B) times
max(1, χ²/ν), the scale of the χ² window. The offset and ratio are `not_determined` when that
window reaches an edge of the grid: the minimum is then not bracketed.

A held E_F(0) or μ(300 K) is fitted without the grid (`fit_off_grid`).
"""

import dataclasses
import math
import time
from collections.abc import Collection, Mapping

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_composition import DISTANT_BAND_REACH
from seeband_core.carrier_type import carrier_type_from_seebeck
from seeband_core.explicit_transport import (
    density_at_potential,
    independent_explicit_potentials,
)
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    Bounds,
    ExplicitBands,
    FitDiagnostics,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    NestedGrid,
    ParameterStatus,
    Quantity,
)
from seeband_core.nested_grid import (
    EXPLORE_WIDTHS,
    FAR_EV,
    FAR_LEVEL_EV,
    GAPS_EV,
    K_PER_EV,
    POINT_BUDGET_S,
    POINT_STARTS,
    RATIOS,
    REFINE_MOVES,
    REFINE_STARTS,
    REFINED_VALLEYS,
    SHIFTS_EV,
    BandFit,
    adaptive_grid,
    fit_off_grid,
    grid_score,
    grid_valleys,
    grid_window,
    held_level,
    points_of,
    score_window,
)

NESTED_MODES = ("dpb_s_rho", "dpb_s_rho_rh")
NESTED_REFUSAL = (
    "A nested band fit needs an explicit DPB S + ρ or S + ρ + R_H fit with the Fermi energy or the"
    " chemical potential at 300 K on"
    " fit-engine-v1"
)


# Without the one-band fit, nothing says whether band 2 is needed.
FAR_OUT_OF_BOUNDS = (
    "The bounds of the chemical potential at 300 K leave out the fit of one band that the grid is"
    " compared with"
)


def _chosen_by(quantities: tuple[Quantity, ...]) -> str:
    return "S and R_H" if "hall" in quantities else "S"


def _band_2_not_needed(quantities: tuple[Quantity, ...]) -> str:
    return f"Band 2 does not lower the χ² of {_chosen_by(quantities)} enough to be kept"


def _points(configuration: str) -> tuple[list[float], float]:
    """Band 2 offsets on the grid and the far offset, K, in the explicit parameterization."""
    if configuration == "vb_cb":
        return [g * K_PER_EV for g in GAPS_EV], FAR_EV * K_PER_EV
    deeper = -1.0 if configuration == "vb_vb" else 1.0
    return [deeper * d * K_PER_EV for d in SHIFTS_EV], deeper * FAR_EV * K_PER_EV


def _far_at_every_temperature(request: FitRequest, bands: ExplicitBands, far: float) -> float:
    """The far offset at 300 K, K, moved further out where a band offset slope would otherwise
    bring band 2 within `DISTANT_BAND_REACH`·T of band 1's edge at a measured temperature."""
    if bands.band_offset_slope_ev_per_k == 0:
        return far
    side = math.copysign(1.0, far)
    t = np.concatenate([np.asarray(m.temperature_k, float) for m in request.measurements.values()])
    needed = float(np.max(DISTANT_BAND_REACH * t - side * bands.band_offset_shift_k(t)))
    return side * max(abs(far), needed)


def _majority(configuration: str, n_type: bool, offset: float) -> tuple[bool, float]:
    """Whether band 2 holds the majority carriers, and the majority band edge, K."""
    if configuration == "vb_cb":
        return n_type, offset if n_type else 0.0
    if configuration == "cb_cb":
        return offset < 0, min(0.0, offset)
    return offset > 0, max(0.0, offset)


def held_inside(
    bounds: Mapping[str, Bounds], held: Collection[str], start: Mapping[str, float]
) -> dict[str, Bounds]:
    """The bounds of a fit that holds `held`. A held value keeps bounds that contain it: without
    them it is checked against the mode's default bounds, which the user may have widened. One
    outside them (a band placed far away) goes without."""
    return {k: b for k, b in bounds.items() if k not in held or b.lower <= start[k] <= b.upper}


def _inside(request: FitRequest, name: str, value: float) -> bool:
    b = request.bounds.get(name)
    return b is None or b.lower <= value <= b.upper


def _clipped(value: float, low: float, high: float) -> float:
    """`value` within `low` and `high`, bounds already moved inwards; their middle where the box is
    too narrow for that and they have crossed."""
    return (low + high) / 2 if low > high else float(np.clip(value, low, high))


def _bracket(grid: list[float], value: float) -> list[int]:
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


def fit_nested(
    request: FitRequest,
    mode_id: str,
    two_step: BandFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    bands = request.explicit_bands
    if (
        mode_id not in NESTED_MODES
        or request.algorithm != "fit-engine-v1"
        or bands is None
        or bands.filling_parameter is None
    ):
        raise ValueError(NESTED_REFUSAL)
    held = held_level(request)
    if held is not None:
        return fit_off_grid(request, held, two_step, on_iteration)
    nested = _NestedDpbRun(request, bands, two_step, on_iteration)
    if nested.far_type_out_of_bounds():
        return fit_off_grid(request, FAR_OUT_OF_BOUNDS, two_step, on_iteration)

    # 1. Band 2 far away: the one-band model inside DPB.
    far_fit, far_score, far_on_bound = nested.far_fit()

    # 2. The grid, adaptively; with the far fit on a bound, the whole grid (below).
    quantities: tuple[Quantity, ...] = tuple(
        q for q in ("seebeck", "hall") if q in request.measurements
    )
    dof = max(points_of(request, quantities) - 4, 1)
    # With the far fit on a bound, one band is far from S, and no grid point's χ² says yet where
    # a narrow band 2 valley between the coarse points lies: the whole grid is visited (a rule
    # of thumb, fixed before the data are seen).
    by_point = adaptive_grid(
        len(nested.offsets), len(nested.ratios), nested.evaluate, dof, full=far_on_bound
    )

    # 3. Refine the best grid valleys; the lowest χ² of S (+ R_H), grid point or refined, is the
    # choice.
    best, refined_best, refined_count = nested.refine_valleys(by_point, dof)
    # 4. Keep band 2 only if it pays for itself.
    best_score = best[2] if best is not None else math.inf
    if refined_best is not None and grid_score(refined_best) <= best_score:
        best_fit, best_score = refined_best, grid_score(refined_best)
    else:
        best_fit = best[3] if best is not None else far_fit
    # BIC's 3 ln N, on the same χ² scale as the window: when χ²/ν > 1 the misfit inflates every
    # Δχ², so the threshold grows with it (quasi-likelihood), as the window of step 5 does. With
    # N ≥ 4 points the threshold is then wider than the window, so a far fit as good as the
    # choice can never be called worse.
    scale = max(1.0, best_score / dof) if math.isfinite(best_score) else 1.0
    threshold = 3 * math.log(max(points_of(request, quantities), 2)) * scale
    keep = best is not None and best_score < far_score - threshold
    chosen = best_fit if keep else far_fit
    chosen_score = best_score if keep else far_score
    held_out = {n for n in ("band_offset_k", "mass_ratio") if n not in request.held}
    # 5. The χ² window of the choice over the grid, and the statuses it gives.
    statuses, message, window_ranges, window_open = nested.window_statuses(
        chosen, chosen_score, keep and best is not None, held_out, dof, quantities
    )
    determined = keep and all(statuses.get(n) == "estimated" for n in held_out)
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    diagnostics = chosen.diagnostics
    if diagnostics is not None:
        diagnostics = _nested_diagnostics(
            diagnostics,
            NestedGrid(
                points=len(nested.rows),
                refined=refined_count,
                band_2_kept=keep,
                chi2_far=far_score,
                chi2_chosen=chosen_score,
                chi2_threshold=threshold,
                searched={
                    name: (float(min(values)), float(max(values)))
                    for name, values in (
                        ("band_offset_k", nested.offsets),
                        ("mass_ratio", nested.ratios),
                    )
                    if name in held_out
                },
                window=window_ranges,
                window_open=window_open,
                elapsed_s=time.perf_counter() - nested.began,
            ),
            held_out,
            quantities,
            keep,
            far_on_bound,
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


def _majority_n_type(request: FitRequest, bands: ExplicitBands) -> bool:
    """Whether the majority carriers are electrons, as the engine pins the type: the user's, else
    the coolest lobe of S (`carrier_type_from_seebeck`, not for interpolated S), else the median
    sign of S. Two bands of one type hold carriers of that type only, whatever the sign of S."""
    configuration = bands.band_configuration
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
    return n_type


Row = tuple[float, float, float, FitResult]


class _NestedDpbRun:
    """One nested explicit-DPB fit: its grid, the fits at its points and the refinements, with the
    counters and the feed they share."""

    def __init__(
        self,
        request: FitRequest,
        bands: ExplicitBands,
        two_step: BandFit,
        on_iteration: IterationCallback | None,
    ) -> None:
        self.request, self.two_step, self.on_iteration = request, two_step, on_iteration
        self.configuration = bands.band_configuration
        assert bands.filling_parameter is not None
        self.level = bands.filling_parameter
        self.n_type = _majority_n_type(request, bands)
        self.n1, self.n2 = request.band_1_degeneracy, request.band_2_degeneracy
        self.held_offset = "band_offset_k" in request.held
        self.held_ratio = "mass_ratio" in request.held
        offsets, self.far = _points(self.configuration)
        self.far = _far_at_every_temperature(request, bands, self.far)
        if self.held_offset:
            offsets = [request.start["band_offset_k"]]
        ratios = [request.start["mass_ratio"]] if self.held_ratio else list(RATIOS)
        self.offsets = [o for o in offsets if _inside(request, "band_offset_k", o)]
        self.ratios = [r for r in ratios if _inside(request, "mass_ratio", r)]
        self.fitted_m1 = (
            "m1" in request.start and "m1" not in request.held and "m1" in request.bounds
        )
        self.point_held = request.held | {"band_offset_k", "mass_ratio"}
        self.point_budget = min(request.budget_s or POINT_BUDGET_S, POINT_BUDGET_S)
        self.moves_left = REFINE_MOVES
        self.pinned: set[int] = set()
        self.iteration = 0
        self.began = time.perf_counter()
        self.grid_points = 0
        self.seeds: list[tuple[Mapping[str, float], float, float]] = []
        self.rows: list[Row] = []

    def run(
        self,
        start: Mapping[str, float],
        starts: int | None,
        bounds: Mapping[str, Bounds] | None = None,
    ) -> FitResult:
        request = self.request
        box = dict(request.bounds) | dict(bounds or {})
        step = dataclasses.replace(
            request,
            start=dict(start),
            held=frozenset(self.point_held),
            bounds=held_inside(box, self.point_held, start),
            band_parameters_from="seebeck",
            starts=starts,
            budget_s=self.point_budget,
        )
        # Each point solves its own μ(T) roots, so no point depends on the ones before it.
        with mm.independent_chemical_potential(), independent_explicit_potentials():
            return self.two_step(step)

    def refine_once(
        self, point: FitResult, offset: float, ratio: float
    ) -> tuple[FitResult, dict[str, Bounds]] | None:
        """The two-step fit from `point`, its offset and ratio free between the grid neighbours
        of the grid values `offset` and `ratio`, with the bounds it had."""
        request = self.request
        free = {n for n in ("band_offset_k", "mass_ratio") if n not in request.held}
        bounds = dict(request.bounds)
        boxes: dict[str, Bounds] = {}
        axes = (("band_offset_k", self.offsets, offset), ("mass_ratio", self.ratios, ratio))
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
            bounds=held_inside(bounds, held, point.parameters),
            band_parameters_from="seebeck",
            starts=REFINE_STARTS,
            budget_s=self.point_budget,
        )
        try:
            with mm.independent_chemical_potential(), independent_explicit_potentials():
                return self.two_step(step), boxes
        except ValueError:
            return None

    def refine(self, point: FitResult, offset: float, ratio: float) -> FitResult | None:
        """`refine_once` from a grid valley, followed while its minimum sits on an inner side of
        its box: the box is a grid cell, not a bound of the model, so a minimum there only says
        that the valley goes on into the next cell. The box then moves to the grid value it
        reached (the other parameter keeps its box), while `moves_left` lasts,
        and the lowest χ² of S (+ R_H) is kept."""
        centre = (offset, ratio)
        seen = {centre}
        found = self.refine_once(point, offset, ratio)
        best = found if found is not None and math.isfinite(grid_score(found[0])) else None
        while self.moves_left > 0 and found is not None and math.isfinite(grid_score(found[0])):
            result, boxes = found
            key = self.next_centre(result, boxes, centre)
            if key in seen:
                break
            seen.add(key)
            centre = key
            self.moves_left -= 1
            found = self.refine_once(result, *key)
            if found is not None and math.isfinite(grid_score(found[0])):
                if best is None or grid_score(found[0]) < grid_score(best[0]):
                    best = found
        if best is None:
            return None
        # Out of moves (or the next cell failed) with the minimum still on an inner side of its
        # cell: that minimum is not found, so the offset and the ratio are not determined.
        if self.on_inner_wall(*best):
            self.pinned.add(id(best[0]))
        return best[0]

    def next_centre(
        self, result: FitResult, boxes: Mapping[str, Bounds], centre: tuple[float, float]
    ) -> tuple[float, float]:
        """The grid point a result moves its box to: an inner side it ended on, or `centre`."""
        moved = {"band_offset_k": centre[0], "mass_ratio": centre[1]}
        for name, grid in (("band_offset_k", self.offsets), ("mass_ratio", self.ratios)):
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
        return (moved["band_offset_k"], moved["mass_ratio"])

    def on_inner_wall(self, result: FitResult, boxes: Mapping[str, Bounds]) -> bool:
        for name, grid in (("band_offset_k", self.offsets), ("mass_ratio", self.ratios)):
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

    def report(self, result: FitResult, score: float, kind: str = "grid") -> None:
        self.iteration += 1
        if kind == "grid":
            self.grid_points += 1
            kind = f"grid {self.grid_points}"
        if self.on_iteration is not None:
            # One event per fit (band 2 far away, each grid point, each refined minimum), with
            # the S (+ R_H) score that chooses band 2. It has no solver stage, and `start` names
            # the fit ("far", "grid <n>", "candidate <n>" from the neural net or "refined"), so
            # each event is a jump, not a step. The neural net's search also says when it starts
            # to refine a minimum ("refining <n>"), when it refines a cut one again ("refining lead
            # <n>") and to check the range of the chosen one ("range <n>"), with that minimum's
            # values.
            point = (
                f"{kind} {result.parameters['band_offset_k'] / K_PER_EV:.3f} eV"
                f" x {result.parameters['mass_ratio']:.3g}"
            )
            self.on_iteration(
                IterationUpdate(
                    self.iteration,
                    dict(result.parameters),
                    score,
                    None,
                    time.perf_counter() - self.began,
                    point,
                )
            )

    def _far_bands(self) -> dict[str, float]:
        request = self.request
        return {
            "band_offset_k": request.start["band_offset_k"] if self.held_offset else self.far,
            "mass_ratio": request.start["mass_ratio"] if self.held_ratio else 1.0,
        }

    def far_type_out_of_bounds(self) -> bool:
        """Whether, with band 2 far away, no μ(300 K) within its bounds has the majority type."""
        request = self.request
        limits = request.bounds.get("mu_300_k")
        if self.level != "mu_300_k" or limits is None:
            return False
        excess = density_at_potential(
            self.configuration,
            dict(request.start) | self._far_bands(),
            limits.upper if self.n_type else limits.lower,
            REFERENCE_TEMPERATURE_K,
            self.n1,
            self.n2,
            resolve_compensation=True,
        )
        return excess <= 0 if self.n_type else excess >= 0

    def far_fit(self) -> tuple[FitResult, float, bool]:
        """Step 1: band 2 far away, the one-band model inside DPB. Its result, its score and
        whether it ended on a bound of E_F or m1; sets the grid points' seeds."""
        request, n_type, n1, n2 = self.request, self.n_type, self.n1, self.n2
        far = self._far_bands()
        far_offset, far_ratio = far["band_offset_k"], far["mass_ratio"]
        band2_major, edge = _majority(self.configuration, n_type, far_offset)
        start = dict(request.start) | far
        step_e = abs(request.start.get(self.level, 100.0)) or 100.0
        start[self.level] = edge + (step_e if n_type else -step_e)
        limits = request.bounds.get(self.level)
        if limits is not None and band2_major and not self.held_offset:
            # The level then follows band 2's placeholder, so its bounds do not apply yet.
            reach = FAR_LEVEL_EV * K_PER_EV
            limits = Bounds(min(limits.lower, edge - reach), max(limits.upper, edge + reach))
        if self.level == "mu_300_k" and limits is not None:
            # The engine clips an E_F(0) start itself, but refuses a μ(300 K) outside its bounds.
            start[self.level] = _clipped(start[self.level], limits.lower, limits.upper)
        far_fit = self.run(start, None, None if limits is None else {self.level: limits})
        far_score = grid_score(far_fit)
        self.report(far_fit, far_score, "far")
        depth = far_fit.parameters[self.level] - edge
        mass_dos = far_fit.parameters.get("m1", 1.0) * (
            (n2 ** (2 / 3)) * far_ratio if band2_major else n1 ** (2 / 3)
        )
        self.seeds = [(far_fit.parameters, depth, mass_dos)]
        far_on_bound = bool({self.level, "m1"} & set(far_fit.at_bounds))
        if far_on_bound:
            own_offset = request.start.get("band_offset_k", far_offset)
            own_ratio = request.start.get("mass_ratio", far_ratio)
            own_major, own_edge = _majority(self.configuration, n_type, own_offset)
            # The start's own depth past the majority edge; a start on the other side (which would
            # leave the majority band empty at every grid point) takes the far fit's start depth.
            side = 1.0 if n_type else -1.0
            own_depth = side * (request.start.get(self.level, own_edge + side * step_e) - own_edge)
            self.seeds.append(
                (
                    dict(far_fit.parameters) | dict(request.start),
                    side * (own_depth if own_depth > 0 else step_e),
                    request.start.get("m1", 1.0)
                    * ((n2 ** (2 / 3)) * own_ratio if own_major else n1 ** (2 / 3)),
                )
            )
        return far_fit, far_score, far_on_bound

    def evaluate(self, i: int, j: int) -> float:
        """Step 2: the grid point (i, j) from each seed, the best kept in `rows`; its score."""
        request, n1, n2 = self.request, self.n1, self.n2
        offset, ratio = self.offsets[i], self.ratios[j]
        band2_major, edge = _majority(self.configuration, self.n_type, offset)
        found: FitResult | None = None
        for base, seed_depth, seed_mass in self.seeds:
            start = dict(base) | {"band_offset_k": offset, "mass_ratio": ratio}
            start[self.level] = edge + seed_depth
            if self.fitted_m1:
                m1 = seed_mass / (n2 ** (2 / 3) * ratio if band2_major else n1 ** (2 / 3))
                lo, hi = request.bounds["m1"].lower, request.bounds["m1"].upper
                start["m1"] = _clipped(m1, lo * 1.01, hi * 0.99)
            fb = request.bounds.get(self.level)
            if fb is not None:
                start[self.level] = _clipped(start[self.level], fb.lower + 1.0, fb.upper - 1.0)
            try:
                result = self.run(start, POINT_STARTS)
            except ValueError:  # a start the model refuses, e.g. same-type bands left empty
                continue
            if found is None or grid_score(result) < grid_score(found):
                found = result
        if found is None:
            return math.inf
        score = grid_score(found)
        if math.isfinite(score):
            self.report(found, score)
            self.rows.append((offset, ratio, score, found))
        return score

    def refine_valleys(
        self, by_point: dict[tuple[int, int], float], dof: int
    ) -> tuple[Row | None, FitResult | None, int]:
        """Step 3: each of the best grid valleys refined; the best grid row, the best refined
        minimum and how many refinements gave one."""
        rows, offsets, ratios = self.rows, self.offsets, self.ratios
        best = min(rows, key=lambda r: r[2]) if rows else None
        refined_best: FitResult | None = None
        refined_count = 0
        if best is not None:
            index = {(offsets.index(r[0]), ratios.index(r[1])): r for r in rows}
            valleys = grid_valleys(by_point, dof)
            for valley in (index[point] for point in valleys):
                refined = self.refine(valley[3], valley[0], valley[1])
                if refined is None or not math.isfinite(grid_score(refined)):
                    continue
                refined_count += 1
                self.report(refined, grid_score(refined), "refined")
                if refined_best is None or grid_score(refined) < grid_score(refined_best):
                    refined_best = refined
            if refined_best is None or grid_score(refined_best) > best[2]:
                others = {p: r for p, r in index.items() if p not in valleys}
                found, count = self.refine_next_points(by_point, others, best[2], dof)
                refined_count += count
                refined_best = refined_best if found is None else found
            # A refined minimum below every grid point may lie in a cell whose grid corners the
            # search never visited (after a move): visit them, so that the χ² window of step 5 is
            # bracketed by evaluated points, not assumed.
            if refined_best is not None and grid_score(refined_best) <= best[2]:
                corners = [
                    (i, j)
                    for i in _bracket(offsets, refined_best.parameters["band_offset_k"])
                    for j in _bracket(ratios, refined_best.parameters["mass_ratio"])
                    if (i, j) not in by_point
                ]
                for i, j in corners:
                    score = self.evaluate(i, j)
                    by_point[(i, j)] = score if math.isfinite(score) else math.inf
                best = min(rows, key=lambda r: r[2])
        return best, refined_best, refined_count

    def refine_next_points(
        self,
        by_point: Mapping[tuple[int, int], float],
        others: Mapping[tuple[int, int], Row],
        best_score: float,
        dof: int,
    ) -> tuple[FitResult | None, int]:
        """The first refinement of `others`, the best grid points first, to end below the best
        grid point, and how many gave a minimum.

        A refinement can end above its own grid point: its S step takes B as 1, and the point may
        rest on a B far from it. The minimum can then be next to a neighbour that is no valley."""
        near = [p for p in others if by_point[p] <= score_window(best_score, dof, EXPLORE_WIDTHS)]
        count = 0
        for point in sorted(near, key=lambda p: by_point[p])[:REFINED_VALLEYS]:
            offset, ratio, _, result = others[point]
            self.moves_left = REFINE_MOVES
            refined = self.refine(result, offset, ratio)
            if refined is None or not math.isfinite(grid_score(refined)):
                continue
            count += 1
            self.report(refined, grid_score(refined), "refined")
            if grid_score(refined) < best_score:
                return refined, count
        return None, count

    def window_statuses(
        self,
        chosen: FitResult,
        chosen_score: float,
        kept: bool,
        held_out: set[str],
        dof: int,
        quantities: tuple[Quantity, ...],
    ) -> tuple[
        dict[str, ParameterStatus],
        str | None,
        dict[str, tuple[float, float]],
        dict[str, tuple[bool, bool]],
    ]:
        """Step 5: the statuses and message of the choice, with the range and open ends of each
        grid parameter's χ² window where band 2 is kept."""
        window_ranges: dict[str, tuple[float, float]] = {}
        window_open: dict[str, tuple[bool, bool]] = {}
        if kept:
            window = score_window(chosen_score, dof)
            near = [r for r in self.rows if r[2] <= window]
            # The choice itself counts too: a refined point can lie below every grid point's
            # window.
            found = {
                "band_offset_k": [r[0] for r in near] + [chosen.parameters["band_offset_k"]],
                "mass_ratio": [r[1] for r in near] + [chosen.parameters["mass_ratio"]],
            }
            bracketed = True
            for name, grid in (("band_offset_k", self.offsets), ("mass_ratio", self.ratios)):
                if name not in held_out:
                    continue
                window_ranges[name], window_open[name], inside = grid_window(grid, found[name])
                bracketed &= inside
            statuses = dict(chosen.parameter_status)
            # A window that reaches an edge of the grid in either parameter leaves the minimum
            # unbracketed, and the other parameter's value is then only conditional on the edge.
            bracketed &= id(chosen) not in self.pinned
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
        return statuses, message, window_ranges, window_open


def _nested_diagnostics(
    diagnostics: FitDiagnostics,
    nested_grid: NestedGrid,
    held_out: set[str],
    quantities: tuple[Quantity, ...],
    keep: bool,
    far_on_bound: bool,
) -> FitDiagnostics:
    """The choice's diagnostics, with the grid in its engine report and termination."""
    engine = diagnostics.engine
    if engine is not None:
        engine = dataclasses.replace(
            engine,
            band_parameters_from="nested",
            conditional_on=tuple(dict.fromkeys((*sorted(held_out), *engine.conditional_on))),
            nested=nested_grid,
        )
    return dataclasses.replace(
        diagnostics,
        engine=engine,
        termination=(
            f"nested grid of {nested_grid.points} band 2 layouts, chosen by the"
            f" χ² of {_chosen_by(quantities)}"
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


__all__ = ["NESTED_MODES", "NESTED_REFUSAL", "fit_nested"]

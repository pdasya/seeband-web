"""Nested TPB fit: one band first, then each other band on a grid, one at a time.

The nested explicit DPB fit (`nested_band_fit`) chooses band 2 on a grid of offsets and mass
ratios instead of a multistart from S alone. TPB has two bands besides its reference, so a full
grid would be the square of DPB's. This fit grids one band at a time, with the same grids, rules
and inner fit (`two_step_fit` at each point) as DPB:

1. The anchor is the band nearest the gap of the majority carrier type (the user's band order
   need not put it first; band 1 stays the parameters' energy zero). The two other bands are put
   far away (`FAR_EV` on their empty side of the anchor), which is the single-band model inside
   TPB, and the two-step fit finds E_F, m₁ and the scattering for it.
2. Each other band in turn is set on its grid (offset from the anchor × single-valley mass ratio to
   the anchor's, `nested_band_fit.GAPS_EV` for a band of the other type, `SHIFTS_EV` for one of the
   anchor's type, `RATIOS`) with the third band far away, searched adaptively and its best grid
   valleys refined between grid neighbours, as in DPB. These are two DPB searches; the band whose
   choice has the lower χ² of S (and R_H) is the first band added. It is kept only if it lowers
   that χ² below the single-band fit's by more than 3 ln N times max(1, χ²/ν), as in DPB.
3. With the first band held at its choice, the remaining band is searched on its grid the same
   way, and its best valleys are refined with both bands' offsets and ratios free between their
   grid neighbours. It is kept only if it lowers the χ² below the two-band choice's by the same
   threshold.
4. If it is kept, the first band is searched on its grid again with the remaining band held at
   its new choice, so that the first band's χ² window is that of the three-band layout, and a
   better layout it finds is refined and taken.
5. Each kept band's offset and ratio are `estimated` when its χ² window lies inside its grid and
   `not_determined` when the window reaches an edge, as in DPB. A band that is not kept has its
   offset, ratio, weight and crossover `not_determined`, and the fit is then `not_determined`:
   the data do not need three bands.

The bands' offsets, ratios (and, for a band far away, weight and crossover) are held by the
search, not by the user, and are reported free. Grid values outside the request's bounds are
skipped. A parameter the user holds keeps its value: with the anchor as band 1, a held offset or
ratio leaves that band one grid point. When the anchor is not band 1, an offset or ratio the user
holds ties the two other bands together, which this search does not do; that request is fitted in
two steps from S (`band_parameters_from` "seebeck"), as before.
"""

import dataclasses
import itertools
import math
import time
from collections.abc import Callable, Mapping

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_engine_fit import carrier_type_from_seebeck
from seeband_core.model_interface import (
    Bounds,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    NestedGrid,
    Quantity,
)
from seeband_core.nested_band_fit import (
    FAR_EV,
    GAPS_EV,
    K_PER_EV,
    POINT_BUDGET_S,
    POINT_STARTS,
    RATIOS,
    REFINE_STARTS,
    SHIFTS_EV,
    _points_of,
    _score,
    _window,
    adaptive_grid,
    grid_valleys,
    grid_window,
)

NESTED_THREE_BAND_MODES = ("tpb_s_rho", "tpb_s_rho_rh")
NESTED_THREE_BAND_REFUSAL = "A nested TPB fit needs an S + ρ or S + ρ + R_H fit on fit-engine-v1"
BANDS = 3
TwoStepFit = Callable[[FitRequest], FitResult]
# A layout in the anchor's frame: each band's edge from the anchor's, K, and its single-valley mass
# over the anchor's; the anchor is (0, 1).
Layout = dict[int, tuple[float, float]]
# Grid rows: a band's edge from the anchor, K, its ratio, the χ² of S (+ R_H) and the fit.
Rows = list[tuple[float, float, float, FitResult]]


def _offset(band: int) -> str:
    return f"b{band + 1}.edge_offset_k"


def _ratio(band: int) -> str:
    return f"b{band + 1}.mass_ratio"


def _band_names(band: int) -> tuple[str, ...]:
    """The parameters that place a band (0-based) other than band 1."""
    return (_offset(band), _ratio(band))


def _chosen_by(quantities: tuple[Quantity, ...]) -> str:
    return "S and R_H" if "hall" in quantities else "S"


@dataclasses.dataclass(frozen=True)
class _Frame:
    """The anchor band and how a layout in its frame maps to TPB's parameters (band 1 = zero)."""

    types: tuple[str, ...]
    anchor: int
    n_type: bool

    @property
    def others(self) -> tuple[int, int]:
        a, b = (j for j in range(BANDS) if j != self.anchor)
        return a, b

    def side(self, band: int) -> float:
        """+1 for a conduction band, −1 for a valence band: the way its empty side lies."""
        return 1.0 if self.types[band] == "cb" else -1.0

    def grid(self, band: int) -> list[float]:
        """The band's edges from the anchor on its grid, K."""
        if self.types[band] == self.types[self.anchor]:
            # Deeper into its own band is down for a VB, up for a CB.
            return [self.side(band) * d * K_PER_EV for d in SHIFTS_EV]
        return [self.side(band) * g * K_PER_EV for g in GAPS_EV]

    def far(self, band: int) -> float:
        return self.side(band) * FAR_EV * K_PER_EV

    def majority_edge(self, layout: Layout) -> float:
        """The edge of the majority type nearest the gap, K from the anchor."""
        kind = "cb" if self.n_type else "vb"
        edges = [layout[j][0] for j in range(BANDS) if self.types[j] == kind]
        if not edges:
            return 0.0
        return min(edges) if self.n_type else max(edges)

    def to_parameters(self, layout: Layout, fermi_k: float) -> dict[str, float]:
        """TPB's E_F, offsets and mass ratios of a layout with E_F from the anchor, K."""
        e1, m1 = layout[0]
        values = {"fermi_energy": fermi_k - e1}
        for j in (1, 2):
            values[_offset(j)] = layout[j][0] - e1
            values[_ratio(j)] = layout[j][1] / m1
        return values

    def from_parameters(self, values: Mapping[str, float]) -> tuple[Layout, float]:
        """The layout and E_F from the anchor of TPB parameters."""
        edges = [0.0, float(values[_offset(1)]), float(values[_offset(2)])]
        ratios = [1.0, float(values[_ratio(1)]), float(values[_ratio(2)])]
        a = self.anchor
        layout = {j: (edges[j] - edges[a], ratios[j] / ratios[a]) for j in range(BANDS)}
        return layout, float(values["fermi_energy"]) - edges[a]

    def anchor_mass(self, values: Mapping[str, float]) -> float:
        """The anchor's single-valley mass, mₑ."""
        if self.anchor == 0:
            return float(values["b1.mass_me"])
        return float(values["b1.mass_me"]) * float(values[_ratio(self.anchor)])


def fit_nested_three_bands(
    request: FitRequest,
    mode_id: str,
    two_step: TwoStepFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """Fit a TPB S + ρ (+ R_H) request as described in the module docstring.

    `two_step` runs one two-step fit (`band_parameters_from` "seebeck") of a request."""
    structure = request.band_structure
    if (
        mode_id not in NESTED_THREE_BAND_MODES
        or request.algorithm != "fit-engine-v1"
        or structure is None
        or len(structure.types) != BANDS
    ):
        raise ValueError(NESTED_THREE_BAND_REFUSAL)
    measured = request.measurements["seebeck"]
    counted = (request.measured_points or {}).get("seebeck")
    carrier = None
    if counted is None or counted >= len(measured.values):
        carrier = carrier_type_from_seebeck(measured.temperature_k, measured.values)
    if carrier is None:
        n_type = float(np.median(np.asarray(measured.values, float))) < 0
    else:
        n_type = carrier == "n"
    types = tuple(structure.types)
    kind = "cb" if n_type else "vb"
    # The anchor: band 1 when it is of the majority type, as its offsets and ratios are then the
    # parameters themselves; else the band of that type nearest the gap at the start; else band 1.
    of_kind = [j for j in range(BANDS) if types[j] == kind]
    anchor = 0
    if of_kind and 0 not in of_kind:
        layout0, _ = _Frame(types, 0, n_type).from_parameters(request.start)
        side = 1.0 if n_type else -1.0
        anchor = min(of_kind, key=lambda j: (side * layout0[j][0], j))
    frame = _Frame(types, anchor, n_type)
    structural = {n for j in (1, 2) for n in _band_names(j)}
    held_structural = structural & set(request.held)
    if anchor != 0 and held_structural:
        fallback = dataclasses.replace(request, band_parameters_from="seebeck")
        return two_step(fallback)

    held_m1 = "b1.mass_me" in request.held or "b1.mass_me" not in request.bounds
    quantities: tuple[Quantity, ...] = tuple(
        q for q in ("seebeck", "hall") if q in request.measurements
    )
    n_points = _points_of(request, quantities)
    point_budget = min(request.budget_s or POINT_BUDGET_S, POINT_BUDGET_S)
    began = time.perf_counter()
    iteration = 0
    counts = {"points": 0, "refined": 0}

    def inside(name: str, value: float) -> bool:
        b = request.bounds.get(name)
        return b is None or b.lower <= value <= b.upper

    def clip(name: str, value: float) -> float:
        b = request.bounds.get(name)
        if b is None:
            return value
        span = b.upper - b.lower
        return float(np.clip(value, b.lower + 1e-6 * span, b.upper - 1e-6 * span))

    def grids(band: int) -> tuple[list[float], list[float]]:
        """The band's grid of edges and of ratios, within the bounds and the user's holds."""
        edges, ratios = frame.grid(band), list(RATIOS)
        if anchor == 0:
            if _offset(band) in request.held:
                edges = [float(request.start[_offset(band)])]
            if _ratio(band) in request.held:
                ratios = [float(request.start[_ratio(band)])]
            edges = [e for e in edges if inside(_offset(band), e)]
            ratios = [r for r in ratios if inside(_ratio(band), r)]
        return edges, ratios

    def far_layout() -> Layout:
        layout: Layout = {anchor: (0.0, 1.0)}
        for j in frame.others:
            layout[j] = (frame.far(j), 1.0)
            if anchor == 0 and _offset(j) in request.held:
                layout[j] = (float(request.start[_offset(j)]), layout[j][1])
            if anchor == 0 and _ratio(j) in request.held:
                layout[j] = (layout[j][0], float(request.start[_ratio(j)]))
        return layout

    def far_held(band: int) -> set[str]:
        """What a far band holds beyond its place: its weight and crossover, which the data cannot
        see. Band 1 has neither: when it is far, the anchor's weight is held instead, as only its
        product with A is seen."""
        own = band if band != 0 else anchor
        names = {f"b{own + 1}.weight", f"b{band + 1}.crossover_ratio"}
        return {n for n in names if n in request.bounds}

    def values_at(
        base: Mapping[str, float], layout: Layout, depth: float, m_anchor: float
    ) -> dict[str, float]:
        """Start values: the base fit's, with this layout, E_F at the base's depth into the
        majority edge and (when m₁ is fitted) the anchor's mass kept."""
        values = dict(request.start) | dict(base)
        fermi = frame.majority_edge(layout) + depth
        values |= frame.to_parameters(layout, fermi)
        if not held_m1:
            values["b1.mass_me"] = clip("b1.mass_me", m_anchor * layout[0][1])
        else:
            values["b1.mass_me"] = float(request.start["b1.mass_me"])
        return values

    def run(
        values: Mapping[str, float],
        held: set[str],
        starts: int | None,
        bounds: Mapping[str, Bounds] | None = None,
    ) -> FitResult:
        all_held = set(request.held) | held
        box = dict(request.bounds) | dict(bounds or {})
        start = dict(values)
        for name, b in box.items():
            if name not in all_held and name in start:
                start[name] = float(np.clip(start[name], b.lower, b.upper))
        step = dataclasses.replace(
            request,
            start=start,
            held=frozenset(all_held),
            bounds={k: v for k, v in box.items() if k not in all_held},
            band_parameters_from="seebeck",
            starts=starts,
            budget_s=point_budget,
        )
        # Each point solves its own μ(T) roots, so no point depends on the ones before it.
        with mm.independent_chemical_potential():
            return two_step(step)

    def report(result: FitResult, score: float, label: str) -> None:
        nonlocal iteration
        iteration += 1
        if on_iteration is None:
            return
        layout, _ = frame.from_parameters(result.parameters)
        where = ", ".join(
            f"band {j + 1} {layout[j][0] / K_PER_EV:.3f} eV x {layout[j][1]:.3g}"
            for j in frame.others
        )
        on_iteration(
            IterationUpdate(
                iteration,
                dict(result.parameters),
                score,
                None,
                time.perf_counter() - began,
                f"{label} {where}",
            )
        )

    # 1. Both other bands far away: the one-band model inside TPB.
    layout_far = far_layout()
    step_e = abs(float(request.start.get("fermi_energy", 100.0))) or 100.0
    far_values = dict(request.start) | frame.to_parameters(
        layout_far, frame.majority_edge(layout_far) + (step_e if n_type else -step_e)
    )
    for name in structural:
        if name not in request.held:
            far_values[name] = clip(name, far_values[name])
    far_values["fermi_energy"] = clip("fermi_energy", far_values["fermi_energy"])
    far_hold = structural | far_held(frame.others[0]) | far_held(frame.others[1])
    far_fit = run(far_values, far_hold, None)
    far_score = _score(far_fit)
    report(far_fit, far_score, "far")

    def search(
        band: int, base: FitResult, fixed: Layout, joint: int | None
    ) -> tuple[
        list[tuple[float, float, float, FitResult]], FitResult | None, list[float], list[float]
    ]:
        """Grid search of one band from `base`, the other bands at `fixed` (far bands hold their
        weight and crossover). Its best valleys are refined, `joint` (a placed band) free too.
        Returns the grid rows (edge, ratio, score, fit), the best refined fit, and the grids."""
        edges, ratios = grids(band)
        base_layout, base_fermi = frame.from_parameters(base.parameters)
        depth = base_fermi - frame.majority_edge(base_layout)
        m_anchor = frame.anchor_mass(base.parameters)
        extra = set(structural)
        for j in frame.others:
            if j != band and fixed[j][0] == frame.far(j):
                extra |= far_held(j)
        placed = sum(1 for j in frame.others if j == band or fixed[j][0] != frame.far(j))
        dof = max(n_points - 2 - 2 * placed, 1)
        rows: list[tuple[float, float, float, FitResult]] = []

        def evaluate(i: int, k: int) -> float:
            layout = dict(fixed) | {band: (edges[i], ratios[k])}
            values = values_at(base.parameters, layout, depth, m_anchor)
            if any(not inside(n, values[n]) for n in structural if n not in request.held):
                return math.inf
            values["fermi_energy"] = clip("fermi_energy", values["fermi_energy"])
            try:
                result = run(values, extra, POINT_STARTS)
            except ValueError:  # a start the model refuses
                return math.inf
            score = _score(result)
            if math.isfinite(score):
                counts["points"] += 1
                report(result, score, f"grid {counts['points']}")
                rows.append((edges[i], ratios[k], score, result))
            return score

        by_point = adaptive_grid(len(edges), len(ratios), evaluate, dof)
        index = {(edges.index(r[0]), ratios.index(r[1])): r for r in rows}
        refined_best: FitResult | None = None
        for point in grid_valleys(by_point, dof):
            row = index[point]
            boxes = {band: _neighbours(edges, ratios, row[0], row[1])}
            if joint is not None:
                j_edges, j_ratios = grids(joint)
                j_layout, _ = frame.from_parameters(row[3].parameters)
                boxes[joint] = _neighbours(j_edges, j_ratios, *j_layout[joint])
            refined = refine(row[3], boxes, extra)
            if refined is None or not math.isfinite(_score(refined)):
                continue
            counts["refined"] += 1
            report(refined, _score(refined), "refined")
            if refined_best is None or _score(refined) < _score(refined_best):
                refined_best = refined
        return rows, refined_best, edges, ratios

    def refine(
        point: FitResult,
        boxes: Mapping[int, tuple[tuple[float, float], tuple[float, float]]],
        extra: set[str],
    ) -> FitResult | None:
        """The two-step fit from a grid point with the boxed bands' offsets and ratios free within
        their grid neighbours (as a box in TPB's parameters)."""
        layout, _ = frame.from_parameters(point.parameters)
        # The parameters a boxed band moves: its own offset and ratio, or, when it is band 1 (the
        # anchor elsewhere), every offset and ratio, which are measured from band 1.
        moved = set()
        for band in boxes:
            moved |= structural if band == 0 else set(_band_names(band))
        moved -= set(request.held)
        corners = []
        axes = [(band, side) for band in boxes for side in (0, 1)]
        for choice in itertools.product((0, 1), repeat=len(axes)):
            trial = dict(layout)
            for (band, side), pick in zip(axes, choice, strict=True):
                edge, ratio = trial[band]
                span = boxes[band][side]
                if side == 0:
                    edge = span[pick]
                else:
                    ratio = span[pick]
                trial[band] = (edge, ratio)
            corners.append(frame.to_parameters(trial, 0.0))
        bounds: dict[str, Bounds] = {}
        for name in moved:
            lo = min(c[name] for c in corners)
            hi = max(c[name] for c in corners)
            outer = request.bounds.get(name)
            if outer is not None:
                lo, hi = max(lo, outer.lower), min(hi, outer.upper)
            if not lo < hi:
                continue
            bounds[name] = Bounds(lo, hi)
        if not bounds:
            return None
        held = (set(extra) - set(bounds)) | (structural - set(bounds))
        try:
            return run(dict(point.parameters), held, REFINE_STARTS, bounds)
        except ValueError:
            return None

    def best_of(rows: Rows, refined: FitResult | None) -> FitResult | None:
        if not rows:
            return refined
        grid_best: FitResult = min(rows, key=lambda r: r[2])[3]
        if refined is not None and _score(refined) <= _score(grid_best):
            return refined
        return grid_best

    # 2. Each other band on its grid with the third band far away.
    first: dict[int, tuple[Rows, FitResult | None, list[float], list[float]]] = {}
    for band in frame.others:
        first[band] = search(band, far_fit, layout_far, None)
    choices = {band: best_of(found[0], found[1]) for band, found in first.items()}
    candidates = {b: fit for b, fit in choices.items() if fit is not None}

    def threshold(score: float, placed: int) -> float:
        dof = max(n_points - 2 - 2 * placed, 1)
        scale = max(1.0, score / dof) if math.isfinite(score) else 1.0
        return 3 * math.log(max(n_points, 2)) * scale

    kept: list[int] = []
    windows: dict[int, tuple[Rows, list[float], list[float], float, int]] = {}
    chosen = far_fit
    chosen_score = far_score
    last_threshold = math.nan
    if candidates:
        band_a = min(candidates, key=lambda b: _score(candidates[b]))
        fit_a = candidates[band_a]
        score_a = _score(fit_a)
        last_threshold = threshold(score_a, 1)
        if score_a < far_score - last_threshold:
            kept.append(band_a)
            chosen, chosen_score = fit_a, score_a
            windows[band_a] = (first[band_a][0], first[band_a][2], first[band_a][3], score_a, 1)
            # 3. The remaining band on its grid, the first band held at its choice.
            band_b = next(b for b in frame.others if b != band_a)
            layout_a, _ = frame.from_parameters(fit_a.parameters)
            fixed = dict(layout_a) | {band_b: (frame.far(band_b), 1.0)}
            rows_b, refined_b, edges_b, ratios_b = search(band_b, fit_a, fixed, band_a)
            fit_b = best_of(rows_b, refined_b)
            if fit_b is not None:
                score_b = _score(fit_b)
                last_threshold = threshold(score_b, 2)
                if score_b < score_a - last_threshold:
                    kept.append(band_b)
                    chosen, chosen_score = fit_b, score_b
                    windows[band_b] = (rows_b, edges_b, ratios_b, score_b, 2)
                    # 4. The first band again, with the second at its choice.
                    layout_b, _ = frame.from_parameters(fit_b.parameters)
                    rows_a2, refined_a2, edges_a, ratios_a = search(
                        band_a, fit_b, dict(layout_b), band_b
                    )
                    fit_a2 = best_of(rows_a2, refined_a2)
                    if fit_a2 is not None and _score(fit_a2) < chosen_score:
                        chosen, chosen_score = fit_a2, _score(fit_a2)
                    windows[band_a] = (rows_a2, edges_a, ratios_a, chosen_score, 2)

    # 5. Statuses: each kept band's window on its grid; a band not kept is not known.
    statuses = dict(chosen.parameter_status)
    window_ranges: dict[str, tuple[float, float]] = {}
    window_open: dict[str, tuple[bool, bool]] = {}
    searched: dict[str, tuple[float, float]] = {}
    chosen_layout, _ = frame.from_parameters(chosen.parameters)

    def convert(
        band: int, name: str, span: tuple[float, float], opened: tuple[bool, bool]
    ) -> tuple[tuple[float, float], tuple[bool, bool]]:
        """A range of a band's edge or ratio from the anchor in TPB's parameter `name`: band 1's
        place from another anchor is that anchor's offset negated and ratio inverted; another
        band's is measured from band 1 at its chosen place."""
        lo, hi = span
        is_offset = name.endswith("edge_offset_k")
        if band == 0 and anchor != 0:
            mapped = (-hi, -lo) if is_offset else (1.0 / hi, 1.0 / lo)
            return mapped, (opened[1], opened[0])
        e1, m1 = chosen_layout[0]
        if is_offset:
            return (lo - e1, hi - e1), opened
        return (lo / m1, hi / m1), opened

    reported = structural - set(request.held)
    for band in frame.others:
        names = _anchor_names(frame, band)
        edges, ratios = grids(band)
        for name, grid in zip(names, (edges, ratios), strict=True):
            if name in reported and len(grid) > 0:
                searched[name] = convert(
                    band, name, (float(min(grid)), float(max(grid))), (False, False)
                )[0]
        if band not in kept:
            for name in _all_names(frame, band):
                if (
                    name in statuses
                    and statuses[name] not in ("fixed",)
                    and (name not in request.held)
                ):
                    statuses[name] = "not_determined"
            continue
        rows, edges, ratios, score, placed = windows[band]
        window = _window(chosen_score, max(n_points - 2 - 2 * placed, 1))
        near = [r for r in rows if r[2] <= window]
        found_edges = [r[0] for r in near] + [chosen_layout[band][0]]
        found_ratios = [r[1] for r in near] + [chosen_layout[band][1]]
        bracketed = True
        for name, grid, values in zip(
            names, (edges, ratios), (found_edges, found_ratios), strict=True
        ):
            if name not in reported:
                continue
            span, opened, inside_grid = grid_window(grid, values)
            window_ranges[name], window_open[name] = convert(band, name, span, opened)
            bracketed &= inside_grid
        for name in names:
            if name in reported:
                statuses[name] = "estimated" if bracketed else "not_determined"
    # Offsets and ratios the search held are free parameters of the answer.
    for name in reported:
        if statuses.get(name) == "held":
            statuses[name] = "not_determined"
    determined = len(kept) == 2 and all(statuses.get(n) == "estimated" for n in reported)
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    if len(kept) == 2:
        message = chosen.message
    elif kept:
        message = (
            f"Band {next(b for b in frame.others if b not in kept) + 1} does not lower the χ² of"
            f" {_chosen_by(quantities)} enough to be kept"
        )
    else:
        message = (
            f"Neither band {frame.others[0] + 1} nor band {frame.others[1] + 1} lowers the χ² of"
            f" {_chosen_by(quantities)} enough to be kept"
        )
    searched_held = structural | {n for j in frame.others for n in far_held(j)}
    released = searched_held - set(request.held)
    for name in released:
        if statuses.get(name) == "held":
            statuses[name] = "not_determined"
    diagnostics = chosen.diagnostics
    if diagnostics is not None:
        nested_grid = NestedGrid(
            points=counts["points"],
            refined=counts["refined"],
            band_2_kept=bool(kept),
            chi2_far=far_score,
            chi2_chosen=chosen_score,
            chi2_threshold=last_threshold,
            searched=searched,
            window=window_ranges,
            window_open=window_open,
            elapsed_s=time.perf_counter() - began,
            bands_kept=tuple(sorted(b + 1 for b in kept)),
        )
        engine = diagnostics.engine
        if engine is not None:
            engine = dataclasses.replace(
                engine,
                band_parameters_from="nested",
                conditional_on=tuple(dict.fromkeys((*sorted(reported), *engine.conditional_on))),
                nested=nested_grid,
            )
        diagnostics = dataclasses.replace(
            diagnostics,
            engine=engine,
            termination=(
                f"nested grids of {counts['points']} band layouts, chosen by the χ² of"
                f" {_chosen_by(quantities)} (bands kept: "
                + (", ".join(str(b + 1) for b in sorted(kept)) or "none")
                + "); at the choice: "
                + diagnostics.termination
            ),
        )
    return dataclasses.replace(
        chosen,
        status=status,
        message=message,
        held=tuple(h for h in chosen.held if h not in released),
        at_bounds=tuple(a for a in chosen.at_bounds if a not in released),
        parameter_status=statuses,
        diagnostics=diagnostics,
    )


def _neighbours(
    edges: list[float], ratios: list[float], edge: float, ratio: float
) -> tuple[tuple[float, float], tuple[float, float]]:
    """The grid neighbours that bracket an edge and a ratio (the value itself at a grid end)."""

    def bracket(grid: list[float], value: float) -> tuple[float, float]:
        ordered = sorted(grid)
        below = [g for g in ordered if g < value - 1e-9 * max(1.0, abs(value))]
        above = [g for g in ordered if g > value + 1e-9 * max(1.0, abs(value))]
        return (below[-1] if below else value, above[0] if above else value)

    return bracket(edges, edge), bracket(ratios, ratio)


def _anchor_names(frame: _Frame, band: int) -> tuple[str, ...]:
    """The TPB parameters that carry a band's edge and ratio from the anchor: its own, or, for
    band 1 placed from another anchor, the anchor's (with the opposite sign and inverse)."""
    return _band_names(band) if band != 0 else _band_names(frame.anchor)


def _all_names(frame: _Frame, band: int) -> tuple[str, ...]:
    own = _anchor_names(frame, band)
    weight = f"b{(band if band != 0 else frame.anchor) + 1}.weight"
    return (*own, weight, f"b{band + 1}.crossover_ratio")


__all__ = [
    "NESTED_THREE_BAND_MODES",
    "NESTED_THREE_BAND_REFUSAL",
    "fit_nested_three_bands",
]

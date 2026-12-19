"""Nested TPB and KPB fits: one band first, then each other band on a grid, one at a time.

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
   valleys refined between grid neighbours (moved on to the next cell, as in DPB, when a
   minimum sits on a cell side). These are two DPB searches; the band whose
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

KPB (one Kane and one parabolic band) runs steps 1, 2 and 5 with its single other band, as DPB
does with band 2 but from the anchor of the majority type. Its Kane gap E_K is not on a grid: it
is held at the researcher's value by default, and when it is freed the two-step fit at each grid
point fits it from S with the band's place. A Kane band that is far away holds E_K, and when it
is not kept E_K is not determined.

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
    REFINE_MOVES,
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
NESTED_KANE_PARABOLIC_MODES = ("kpb_s_rho", "kpb_s_rho_rh")
NESTED_KANE_PARABOLIC_REFUSAL = (
    "A nested KPB fit needs an S + ρ or S + ρ + R_H fit on fit-engine-v1"
)
# The Kane band's gap parameter (`kane_model.GAP`), named here to keep this module free of models.
KANE_GAP = "kane_gap_ev"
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
    def bands(self) -> int:
        return len(self.types)

    @property
    def others(self) -> tuple[int, ...]:
        return tuple(j for j in range(self.bands) if j != self.anchor)

    def side(self, band: int) -> float:
        """+1 for a conduction band, −1 for a valence band: the way its empty side lies."""
        return 1.0 if self.types[band] == "cb" else -1.0

    def grid(self, band: int, layout: Layout, far: set[int]) -> list[float]:
        """The band's edges from the anchor on its grid, K. A band of the anchor's type is shifted
        from the anchor; a band of the other type lies a gap beyond the edge of the anchor's type
        nearest the gap among the bands placed in `layout` (not `far`), so it never overlaps it."""
        if self.types[band] == self.types[self.anchor]:
            # Deeper into its own band is down for a VB, up for a CB.
            return [self.side(band) * d * K_PER_EV for d in SHIFTS_EV]
        kind = self.types[self.anchor]
        edges = [
            layout[j][0]
            for j in range(self.bands)
            if j != band and j not in far and self.types[j] == kind
        ]
        reference = max(edges) if kind == "vb" else min(edges)
        return [reference + self.side(band) * g * K_PER_EV for g in GAPS_EV]

    def overlap(self, layout: Layout, far: set[int]) -> bool:
        """Whether a conduction band edge of the placed bands lies below a valence band edge."""
        placed = [j for j in range(self.bands) if j not in far]
        cb = [layout[j][0] for j in placed if self.types[j] == "cb"]
        vb = [layout[j][0] for j in placed if self.types[j] == "vb"]
        return bool(cb and vb and min(cb) < max(vb))

    def far(self, band: int) -> float:
        return self.side(band) * FAR_EV * K_PER_EV

    def majority_edge(self, layout: Layout) -> float:
        """The edge of the majority type nearest the gap, K from the anchor."""
        kind = "cb" if self.n_type else "vb"
        edges = [layout[j][0] for j in range(self.bands) if self.types[j] == kind]
        if not edges:
            return 0.0
        return min(edges) if self.n_type else max(edges)

    def to_parameters(self, layout: Layout, fermi_k: float) -> dict[str, float]:
        """E_F, offsets and mass ratios of a layout with E_F from the anchor, K."""
        e1, m1 = layout[0]
        values = {"fermi_energy": fermi_k - e1}
        for j in range(1, self.bands):
            values[_offset(j)] = layout[j][0] - e1
            values[_ratio(j)] = layout[j][1] / m1
        return values

    def from_parameters(self, values: Mapping[str, float]) -> tuple[Layout, float]:
        """The layout and E_F from the anchor of the model's parameters."""
        others = range(1, self.bands)
        edges = [0.0, *(float(values[_offset(j)]) for j in others)]
        ratios = [1.0, *(float(values[_ratio(j)]) for j in others)]
        a = self.anchor
        layout = {j: (edges[j] - edges[a], ratios[j] / ratios[a]) for j in range(self.bands)}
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
    return fit_nested_bands(request, two_step, on_iteration)


def fit_nested_kane_parabolic(
    request: FitRequest,
    mode_id: str,
    two_step: TwoStepFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """Fit a KPB S + ρ (+ R_H) request: the band of the majority type is the anchor and the other
    band is placed on its grid, as in the module docstring with one band to place (steps 1, 2 and
    5). E_K is not on the grid: it stays where the user holds it (the default) or, freed, the
    two-step fit at each point fits it from S with the band's place. It is held while the Kane band
    is far away, and is not determined when the Kane band is not kept."""
    structure = request.band_structure
    if (
        mode_id not in NESTED_KANE_PARABOLIC_MODES
        or request.algorithm != "fit-engine-v1"
        or structure is None
        or len(structure.types) != 2
    ):
        raise ValueError(NESTED_KANE_PARABOLIC_REFUSAL)
    return fit_nested_bands(request, two_step, on_iteration)


def fit_nested_bands(
    request: FitRequest,
    two_step: TwoStepFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """The nested fit of a two- or three-band composition (TPB, KPB) in the bN.* parameters."""
    structure = request.band_structure
    assert structure is not None
    n_bands = len(structure.types)
    shapes = tuple(structure.shapes) or ("parabolic",) * n_bands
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
    of_kind = [j for j in range(n_bands) if types[j] == kind]
    anchor = 0
    if of_kind and 0 not in of_kind:
        layout0, _ = _Frame(types, 0, n_type).from_parameters(request.start)
        side = 1.0 if n_type else -1.0
        anchor = min(of_kind, key=lambda j: (side * layout0[j][0], j))
    frame = _Frame(types, anchor, n_type)
    structural = {n for j in range(1, n_bands) for n in _band_names(j)}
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

    def grids(band: int, layout: Layout, far: set[int]) -> tuple[list[float], list[float]]:
        """The band's grid of edges and of ratios, within the bounds and the user's holds."""
        edges, ratios = frame.grid(band, layout, far), list(RATIOS)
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
        if shapes[band] == "kane":
            # A far Kane band's E_K reaches no curve either.
            names.add(KANE_GAP)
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
            nested_step=True,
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
    # The far bands' places are held by the search, not clipped to the user's bounds: a band pulled
    # into reach by narrow bounds would make the one-band baseline a two-band fit.
    far_values["fermi_energy"] = clip("fermi_energy", far_values["fermi_energy"])
    far_hold = set(structural)
    for j in frame.others:
        far_hold |= far_held(j)
    far_fit = run(far_values, far_hold, None)
    far_score = _score(far_fit)
    report(far_fit, far_score, "far")

    def search(band: int, base: FitResult, far: set[int], joint: int | None) -> Search:
        """Grid search of one band from `base`, every other band where `base` has it; the other
        `far` bands hold their weight and crossover. Its best valleys are refined, with `joint`
        (a placed band) free between its grid neighbours too."""
        far = far - {band}
        fixed, base_fermi = frame.from_parameters(base.parameters)
        edges, ratios = grids(band, fixed, far | {band})
        depth = base_fermi - frame.majority_edge(fixed)
        m_anchor = frame.anchor_mass(base.parameters)
        extra = set(structural)
        for j in far:
            extra |= far_held(j)
        placed = len(frame.others) - len(far)
        dof = max(n_points - 2 - 2 * placed, 1)
        rows: Rows = []
        infeasible: set[tuple[int, int]] = set()

        def evaluate(i: int, k: int) -> float:
            layout = dict(fixed) | {band: (edges[i], ratios[k])}
            values = values_at(base.parameters, layout, depth, m_anchor)
            if frame.overlap(layout, far) or any(
                not inside(n, values[n]) for n in structural if n not in request.held
            ):
                infeasible.add((i, k))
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
        moves = [REFINE_MOVES]
        for point in grid_valleys(by_point, dof):
            row = index[point]
            boxes = {band: _neighbours(edges, ratios, row[0], row[1])}
            if joint is not None:
                j_layout, _ = frame.from_parameters(row[3].parameters)
                j_edges, j_ratios = grids(joint, j_layout, far | {joint})
                boxes[joint] = _neighbours(j_edges, j_ratios, *j_layout[joint])
            refined = follow(
                row[3], (row[0], row[1]), boxes, extra, far, edges, ratios, band, joint, moves
            )
            if refined is None or not math.isfinite(_score(refined)):
                continue
            counts["refined"] += 1
            report(refined, _score(refined), "refined")
            if refined_best is None or _score(refined) < _score(refined_best):
                refined_best = refined
        return Search(rows, refined_best, edges, ratios, infeasible, placed)

    def refine(
        point: FitResult,
        boxes: Mapping[int, tuple[tuple[float, float], tuple[float, float]]],
        extra: set[str],
        far: set[int],
    ) -> FitResult | None:
        """The two-step fit from a grid point with the boxed bands' offsets and ratios free within
        their grid neighbours (as a box in TPB's parameters). None if the refined layout leaves a
        band's box (a relabelling of two like bands) or makes the bands overlap."""
        layout, _ = frame.from_parameters(point.parameters)
        # The parameters that carry a boxed band's place: its own offset and ratio, or, for band 1
        # placed from another anchor, the anchor's.
        moved: set[str] = set()
        for band in boxes:
            moved |= set(_anchor_names(frame, band))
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
            refined = run(dict(point.parameters), held, REFINE_STARTS, bounds)
        except ValueError:
            return None
        found, _ = frame.from_parameters(refined.parameters)
        if frame.overlap(found, far):
            return None
        for band, ((e_lo, e_hi), (r_lo, r_hi)) in boxes.items():
            edge, ratio = found[band]
            tolerance = 1e-6 * max(abs(e_lo), abs(e_hi), 1.0)
            if not (e_lo - tolerance <= edge <= e_hi + tolerance):
                return None
            if not (r_lo * (1 - 1e-6) <= ratio <= r_hi * (1 + 1e-6)):
                return None
        return refined

    def follow(
        point: FitResult,
        centre: tuple[float, float],
        boxes: dict[int, tuple[tuple[float, float], tuple[float, float]]],
        extra: set[str],
        far: set[int],
        edges: list[float],
        ratios: list[float],
        band: int,
        joint: int | None,
        moves: list[int],
    ) -> FitResult | None:
        """`refine` from the grid valley `centre`, followed while the searched band's minimum
        sits on an inner side of its box: the box is a grid cell, not a bound of the model, so a
        minimum there only says that the valley goes on into the next cell. The box then moves to
        the grid value it reached (the other axis keeps its centre), as long as `moves` (shared
        by one search) lasts; the lowest χ² of S (+ R_H) is kept."""
        found = refine(point, boxes, extra, far)
        best = found
        seen = {centre}
        while moves[0] > 0 and found is not None and math.isfinite(_score(found)):
            layout, _ = frame.from_parameters(found.parameters)
            values = layout[band]
            target = list(centre)
            for i, grid in ((0, edges), (1, ratios)):
                sides = boxes[band][i]
                tolerance = 1e-6 * max(abs(sides[0]), abs(sides[1]), 1.0)
                inner = [g for g in grid if g not in (min(grid), max(grid))]
                for side in sides:
                    # An end of the grid is a real edge: stay.
                    if abs(values[i] - side) <= tolerance and side in inner:
                        target[i] = side
            key = (target[0], target[1])
            if key in seen:
                break
            seen.add(key)
            centre = key
            moves[0] -= 1
            boxes = dict(boxes)
            boxes[band] = _neighbours(edges, ratios, *centre)
            if joint is not None:
                j_layout, _ = frame.from_parameters(found.parameters)
                j_edges, j_ratios = grids(joint, j_layout, far | {joint})
                boxes[joint] = _neighbours(j_edges, j_ratios, *j_layout[joint])
            found = refine(found, boxes, extra, far)
            if found is not None and math.isfinite(_score(found)):
                if best is None or _score(found) < _score(best):
                    best = found
        return best

    def threshold(score: float, placed: int) -> float:
        dof = max(n_points - 2 - 2 * placed, 1)
        scale = max(1.0, score / dof) if math.isfinite(score) else 1.0
        return 3 * math.log(max(n_points, 2)) * scale

    # 2. Each other band on its grid with the third band far away.
    first = {band: search(band, far_fit, set(frame.others), None) for band in frame.others}
    candidates = {b: fit for b, found in first.items() if (fit := found.best()) is not None}

    kept: list[int] = []
    windows: dict[int, Search] = {}
    settled = True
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
            windows[band_a] = first[band_a]
            # 3. The remaining band on its grid, the first band held at its choice (TPB only: KPB
            # has no other band to place).
            remaining = [b for b in frame.others if b != band_a]
            band_b = remaining[0] if remaining else band_a
            found_b = search(band_b, fit_a, {band_b}, band_a) if remaining else None
            fit_b = found_b.best() if found_b is not None else None
            if found_b is not None and fit_b is not None:
                score_b = _score(fit_b)
                last_threshold = threshold(score_b, 2)
                if score_b < score_a - last_threshold:
                    kept.append(band_b)
                    chosen, chosen_score = fit_b, score_b
                    windows[band_b] = found_b
                    # 4. The first band again, with the second at its choice; if that moves the
                    # first band, the second once more, so that each window is taken with the
                    # other band at the final choice. A second move leaves the layout unsettled.
                    found_a = search(band_a, fit_b, set(), band_b)
                    windows[band_a] = found_a
                    fit_a2 = found_a.best()
                    if fit_a2 is not None and _score(fit_a2) < chosen_score:
                        chosen, chosen_score = fit_a2, _score(fit_a2)
                        found_b2 = search(band_b, fit_a2, set(), band_a)
                        windows[band_b] = found_b2
                        fit_b2 = found_b2.best()
                        if fit_b2 is not None and _score(fit_b2) < chosen_score:
                            chosen, chosen_score = fit_b2, _score(fit_b2)
                            settled = False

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

    def not_known(names: tuple[str, ...] | set[str]) -> None:
        for name in names:
            if name in statuses and statuses[name] != "fixed" and name not in request.held:
                statuses[name] = "not_determined"

    reported = structural - set(request.held)
    bracketed_bands: set[int] = set()
    unbracketed: list[int] = []
    for band in frame.others:
        names = _anchor_names(frame, band)
        found = windows.get(band, first[band])
        for name, grid in zip(names, (found.edges, found.ratios), strict=True):
            if name in reported and len(grid) > 0:
                searched[name] = convert(
                    band, name, (float(min(grid)), float(max(grid))), (False, False)
                )[0]
        if band not in kept:
            not_known(_all_names(frame, band))
            if shapes[band] == "kane":
                not_known({KANE_GAP})
            continue
        window = _window(chosen_score, max(n_points - 2 - 2 * found.placed, 1))
        near = [r for r in found.rows if r[2] <= window]
        # A window next to a skipped grid point (outside the bounds, or overlapping bands) is
        # open there: the grid cannot say the χ² rises beyond it.
        index = {(found.edges.index(r[0]), found.ratios.index(r[1])) for r in near}
        skipped = [
            (i, k, di, dk)
            for i, k in index
            for di in (-1, 0, 1)
            for dk in (-1, 0, 1)
            if (i + di, k + dk) in found.infeasible
        ]
        blocked = bool(skipped)
        # The choice itself counts, as in DPB: a minimum sharper than the grid leaves no grid point
        # in the window, yet the grid points around it still bracket it.
        bracketed = settled and not blocked
        values = (
            [r[0] for r in near] + [chosen_layout[band][0]],
            [r[1] for r in near] + [chosen_layout[band][1]],
        )
        for name, grid, found_values in zip(
            names, (found.edges, found.ratios), values, strict=True
        ):
            if name not in reported:
                continue
            span, opened, inside_grid = grid_window(grid, found_values)
            # The window is open toward a skipped neighbour along this parameter's axis too.
            axis = 0 if grid is found.edges else 1
            for i, k, di, dk in skipped:
                step = (di, dk)[axis]
                if step == 0:
                    continue
                here = grid[(i, k)[axis]]
                beyond = grid[(i, k)[axis] + step]
                low = beyond < here
                opened = (opened[0] or low, opened[1] or not low)
            window_ranges[name], window_open[name] = convert(band, name, span, opened)
            bracketed &= inside_grid
        if bracketed:
            bracketed_bands.add(band)
        else:
            unbracketed.append(band)
            if shapes[band] == "kane":
                # A freed E_K is conditional on the band's place, which the grid did not bracket.
                not_known({KANE_GAP})
        for name in names:
            if name in reported:
                statuses[name] = "estimated" if bracketed else "not_determined"
    # With another anchor, TPB and KPB measure E_F, every offset and ratio, m₁ and the amplitude
    # from band 1: without band 1 kept and placed (bracketed), they rest on its placeholder.
    if anchor != 0 and 0 not in bracketed_bands:
        not_known(reported | {"fermi_energy", "b1.mass_me", "A", "F"})
        if shapes[0] == "kane":
            not_known({KANE_GAP})
    # What the search held, not the user, is free in the answer.
    released = set(chosen.held) - set(request.held)
    not_known({n for n in released if statuses.get(n) == "held"})
    determined = len(kept) == len(frame.others) and all(
        statuses.get(n) == "estimated" for n in reported
    )
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    if len(kept) == len(frame.others):
        message = chosen.message
        if unbracketed:
            which = " and ".join(str(b + 1) for b in unbracketed)
            message = (
                f"Band {which}'s grid window reaches the edge of its grid or a skipped point:"
                " its place is not determined"
                if len(unbracketed) == 1
                else f"Bands {which}: their grid windows reach the edge of their grids or a"
                " skipped point, so their places are not determined"
            )
        if not settled:
            message = (
                f"Bands {frame.others[0] + 1} and {frame.others[1] + 1} moved each other between"
                " grid searches: their places are not settled"
            )
    elif kept:
        message = (
            f"Band {next(b for b in frame.others if b not in kept) + 1} does not lower the χ² of"
            f" {_chosen_by(quantities)} enough to be kept"
        )
    elif len(frame.others) == 1:
        message = (
            f"Band {frame.others[0] + 1} does not lower the χ² of {_chosen_by(quantities)} enough"
            " to be kept"
        )
    else:
        message = (
            f"Neither band {frame.others[0] + 1} nor band {frame.others[1] + 1} lowers the χ² of"
            f" {_chosen_by(quantities)} enough to be kept"
        )

    def at_user_bound(name: str) -> bool:
        b = request.bounds.get(name)
        if b is None:
            return False
        value = float(chosen.parameters[name])
        tolerance = 1e-9 * max(abs(b.lower), abs(b.upper), 1.0)
        return abs(value - b.lower) <= tolerance or abs(value - b.upper) <= tolerance

    # A structural value at its refinement box is at a grid neighbour, not at a bound the user set.
    at_bounds = tuple(
        a
        for a in chosen.at_bounds
        if a not in released and (a not in structural or at_user_bound(a))
    )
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
            bands=n_bands,
            settled=settled,
            bands_searched=tuple(sorted(b + 1 for b in frame.others)),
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
        at_bounds=at_bounds,
        parameter_status=statuses,
        diagnostics=diagnostics,
    )


@dataclasses.dataclass(frozen=True)
class Search:
    """One band's grid search: the grid rows, the best refined fit, the grids, the grid points
    skipped as outside the bounds or overlapping (by index), and how many bands were placed."""

    rows: Rows
    refined: FitResult | None
    edges: list[float]
    ratios: list[float]
    infeasible: set[tuple[int, int]]
    placed: int

    def best(self) -> FitResult | None:
        """The lowest χ² of S (+ R_H), refined or grid point."""
        if not self.rows:
            return self.refined
        grid_best: FitResult = min(self.rows, key=lambda r: r[2])[3]
        if self.refined is not None and _score(self.refined) <= _score(grid_best):
            return self.refined
        return grid_best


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
    "NESTED_KANE_PARABOLIC_MODES",
    "NESTED_KANE_PARABOLIC_REFUSAL",
    "NESTED_THREE_BAND_MODES",
    "NESTED_THREE_BAND_REFUSAL",
    "fit_nested_bands",
    "fit_nested_kane_parabolic",
    "fit_nested_three_bands",
]

"""Nested TPB and KPB fits: one band first, then each other band on a grid, one at a time.

A full TPB grid would be the square of DPB's, so this places one band at a time with the grids,
rules and inner fit of `nested_grid`, up to the user's bounds. The anchor is the band nearest the
gap of the majority carrier type (band 1 stays the energy zero); the other bands start `FAR_EV` away
on their empty side. Each band is added only if it lowers the χ² of S (and R_H) by the DPB
threshold; a band not kept leaves its offset, ratio, weight and crossover, and the fit,
`not_determined`: the data do not need it. A kept third band triggers one more search of the first,
so that each window is that of the three-band layout.

KPB places its one other band the same way. Its E_K is not on a grid: it is held by default, or
fitted from S at each grid point when freed, and is not determined when the Kane band is not kept.
The searched offsets and ratios are reported free. The far places are only the search's: a band not
kept is moved inside the user's bounds for the answer (`_NestedRun.place_inside`). When the anchor
is not band 1, a user-held offset or ratio ties the two other bands together, which this search does
not do; that request is fitted in two steps from S (`band_parameters_from` "seebeck"), as is one
with E_F(0) or μ(300 K) held (`fit_off_grid`).
"""

import dataclasses
import itertools
import math
import time
from collections.abc import Collection, Mapping

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_composition import DISTANT_BAND_REACH
from seeband_core.band_filling import FERMI_ENERGY, POTENTIAL, uses_potential
from seeband_core.both_carrier_types import (
    NESTED_LIMIT_S,
    OutOfTimeError,
    chi2_of_all_data,
    clearly_better,
    not_compared,
)
from seeband_core.carrier_type import carrier_type_from_seebeck
from seeband_core.composition_carrier_types import (
    better_of_types,
    bounds_of_type,
    carrier_type,
    has_type,
    improved,
    with_grid_of,
    without_cut,
)
from seeband_core.model_interface import (
    Bounds,
    CarrierType,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    NestedGrid,
    NestedOpenReason,
    ParameterStatus,
    Quantity,
)
from seeband_core.nested_grid import (
    EXPLORE_WIDTHS,
    FAR_EV,
    FAR_LEVEL_EV,
    K_PER_EV,
    LEVEL_ROOM_EV,
    POINT_BUDGET_S,
    POINT_STARTS,
    REFINE_MOVES,
    REFINE_STARTS,
    WIDE_GAPS_EV,
    WIDE_RATIOS,
    WIDE_SHIFTS_EV,
    BandFit,
    adaptive_grid,
    carries_with_majority,
    fit_off_grid,
    grid_score,
    grid_valleys,
    grid_window,
    held_level,
    points_of,
    score_window,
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
HELD_FROM_BAND_1 = (
    "A band offset or mass ratio is held, and band 1, which it is measured from, is not of the"
    " majority carrier type"
)
NOT_INSIDE_BOUNDS = (
    "The bands that the data do not need could not be fitted inside their bounds: the values are"
    " the fit without them, with these bands put on their bounds, not fitted there"
)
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
    # The parameter that sets the filling: E_F(0) or μ at 300 K.
    level: str = FERMI_ENERGY
    # How far, K, a band offset slope brings each of two bands closer to the gap side of the other
    # than at 300 K, at most over the data; and the far distance, which leaves room for that.
    closing_k: tuple[float, ...] = ()
    far_k: float = FAR_EV * K_PER_EV

    @property
    def bands(self) -> int:
        return len(self.types)

    @property
    def others(self) -> tuple[int, ...]:
        return tuple(j for j in range(self.bands) if j != self.anchor)

    def side(self, band: int) -> float:
        return 1.0 if self.types[band] == "cb" else -1.0

    def grid(self, band: int, layout: Layout, far: set[int]) -> list[float]:
        """The band's edges from the anchor on its grid, K. A band of the anchor's type is shifted
        from the anchor; a band of the other type lies a gap beyond the edge of the anchor's type
        nearest the gap among the bands placed in `layout` (not `far`), or overlaps it."""
        if self.types[band] == self.types[self.anchor]:
            # Deeper into its own band is down for a VB, up for a CB.
            return [self.side(band) * d * K_PER_EV for d in WIDE_SHIFTS_EV]
        kind = self.types[self.anchor]
        edges = [
            layout[j][0]
            for j in range(self.bands)
            if j != band and j not in far and self.types[j] == kind
        ]
        reference = max(edges) if kind == "vb" else min(edges)
        return [reference + self.side(band) * g * K_PER_EV for g in WIDE_GAPS_EV]

    def far(self, band: int) -> float:
        return self.side(band) * self.far_k

    def closing(self, band: int) -> float:
        return self.closing_k[band] if self.closing_k else 0.0

    def majority_edge(self, layout: Layout) -> float:
        """The edge of the majority type nearest the gap, K from the anchor."""
        kind = "cb" if self.n_type else "vb"
        edges = [layout[j][0] for j in range(self.bands) if self.types[j] == kind]
        if not edges:
            return 0.0
        return min(edges) if self.n_type else max(edges)

    def majority_band(self, layout: Layout, kept: Collection[int]) -> int:
        """The band of the majority type nearest the gap, among the anchor and the bands kept."""
        kind, side = ("cb", 1.0) if self.n_type else ("vb", -1.0)
        bands = [b for b in (self.anchor, *kept) if self.types[b] == kind]
        return min(bands, key=lambda b: side * layout[b][0], default=self.anchor)

    def to_parameters(self, layout: Layout, level_k: float) -> dict[str, float]:
        """The level, offsets and mass ratios of a layout with the level from the anchor, K."""
        e1, m1 = layout[0]
        values = {self.level: level_k - e1}
        for j in range(1, self.bands):
            values[_offset(j)] = layout[j][0] - e1
            values[_ratio(j)] = layout[j][1] / m1
        return values

    def from_parameters(self, values: Mapping[str, float]) -> tuple[Layout, float]:
        others = range(1, self.bands)
        edges = [0.0, *(float(values[_offset(j)]) for j in others)]
        ratios = [1.0, *(float(values[_ratio(j)]) for j in others)]
        a = self.anchor
        layout = {j: (edges[j] - edges[a], ratios[j] / ratios[a]) for j in range(self.bands)}
        return layout, float(values[self.level]) - edges[a]

    def anchor_mass(self, values: Mapping[str, float]) -> float:
        """The anchor's single-valley mass, mₑ."""
        if self.anchor == 0:
            return float(values["b1.mass_me"])
        return float(values["b1.mass_me"]) * float(values[_ratio(self.anchor)])


def fit_nested_three_bands(
    request: FitRequest,
    mode_id: str,
    two_step: BandFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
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
    two_step: BandFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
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
    two_step: BandFit,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    structure = request.band_structure
    assert structure is not None
    held = held_level(request)
    if held is not None:
        return fit_off_grid(request, held, two_step, on_iteration)
    n_bands = len(structure.types)
    n_type = _majority_n_type(request)
    types = tuple(structure.types)
    anchor = _anchor(request, types, n_type)
    closing = _closing(request)
    far_k = FAR_EV * K_PER_EV
    if closing:
        needed = DISTANT_BAND_REACH * float(_temperatures(request).max()) + max(closing)
        far_k = max(far_k, needed)
    frame = _Frame(types, anchor, n_type, _level(request), closing, far_k)
    structural = {n for j in range(1, n_bands) for n in _band_names(j)}
    held_structural = structural & set(request.held)
    if anchor != 0 and held_structural:
        return fit_off_grid(request, HELD_FROM_BAND_1, two_step, on_iteration)
    free = _NestedRun(request, two_step, on_iteration, frame, structural)
    result = _nested_fit(free)
    other = free.other_type(result)
    if other is None:
        return result
    own: CarrierType = "p" if other == "n" else "n"
    fits = {own: result}
    short = free.short_fit(result, other)
    if not free.may_fit(result, other, short):
        _add_fit(request, fits, short, own, other)
        if fits[own] is not result:
            free.report_result(fits[own])
        return fits[own]
    # The two types lead the steps to different layouts, so they are all taken again. A fit in E_F
    # rarely crosses between the types: over the whole gap it gives n = p.
    kept = _NestedRun(request, two_step, on_iteration, frame, structural, keep_type=other)
    kept.iteration, kept.began = free.iteration, free.began
    second: FitResult | None
    try:
        second = _nested_fit(kept)
    except OutOfTimeError:
        second = None
    for fit in (second, short):
        _add_fit(request, fits, fit, own, other)
    chosen = fits[own]
    if other in fits:
        chosen = better_of_types(request, fits, "n" if free.n_type else "p")
    if second is None:
        basis = "only a single fit of it" if other in fits else "no fit of it"
        chosen = not_compared(chosen, other, basis=f"{basis} was compared")
    elif other not in fits:
        chosen = not_compared(chosen, other, "had no result", "the two types are not compared")
    kept.report_result(chosen)
    return chosen


def _temperatures(request: FitRequest) -> np.ndarray:
    return np.concatenate(
        [np.asarray(m.temperature_k, dtype=float) for m in request.measurements.values()]
    )


def _closing(request: FitRequest) -> tuple[float, ...]:
    """`_Frame.closing_k` of two bands with an offset slope; empty without one."""
    structure = request.band_structure
    assert structure is not None
    if structure.band_offset_slope_ev_per_k == 0:
        return ()
    # Band 2 moves by the shift from band 1, and band 1 by its negative from band 2.
    shift = structure.band_offset_shift_k(_temperatures(request))
    side_1, side_2 = (1.0 if kind == "cb" else -1.0 for kind in structure.types)
    return tuple(
        max(0.0, float(np.max(-side * moved)))
        for side, moved in ((side_1, -shift), (side_2, shift))
    )


def _add_fit(
    request: FitRequest,
    fits: dict[CarrierType, FitResult],
    fit: FitResult | None,
    own: CarrierType,
    other: CarrierType,
) -> None:
    """Take `fit`, made for the `other` type, into `fits` under the type it ended on: a search may
    leave its type as n = p moves with the bands, and still find a better fit of the own one."""
    if fit is None or fit.status == "failed":
        return
    fit = without_cut(request, fit)
    kind = other if has_type(request, fit.parameters, other) else own
    fits[kind] = improved(request, fits[kind], fit) if kind in fits else fit


def _nested_fit(nested: "_NestedRun") -> FitResult:
    frame = nested.frame
    # 1. Both other bands far away: the one-band model inside TPB.
    far_fit = nested.far_fit()
    far_score = grid_score(far_fit)
    nested.report(far_fit, far_score, "far")
    # 2.–4. Each other band on its grid, kept where it pays for itself.
    first = {band: nested.search(band, far_fit, set(frame.others), None) for band in frame.others}
    placed = nested.place_bands(first, far_fit, far_score)
    nested.place_inside(placed, first)
    # 5. Statuses: each kept band's window on its grid; a band not kept is not known.
    window = nested.window_statuses(first, placed)
    return nested.result(placed, window, far_score)


def _level(request: FitRequest) -> str:
    return POTENTIAL if uses_potential(request.start) else FERMI_ENERGY


def _majority_n_type(request: FitRequest) -> bool:
    """Whether the majority carriers are electrons: the coolest lobe of S
    (`carrier_type_from_seebeck`, not for interpolated S), else the median sign of S."""
    measured = request.measurements["seebeck"]
    counted = (request.measured_points or {}).get("seebeck")
    carrier = None
    if counted is None or counted >= len(measured.values):
        carrier = carrier_type_from_seebeck(measured.temperature_k, measured.values)
    if carrier is None:
        return float(np.median(np.asarray(measured.values, float))) < 0
    return carrier == "n"


def _anchor(request: FitRequest, types: tuple[str, ...], n_type: bool) -> int:
    """The anchor: band 1 when it is of the majority type, as its offsets and ratios are then the
    parameters themselves; else the band of that type nearest the gap at the start; else band 1."""
    kind = "cb" if n_type else "vb"
    of_kind = [j for j in range(len(types)) if types[j] == kind]
    anchor = 0
    if of_kind and 0 not in of_kind:
        layout0, _ = _Frame(types, 0, n_type, _level(request)).from_parameters(request.start)
        side = 1.0 if n_type else -1.0
        anchor = min(of_kind, key=lambda j: (side * layout0[j][0], j))
    return anchor


SINGLE_FIT = "A single fit found the bands, not the search, so their places are not determined"
# How often a fit held to one carrier type follows n = p of the bands it moved.
CUT_REPEATS = 3
Range = tuple[float, float]
Box = tuple[Range, Range]
EVERYWHERE: Range = (-math.inf, math.inf)


def _overlap(a: Range, b: Range) -> Range:
    return max(a[0], b[0]), min(a[1], b[1])


def _into(value: float, limits: Range) -> float:
    """`value`, or the limit nearest it; `value` itself where the limits leave no room."""
    lower, upper = limits
    return value if lower > upper else min(max(value, lower), upper)


def _cut(nodes: list[float], limits: Range) -> list[float]:
    """The grid nodes within the limits, and the limits themselves: the grid ends exactly on them.
    Never empty."""
    lower, upper = limits
    if lower > upper:
        return nodes[:1]
    kept = [n for n in nodes if lower <= n <= upper]
    ends = [
        end
        for end in (lower, upper)
        if math.isfinite(end) and all(abs(end - n) > 1e-6 * max(abs(n), 1e-3) for n in kept)
    ]
    return sorted({*kept, *ends}, reverse=nodes[0] > nodes[-1])


@dataclasses.dataclass
class _Placed:
    """Steps 2–4: the bands kept, the search that gives each kept band's window, the choice and
    whether the bands' places settled."""

    kept: list[int]
    windows: dict[int, "Search"]
    settled: bool
    chosen: FitResult
    chosen_score: float
    last_threshold: float
    # The bands not kept that the user's bounds hold close enough to change the curves.
    forced: tuple[int, ...] = ()


@dataclasses.dataclass
class _Windows:
    """Step 5: the statuses, the grid parameters' searched ranges and χ² windows, and the bands
    whose window the grid did not bracket."""

    statuses: dict[str, ParameterStatus]
    searched: dict[str, tuple[float, float]]
    ranges: dict[str, tuple[float, float]]
    opened: dict[str, tuple[bool, bool]]
    unbracketed: list[int]
    reported: set[str]


class _NestedRun:
    """One nested TPB or KPB fit: the grids of the bands other than the anchor, the fits at their
    points and the refinements, with the counters and the feed they share."""

    def __init__(
        self,
        request: FitRequest,
        two_step: BandFit,
        on_iteration: IterationCallback | None,
        frame: _Frame,
        structural: set[str],
        keep_type: CarrierType | None = None,
    ) -> None:
        structure = request.band_structure
        assert structure is not None
        self.request, self.two_step, self.on_iteration = request, two_step, on_iteration
        self.frame, self.anchor, self.n_type = frame, frame.anchor, frame.n_type
        self.level = frame.level
        self.n_bands = len(structure.types)
        self.shapes = tuple(structure.shapes) or ("parabolic",) * self.n_bands
        self.structural = structural
        self.held_m1 = "b1.mass_me" in request.held or "b1.mass_me" not in request.bounds
        self.quantities: tuple[Quantity, ...] = tuple(
            q for q in ("seebeck", "hall") if q in request.measurements
        )
        self.n_points = points_of(request, self.quantities)
        self.point_budget = min(request.budget_s or POINT_BUDGET_S, POINT_BUDGET_S)
        self.began = time.perf_counter()
        self.iteration = 0
        # The carrier type that the grid points in μ(300 K) are held to, and the lowest χ² that a
        # fit which counted reached with each.
        self.keep_type = keep_type
        self.best_of_type: dict[CarrierType, float] = {"n": math.inf, "p": math.inf}
        self.counts = {"points": 0, "refined": 0}

    def user_range(self, name: str) -> Range:
        """The user's bounds of a parameter the fit moves."""
        b = self.request.bounds.get(name)
        return EVERYWHERE if b is None or name in self.request.held else (b.lower, b.upper)

    def limits(self, band: int, layout: Layout, far: set[int]) -> Box:
        """Where the user's bounds let a band's edge and ratio from the anchor lie, with the bands
        placed in `layout` (not `far`). The bounds are on places from band 1; while band 1 is far,
        they still limit every other band's place from the anchor."""
        if band == 0:
            edges, ratios = EVERYWHERE, (0.0, math.inf)
            for j in range(1, self.n_bands):
                if j not in far:
                    edge, ratio = layout[j]
                    low, high = self.user_range(_offset(j))
                    edges = _overlap(edges, (edge - high, edge - low))
                    low, high = self.user_range(_ratio(j))
                    ratios = _overlap(ratios, (ratio / high, ratio / low if low > 0 else math.inf))
            return edges, ratios
        (low, high), (low_r, high_r) = map(self.user_range, _band_names(band))
        if self.anchor != 0 and 0 in far:
            (low_a, high_a), (low_ar, high_ar) = map(self.user_range, _band_names(self.anchor))
            return (low - high_a, high - low_a), (
                low_r / high_ar,
                high_r / low_ar if low_ar > 0 else math.inf,
            )
        edge, ratio = layout[0]
        return (edge + low, edge + high), (ratio * low_r, ratio * high_r)

    def within_bounds(self, layout: Layout, far: set[int]) -> bool:
        """Whether the user's bounds allow the places of the bands not `far`."""
        for band in self.frame.others:
            if band in far:
                continue
            for value, (low, high) in zip(
                layout[band], self.limits(band, layout, far | {band}), strict=True
            ):
                rounding = 1e-9 * max(abs(value), 1.0)
                if not low - rounding <= value <= high + rounding:
                    return False
        return True

    def level_bounds(self, layout: Layout, far: set[int]) -> dict[str, Bounds]:
        """The level's bounds: the user's, widened where band 1, its zero, is a far placeholder."""
        user = self.request.bounds.get(self.level)
        if user is None:
            return {}
        if self.anchor == 0 or 0 not in far:
            return {self.level: user}
        edge = self.frame.majority_edge(layout) - layout[0][0]
        reach = FAR_LEVEL_EV * K_PER_EV
        return {self.level: Bounds(min(user.lower, edge - reach), max(user.upper, edge + reach))}

    def point_level(
        self, layout: Layout, far: set[int], values: Mapping[str, float]
    ) -> dict[str, Bounds]:
        """`level_bounds`, cut to `keep_type` for the bands of `values`."""
        bounds = self.level_bounds(layout, far)
        if self.keep_type is None or not bounds:
            return bounds
        user = bounds[self.level]
        return {self.level: bounds_of_type(self.request, user, values, self.keep_type)}

    def note_type(self, result: FitResult) -> None:
        """Remember how well a fit in μ(300 K) does with the carrier type it has."""
        score = grid_score(result)
        if self.level == POTENTIAL and math.isfinite(score):
            kind = carrier_type(self.request, result.parameters)
            self.best_of_type[kind] = min(self.best_of_type[kind], score)

    def other_type(self, result: FitResult) -> CarrierType | None:
        """The carrier type `result` does not have, where the structure has a band of it."""
        structure = self.request.band_structure
        if self.level != POTENTIAL or result.status == "failed" or structure is None:
            return None
        other: CarrierType = "p" if carrier_type(self.request, result.parameters) == "n" else "n"
        return other if ("cb" if other == "n" else "vb") in structure.types else None

    def may_fit(self, result: FitResult, other: CarrierType, short: FitResult | None) -> bool:
        """Whether the `other` type may fit as well as `result`: S shows it, a fit with it came
        within the χ² window of `result`, or the `short` fit came near, or left the type but found
        `result` to be far from the best. Also with no time left, so that the result says so."""
        dof = self.structure_dof()
        best = grid_score(result)
        if (other == "n") == self.n_type or self.best_of_type[other] <= score_window(best, dof):
            return True
        if self.out_of_time():
            return True
        # A search that followed S may never have looked at the other type.
        if short is None or short.status == "failed":
            return False
        if not has_type(self.request, short.parameters, other):
            return clearly_better(self.request, result, short, 2 * self.n_bands) is short
        of_s = grid_score(short)
        if of_s > score_window(best, dof, EXPLORE_WIDTHS):
            return False
        if best > score_window(of_s, dof):
            return True
        # S leaves both open, so the χ² of all data decides.
        engine = None if short.diagnostics is None else short.diagnostics.engine
        of_all = score_window(
            chi2_of_all_data(result), 1 if engine is None else max(engine.dof, 1), EXPLORE_WIDTHS
        )
        return chi2_of_all_data(short) <= of_all

    def out_of_time(self) -> bool:
        """Whether a second search would pass the server's time limit, which loses the first."""
        elapsed = time.perf_counter() - self.began
        return self.request.wall_clock_limits and elapsed > NESTED_LIMIT_S

    def structure_dof(self) -> int:
        return max(self.n_points - 2 * self.n_bands, 1)

    def short_fit(self, result: FitResult, carrier: CarrierType) -> FitResult | None:
        """One fit of `carrier` type from `result`, with the places of the bands that `result`
        kept free in the user's bounds; one the data do not need stays far away. None if no place
        is free, no band in sight is of that type, no time is left or no fit is possible."""
        engine = None if result.diagnostics is None else result.diagnostics.engine
        if engine is None or engine.nested is None or self.out_of_time():
            return None
        kept = {number - 1 for number in engine.nested.bands_kept}
        types_in_sight = {self.frame.types[band] for band in (self.anchor, *kept)}
        names = {name for band in kept for name in _anchor_names(self.frame, band)}
        moved = {name for name in names - set(self.request.held) if name in self.request.bounds}
        if (
            not moved
            or self.level not in self.request.bounds
            or ("cb" if carrier == "n" else "vb") not in types_in_sight
        ):
            return None
        box = {name: self.request.bounds[name] for name in (*moved, self.level)}
        held = (self.structural - moved) | set(result.held)
        try:
            fit = self.run_of_type(result.parameters, held, REFINE_STARTS, box, carrier)
        except ValueError:
            return None
        # What only this fit kept fixed is not known, nor whether the bands fit elsewhere as well.
        statuses: dict[str, ParameterStatus] = dict(fit.parameter_status)
        unknown = moved | {n for n in held if statuses.get(n) == "held"}
        _not_known(statuses, self.request.held, unknown)
        found = dataclasses.replace(
            fit,
            status="not_determined" if fit.status == "converged" else fit.status,
            message=f"{fit.message}. {SINGLE_FIT}" if fit.message else SINGLE_FIT,
            parameter_status=statuses,
            held=result.held,
        )
        return with_grid_of(found, result)

    def run_of_type(
        self,
        values: Mapping[str, float],
        held: set[str],
        starts: int,
        box: Mapping[str, Bounds],
        carrier: CarrierType,
    ) -> FitResult:
        """`run` with μ(300 K) held to `carrier`. The level of n = p moves with the bands, so a fit
        that ends beyond it, or at the cut of other bands, is repeated from there."""
        for _ in range(CUT_REPEATS):
            cut = bounds_of_type(self.request, box[self.level], values, carrier)
            result = self.run(values, held, starts, {**box, self.level: cut})
            moved = bounds_of_type(self.request, box[self.level], result.parameters, carrier)
            stopped = self.level in result.at_bounds
            if moved == cut or has_type(self.request, result.parameters, carrier) and not stopped:
                break
            values = result.parameters
        return result

    def report_result(self, result: FitResult) -> None:
        """The last update: the result, as the search before it may have ended on another fit."""
        if self.on_iteration is not None and result.status != "failed":
            engine = None if result.diagnostics is None else result.diagnostics.engine
            self.on_iteration(
                IterationUpdate(
                    self.iteration,
                    dict(result.parameters),
                    None if engine is None else engine.chi2,
                    "result",
                    time.perf_counter() - self.began,
                )
            )

    def clip(self, name: str, value: float, bounds: Mapping[str, Bounds] | None = None) -> float:
        b = (self.request.bounds if bounds is None else bounds).get(name)
        if b is None:
            return value
        span = b.upper - b.lower
        return float(np.clip(value, b.lower + 1e-6 * span, b.upper - 1e-6 * span))

    def grids(self, band: int, layout: Layout, far: set[int]) -> tuple[list[float], list[float]]:
        request = self.request
        edges, ratios = self.frame.grid(band, layout, far), list(WIDE_RATIOS)
        if self.anchor == 0:
            if _offset(band) in request.held:
                edges = [float(request.start[_offset(band)])]
            if _ratio(band) in request.held:
                ratios = [float(request.start[_ratio(band)])]
        edge_limits, ratio_limits = self.limits(band, layout, far)
        low, high = ratio_limits
        # A ratio of 0 is no band: without a positive limit the grid ends on its own last node.
        return _cut(edges, edge_limits), _cut(ratios, (low if low > 0 else -math.inf, high))

    def far_layout(self) -> Layout:
        request = self.request
        layout: Layout = {self.anchor: (0.0, 1.0)}
        for j in self.frame.others:
            layout[j] = (self.frame.far(j), 1.0)
            if self.anchor == 0 and _offset(j) in request.held:
                layout[j] = (float(request.start[_offset(j)]), layout[j][1])
            if self.anchor == 0 and _ratio(j) in request.held:
                layout[j] = (layout[j][0], float(request.start[_ratio(j)]))
        return layout

    def far_held(self, band: int) -> set[str]:
        """What a far band holds beyond its place: its weight and crossover, which the data cannot
        see. Band 1 has neither: when it is far, the anchor's weight is held instead, as only its
        product with A is seen."""
        own = band if band != 0 else self.anchor
        names = {f"b{own + 1}.weight", f"b{band + 1}.crossover_ratio"}
        if self.shapes[band] == "kane":
            # A far Kane band's E_K reaches no curve either.
            names.add(KANE_GAP)
        return {n for n in names if n in self.request.bounds}

    def within_rounding(self, values: dict[str, float]) -> dict[str, float]:
        """The offsets and ratios of a grid node on a bound, put on it: from another anchor than
        band 1 they come from a difference and a quotient."""
        out = dict(values)
        for name in self.structural & set(values):
            low, high = self.user_range(name)
            inside = _into(values[name], (low, high))
            if abs(inside - values[name]) <= 1e-9 * max(abs(inside), 1.0):
                out[name] = inside
        return out

    def values_at(
        self, base: Mapping[str, float], layout: Layout, depth: float, m_anchor: float
    ) -> dict[str, float]:
        """Start values: the base fit's, with this layout, the level at the base's depth into the
        majority edge and (when m₁ is fitted) the anchor's mass kept."""
        values = dict(self.request.start) | dict(base)
        level_k = self.frame.majority_edge(layout) + depth
        values |= self.within_rounding(self.frame.to_parameters(layout, level_k))
        if not self.held_m1:
            values["b1.mass_me"] = self.clip("b1.mass_me", m_anchor * layout[0][1])
        else:
            values["b1.mass_me"] = float(self.request.start["b1.mass_me"])
        return values

    def run(
        self,
        values: Mapping[str, float],
        held: set[str],
        starts: int | None,
        bounds: Mapping[str, Bounds] | None = None,
    ) -> FitResult:
        request = self.request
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
            budget_s=self.point_budget,
        )
        # Each point solves its own μ(T) roots, so no point depends on the ones before it.
        with mm.independent_chemical_potential():
            return self.two_step(step)

    def report(self, result: FitResult, score: float, label: str) -> None:
        self.iteration += 1
        if self.keep_type is not None and self.out_of_time():
            raise OutOfTimeError
        if self.on_iteration is None:
            return
        layout, _ = self.frame.from_parameters(result.parameters)
        where = ", ".join(
            f"band {j + 1} {layout[j][0] / K_PER_EV:.3f} eV x {layout[j][1]:.3g}"
            for j in self.frame.others
        )
        self.on_iteration(
            IterationUpdate(
                self.iteration,
                dict(result.parameters),
                score,
                None,
                time.perf_counter() - self.began,
                f"{label} {where}",
            )
        )

    def far_fit(self) -> FitResult:
        """Step 1: both other bands far away, the one-band model inside TPB."""
        request, frame = self.request, self.frame
        layout_far = self.far_layout()
        step_e = abs(float(request.start.get(self.level, 100.0))) or 100.0
        far_values = dict(request.start) | frame.to_parameters(
            layout_far, frame.majority_edge(layout_far) + (step_e if self.n_type else -step_e)
        )
        # The far bands' places are held by the search, not clipped to the user's bounds: a band
        # pulled into reach by narrow bounds would make the one-band baseline a two-band fit.
        level = self.level_bounds(layout_far, set(frame.others))
        far_values[self.level] = self.clip(self.level, far_values[self.level], level)
        far_hold = set(self.structural)
        for j in frame.others:
            far_hold |= self.far_held(j)
        return self.run(far_values, far_hold, None, level)

    def search(self, band: int, base: FitResult, far: set[int], joint: int | None) -> "Search":
        """Grid search of one band from `base`, every other band where `base` has it; the other
        `far` bands hold their weight and crossover. Its best valleys are refined, with `joint`
        (a placed band) free between its grid neighbours too."""
        frame = self.frame
        far = far - {band}
        fixed, base_level_k = frame.from_parameters(base.parameters)
        edges, ratios = self.grids(band, fixed, far | {band})
        depth = base_level_k - frame.majority_edge(fixed)
        m_anchor = frame.anchor_mass(base.parameters)
        extra = set(self.structural)
        for j in far:
            extra |= self.far_held(j)
        placed = len(frame.others) - len(far)
        dof = max(self.n_points - 2 - 2 * placed, 1)
        rows: Rows = []
        infeasible: set[tuple[int, int]] = set()

        def evaluate(i: int, k: int) -> float:
            layout = dict(fixed) | {band: (edges[i], ratios[k])}
            values = self.values_at(base.parameters, layout, depth, m_anchor)
            if not self.within_bounds(layout, far):
                infeasible.add((i, k))
                return math.inf
            try:
                level = self.point_level(layout, far, values)
                values[self.level] = self.clip(self.level, values[self.level], level)
                result = self.run(values, extra, POINT_STARTS, level)
            except ValueError:  # a start the model refuses
                return math.inf
            score = grid_score(result)
            if math.isfinite(score):
                self.counts["points"] += 1
                self.report(result, score, f"grid {self.counts['points']}")
                rows.append((edges[i], ratios[k], score, result))
                self.note_type(result)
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
                j_edges, j_ratios = self.grids(joint, j_layout, far | {joint})
                boxes[joint] = _neighbours(j_edges, j_ratios, *j_layout[joint])
            refined = self.follow(
                row[3], (row[0], row[1]), boxes, extra, far, edges, ratios, band, joint, moves
            )
            if refined is None or not math.isfinite(grid_score(refined)):
                continue
            self.counts["refined"] += 1
            self.report(refined, grid_score(refined), "refined")
            if refined_best is None or grid_score(refined) < grid_score(refined_best):
                refined_best = refined
        return Search(rows, refined_best, edges, ratios, infeasible, placed)

    def refine(
        self,
        point: FitResult,
        boxes: Mapping[int, Box],
        extra: set[str],
        far: set[int],
    ) -> FitResult | None:
        """The two-step fit from a grid point with the boxed bands' offsets and ratios free within
        their grid neighbours (as a box in TPB's parameters). None if the refined layout leaves a
        band's box (a relabelling of two like bands)."""
        request, frame = self.request, self.frame
        layout, _ = frame.from_parameters(point.parameters)
        # The parameters that carry a boxed band's place: its own offset and ratio, or, for band 1
        # placed from another anchor, the anchor's.
        moved: set[str] = set()
        for band in boxes:
            moved |= set(_anchor_names(frame, band))
        moved -= set(request.held)
        corners = _box_corners(frame, layout, boxes)
        # With band 1 far, its placeholder is not what the user's bounds are measured from; the
        # boxes, cut by `limits`, hold them.
        placeholder = self.anchor != 0 and 0 in far
        bounds = _corner_bounds(moved, corners, {} if placeholder else request.bounds)
        if not bounds:
            return None
        held = (set(extra) - set(bounds)) | (self.structural - set(bounds))
        level = self.level_bounds(layout, far)
        try:
            if self.keep_type is None or not level:
                refined = self.run(point.parameters, held, REFINE_STARTS, bounds | level)
            else:
                refined = self.run_of_type(
                    point.parameters, held, REFINE_STARTS, bounds | level, self.keep_type
                )
        except ValueError:
            return None
        self.note_type(refined)
        found, _ = frame.from_parameters(refined.parameters)
        if not _inside_boxes(found, boxes):
            return None
        return refined

    def follow(
        self,
        point: FitResult,
        centre: tuple[float, float],
        boxes: dict[int, Box],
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
        frame = self.frame
        found = self.refine(point, boxes, extra, far)
        best = found
        seen = {centre}
        while moves[0] > 0 and found is not None and math.isfinite(grid_score(found)):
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
                j_edges, j_ratios = self.grids(joint, j_layout, far | {joint})
                boxes[joint] = _neighbours(j_edges, j_ratios, *j_layout[joint])
            found = self.refine(found, boxes, extra, far)
            if found is not None and math.isfinite(grid_score(found)):
                if best is None or grid_score(found) < grid_score(best):
                    best = found
        return best

    def threshold(self, score: float, placed: int) -> float:
        dof = max(self.n_points - 2 - 2 * placed, 1)
        scale = max(1.0, score / dof) if math.isfinite(score) else 1.0
        return 3 * math.log(max(self.n_points, 2)) * scale

    def place_bands(
        self, first: dict[int, "Search"], far_fit: FitResult, far_score: float
    ) -> _Placed:
        """Steps 2–4: the band whose grid lowers χ² most is kept if it pays for itself, then the
        remaining band on its grid with the first held at its choice, then each again at the
        other's choice."""
        frame = self.frame
        candidates = {b: fit for b, found in first.items() if (fit := found.best()) is not None}
        placed = _Placed([], {}, True, far_fit, far_score, math.nan)
        if candidates:
            band_a = min(candidates, key=lambda b: grid_score(candidates[b]))
            fit_a = candidates[band_a]
            score_a = grid_score(fit_a)
            placed.last_threshold = self.threshold(score_a, 1)
            if score_a < far_score - placed.last_threshold:
                placed.kept.append(band_a)
                placed.chosen, placed.chosen_score = fit_a, score_a
                placed.windows[band_a] = first[band_a]
                # 3. The remaining band on its grid, the first band held at its choice (TPB only:
                # KPB has no other band to place).
                remaining = [b for b in frame.others if b != band_a]
                band_b = remaining[0] if remaining else band_a
                found_b = self.search(band_b, fit_a, {band_b}, band_a) if remaining else None
                fit_b = found_b.best() if found_b is not None else None
                if found_b is not None and fit_b is not None:
                    score_b = grid_score(fit_b)
                    placed.last_threshold = self.threshold(score_b, 2)
                    if score_b < score_a - placed.last_threshold:
                        placed.kept.append(band_b)
                        placed.chosen, placed.chosen_score = fit_b, score_b
                        placed.windows[band_b] = found_b
                        # 4. The first band again, with the second at its choice; if that moves
                        # the first band, the second once more, so that each window is taken with
                        # the other band at the final choice. A second move leaves the layout
                        # unsettled.
                        found_a = self.search(band_a, fit_b, set(), band_b)
                        placed.windows[band_a] = found_a
                        fit_a2 = found_a.best()
                        if fit_a2 is not None and grid_score(fit_a2) < placed.chosen_score:
                            placed.chosen, placed.chosen_score = fit_a2, grid_score(fit_a2)
                            found_b2 = self.search(band_b, fit_a2, set(), band_a)
                            placed.windows[band_b] = found_b2
                            fit_b2 = found_b2.best()
                            if fit_b2 is not None and grid_score(fit_b2) < placed.chosen_score:
                                placed.chosen, placed.chosen_score = fit_b2, grid_score(fit_b2)
                                placed.settled = False
        return placed

    def nearest_inside(
        self, parameters: Mapping[str, float], unneeded: Collection[int]
    ) -> dict[str, float]:
        """`parameters` with the unneeded bands as near their far places as the user's bounds let
        them; band 1's place also keeps the level and m₁, which are measured from it, in theirs."""
        frame, far = self.frame, set(unneeded)
        layout, level_k = frame.from_parameters(parameters)
        values = dict(parameters)
        if self.anchor != 0 and 0 in far:
            edges, ratios = self.limits(0, layout, far)
            low, high = self.user_range(self.level)
            room = min(LEVEL_ROOM_EV * K_PER_EV, (high - low) / 2)
            level = (level_k - high + room, level_k - low - room)
            mass = frame.anchor_mass(parameters)
            if not self.held_m1:
                low, high = self.user_range("b1.mass_me")
                both = _overlap(ratios, (low / mass, high / mass))
                ratios = both if both[0] <= both[1] else ratios
            edge, ratio = layout[0]
            # Where the bounds of the bands leave the level no room, the place nearest to it.
            edge = _into(_into(edge, level), edges)
            allowed = _overlap(edges, level)
            for other in far - {0}:
                edge = self.shared_place(edge, allowed, layout[other][0], other)
            layout[0] = (edge, _into(ratio, ratios))
            if not self.held_m1:
                values["b1.mass_me"] = _into(mass * layout[0][1], self.user_range("b1.mass_me"))
        for band in far - {0}:
            edges, ratios = self.limits(band, layout, set())
            layout[band] = (_into(layout[band][0], edges), _into(layout[band][1], ratios))
        placed = self.within_rounding(frame.to_parameters(layout, level_k))
        placed[self.level] = _into(placed[self.level], self.user_range(self.level))
        # A place that did not move keeps its exact value.
        for name, value in placed.items():
            if abs(value - values[name]) > 1e-9 * max(abs(value), 1.0) or name in self.structural:
                values[name] = value
        return values

    def shared_place(self, edge: float, allowed: Range, far: float, band: int) -> float:
        """Band 1's edge from the anchor, `edge` or one that leaves both band 1 and `band`, also
        not needed, more room: the bounds limit how far apart the two lie, so what one gains the
        other can lose. The nearer of the two is put as far away as it goes."""
        low, high = self.user_range(_offset(band))
        side_1, side = self.frame.side(0), self.frame.side(band)

        def nearer(place: float) -> float:
            other = _into(far, (place + low, place + high))
            return min(side_1 * place, side * other)

        # `nearer` is piecewise linear: its maximum lies at an end, at a kink or where both bands
        # are as far away.
        places = [*allowed, *(far - b for b in (low, high))]
        if side_1 != side:
            places += [-b / 2 for b in (low, high)]
        possible = [p for p in places if math.isfinite(p) and allowed[0] <= p <= allowed[1]]
        return max((edge, *possible), key=nearer)

    def in_sight(self, parameters: Mapping[str, float], bands: Collection[int]) -> bool:
        """Whether one of these bands, of the majority type, shares the majority's carriers."""
        frame = self.frame
        layout, level_k = frame.from_parameters(parameters)
        assert self.request.band_structure is not None
        valleys = self.request.band_structure.valleys
        kind = "cb" if self.n_type else "vb"
        side = 1.0 if self.n_type else -1.0
        majority = min(
            (b for b in range(self.n_bands) if frame.types[b] == kind and b not in bands),
            key=lambda b: side * layout[b][0],
            default=self.anchor,
        )
        level = max(side * level_k, side * layout[majority][0])
        return any(
            frame.types[b] == kind
            and carries_with_majority(
                self.request,
                side * layout[b][0] - level - frame.closing(b),
                valleys[b] / valleys[majority],
                layout[b][1] / layout[majority][1],
            )
            for b in bands
        )

    def place_inside(self, placed: _Placed, first: dict[int, "Search"]) -> None:
        """Move the bands not kept from their far places to inside the user's bounds, as an answer
        never leaves them. Where they still change the curves there (χ² above that of the far
        places by more than a band's threshold, or a share of the majority carriers, which only A
        would show), the bounds force them in, and the best layout
        found inside the bounds is the answer."""
        frame = self.frame
        unneeded = [b for b in frame.others if b not in placed.kept]
        if not unneeded or not math.isfinite(placed.chosen_score):
            return
        far_place = placed.chosen.parameters
        inside = self.nearest_inside(far_place, unneeded)
        if all(abs(inside[n] - far_place[n]) <= 1e-9 * max(abs(far_place[n]), 1.0) for n in inside):
            return
        hold = set(self.structural).union(*(self.far_held(b) for b in unneeded))
        try:
            best: FitResult | None = self.run(inside, hold, REFINE_STARTS)
        except ValueError:
            best = None
        best = best if best is not None and math.isfinite(grid_score(best)) else None
        limit = placed.chosen_score + self.threshold(placed.chosen_score, len(placed.kept))
        if len(unneeded) == self.n_bands - 1 == 1:
            # With one other band, its grid lay inside the bounds and is compared with too.
            found = first[unneeded[0]].best()
            score = grid_score(found) if found is not None else math.inf
            limit = min(limit, score + self.threshold(score, 1))
        # Only the bands that had to move: the bounds of the others do not hold them.
        far_layout, _ = frame.from_parameters(far_place)
        near_layout, _ = frame.from_parameters(inside)
        held_in = [
            b
            for b in unneeded
            if any(
                abs(x - y) > 1e-6 * max(abs(x), 1e-3)
                for x, y in zip(far_layout[b], near_layout[b], strict=True)
            )
        ]
        if best is None or grid_score(best) > limit or self.in_sight(best.parameters, held_in):
            placed.forced = tuple(held_in or unneeded)
            best = self.best_inside(
                best, dataclasses.replace(placed.chosen, parameters=inside), first
            )
        if best is None:
            placed.chosen = dataclasses.replace(
                placed.chosen, parameters=inside, status="failed", message=NOT_INSIDE_BOUNDS
            )
            return
        placed.chosen, placed.chosen_score = best, grid_score(best)
        self.report(best, placed.chosen_score, "inside")

    def best_inside(
        self, moved: FitResult | None, base: FitResult, first: dict[int, "Search"]
    ) -> FitResult | None:
        """The best layout with every band inside the user's bounds: `moved`, or one of the grids
        with no band far away (for one other band, its first grid was that)."""
        others = self.frame.others
        best = moved
        for band in others:
            if len(others) == 1:
                found = first[band].best()
            else:
                joint = next(b for b in others if b != band)
                found = self.search(band, best or base, set(), joint).best()
            if found is not None and (best is None or grid_score(found) < grid_score(best)):
                best = found
        return best

    def window_statuses(self, first: dict[int, "Search"], placed: _Placed) -> _Windows:
        """Step 5: each kept band's window on its grid; a band not kept is not known."""
        request, frame, anchor, shapes = self.request, self.frame, self.anchor, self.shapes
        chosen = placed.chosen
        statuses = dict(chosen.parameter_status)
        window_ranges: dict[str, tuple[float, float]] = {}
        window_open: dict[str, tuple[bool, bool]] = {}
        searched: dict[str, tuple[float, float]] = {}
        chosen_layout, _ = frame.from_parameters(chosen.parameters)
        reported = self.structural - set(request.held)
        bracketed_bands: set[int] = set()
        unbracketed: list[int] = []
        for band in frame.others:
            names = _anchor_names(frame, band)
            found = placed.windows.get(band, first[band])
            searched |= _searched_ranges(anchor, chosen_layout, band, names, found, reported)
            if band not in placed.kept:
                _not_known(statuses, request.held, _all_names(frame, band))
                if shapes[band] == "kane":
                    _not_known(statuses, request.held, {KANE_GAP})
                continue
            bracketed = self.band_window(
                band, found, placed, chosen_layout, reported, (window_ranges, window_open)
            )
            if bracketed:
                bracketed_bands.add(band)
            else:
                unbracketed.append(band)
                if shapes[band] == "kane":
                    # A freed E_K is conditional on the band's place, which the grid did not
                    # bracket.
                    _not_known(statuses, request.held, {KANE_GAP})
            for name in names:
                if name in reported:
                    statuses[name] = "estimated" if bracketed else "not_determined"
        # With another anchor, TPB and KPB measure the level, every offset and ratio, m₁ and the
        # amplitude from band 1: without band 1 kept and placed (bracketed), they rest on its
        # placeholder.
        if anchor != 0 and 0 not in bracketed_bands:
            _not_known(statuses, request.held, reported | {self.level, "b1.mass_me", "A", "F"})
            if shapes[0] == "kane":
                _not_known(statuses, request.held, {KANE_GAP})
        # So does the level where the majority edge is another band's whose place is not determined.
        if frame.majority_band(chosen_layout, placed.kept) in unbracketed:
            _not_known(statuses, request.held, {self.level, "b1.mass_me", "A", "F"})
        # What the search held, not the user, is free in the answer.
        released = set(chosen.held) - set(request.held)
        _not_known(statuses, request.held, {n for n in released if statuses.get(n) == "held"})
        return _Windows(
            statuses,
            self.ranges_inside(searched),
            self.ranges_inside(window_ranges),
            window_open,
            unbracketed,
            reported,
        )

    def ranges_inside(self, ranges: Mapping[str, Range]) -> dict[str, Range]:
        """Ranges of parameters within the user's bounds: a grid taken while band 1 was far is
        reported from its place in the answer, which can shift its ends past them."""
        inside = {}
        for name, (low, high) in ranges.items():
            user = self.user_range(name)
            inside[name] = (_into(low, user), _into(high, user))
        return inside

    def band_window(
        self,
        band: int,
        found: "Search",
        placed: _Placed,
        chosen_layout: Layout,
        reported: set[str],
        windows: tuple[dict[str, tuple[float, float]], dict[str, tuple[bool, bool]]],
    ) -> bool:
        """Set a kept band's χ² window of each reported parameter in `windows` (ranges, open
        sides) and return whether the grid brackets it."""
        window_ranges, window_open = windows
        names = _anchor_names(self.frame, band)
        window = score_window(placed.chosen_score, max(self.n_points - 2 - 2 * found.placed, 1))
        near = [r for r in found.rows if r[2] <= window]
        # A window next to a skipped grid point (outside the bounds) is open there: the grid
        # cannot say the χ² rises beyond it. Neither can a point where the level stopped on its
        # bound: its χ² rises because it could not follow the band.
        index = {(found.edges.index(r[0]), found.ratios.index(r[1])) for r in near}
        blocking = found.infeasible | {
            (found.edges.index(r[0]), found.ratios.index(r[1]))
            for r in found.rows
            if r[2] > window and self.level in r[3].at_bounds
        }
        skipped = [
            (i, k, di, dk)
            for i, k in index
            for di in (-1, 0, 1)
            for dk in (-1, 0, 1)
            if (i + di, k + dk) in blocking
        ]
        blocked = bool(skipped)
        # The choice itself counts, as in DPB: a minimum sharper than the grid leaves no grid
        # point in the window, yet the grid points around it still bracket it.
        # As good a layout in another valley leaves the place open, as in DPB.
        cell = _cell(found, chosen_layout[band])
        bracketed = placed.settled and not placed.forced and not blocked and _connected(index, cell)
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
            opened = _open_toward_skipped(grid, axis, skipped, opened)
            window_ranges[name], window_open[name] = _from_anchor(
                self.anchor, chosen_layout, band, name, span, opened
            )
            bracketed &= inside_grid
        return bracketed

    def message(self, placed: _Placed, unbracketed: list[int]) -> str | None:
        frame, kept, quantities = self.frame, placed.kept, self.quantities
        if placed.chosen.status == "failed":
            return placed.chosen.message
        if placed.forced:
            which = " and ".join(str(b + 1) for b in placed.forced)
            return (
                f"Band {which} is not needed, but its bounds keep it close enough to change the"
                " curves: the values are the best layout found inside them"
                if len(placed.forced) == 1
                else f"Bands {which} are not needed, but their bounds keep them close enough to"
                " change the curves: the values are the best layout found inside them"
            )
        if len(kept) == len(frame.others):
            message = placed.chosen.message
            if unbracketed:
                which = " and ".join(str(b + 1) for b in unbracketed)
                message = (
                    f"Band {which}'s grid window reaches the edge of its grid or a skipped point:"
                    " its place is not determined"
                    if len(unbracketed) == 1
                    else f"Bands {which}: their grid windows reach the edge of their grids or a"
                    " skipped point, so their places are not determined"
                )
            if not placed.settled:
                message = (
                    f"Bands {frame.others[0] + 1} and {frame.others[1] + 1} moved each other"
                    " between grid searches: their places are not settled"
                )
        elif kept:
            message = (
                f"Band {next(b for b in frame.others if b not in kept) + 1} does not lower the χ²"
                f" of {_chosen_by(quantities)} enough to be kept"
            )
        elif len(frame.others) == 1:
            message = (
                f"Band {frame.others[0] + 1} does not lower the χ² of {_chosen_by(quantities)}"
                " enough to be kept"
            )
        else:
            message = (
                f"Neither band {frame.others[0] + 1} nor band {frame.others[1] + 1} lowers the χ²"
                f" of {_chosen_by(quantities)} enough to be kept"
            )
        return message

    def result(self, placed: _Placed, window: _Windows, far_score: float) -> FitResult:
        """The choice with the statuses, message and grid of the nested fit."""
        request, frame, chosen = self.request, self.frame, placed.chosen
        statuses, reported = window.statuses, window.reported
        released = set(chosen.held) - set(request.held)
        determined = len(placed.kept) == len(frame.others) and all(
            statuses.get(n) == "estimated" for n in reported
        )
        status = chosen.status
        if status == "converged" and not determined:
            status = "not_determined"
        message = self.message(placed, window.unbracketed)

        def at_user_bound(name: str) -> bool:
            b = request.bounds.get(name)
            if b is None:
                return False
            value = float(chosen.parameters[name])
            tolerance = 1e-9 * max(abs(b.lower), abs(b.upper), 1.0)
            return abs(value - b.lower) <= tolerance or abs(value - b.upper) <= tolerance

        # A structural value at its refinement box is at a grid neighbour, not at a bound the user
        # set.
        at_bounds = tuple(
            a
            for a in chosen.at_bounds
            if a not in released and (a not in self.structural or at_user_bound(a))
        )
        # A place the search held can be on a bound too: a grid node on it, or a band not needed.
        at_bounds += tuple(
            sorted(n for n in self.structural & released - set(at_bounds) if at_user_bound(n))
        )
        diagnostics = chosen.diagnostics
        if diagnostics is not None:
            nested_grid = NestedGrid(
                points=self.counts["points"],
                refined=self.counts["refined"],
                band_2_kept=bool(placed.kept),
                chi2_far=far_score,
                chi2_chosen=placed.chosen_score,
                chi2_threshold=placed.last_threshold,
                searched=window.searched,
                window=window.ranges,
                window_open=window.opened,
                elapsed_s=time.perf_counter() - self.began,
                bands_kept=tuple(sorted(b + 1 for b in placed.kept)),
                bands=self.n_bands,
                settled=placed.settled,
                bands_searched=tuple(sorted(b + 1 for b in frame.others)),
                open_reason=(
                    NestedOpenReason("bounds_hold_band", bands=tuple(b + 1 for b in placed.forced))
                    if placed.forced and chosen.status != "failed"
                    else None
                ),
            )
            engine = diagnostics.engine
            if engine is not None:
                engine = dataclasses.replace(
                    engine,
                    band_parameters_from="nested",
                    conditional_on=tuple(
                        dict.fromkeys((*sorted(reported), *engine.conditional_on))
                    ),
                    nested=nested_grid,
                )
            diagnostics = dataclasses.replace(
                diagnostics,
                engine=engine,
                termination=(
                    f"nested grids of {self.counts['points']} band layouts, chosen by the χ² of"
                    f" {_chosen_by(self.quantities)} (bands kept: "
                    + (", ".join(str(b + 1) for b in sorted(placed.kept)) or "none")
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
    rows: Rows
    refined: FitResult | None
    edges: list[float]
    ratios: list[float]
    infeasible: set[tuple[int, int]]
    placed: int

    def best(self) -> FitResult | None:
        if not self.rows:
            return self.refined
        grid_best: FitResult = min(self.rows, key=lambda r: r[2])[3]
        if self.refined is not None and grid_score(self.refined) <= grid_score(grid_best):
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


def _from_anchor(
    anchor: int,
    chosen_layout: Layout,
    band: int,
    name: str,
    span: tuple[float, float],
    opened: tuple[bool, bool],
) -> tuple[tuple[float, float], tuple[bool, bool]]:
    """A range of a band's edge or ratio from the anchor in TPB's parameter `name`: band 1's place
    from another anchor is that anchor's offset negated and ratio inverted; another band's is
    measured from band 1 at its chosen place."""
    lo, hi = span
    is_offset = name.endswith("edge_offset_k")
    if band == 0 and anchor != 0:
        mapped = (-hi, -lo) if is_offset else (1.0 / hi, 1.0 / lo)
        return mapped, (opened[1], opened[0])
    e1, m1 = chosen_layout[0]
    if is_offset:
        return (lo - e1, hi - e1), opened
    return (lo / m1, hi / m1), opened


def _searched_ranges(
    anchor: int,
    chosen_layout: Layout,
    band: int,
    names: tuple[str, ...],
    found: "Search",
    reported: set[str],
) -> dict[str, tuple[float, float]]:
    """The range each reported parameter of a band's grid spans."""
    searched: dict[str, tuple[float, float]] = {}
    for name, grid in zip(names, (found.edges, found.ratios), strict=True):
        if name in reported and len(grid) > 0:
            searched[name] = _from_anchor(
                anchor,
                chosen_layout,
                band,
                name,
                (float(min(grid)), float(max(grid))),
                (False, False),
            )[0]
    return searched


def _not_known(
    statuses: dict[str, ParameterStatus],
    held: Collection[str],
    names: tuple[str, ...] | set[str],
) -> None:
    for name in names:
        if name in statuses and statuses[name] != "fixed" and name not in held:
            statuses[name] = "not_determined"


def _open_toward_skipped(
    grid: list[float],
    axis: int,
    skipped: list[tuple[int, int, int, int]],
    opened: tuple[bool, bool],
) -> tuple[bool, bool]:
    for i, k, di, dk in skipped:
        step = (di, dk)[axis]
        if step == 0:
            continue
        here = grid[(i, k)[axis]]
        beyond = grid[(i, k)[axis] + step]
        low = beyond < here
        opened = (opened[0] or low, opened[1] or not low)
    return opened


def _cell(found: "Search", place: tuple[float, float]) -> set[tuple[int, int]]:
    """The grid points around a place: the corners of its cell."""

    def around(grid: list[float], value: float) -> list[int]:
        order = sorted(range(len(grid)), key=lambda i: grid[i])
        below = [i for i in order if grid[i] <= value]
        above = [i for i in order if grid[i] >= value]
        return [*below[-1:], *above[:1]]

    edge, ratio = place
    return {(i, k) for i in around(found.edges, edge) for k in around(found.ratios, ratio)}


def _connected(points: set[tuple[int, int]], cell: set[tuple[int, int]]) -> bool:
    """Whether the grid points of a χ² window form one region with the cell of the choice."""
    left, reached = set(points) - cell, set(cell)
    while left:
        near = {(i, k) for i, k in left if any(abs(i - a) <= 1 >= abs(k - b) for a, b in reached)}
        if not near:
            return False
        reached = near
        left -= near
    return True


def _box_corners(frame: _Frame, layout: Layout, boxes: Mapping[int, Box]) -> list[dict[str, float]]:
    """The parameters at every corner of the boxes, the other bands as in `layout`."""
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
    return corners


def _corner_bounds(
    moved: set[str], corners: list[dict[str, float]], outer_bounds: Mapping[str, Bounds]
) -> dict[str, Bounds]:
    """Bounds of each moved parameter over the corners, within the request's, where not empty."""
    bounds: dict[str, Bounds] = {}
    for name in moved:
        lo = min(c[name] for c in corners)
        hi = max(c[name] for c in corners)
        outer = outer_bounds.get(name)
        if outer is not None:
            lo, hi = max(lo, outer.lower), min(hi, outer.upper)
        if not lo < hi:
            continue
        bounds[name] = Bounds(lo, hi)
    return bounds


def _inside_boxes(found: Layout, boxes: Mapping[int, Box]) -> bool:
    for band, ((e_lo, e_hi), (r_lo, r_hi)) in boxes.items():
        edge, ratio = found[band]
        tolerance = 1e-6 * max(abs(e_lo), abs(e_hi), 1.0)
        if not (e_lo - tolerance <= edge <= e_hi + tolerance):
            return False
        if not (r_lo * (1 - 1e-6) <= ratio <= r_hi * (1 + 1e-6)):
            return False
    return True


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

"""Kane + parabolic (KPB) fit with band 2 placed from the neural net's proposals instead of a grid.

The fit of `band_parameters_from` "nested" for KPB S + ρ (+ R_H), with the steps of the explicit
DPB net fit (`neural_band_fit`) on KPB's parameters: the far fit of the nested KPB fit (band 2 far
away, the one-band model inside KPB); `SAMPLES` net samples of band 2's offset, mass ratio, filling
and weight b₂, read under the held Kane gap E_K; each as a held-structure two-step point fit; the
best distinct points refined in a local box; band 2 kept by the same χ² test of S (+ R_H); and Δ
and m₂/m₁ estimated only where their profiles close inside the search range and no fit as good
lies outside it. The search range is the KPB grid's, cut by the user's bounds.
"""

import dataclasses
import math
import time
from collections.abc import Callable, Mapping

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_composition import (
    BandComposition,
    ParabolicBand,
    chemical_potentials,
    zero_temperature_excess,
)
from seeband_core.grain_boundary import base_scattering
from seeband_core.model_interface import (
    Bounds,
    FitRequest,
    FitResult,
    IterationCallback,
    NestedGrid,
    Quantity,
)
from seeband_core.nested_grid import (
    GAPS_EV,
    K_PER_EV,
    POINT_STARTS,
    RATIOS,
    SHIFTS_EV,
    BandFit,
    fit_off_grid,
    grid_score,
    held_level,
    points_of,
    score_window,
)
from seeband_core.nested_three_band_fit import (
    KANE_GAP,
    NESTED_KANE_PARABOLIC_MODES,
    NESTED_KANE_PARABOLIC_REFUSAL,
    _anchor,
    _chosen_by,
    _Frame,
    _majority_n_type,
    _NestedRun,
)
from seeband_core.neural_band_fit import (
    BRANCH_SAMPLES,
    FORCED_IN,
    NO_NET,
    SAMPLES,
    SEED,
    UNSURE_BRANCH,
    Window,
    _box,
    _diagnostics,
    _distinct_best,
    _far_in_bounds,
    _on_user_bound,
    _Search,
    _span,
)
from seeband_core.start_net import kpb_start_net

OFFSET, RATIO, WEIGHT, MASS = "b2.edge_offset_k", "b2.mass_ratio", "b2.weight", "b1.mass_me"
FERMI = "fermi_energy"
# The net's E_K condition: log10 E_K in eV, centred and scaled as in training.
LOG_GAP_CENTRE, LOG_GAP_SCALE = -0.75, 1.0
# μ at 300 K, where the net's filling target is read.
REFERENCE_T_K = 300.0
# E_F(0) is searched this far beyond the band edges, K; bisection steps to the last bit.
_REACH_K = 60.0 * K_PER_EV
_BISECTIONS = 200
_SIGN = {"vb": -1.0, "cb": 1.0}


def _composition(
    request: FitRequest, offset: float, ratio: float, fermi: float, m1: float
) -> BandComposition:
    structure = request.band_structure
    assert structure is not None
    gap = float(request.start[KANE_GAP])
    bands = tuple(
        ParabolicBand(
            f"b{i + 1}",
            structure.types[i],  # type: ignore[arg-type]
            structure.valleys[i],
            0.0 if i == 0 else offset,
            1.0 if i == 0 else ratio,
            kane_gap_ev=gap if structure.shapes[i] == "kane" else 0.0,
        )
        for i in range(2)
    )
    return BandComposition(bands, fermi, m1)


def _mu300(composition: BandComposition) -> float:
    return float(chemical_potentials(composition, [REFERENCE_T_K]).mu_k[0])


def _bisect(function: Callable[[float], float], low: float, high: float, target: float) -> float:
    """The argument where the increasing `function` reaches `target`, to the last bit."""
    for _ in range(_BISECTIONS):
        mid = 0.5 * (low + high)
        if mid in (low, high):
            break
        if function(mid) < target:
            low = mid
        else:
            high = mid
    return 0.5 * (low + high)


def _intrinsic_fermi(request: FitRequest, offset: float, ratio: float, m1: float) -> float:
    """E_F(0) of no net carriers: mid-gap with a gap, else where both fillings agree."""
    types = request.band_structure.types  # type: ignore[union-attr]
    edges = np.array([0.0, offset])
    signs = np.array([_SIGN[t] for t in types])
    vb, cb = edges[signs < 0].max(), edges[signs > 0].min()
    if cb >= vb:
        return float((vb + cb) / 2)
    return _bisect(
        lambda ef: zero_temperature_excess(_composition(request, offset, ratio, ef, m1)),
        float(cb),
        float(vb),
        0.0,
    )


def _fermi_for_filling(
    request: FitRequest, offset: float, ratio: float, filling: float, zero_density: bool, m1: float
) -> float:
    """E_F(0) whose μ at 300 K matches the net's filling target f (in units of 3 asinh of
    k_B·300 K): from μ of the same bands with no net carriers for mixed types, else from the
    innermost edge of the bands, positive inside them (`composition_gen.labels` of the tool)."""
    types = request.band_structure.types  # type: ignore[union-attr]
    mixed = len(set(types)) == 2
    f = 3.0 * math.sinh(filling)
    if mixed:
        intrinsic = _intrinsic_fermi(request, offset, ratio, m1)
        if zero_density:
            return intrinsic
        target = _mu300(_composition(request, offset, ratio, intrinsic, m1)) + REFERENCE_T_K * f
        low, high = min(0.0, offset) - _REACH_K, max(0.0, offset) + _REACH_K
    elif types[0] == "cb":
        target = min(0.0, offset) + REFERENCE_T_K * f
        low, high = min(0.0, offset), max(0.0, offset) + _REACH_K
    else:
        target = max(0.0, offset) - REFERENCE_T_K * f
        low, high = min(0.0, offset) - _REACH_K, max(0.0, offset)
    # μ(300 K) rises with E_F(0); one type holds no carriers with E_F at its innermost edge.
    span = 1e-9 * max(abs(low), abs(high), 1.0)
    if not mixed:
        low, high = (low + span, high) if types[0] == "cb" else (low, high - span)

    def mu(ef: float) -> float:
        return _mu300(_composition(request, offset, ratio, ef, m1))

    if not mu(low) <= target <= mu(high):
        raise ValueError("The net's filling lies beyond the reach of E_F")
    return _bisect(mu, low, high, target)


def _offset_sign(configuration: str) -> float:
    # The net's offset: the gap for mixed types (CB − VB edge), else how much deeper band 2 lies.
    return -1.0 if configuration in ("cb_vb", "vb_vb") else 1.0


def kpb_proposal(
    request: FitRequest, theta: dict[str, float], zero_density: bool, zero_gap: bool
) -> dict[str, float] | None:
    """One net sample in KPB's parameters, or None where it has no physical layout."""
    structure = request.band_structure
    assert structure is not None
    configuration = "_".join(structure.types)
    offset = 0.0 if zero_gap else theta["offset_ev"] * _offset_sign(configuration) * K_PER_EV
    ratio = 10.0 ** theta["log_mass_ratio"]
    m1 = float(request.start[MASS])
    try:
        fermi = _fermi_for_filling(request, offset, ratio, theta["filling"], zero_density, m1)
    except (ValueError, ArithmeticError, mm.ChemicalPotentialError):
        return None
    values = {OFFSET: offset, RATIO: ratio, FERMI: fermi}
    if WEIGHT in request.start and request.fit_mode != "kpb_s":
        values[WEIGHT] = 10.0 ** theta["log_weight"]
    for name, b in request.bounds.items():
        if name in values and name not in request.held:
            values[name] = min(max(values[name], b.lower), b.upper)
    return values if all(math.isfinite(v) for v in values.values()) else None


def kpb_proposals(request: FitRequest) -> tuple[list[dict[str, float]], str | None]:
    """The net's samples in KPB's parameters, or none with the reason."""
    structure = request.band_structure
    assert structure is not None
    configuration = "_".join(structure.types)
    net = kpb_start_net()
    extra = {
        "kane_first": 1.0 if structure.shapes[0] == "kane" else 0.0,
        "log_kane_gap": (math.log10(float(request.start[KANE_GAP])) - LOG_GAP_CENTRE)
        / LOG_GAP_SCALE,
    }
    try:
        inputs = net.inputs(
            request.measurements,
            configuration,
            base_scattering(request.scattering) or "",
            request.fit_mode,
            float(structure.valleys[0]),
            float(structure.valleys[1]),
            extra,
        )
    except ValueError as error:
        return [], str(error)
    samples, probabilities = net.sample(inputs, SAMPLES, SEED)
    p = probabilities[0]
    branches = [(False, False)]
    if configuration in ("vb_cb", "cb_vb"):
        branches = [(bool(p[0] > 0.5), bool(p[1] > 0.5))]
        if UNSURE_BRANCH[0] < p[0] < UNSURE_BRANCH[1]:
            branches.append((bool(p[0] <= 0.5), bool(p[1] > 0.5)))
        if UNSURE_BRANCH[0] < p[1] < UNSURE_BRANCH[1]:
            branches.append((bool(p[0] > 0.5), bool(p[1] <= 0.5)))
    out = []
    for j in range(SAMPLES):
        theta = dict(zip(net.targets, (float(x) for x in samples[0, j]), strict=True))
        for b, (zero_density, zero_gap) in enumerate(branches):
            if b and j >= BRANCH_SAMPLES:
                break
            values = kpb_proposal(request, theta, zero_density, zero_gap)
            if values:
                out.append(values)
    return out, None


def _grid_nodes(types: tuple[str, ...]) -> list[float]:
    """Band 2's offsets on the KPB grid (band 1 as the anchor), K."""
    if types[0] == types[1]:
        deeper = -1.0 if types[0] == "vb" else 1.0
        return [deeper * d * K_PER_EV for d in SHIFTS_EV]
    side = 1.0 if types[1] == "cb" else -1.0
    return [side * g * K_PER_EV for g in GAPS_EV]


class _KaneSearch(_Search):
    offset, ratio = OFFSET, RATIO

    def __init__(self, nested: _NestedRun, far_fit: FitResult) -> None:
        request = nested.request
        self.nested, self.request, self.far = nested, request, far_fit
        self.point_budget = nested.point_budget
        self.rows: list[FitResult] = []
        types = tuple(request.band_structure.types)  # type: ignore[union-attr]
        self.box: dict[str, Bounds] = {}
        if OFFSET not in request.held:
            self.box[OFFSET] = _box(request, OFFSET, _grid_nodes(types))
        if RATIO not in request.held:
            self.box[RATIO] = _box(request, RATIO, RATIOS)

    def _fit(self, step: FitRequest) -> FitResult:
        with mm.independent_chemical_potential():
            return self.nested.two_step(step)

    def candidates(self, net: list[dict[str, float]]) -> list[dict[str, float]]:
        request = self.request
        physical = {k: float(request.start[k]) for k in (OFFSET, RATIO, FERMI)}
        out: list[dict[str, float]] = []
        for c in [physical, *net]:
            c = dict(c)
            for name, b in self.box.items():
                c[name] = min(max(c[name], b.lower), b.upper)
            for name in (OFFSET, RATIO):
                if name in request.held:
                    c[name] = float(request.start[name])
            if not any(
                abs(c[OFFSET] - o[OFFSET]) < 1e-3 and abs(math.log(c[RATIO] / o[RATIO])) < 1e-3
                for o in out
            ):
                out.append(c)
        return out

    def _starts(self, cand: Mapping[str, float]) -> list[dict[str, float]]:
        """The candidate seeded from its own E_F (and b₂), and from the far fit's depth into the
        majority edge, m₁ and b₂."""
        nested, request = self.nested, self.request
        frame = nested.frame
        base = dict(request.start) | dict(self.far.parameters)
        own = base | dict(cand)
        layout, fermi = frame.from_parameters(self.far.parameters)
        depth = fermi - frame.majority_edge(layout)
        placed, _ = frame.from_parameters(base | {OFFSET: cand[OFFSET], RATIO: cand[RATIO]})
        seeded = nested.values_at(base, placed, depth, frame.anchor_mass(self.far.parameters))
        out = []
        for start in (own, seeded):
            for name, b in request.bounds.items():
                if name in start and name not in request.held:
                    start[name] = float(np.clip(start[name], b.lower, b.upper))
            out.append(start)
        return out

    def point(self, cand: Mapping[str, float]) -> FitResult | None:
        nested = self.nested
        found = None
        for start in self._starts(cand):
            try:
                result = nested.run(start, {OFFSET, RATIO}, POINT_STARTS)
            except ValueError:
                continue
            if found is None or grid_score(result) < grid_score(found):
                found = result
        if found is not None and math.isfinite(grid_score(found)):
            nested.counts["points"] += 1
            nested.report(found, grid_score(found), f"candidate {nested.counts['points']}")
            self.rows.append(found)
            return found
        return None


def fit_neural_kane(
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
    held = held_level(request)
    if held is not None:
        return fit_off_grid(request, held, two_step, on_iteration)
    types = tuple(structure.types)
    n_type = _majority_n_type(request)
    frame = _Frame(types, _anchor(request, types, n_type), n_type)
    nested = _NestedRun(request, two_step, on_iteration, frame, {OFFSET, RATIO})
    far_fit = nested.far_fit()
    far_score = grid_score(far_fit)
    nested.report(far_fit, far_score, "far")
    quantities: tuple[Quantity, ...] = tuple(
        q for q in ("seebeck", "hall") if q in request.measurements
    )
    n = points_of(request, quantities)
    dof = max(n - 4, 1)
    search = _KaneSearch(nested, far_fit)
    net, refused = kpb_proposals(request)
    points = [p for p in (search.point(c) for c in search.candidates(net)) if p is not None]
    picked = _distinct_best(points, OFFSET, RATIO)
    refined = [r for r in (search.refine(p) for p in picked) if r is not None]
    for r in refined:
        nested.counts["refined"] += 1
        nested.report(r, grid_score(r), "refined")
    pool = picked + refined
    best = min(pool, key=grid_score) if pool else None
    best_score = grid_score(best) if best is not None else math.inf
    # BIC's 3 ln N on the χ² scale of the window, as in the nested fit.
    scale = max(1.0, best_score / dof) if math.isfinite(best_score) else 1.0
    threshold = 3 * math.log(max(n, 2)) * scale
    keep = best is not None and best_score < far_score - threshold
    forced = False
    if keep:
        assert best is not None
        chosen, chosen_score = best, best_score
    else:
        chosen, chosen_score, forced = _far_in_bounds(search, far_fit, far_score, best, threshold)
    held_out = {name for name in (OFFSET, RATIO) if name not in request.held}
    # The band placed from the anchor, by number: band 2, or band 1 when band 2 is the anchor.
    other = frame.others[0] + 1
    statuses = dict(chosen.parameter_status)
    window: Window = ({}, {})
    if keep:
        fitted = search.rows + refined
        if any(chosen is r for r in refined):
            bracketed, window = search.bracketed(chosen, chosen_score, dof, fitted)
        else:
            bracketed = False
            window = _span([chosen, *fitted], score_window(chosen_score, dof), search.box)
        for name in held_out:
            statuses[name] = "estimated" if bracketed else "not_determined"
        message = chosen.message
    else:
        for name in held_out:
            statuses[name] = "not_determined"
        if WEIGHT in statuses and statuses[WEIGHT] not in ("fixed", "held"):
            statuses[WEIGHT] = "not_determined"
        if chosen.status == "failed":
            message = chosen.message
        else:
            message = (
                FORCED_IN
                if forced
                else f"Band {other} does not lower the χ² of {_chosen_by(quantities)} enough to"
                " be kept"
            )
    if not net:
        message = (
            NO_NET + (f" ({refused})" if refused else "") + (f". {message}" if message else "")
        )
    determined = keep and all(statuses.get(name) == "estimated" for name in held_out)
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    grid = NestedGrid(
        points=len(search.rows),
        refined=len(refined),
        band_2_kept=keep,
        chi2_far=far_score,
        chi2_chosen=chosen_score,
        chi2_threshold=threshold,
        searched={name: (b.lower, b.upper) for name, b in search.box.items()},
        window=window[0],
        window_open=window[1],
        elapsed_s=time.perf_counter() - nested.began,
        bands_kept=(other,) if keep else (),
        bands=2,
        bands_searched=(other,),
        search="net",
        proposals=len(net),
    )
    return dataclasses.replace(
        chosen,
        status=status,
        message=message,
        held=tuple(h for h in chosen.held if h not in held_out),
        at_bounds=tuple(a for a in chosen.at_bounds if a not in held_out)
        + tuple(sorted(n for n in held_out if _on_user_bound(request, n, chosen.parameters[n]))),
        parameter_status=statuses,
        diagnostics=_diagnostics(chosen, grid, held_out, quantities),
    )


__all__ = ["fit_neural_kane", "kpb_proposals"]

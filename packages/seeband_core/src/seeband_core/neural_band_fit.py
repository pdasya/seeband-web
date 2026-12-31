"""Explicit DPB fit with band 2 placed from the neural net's proposals instead of a grid.

The fit of `band_parameters_from` "nested" for explicit DPB S + ρ (+ R_H). It keeps the steps of the
nested fit around the search and replaces the grid of band 2 layouts with the start net
(`start_net`):

1. Band 2 far away (the one-band model inside DPB), as the nested fit does.
2. Proposals: the request's own start and `SAMPLES` net samples, turned into band offset, mass
   ratio, filling and B; for VB + CB also from the other branch (no net carriers, or bands
   touching) where the net is unsure of it. The search range is the user's bounds: a proposal
   outside them goes onto the nearest one, and a few layouts are added where no proposal is within
   reach of a refinement.
3. Each proposal: the nested fit's held-structure two-step point fit (S, + R_H, choose; ρ gives B
   and the scattering), seeded from the far fit and from the proposal's own level, m1 and B.
4. The best `REFINED` distinct proposals, and as many of the added layouts that do not fit as the
   far fit does and that the level can reach inside its bounds, refined with Δ and m2/m1 free in a
   box Δ ± 0.1 eV, m2/m1 ×/÷ 2, cut by the search range and moved after the minimum while it sits
   on an inner side. Where the lowest layout of all was cut by its time limit, it is then refined
   again with a longer one, `FINISH_POINTS` times that of a point in all.
5. Band 2 is kept only if it lowers the χ² of S (+ R_H) by more than 3 ln N · max(1, χ²/ν) below
   the far fit (the nested fit's rule). Where it is not, the far fit is the result, with band 2
   moved inside the user's bounds, and Δ and m2/m1 are not determined.
6. How far Δ and m2/m1 can move with S (+ R_H) fitted as well (`band_2_range`), for every kept
   band 2. They are estimated only when that range closes on all four sides inside the search range
   and is no wider than ±0.05 eV and ×/÷ 1.4 around the answer.

The net reads the structure under the base scattering law: it was trained without grain
boundaries, which change S only through the bands' weights. The fit keeps the user's law. With no
usable proposal from the net, only the request's start, the spread layouts and the far fit remain,
and the result says so.
"""

import dataclasses
import math
import time
from collections.abc import Mapping

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_2_range import BUDGET_S, FINE, End, RangeCheck, past_end
from seeband_core.both_carrier_types import REFINING_LEAD, type_is_fitted_twice
from seeband_core.explicit_transport import (
    density_at_potential,
    density_settings,
    explicit_curves,
    fermi_energy_at_density,
    independent_explicit_potentials,
    potential_at_density,
    zero_temperature_density,
)
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_interface import (
    Bounds,
    ExplicitBands,
    FitDiagnostics,
    FitRequest,
    FitResult,
    IterationCallback,
    NestedGrid,
    NestedOpenReason,
    Quantity,
)
from seeband_core.nested_band_fit import (
    FAR_OUT_OF_BOUNDS,
    NESTED_MODES,
    NESTED_REFUSAL,
    _band_2_not_needed,
    _chosen_by,
    _clipped,
    _majority,
    _NestedDpbRun,
    held_inside,
)
from seeband_core.nested_grid import (
    K_PER_EV,
    LEVEL_ROOM_EV,
    POINT_STARTS,
    REFINE_MOVES,
    REFINE_STARTS,
    BandFit,
    carries_with_majority,
    fit_off_grid,
    grid_score,
    held_level,
    points_of,
    score_window,
)
from seeband_core.start_net import dpb_start_net

DISTINCT_EV, DISTINCT_LOG_RATIO, REFINED = 0.03, 0.2, 3
LOCAL_EV, LOCAL_FACTOR = 0.1, 2.0
# A closed range wider than this around the answer does not pin it down: a practical choice.
DETERMINED_EV, DETERMINED_FACTOR = 0.05, 1.4
# The range check's time where the fit may run for both carrier types, which share one time limit.
BOTH_TYPES_RANGE_S = 30.0
# The check ends by this time after the start of the fit: the server ends a fit at 300 s and would
# lose the answer.
FIT_AND_RANGE_S = 240.0
# A joint refit of the range check takes about 0.3 s where it can fit at all; far from the data it
# would use up a whole point's budget.
JOINT_BUDGET_S = 2.0
# The time, in budgets of one point, to refine layouts cut by theirs again before band 2 is decided.
FINISH_POINTS = 3
SAMPLES, SEED, BRANCH_SAMPLES = 32, 0, 8
# The net's branch probability between these is unsure: the other branch is proposed too.
UNSURE_BRANCH = (0.2, 0.8)
# A fit lower than the choice by more than this share is a lower minimum, not rounding.
LOWER_TOLERANCE = 1e-6
# A layout this close to the far fit's χ², as a share of it, has band 2 out of sight.
SAME_AS_FAR = 0.01
# Beyond e^700 a scale overflows a float; any bound on it is far inside.
MAX_LOG_SCALE = 700.0
FILLINGS = ("fermi_energy", "mu_300_k")
STRUCTURE = ("band_offset_k", "mass_ratio", "fermi_energy", "mu_300_k", "B", "m1")
# Δ and m2/m1: their ranges and whether each end is open.
Window = tuple[dict[str, tuple[float, float]], dict[str, tuple[bool, bool]]]
# The lowest m2/m1 to start from where its lower bound is 0.
SPREAD_RATIO_FLOOR = 0.01
NO_NET = (
    "The neural net gave no usable start: band 2 started from the current values, a few places"
    " spread over its bounds and the fit of one band only"
)
FORCED_IN = (
    "Band 2 is not needed, but its bounds keep it close enough to change the curves: the values"
    " are the best layout found inside them"
)
NOT_INSIDE = (
    "Band 2 could not be fitted inside its bounds: the values are the one-band fit with band 2 put"
    " on its bound, not fitted there"
)


def _scale_from(
    request: FitRequest, values: dict[str, float], name: str, quantity: Quantity, slope: float
) -> dict[str, float]:
    """The scale `name` (m1) that best matches `quantity` in log space, with the exponent measured
    from two curves (y ∝ name^k at a fixed level: μ at 300 K where given, else E_F), not assumed."""
    if quantity not in request.measurements or name not in values:
        return values
    measurement = request.measurements[quantity]
    data = np.asarray(measurement.values, dtype=float)
    bands = request.explicit_bands
    assert bands is not None
    n1, n2 = request.band_1_degeneracy, request.band_2_degeneracy

    def curve(scale: float) -> np.ndarray:
        p = values | {name: scale}
        # At the net's level for a fixed n − p too: there n ∝ m1^1.5, so R_H gives m1, while at a
        # fixed n − p R_H hardly depends on it.
        filled = ExplicitBands(
            bands.band_configuration, uses_chemical_potential="mu_300_k" in values
        )
        settings = density_settings(filled, p, n1, n2)
        if slope:
            settings = dataclasses.replace(settings, band_offset_slope_ev_per_k=slope)
        curves = explicit_curves(
            *(settings, request.fit_mode, p, np.asarray(measurement.temperature_k, dtype=float)),
            *(request.scattering.removesuffix("GB") if request.scattering else None, n1, n2),
            kind="measured",
        )
        return np.asarray(curves[CURVE_NAMES[quantity]])

    try:
        y1, y2 = curve(1.0), curve(2.0)
    except (ValueError, ArithmeticError, mm.ChemicalPotentialError):
        return values
    # Signs compared, not products: products of large curves overflow.
    ok = (
        np.isfinite(y1)
        & np.isfinite(y2)
        & (np.sign(y1) == np.sign(data))
        & (np.sign(y2) == np.sign(y1))
        & (y1 != 0)
    )
    if ok.sum() < 1:
        return values
    k = float(np.median(np.log(y2[ok] / y1[ok]) / math.log(2.0)))
    if abs(k) < 0.05:
        return values
    log_scale = float(np.median(np.log(data[ok] / y1[ok]))) / k
    bounds = request.bounds.get(name)
    if bounds is not None:
        log_scale = min(max(log_scale, math.log(bounds.lower)), math.log(bounds.upper))
    return values | {name: math.exp(min(log_scale, MAX_LOG_SCALE))}


def _filling_density(
    configuration: str, p: dict[str, float], offset: float, filling: float, n1: float, n2: float
) -> float:
    """n − p from the net's filling target: μ at 300 K, in units of 3 asinh of k_B·300 K, from the
    intrinsic level for VB + CB, else from the innermost edge of the majority bands."""
    f = 3.0 * math.sinh(filling)
    if configuration == "vb_cb":
        mu = potential_at_density(configuration, p, 0.0, 300.0, n1, n2) + 300.0 * f
    elif configuration == "cb_cb":
        mu = min(0.0, offset) + 300.0 * f
    else:
        mu = max(0.0, offset) - 300.0 * f
    return density_at_potential(configuration, p, mu, 300.0, n1, n2, resolve_compensation=True)


def _allowed(request: FitRequest, name: str, value: float) -> float:
    """The held value where `name` is held, else `value` moved into its bounds."""
    if name in request.held and name in request.start:
        return request.start[name]
    limits = request.bounds.get(name)
    return value if limits is None else min(max(value, limits.lower), limits.upper)


def _allowed_layout(
    request: FitRequest, level: str, net: dict[str, float], fermi: float
) -> dict[str, float]:
    """The net's layout and level, each held or inside its bounds.

    A held Δ or m2/m1 leaves μ at 300 K where the net put it; one moved by a bound leaves E_F(0)
    there, and μ follows. Where E_F(0) is the parameter, it stays in both cases."""
    layout = {name: _allowed(request, name, value) for name, value in net.items()}
    if level != "mu_300_k":
        return layout | {"fermi_energy": _allowed(request, "fermi_energy", fermi)}
    bands = request.explicit_bands
    assert bands is not None
    cfg, n1, n2 = bands.band_configuration, request.band_1_degeneracy, request.band_2_degeneracy
    read = {name: net[name] if name in request.held else layout[name] for name in net}
    excess = zero_temperature_density(cfg, read, fermi, n1, n2, resolve_compensation=True)
    mu = potential_at_density(cfg, read, excess, 300.0, n1, n2)
    return layout | {"mu_300_k": _allowed(request, "mu_300_k", mu)}


def _proposal(
    request: FitRequest,
    level: str,
    theta: dict[str, float],
    zero_density: bool,
    zero_gap: bool,
    refilled: bool = False,
) -> dict[str, float] | None:
    """One net sample in the request's parameters, or None where it has no physical layout. With
    `refilled`, its n − p fills the layout proposed, instead of its level staying there."""
    bands = request.explicit_bands
    assert bands is not None
    cfg, n1, n2 = bands.band_configuration, request.band_1_degeneracy, request.band_2_degeneracy
    # The deeper valence band 2 lies below band 1: the net's offset is a depth in eV.
    deeper = -1.0 if cfg == "vb_vb" else 1.0
    offset = 0.0 if zero_gap else theta["offset_ev"] * deeper * K_PER_EV
    net = {
        "m1": request.start.get("m1", 1.0),
        "mass_ratio": 10.0 ** theta["log_mass_ratio"],
        "band_offset_k": offset,
    }
    try:
        compensated = zero_density and cfg == "vb_cb"
        density = (
            0.0 if compensated else _filling_density(cfg, net, offset, theta["filling"], n1, n2)
        )
        if cfg != "vb_cb" and density == 0.0:
            return None
        if refilled or compensated:
            net = {name: _allowed(request, name, value) for name, value in net.items()}
        fermi = fermi_energy_at_density(cfg, net, density, n1, n2)
        placed = _allowed_layout(request, level, net, fermi)
    except (ValueError, ArithmeticError, mm.ChemicalPotentialError):
        return None
    # The other level of the start, where it has one, would fill the bands otherwise.
    values = {k: v for k, v in request.start.items() if k not in FILLINGS} | placed
    # The net's G, C and D are not proposed, so m1 must not be read with them either.
    if (request.scattering or "").removesuffix("GB") != "dis":
        values["B"] = _allowed(request, "B", 10.0 ** theta["log_shape"])
    # Last: R_H gives m1 for exactly the values proposed.
    if request.fit_mode == "dpb_s_rho_rh" and "m1" not in request.held:
        values = _scale_from(request, values, "m1", "hall", bands.band_offset_slope_ev_per_k)
        values["m1"] = _allowed(request, "m1", values["m1"])
    out = {n: float(values[n]) for n in STRUCTURE if n in values}
    return out if all(math.isfinite(v) for v in out.values()) else None


def _branches(configuration: str, p: np.ndarray) -> list[tuple[bool, bool]]:
    """(no net carriers, bands touching): the likelier branch, then the others where p is unsure."""
    if configuration != "vb_cb":
        return [(False, False)]
    branches = [(bool(p[0] > 0.5), bool(p[1] > 0.5))]
    if UNSURE_BRANCH[0] < p[0] < UNSURE_BRANCH[1]:
        branches.append((bool(p[0] <= 0.5), bool(p[1] > 0.5)))
    if UNSURE_BRANCH[0] < p[1] < UNSURE_BRANCH[1]:
        branches.append((bool(p[0] > 0.5), bool(p[1] <= 0.5)))
    return branches


def net_proposals(
    request: FitRequest, level: str, refill: bool = False
) -> tuple[list[dict[str, float]], str | None]:
    """The net's samples in the request's parameters, or none with the reason.

    With `refill`, a sample whose layout a held value or a bound moves is also given with its own
    n − p there: at the level it had, a conduction band moved up loses its electrons."""
    bands = request.explicit_bands
    assert bands is not None
    net = dpb_start_net()
    try:
        inputs = net.inputs(
            request.measurements,
            bands.band_configuration,
            (request.scattering or "").removesuffix("GB"),
            request.fit_mode,
            request.band_1_degeneracy,
            request.band_2_degeneracy,
        )
    except ValueError as error:
        return [], str(error)
    samples, probabilities = net.sample(inputs, SAMPLES, SEED)
    branches = _branches(bands.band_configuration, probabilities[0])
    out: list[dict[str, float]] = []
    for j in range(SAMPLES):
        theta = dict(zip(net.targets, (float(x) for x in samples[0, j]), strict=True))
        for b, (zero_density, zero_gap) in enumerate(branches):
            if b and j >= BRANCH_SAMPLES:
                break
            for refilled in (False, True) if refill else (False,):
                try:
                    values = _proposal(request, level, theta, zero_density, zero_gap, refilled)
                except (ValueError, ArithmeticError, mm.ChemicalPotentialError):
                    continue
                if values and not (refilled and out and values == out[-1]):
                    out.append(values)
    return out, None


def _on_user_bound(request: FitRequest, name: str, value: float) -> bool:
    limits = request.bounds.get(name)
    if limits is None:
        return False
    tolerance = 1e-6 * max(abs(limits.lower), abs(limits.upper), 1.0)
    return min(abs(value - limits.lower), abs(value - limits.upper)) <= tolerance


class _Search:
    def __init__(self, run: _NestedDpbRun) -> None:
        self.run = run
        self.request = run.request
        self.box: dict[str, Bounds] = {
            name: run.request.bounds[name]
            for name in ("band_offset_k", "mass_ratio")
            if name not in run.request.held
        }

    def fit_free(
        self,
        start: Mapping[str, float],
        boxes: Mapping[str, Bounds],
        budget_s: float | None = None,
    ) -> FitResult | None:
        request = self.request
        held = request.held | ({"band_offset_k", "mass_ratio"} - set(boxes))
        step = dataclasses.replace(
            request,
            start=dict(start),
            held=frozenset(held),
            bounds=held_inside(dict(request.bounds) | dict(boxes), held, start),
            band_parameters_from="seebeck",
            starts=REFINE_STARTS,
            budget_s=self.run.point_budget if budget_s is None else budget_s,
        )
        try:
            with mm.independent_chemical_potential(), independent_explicit_potentials():
                result = self.run.two_step(step)
        except ValueError:
            return None
        return result if math.isfinite(grid_score(result)) else None

    def candidates(self, net: list[dict[str, float]]) -> list[dict[str, float]]:
        request, run = self.request, self.run
        physical = {k: request.start[k] for k in STRUCTURE if k in request.start}
        out: list[dict[str, float]] = []
        for c in [physical, *net]:
            c = dict(c)
            for name, b in self.box.items():
                c[name] = min(max(c[name], b.lower), b.upper)
            if run.held_offset:
                c["band_offset_k"] = request.start["band_offset_k"]
            if run.held_ratio:
                c["mass_ratio"] = request.start["mass_ratio"]
            if not any(
                abs(c["band_offset_k"] - o["band_offset_k"]) < 1e-3
                and abs(math.log(c["mass_ratio"] / o["mass_ratio"])) < 1e-3
                for o in out
            ):
                out.append(c)
        return out

    def spread(self, found: list[dict[str, float]]) -> list[dict[str, float]]:
        """Layouts that fill the gaps between the starts along Δ and, separately, along m2/m1,
        wider than a refinement can move: the net's proposals can all lie at one end of the
        bounds. Only the best of them are refined, so this does not search every pair."""
        first, out = found[0], []
        moves = REFINE_MOVES + 1
        if (b := self.box.get("band_offset_k")) is not None:
            places = [c["band_offset_k"] for c in found]
            for offset in _uncovered(places, (b.lower, b.upper), moves * LOCAL_EV * K_PER_EV):
                out.append({"band_offset_k": offset, "mass_ratio": first["mass_ratio"]})
        if (b := self.box.get("mass_ratio")) is not None:
            logs = [math.log(c["mass_ratio"]) for c in found]
            # A lower bound of 0 has no logarithm: the starts end at a floor, the fit does not.
            low = b.lower if b.lower > 0 else min(SPREAD_RATIO_FLOOR, b.upper / LOCAL_FACTOR)
            span = (math.log(low), math.log(b.upper))
            for log_ratio in _uncovered(logs, span, moves * math.log(LOCAL_FACTOR)):
                ratio = min(max(math.exp(log_ratio), b.lower), b.upper)
                out.append({"band_offset_k": first["band_offset_k"], "mass_ratio": ratio})
        return out

    def _seed(
        self, base: Mapping[str, float], layout: Mapping[str, float]
    ) -> tuple[Mapping[str, float], float, float]:
        """`base` with the depth of the level and the mass of the majority band in `layout`."""
        run = self.run
        major, edge = _majority(run.configuration, run.n_type, layout["band_offset_k"])
        mass = layout.get("m1", 1.0) * (
            (run.n2 ** (2 / 3)) * layout["mass_ratio"] if major else run.n1 ** (2 / 3)
        )
        return base, layout[run.level] - edge, mass

    def _own_seed(
        self, cand: Mapping[str, float]
    ) -> tuple[Mapping[str, float], float, float] | None:
        if self.run.level not in cand:
            return None
        base = dict(self.run.seeds[0][0])
        if "B" in cand and "B" in base and "B" not in self.request.held:
            base["B"] = cand["B"]
        return self._seed(base, cand)

    def _start(
        self, base: Mapping[str, float], depth: float, mass: float, offset: float, ratio: float
    ) -> dict[str, float]:
        run, request = self.run, self.request
        band2_major, edge = _majority(run.configuration, run.n_type, offset)
        start = dict(base) | {"band_offset_k": offset, "mass_ratio": ratio}
        start[run.level] = edge + depth
        if run.fitted_m1:
            m1 = mass / (run.n2 ** (2 / 3) * ratio if band2_major else run.n1 ** (2 / 3))
            m = request.bounds["m1"]
            start["m1"] = _clipped(m1, m.lower * 1.01, m.upper * 0.99)
        shape = request.bounds.get("B")
        if shape is not None and "B" in start:
            start["B"] = _clipped(start["B"], shape.lower * 1.01, shape.upper * 0.99)
        level = request.bounds.get(run.level)
        if level is not None:
            start[run.level] = _clipped(start[run.level], level.lower + 1.0, level.upper - 1.0)
        return start

    def point(self, cand: Mapping[str, float]) -> FitResult | None:
        run = self.run
        offset, ratio = cand["band_offset_k"], cand["mass_ratio"]
        seeds = list(run.seeds)
        own = self._own_seed(cand)
        if own is not None:
            seeds.append(own)
        found = None
        for base, depth, mass in seeds:
            try:
                result = run.run(self._start(base, depth, mass, offset, ratio), POINT_STARTS)
            except ValueError:
                continue
            if found is None or grid_score(result) < grid_score(found):
                found = result
        if found is not None and math.isfinite(grid_score(found)):
            run.report(found, grid_score(found), f"candidate {len(run.rows) + 1}")
            run.rows.append((offset, ratio, grid_score(found), found))
            return found
        return None

    def _local(self, centre: Mapping[str, float]) -> dict[str, Bounds]:
        box = {}
        for name, b in self.box.items():
            v = centre[name]
            if name == "band_offset_k":
                lo, hi = v - LOCAL_EV * K_PER_EV, v + LOCAL_EV * K_PER_EV
            else:
                lo, hi = v / LOCAL_FACTOR, v * LOCAL_FACTOR
            box[name] = Bounds(max(lo, b.lower), min(hi, b.upper))
        return box

    def _inner(self, result: FitResult, box: Mapping[str, Bounds]) -> bool:
        """Whether the result sits on a side of `box` that is not a side of the search range."""
        for name, b in box.items():
            tolerance = 1e-6 * max(abs(b.lower), abs(b.upper), 1.0)
            v = result.parameters[name]
            for side, outer in ((b.lower, self.box[name].lower), (b.upper, self.box[name].upper)):
                if abs(v - side) <= tolerance and abs(side - outer) > tolerance:
                    return True
        return False

    def refine(self, point: FitResult) -> FitResult | None:
        if not self.box:
            return None
        best, centre = None, dict(point.parameters)
        for _ in range(REFINE_MOVES + 1):
            box = self._local(centre)
            result = self.fit_free(centre, box)
            if result is None:
                break
            if best is None or grid_score(result) < grid_score(best):
                best = result
            if not self._inner(result, box):
                break
            centre = dict(result.parameters)
        return best

    def refine_until(self, point: FitResult, ends: float) -> FitResult | None:
        """The last refinement from `point` that `ends` (`time.perf_counter`) did not cut, moved as
        `refine` moves it; the first one even if cut."""
        last, centre = None, dict(point.parameters)
        for _ in range(REFINE_MOVES + 1):
            left = ends - time.perf_counter()
            if left <= 0:
                break
            box = self._local(centre)
            result = self.fit_free(centre, box, left)
            if result is None or (last is not None and result.status == "budget_reached"):
                break
            last = result
            if not self._inner(result, box):
                break
            centre = dict(result.parameters)
        return last

    def fit_joint(self, start: Mapping[str, float], held: str) -> FitResult | None:
        """All data at once with `held` held and the other band parameters free, B among them."""
        request = self.request
        fixed = request.held | {held}
        free = {n: b for n, b in request.bounds.items() if n not in fixed and n in start}
        step = dataclasses.replace(
            request,
            start=dict(start) | {n: _off_the_ends(start[n], b) for n, b in free.items()},
            held=frozenset(fixed),
            bounds=held_inside(request.bounds, fixed, start),
            band_parameters_from="joint",
            starts=0,
            budget_s=min(JOINT_BUDGET_S, self.run.point_budget),
        )
        try:
            with mm.independent_chemical_potential(), independent_explicit_potentials():
                return self.run.two_step(step)
        except ValueError:
            return None

    def fit_layout(self, near: FitResult, offset_k: float, ratio: float) -> FitResult | None:
        """The best point fit at this Δ and m2/m1, from `near` and from the far fit."""
        best = None
        for base, depth, mass in (self._seed(near.parameters, near.parameters), self.run.seeds[0]):
            try:
                found = self.run.run(self._start(base, depth, mass, offset_k, ratio), POINT_STARTS)
            except ValueError:
                continue
            if best is None or grid_score(found) < grid_score(best):
                best = found
        return best

    def bracketed(
        self, chosen: FitResult, score: float, dof: int, fitted: list[FitResult]
    ) -> tuple[bool, Window, NestedOpenReason | None]:
        """Whether Δ and m2/m1 are determined, their range in the χ² window, and why not.

        Determined: the range closes on every side inside the search range and is narrow, no better
        layout was found, and none as good as the choice lies outside the range, in another valley.
        A better layout is the reason given wherever there is one: the choice is then not the
        minimum."""
        window = score_window(score, dof)
        both_types = type_is_fitted_twice(self.request)
        left = FIT_AND_RANGE_S - (time.perf_counter() - self.run.began)
        check = RangeCheck(
            self,
            chosen,
            window,
            # The values stay the chosen ones: those of the check are no candidates for the result.
            on_fit=lambda n: self.run.report(chosen, score, f"range {n}"),
            budget_s=min(BOTH_TYPES_RANGE_S if both_types else BUDGET_S, left)
            if self.request.wall_clock_limits
            else math.inf,
        )
        ends = check.run()
        pool = [chosen, *fitted, *check.pool]
        reason = _why_open(chosen, score, window, pool, ends)
        if reason is None and not check.complete:
            reason = NestedOpenReason("range_check_cut_short")
        shown = _window(ends, [p for p in pool if grid_score(p) <= window])
        if reason is not None and reason.checked is not None and reason.parameter is not None:
            reason = dataclasses.replace(reason, checked=shown[0][reason.parameter])
        return reason is None, shown, reason


def _off_the_ends(value: float, bounds: Bounds) -> float:
    room = 1e-9 * (bounds.upper - bounds.lower)
    return _clipped(value, bounds.lower + room, bounds.upper - room)


def _window(ends: Mapping[str, tuple[End, End]], inside: list[FitResult]) -> Window:
    """The range between the ends. An open end goes out to the farthest fit found inside the χ²
    window: the range is at least that wide."""
    ranges, opened = {}, {}
    for name, (low, high) in ends.items():
        found = [p.parameters[name] for p in inside]
        ranges[name] = (
            low.value if low.kind == "closed" else min([low.value, *found]),
            high.value if high.kind == "closed" else max([high.value, *found]),
        )
        opened[name] = (low.kind != "closed", high.kind != "closed")
    return ranges, opened


def _why_open(
    chosen: FitResult,
    score: float,
    window: float,
    pool: list[FitResult],
    ends: Mapping[str, tuple[End, End]],
) -> NestedOpenReason | None:
    """Why Δ and m2/m1 are not determined; None where they are."""
    best = min(pool, key=grid_score)
    if _better_layout(best, chosen, score, window):
        return NestedOpenReason("lower_fit_found", layout=_layout(best))
    elsewhere = _equal_elsewhere(pool, window, ends)
    if elsewhere is not None:
        return elsewhere
    for name, pair in ends.items():
        for end in pair:
            if end.kind == "edge":
                return NestedOpenReason("range_to_search_edge", parameter=name)
            if end.kind == "failed":
                return NestedOpenReason("profile_fit_failed", parameter=name)
            if end.kind == "stopped":
                low, high = (e.value for e in pair)
                if any(e.kind == "stopped" and not _moved(name, chosen, e.value) for e in pair):
                    return NestedOpenReason("range_check_cut_short")
                return NestedOpenReason("range_past_steps", parameter=name, checked=(low, high))
    for name, pair in ends.items():
        # An end can lie further out by what it is narrowed to.
        if any(_far_apart(name, chosen.parameters[name], end.value, FINE[name]) for end in pair):
            return NestedOpenReason("range_wide", parameter=name)
    return None


def _moved(name: str, chosen: FitResult, value: float) -> bool:
    return not math.isclose(chosen.parameters[name], value, rel_tol=1e-9, abs_tol=1e-6)


def _better_layout(best: FitResult, chosen: FitResult, score: float, window: float) -> bool:
    """Whether `best` is another answer than the choice: lower by more than the χ² window is wide,
    or lower at all and further away than a determined value may lie."""
    drop = score - grid_score(best)
    return drop > window - score or (
        drop > LOWER_TOLERANCE * max(score, 1.0)
        and any(
            _far_apart(name, value, chosen.parameters[name])
            for name, value in _layout(best).items()
        )
    )


def _far_apart(name: str, a: float, b: float, margin: float = 0.0) -> bool:
    """Further apart than a determined value may lie; `margin` in eV, or in ln for m2/m1."""
    if name == "band_offset_k":
        return abs(a - b) / K_PER_EV + margin > DETERMINED_EV
    return abs(math.log(a / b)) + margin > math.log(DETERMINED_FACTOR)


def _uncovered(places: list[float], span: tuple[float, float], reach: float) -> list[float]:
    """Places to add so that every point of `span` lies within `reach` of one."""
    covered, upper = span
    added = []
    for place in (*sorted(places), math.inf):
        while covered < min(place - reach, upper):
            added.append(min(covered + reach, upper))
            covered += 2 * reach
        covered = max(covered, place + reach)
    return added


def _layout(result: FitResult) -> dict[str, float]:
    return {name: result.parameters[name] for name in ("band_offset_k", "mass_ratio")}


def _equal_elsewhere(
    pool: list[FitResult], window: float, ends: Mapping[str, tuple[End, End]]
) -> NestedOpenReason | None:
    """The best fit inside the χ² window that lies past a closed end, as a reason."""
    outside = [
        p
        for p in pool
        if grid_score(p) <= window
        and any(past_end(name, p.parameters[name], pair) for name, pair in ends.items())
    ]
    if not outside:
        return None
    return NestedOpenReason("equal_fit_elsewhere", layout=_layout(min(outside, key=grid_score)))


def _nearest_inside(search: _Search, far: Mapping[str, float]) -> dict[str, float]:
    """`far` with band 2 and the level moved into the user's bounds. A far band 2 that holds the
    majority carriers takes the level with it, so its offset also leaves the level its bounds."""
    request, run = search.request, search.run
    inside, level = dict(far), far[run.level]
    offset = far["band_offset_k"]
    band2_major, edge = _majority(run.configuration, run.n_type, offset)
    depth = level - edge
    limits = request.bounds.get(run.level)
    if limits is not None and band2_major:
        room = min(LEVEL_ROOM_EV * K_PER_EV, (limits.upper - limits.lower) / 2)
        inside["band_offset_k"] += min(max(level, limits.lower + room), limits.upper - room) - level
    for name in ("band_offset_k", "mass_ratio"):
        inside[name] = _allowed(request, name, inside[name])
    if inside["band_offset_k"] != offset:
        edge = _majority(run.configuration, run.n_type, inside["band_offset_k"])[1]
        inside[run.level] = edge + depth
    if limits is not None:
        inside[run.level] = min(max(inside[run.level], limits.lower), limits.upper)
    return inside


def _in_sight(search: _Search, parameters: Mapping[str, float]) -> bool:
    """Whether a second band of the majority type shares the carriers, which only A would show."""
    run = search.run
    if run.configuration == "vb_cb":
        return False
    side = 1.0 if run.n_type else -1.0
    offset, level = side * parameters["band_offset_k"], side * parameters[run.level]
    # The band behind the other one, seen from the level or the majority edge.
    behind = max(offset, 0.0) - max(level, min(offset, 0.0))
    valleys, mass = run.n2 / run.n1, parameters["mass_ratio"]
    if offset < 0:
        valleys, mass = 1 / valleys, 1 / mass
    return carries_with_majority(search.request, behind, valleys, mass)


def _far_in_bounds(
    search: _Search,
    far_fit: FitResult,
    far_score: float,
    best: FitResult | None,
    threshold: float,
) -> tuple[FitResult, float, bool]:
    """Where band 2 is not needed, the far fit with band 2 moved inside the user's bounds.

    A result never leaves the user's bounds. Band 2 goes to the bound on the far side; if it still
    changes the curves there (χ² above the far fit's, or above that of the best point found inside
    them, by more than the band 2 threshold), the bounds force it in and that point is returned
    instead, flagged as forced."""
    inside = _nearest_inside(search, far_fit.parameters)
    if inside == dict(far_fit.parameters):
        return far_fit, far_score, False
    moved = search.fit_free(inside, {})
    moved_score = grid_score(moved) if moved is not None else math.inf
    # Not needed there either: no better than the far fit, nor than the best layout found inside.
    limit = min(far_score, grid_score(best) if best is not None else math.inf) + threshold
    if moved is not None and moved_score <= limit and not _in_sight(search, moved.parameters):
        return moved, moved_score, False
    if best is not None and grid_score(best) <= moved_score:
        return best, grid_score(best), True
    if moved is not None:
        return moved, moved_score, True
    failed = dataclasses.replace(far_fit, parameters=inside, status="failed", message=NOT_INSIDE)
    return failed, far_score, False


def _unfillable(search: _Search, point: FitResult, far_score: float) -> bool:
    """Whether the bounds of the level keep the majority carriers out of a layout, refined or not.

    Its level is on the user's bound, it fits worse than one band alone, and the majority edge lies
    further past that bound than a refinement can move Δ. Refining it would only use up its time."""
    run, request = search.run, search.request
    limits = request.bounds.get(run.level)
    if limits is None or grid_score(point) <= far_score:
        return False
    if not _on_user_bound(request, run.level, point.parameters[run.level]):
        return False
    edge = _majority(run.configuration, run.n_type, point.parameters["band_offset_k"])[1]
    reach = (REFINE_MOVES + 1) * LOCAL_EV * K_PER_EV if "band_offset_k" in search.box else 0.0
    return max(edge - limits.upper, limits.lower - edge) > reach


def _distinct_best(points: list[FitResult]) -> list[FitResult]:
    picked: list[FitResult] = []
    for p in sorted(points, key=grid_score):
        o, r = p.parameters["band_offset_k"], p.parameters["mass_ratio"]
        if any(
            abs(o - q.parameters["band_offset_k"]) < DISTINCT_EV * K_PER_EV
            and abs(math.log(r / q.parameters["mass_ratio"])) < DISTINCT_LOG_RATIO
            for q in picked
        ):
            continue
        picked.append(p)
        if len(picked) >= REFINED:
            break
    return picked


def _finish_lead(search: _Search, pool: list[FitResult]) -> list[FitResult]:
    """`pool` with its lowest layout refined again, for longer, where a time limit cut it.

    A fit ends with a pass under errors taken from its own curves. One cut before that pass can
    have a lower χ² under the errors of the data, which decide on band 2, than the same layout
    finished, and the answer would then depend on the speed of the machine. So the new fit takes
    the place of the cut one even with a higher χ²."""
    run, pool = search.run, list(pool)
    again: list[FitResult] = []
    now = time.perf_counter()
    ends = min(now + FINISH_POINTS * run.point_budget, run.began + FIT_AND_RANGE_S)
    while pool:
        lead = min(pool, key=grid_score)
        if lead.status != "budget_reached" or any(lead is f for f in again):
            break
        run.report(lead, grid_score(lead), f"{REFINING_LEAD}{len(again) + 1}")
        result = search.refine_until(lead, ends)
        if result is None:
            break
        run.report(result, grid_score(result), f"{REFINING_LEAD}{len(again) + 1}")
        again.append(result)
        pool = [result if p is lead else p for p in pool]
    return pool


def _diagnostics(
    chosen: FitResult, grid: NestedGrid, held_out: set[str], quantities: tuple[Quantity, ...]
) -> FitDiagnostics | None:
    diagnostics = chosen.diagnostics
    if diagnostics is None:
        return None
    engine = diagnostics.engine
    if engine is not None:
        engine = dataclasses.replace(
            engine,
            band_parameters_from="nested",
            conditional_on=tuple(dict.fromkeys((*sorted(held_out), *engine.conditional_on))),
            nested=grid,
        )
    return dataclasses.replace(
        diagnostics,
        engine=engine,
        termination=(
            f"neural net: {grid.points} band 2 layouts fitted, chosen by the χ² of"
            f" {_chosen_by(quantities)}"
            f" ({'band 2 kept' if grid.band_2_kept else 'band 2 not needed'}); at the choice: "
            + diagnostics.termination
        ),
    )


def fit_neural(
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
    run = _NestedDpbRun(request, bands, two_step, on_iteration)
    if run.far_type_out_of_bounds():
        return fit_off_grid(request, FAR_OUT_OF_BOUNDS, two_step, on_iteration)
    far_fit, far_score, _ = run.far_fit()
    quantities: tuple[Quantity, ...] = tuple(
        q for q in ("seebeck", "hall") if q in request.measurements
    )
    dof = max(points_of(request, quantities) - 4, 1)
    search = _Search(run)
    net, refused = net_proposals(request, run.level)
    starts = search.candidates(net)
    points, spread = (
        [p for p in map(search.point, group) if p is not None]
        for group in (starts, search.spread(starts))
    )
    # Picked apart: a spread layout with band 2 out of sight fits as the far fit does, often better
    # than any proposal before its refinement, and would leave none of the proposals refined. Its χ²
    # is flat in Δ and m2/m1 there, so it is not refined itself.
    near_far = SAME_AS_FAR * max(far_score, 1.0)
    seen = [
        p
        for p in spread
        if abs(grid_score(p) - far_score) > near_far and not _unfillable(search, p, far_score)
    ]
    picked = _distinct_best(points) + _distinct_best(seen)
    refined = []
    for number, point in enumerate(picked, 1):
        run.report(point, grid_score(point), f"refining {number}")
        result = search.refine(point)
        if result is not None:
            run.report(result, grid_score(result), "refined")
            refined.append(result)
    pool = _finish_lead(search, points + spread + refined)
    best = min(pool, key=grid_score) if pool else None
    best_score = grid_score(best) if best is not None else math.inf
    # BIC's 3 ln N on the χ² scale of the window, as in the nested fit.
    scale = max(1.0, best_score / dof) if math.isfinite(best_score) else 1.0
    threshold = 3 * math.log(max(points_of(request, quantities), 2)) * scale
    keep = best is not None and best_score < far_score - threshold
    forced = False
    if keep:
        assert best is not None
        chosen, chosen_score = best, best_score
    else:
        chosen, chosen_score, forced = _far_in_bounds(search, far_fit, far_score, best, threshold)
    held_out = {n for n in ("band_offset_k", "mass_ratio") if n not in request.held}
    statuses = dict(chosen.parameter_status)
    window: Window = ({}, {})
    reason: NestedOpenReason | None = None
    if keep:
        bracketed, window, reason = search.bracketed(chosen, chosen_score, dof, pool)
        for name in held_out:
            statuses[name] = "estimated" if bracketed else "not_determined"
        message = chosen.message
    else:
        # With Δ held, the far fit has band 2 at that Δ with m2/m1 = 1: it is not one band alone.
        if forced:
            reason = NestedOpenReason("bounds_hold_band", bands=(2,))
        elif best is not None and "band_offset_k" in held_out:
            reason = NestedOpenReason("band_2_not_needed")
        for name in held_out:
            statuses[name] = "not_determined"
        for name in ("B", "G"):
            if name in statuses and statuses[name] not in ("fixed", "held"):
                statuses[name] = "not_determined"
        if chosen.status == "failed":
            message = chosen.message
        else:
            message = FORCED_IN if forced else _band_2_not_needed(quantities)
    if not net:
        message = (
            NO_NET + (f" ({refused})" if refused else "") + (f". {message}" if message else "")
        )
    determined = keep and all(statuses.get(n) == "estimated" for n in held_out)
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    grid = NestedGrid(
        points=len(run.rows),
        refined=len(refined),
        band_2_kept=keep,
        chi2_far=far_score,
        chi2_chosen=chosen_score,
        chi2_threshold=threshold,
        searched={name: (b.lower, b.upper) for name, b in search.box.items()},
        window=window[0],
        window_open=window[1],
        elapsed_s=time.perf_counter() - run.began,
        search="net",
        proposals=len(net),
        open_reason=reason if held_out else None,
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


__all__ = ["fit_neural", "net_proposals"]

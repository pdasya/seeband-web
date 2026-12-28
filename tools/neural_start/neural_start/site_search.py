"""Test version only: the site's explicit DPB fit with the neural net's starts and no grid search.

Illia (24.12): the grid search will be removed and only the net will run on the site; until the net
passes the physics gate this lives on a test branch, switched on by SEEBAND_NEURAL_NET_DIR (the
folder of the net's weights) in the API's worker processes. It replaces fit_nested's steps 2–3
and its statuses, as step-1 arm N3-local (release/step1-report.md):

1. Band 2 far away (the one-band model inside DPB), as the site does.
2. Candidates: the request's own start (a physical start the net does not choose) and 32 net
   samples. The site's box (its search range cut by the user's bounds) is a rule: a candidate
   outside it goes onto its edge. Illia (25.12)
   chose flow_a for the test version: it reads S, ρ and R_H, so ρ informs the starts only; the
   fit, Q and the choice of the result stay the site's. flow_c (S + R_H only) still works.
3. Each candidate: the site's held-structure two-step point fit (S, + R_H, choose; ρ gives B and the
   scattering), seeded from the far fit and from the candidate's own level, m1 and B.
4. The best 3 distinct points refined with Δ and m2/m1 free in a box Δ ± 0.1 eV, m2/m1 ×/÷ 2,
   cut by the site's box and moved after the minimum while it sits on an inner side (3 moves).
5. Band 2 counts as needed only if Q drops by more than 3 ln N · max(1, Q/ν) below the far fit
   (site's rule). Where it is not, the far fit is the result, with band 2 moved inside the user's
   bounds (Illia, 25.12) and Δ and m2/m1 not determined.
6. Statuses of Δ and m2/m1 from profiles: each held in turn, stepped 0.03 eV / ×1.3, the other
   refitted; estimated only when all four sides leave the χ² window inside the box.

With no usable net candidate only the physical start and the far fit remain; the result says so.
flow_c's structure view covers acPh only: there other laws get no net candidates.
"""

import dataclasses
import math
import os
from collections.abc import Mapping
from functools import cache
from pathlib import Path

import numpy as np
import seeband_core.nested_band_fit as nbf
from seeband_core.model_interface import Bounds, ExplicitBands, FitRequest, FitResult, Measurement
from seeband_core.nested_grid import grid_score, score_window

DISTINCT_EV, DISTINCT_LOG_RATIO, REFINED = 0.03, 0.2, 3
LOCAL_EV, LOCAL_FACTOR = 0.1, 2.0
PROFILE_EV, PROFILE_FACTOR, PROFILE_STEPS = 0.03, 1.3, 8
SAMPLES, SEED, BRANCH_SAMPLES = 32, 0, 8
STRUCT = ("band_offset_k", "mass_ratio", "fermi_energy", "mu_300_k", "B", "m1")
NO_NET = "The neural net gave no usable start: the fit started from the current values only"


@cache
def _checkpoint(path: str):
    from neural_start.strict_bridge import load_checkpoint

    return load_checkpoint(Path(path))


@cache
def _variant(path: str) -> str:
    import json

    return str(json.loads((Path(path) / "train.json").read_text())["config"]["variant"])


@cache
def _flow_a(path: str):
    from neural_start.train import load_net

    return load_net(Path(path))


def _window(request: FitRequest):
    from neural_start.fitcheck import Window

    bands = request.explicit_bands
    assert bands is not None
    meas = {q: (list(m.temperature_k), list(m.values)) for q, m in request.measurements.items()}
    n1, n2 = int(request.band_1_degeneracy), int(request.band_2_degeneracy)
    return Window(
        0, 0, bands.band_configuration, n1, n2, request.scattering, request.fit_mode, meas, {}
    )


def net_candidates(request: FitRequest, level: str) -> tuple[list[dict[str, float]], str | None]:
    """Net samples in the request's coordinates, or none with the reason."""
    path = os.environ["SEEBAND_NEURAL_NET_DIR"]
    if _variant(path) == "flow_c":
        return _flow_c_candidates(request, level, path)
    return _flow_a_candidates(request, level, path)


def _flow_a_inputs(w):
    import torch

    from neural_start.features import (
        BOLTZMANN_OVER_E_V_PER_K,
        CONDITION_NAMES,
        GLOBAL_NAMES,
        MAX_POINTS,
    )
    from neural_start.generate import QUANTITY_NAMES
    from neural_start.priors import CONFIGURATIONS, MODES, SCATTERING

    pts = np.zeros((1, 3, MAX_POINTS, 3), np.float32)
    g = np.zeros((1, len(GLOBAL_NAMES)), np.float32)
    allt = np.concatenate([np.asarray(t) for t, _ in w.measurements.values()])
    g[0, 4], g[0, 5] = np.log10(allt.min()), np.log10(allt.max())
    for qi, q in enumerate(QUANTITY_NAMES):
        if q not in w.measurements:
            continue
        t, v = map(np.asarray, w.measurements[q])
        if t.size > MAX_POINTS:  # training never saw more points: an even subsample
            idx = np.unique(np.round(np.linspace(0, t.size - 1, MAX_POINTS)).astype(int))
            t, v = t[idx], v[idx]
        m = t.size
        pts[0, qi, :m, 0] = np.log10(t)
        pts[0, qi, :m, 2] = 1
        if q == "seebeck":
            pts[0, qi, :m, 1] = v / BOLTZMANN_OVER_E_V_PER_K
        elif q == "resistivity":
            logs = np.log10(v)
            pts[0, qi, :m, 1] = logs - logs.mean()
            g[0, 0], g[0, 2] = 1, logs.mean() / 3
        else:
            scale = float(np.median(np.abs(v))) or 1e-12
            pts[0, qi, :m, 1] = np.arcsinh(v / scale)
            g[0, 1], g[0, 3] = 1, (np.log10(scale) + 3) / 3
    c = np.zeros((1, len(CONDITION_NAMES)), np.float32)
    c[0, CONFIGURATIONS.index(w.configuration)] = 1
    c[0, 3 + SCATTERING.index(w.scattering)] = 1
    c[0, 3 + len(SCATTERING) + MODES.index(w.mode)] = 1
    c[0, -2], c[0, -1] = math.log(w.n1) / math.log(12), math.log(w.n2) / math.log(12)
    return torch.from_numpy(pts), torch.from_numpy(g), torch.from_numpy(c)


def _flow_a_candidates(
    request: FitRequest, level: str, path: str
) -> tuple[list[dict[str, float]], str | None]:
    import torch

    from neural_start.fitcheck import physical_values, to_reference_potential

    w = _window(request)
    # The net was trained without grain boundaries (Seto, grain_boundary.py): it reads the
    # structure under the base law, where they would change S only through the bands' weights.
    # The fit itself keeps the user's law.
    w = dataclasses.replace(w, scattering=w.scattering.removesuffix("GB"))
    try:
        net, mean, std, _ = _flow_a(path)
        torch.manual_seed(SEED)
        with torch.no_grad():
            samples, probs = net.sample(*_flow_a_inputs(w), SAMPLES)
    except Exception as error:  # a law or mode the net was not trained on
        return [], str(error)
    samples = samples.double().numpy()[0] * std + mean
    p = probs.double().numpy()[0]
    branches = [(False, False)]
    if w.configuration == "vb_cb":
        branches = [(p[0] > 0.5, p[1] > 0.5)]
        if 0.2 < p[0] < 0.8:
            branches.append((p[0] <= 0.5, p[1] > 0.5))
        if 0.2 < p[1] < 0.8:
            branches.append((p[0] > 0.5, p[1] <= 0.5))
    out = []
    for j in range(SAMPLES):
        for b, (zero_density, zero_gap) in enumerate(branches):
            if b and j >= BRANCH_SAMPLES:
                break
            values = physical_values(w, samples[j], bool(zero_density), bool(zero_gap), "a")
            if not values:
                continue
            if level != "fermi_energy":
                try:
                    values = to_reference_potential(w, values)
                except Exception:
                    continue
            out.append({n: float(values[n]) for n in STRUCT if n in values})
    return out, None


def _flow_c_candidates(
    request: FitRequest, level: str, path: str
) -> tuple[list[dict[str, float]], str | None]:
    from seeband_core.structure_view import build_structure_view, default_bounds

    from neural_start.fitcheck import to_fermi_energy, to_reference_potential
    from neural_start.strict_bridge import candidates_for

    w = _window(request)
    cfg, n1, n2 = w.configuration, w.n1, w.n2
    meas = w.measurements
    settings = ExplicitBands(cfg, uses_chemical_potential=True, band_offset_slope_status="unknown")
    start = dict(request.start)
    if level == "fermi_energy":
        start = to_reference_potential(w, start)
    bounds = dict(default_bounds(settings))
    for name in ("band_offset_k", "mass_ratio", "B", "m1"):
        if name in request.bounds and name in bounds:
            bounds[name] = request.bounds[name]
    held = frozenset(n for n in request.held if n in STRUCT)
    data = {
        q: Measurement(np.asarray(t, float), np.asarray(v, float)) for q, (t, v) in meas.items()
    }
    try:
        view = build_structure_view(
            data, settings, request.scattering, start, held=held, bounds=bounds, n1=n1, n2=n2
        )
    except Exception as error:  # e.g. the view covers acPh only
        return [], str(error)
    cands = candidates_for(view, checkpoint=_checkpoint(path), seed=SEED, k=SAMPLES)
    out = []
    for c in cands:
        values = dict(view.values) | dict(c.values)
        if level == "fermi_energy":
            try:
                values = to_fermi_energy(w, values)
            except Exception:
                continue
        out.append({n: float(values[n]) for n in STRUCT if n in values})
    return out, None


def _box(request: FitRequest, name: str, nodes) -> Bounds:
    """The site's search range cut by the user's bounds, as intervals.

    Cutting the grid's nodes instead left a single node where the bounds hold only one (Δ 0.6–0.9 eV
    holds only 0.65 eV), and every candidate and refinement was pinned there (Illia, 26.12).
    """
    lower, upper = min(nodes), max(nodes)
    limits = request.bounds.get(name)
    if limits is None:
        return Bounds(lower, upper)
    lower, upper = max(lower, limits.lower), min(upper, limits.upper)
    return Bounds(lower, upper) if lower < upper else Bounds(limits.lower, limits.upper)


def _on_user_bound(request: FitRequest, name: str, value: float) -> bool:
    """Whether Δ or m2/m1 ends on the user's bound; the search's own boxes are not reported."""
    limits = request.bounds.get(name)
    if limits is None:
        return False
    tolerance = 1e-6 * max(abs(limits.lower), abs(limits.upper), 1.0)
    return min(abs(value - limits.lower), abs(value - limits.upper)) <= tolerance


class _Search:
    def __init__(self, run: nbf._NestedDpbRun) -> None:
        self.run = run
        self.request = run.request
        self.box: dict[str, Bounds] = {}
        if not run.held_offset:
            self.box["band_offset_k"] = _box(
                run.request, "band_offset_k", nbf._points(run.configuration)[0]
            )
        if not run.held_ratio:
            self.box["mass_ratio"] = _box(run.request, "mass_ratio", nbf.RATIOS)

    def fit_free(self, start: Mapping[str, float], boxes: Mapping[str, Bounds]) -> FitResult | None:
        request = self.request
        held = request.held | ({"band_offset_k", "mass_ratio"} - set(boxes))
        bounds = {k: v for k, v in request.bounds.items() if k not in held} | dict(boxes)
        step = dataclasses.replace(
            request,
            start=dict(start),
            held=frozenset(held),
            bounds=bounds,
            band_parameters_from="seebeck",
            starts=nbf.REFINE_STARTS,
            budget_s=self.run.point_budget,
        )
        try:
            with nbf.mm.independent_chemical_potential(), nbf.independent_explicit_potentials():
                result = self.run.two_step(step)
        except ValueError:
            return None
        return result if math.isfinite(grid_score(result)) else None

    def candidates(self, net: list[dict[str, float]]) -> list[dict[str, float]]:
        request, run = self.request, self.run
        physical = {k: request.start[k] for k in STRUCT if k in request.start}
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

    def _own_seed(self, cand: Mapping[str, float]):
        run = self.run
        if run.level not in cand:
            return None
        major, edge = nbf._majority(run.configuration, run.n_type, cand["band_offset_k"])
        mass = cand.get("m1", 1.0) * (
            (run.n2 ** (2 / 3)) * cand["mass_ratio"] if major else run.n1 ** (2 / 3)
        )
        base = dict(run.seeds[0][0])
        if "B" in cand and "B" in base and "B" not in self.request.held:
            base["B"] = cand["B"]
        return (base, cand[run.level] - edge, mass)

    def point(self, cand: Mapping[str, float]) -> FitResult | None:
        run, request = self.run, self.request
        offset, ratio = cand["band_offset_k"], cand["mass_ratio"]
        band2_major, edge = nbf._majority(run.configuration, run.n_type, offset)
        seeds = list(run.seeds)
        own = self._own_seed(cand)
        if own is not None:
            seeds.append(own)
        found = None
        for base, depth, mass in seeds:
            start = dict(base) | {"band_offset_k": offset, "mass_ratio": ratio}
            start[run.level] = edge + depth
            if run.fitted_m1:
                m1 = mass / (run.n2 ** (2 / 3) * ratio if band2_major else run.n1 ** (2 / 3))
                b = request.bounds["m1"]
                start["m1"] = nbf._clipped(m1, b.lower * 1.01, b.upper * 0.99)
            b = request.bounds.get("B")
            if b is not None and "B" in start:
                start["B"] = nbf._clipped(start["B"], b.lower * 1.01, b.upper * 0.99)
            b = request.bounds.get(run.level)
            if b is not None:
                start[run.level] = nbf._clipped(start[run.level], b.lower + 1.0, b.upper - 1.0)
            try:
                result = run.run(start, nbf.POINT_STARTS)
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
                lo, hi = v - LOCAL_EV * nbf.K_PER_EV, v + LOCAL_EV * nbf.K_PER_EV
            else:
                lo, hi = v / LOCAL_FACTOR, v * LOCAL_FACTOR
            box[name] = Bounds(max(lo, b.lower), min(hi, b.upper))
        return box

    def _inner(self, result: FitResult, box: Mapping[str, Bounds]) -> bool:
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
        for _ in range(nbf.REFINE_MOVES + 1):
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

    def profiles(self, chosen: FitResult, score: float, dof: int) -> bool:
        window = score_window(score, dof)
        for name in self.box:
            other = {k: v for k, v in self.box.items() if k != name}
            for direction in (-1, 1):
                start, value, closed = dict(chosen.parameters), chosen.parameters[name], False
                for _ in range(PROFILE_STEPS):
                    if name == "band_offset_k":
                        value += direction * PROFILE_EV * nbf.K_PER_EV
                    else:
                        value *= PROFILE_FACTOR**direction
                    b = self.box[name]
                    if not b.lower <= value <= b.upper:
                        break
                    start[name] = value
                    result = self.fit_free(start, other)
                    if result is None:
                        break
                    start = dict(result.parameters) | {name: value}
                    if grid_score(result) > window:
                        closed = True
                        break
                if not closed:
                    return False
        return True


def _far_in_bounds(
    search: _Search,
    far_fit: FitResult,
    far_score: float,
    best: FitResult | None,
    threshold: float,
) -> tuple[FitResult, float]:
    """Where band 2 is not needed, the far fit with band 2 moved inside the user's bounds.

    Illia (25.12): a result never leaves the user's bounds. Band 2 goes to the bound on the far
    side; if it still changes the curves there (Q above the far fit by more than the band-2
    threshold), the bounds force it in and the best point found inside them is returned instead.
    """
    request = search.request
    inside = dict(far_fit.parameters)
    for name in ("band_offset_k", "mass_ratio"):
        limits = request.bounds.get(name)
        if name not in request.held and limits is not None:
            inside[name] = min(max(inside[name], limits.lower), limits.upper)
    if all(inside[n] == far_fit.parameters[n] for n in ("band_offset_k", "mass_ratio")):
        return far_fit, far_score
    moved = search.fit_free(inside, {})
    moved_score = grid_score(moved) if moved is not None else math.inf
    if moved is not None and moved_score <= far_score + threshold:
        return moved, moved_score
    if best is not None:
        return best, grid_score(best)
    return (moved, moved_score) if moved is not None else (far_fit, far_score)


def fit_dpb_neural(request, mode_id, two_step, on_iteration=None) -> FitResult:
    bands = request.explicit_bands
    if (
        mode_id not in nbf.NESTED_MODES
        or request.algorithm != "fit-engine-v1"
        or bands is None
        or bands.filling_parameter is None
    ):
        raise ValueError(nbf.NESTED_REFUSAL)
    held = nbf.held_level(request)
    if held is not None:
        return nbf.fit_off_grid(request, held, two_step, on_iteration)
    run = nbf._NestedDpbRun(request, bands, two_step, on_iteration)
    if run.far_type_out_of_bounds():
        return nbf.fit_off_grid(request, nbf.FAR_OUT_OF_BOUNDS, two_step, on_iteration)
    far_fit, far_score, _ = run.far_fit()
    quantities = tuple(q for q in ("seebeck", "hall") if q in request.measurements)
    dof = max(nbf.points_of(request, quantities) - 4, 1)
    search = _Search(run)
    net, refused = net_candidates(request, run.level)
    points = [p for p in (search.point(c) for c in search.candidates(net)) if p is not None]
    picked: list[FitResult] = []
    for p in sorted(points, key=grid_score):
        o, r = p.parameters["band_offset_k"], p.parameters["mass_ratio"]
        if any(
            abs(o - q.parameters["band_offset_k"]) < DISTINCT_EV * nbf.K_PER_EV
            and abs(math.log(r / q.parameters["mass_ratio"])) < DISTINCT_LOG_RATIO
            for q in picked
        ):
            continue
        picked.append(p)
        if len(picked) >= REFINED:
            break
    refined = [r for r in (search.refine(p) for p in picked) if r is not None]
    for r in refined:
        run.report(r, grid_score(r), "refined")
    pool = picked + refined
    best = min(pool, key=grid_score) if pool else None
    best_score = grid_score(best) if best is not None else math.inf
    scale = max(1.0, best_score / dof) if math.isfinite(best_score) else 1.0
    threshold = 3 * math.log(max(nbf.points_of(request, quantities), 2)) * scale
    keep = best is not None and best_score < far_score - threshold
    chosen, chosen_score = (best, best_score) if keep else (far_fit, far_score)
    if not keep:
        chosen, chosen_score = _far_in_bounds(search, far_fit, far_score, best, threshold)
    held_out = {n for n in ("band_offset_k", "mass_ratio") if n not in request.held}
    statuses = dict(chosen.parameter_status)
    if keep:
        bracketed = search.profiles(chosen, chosen_score, dof) and any(chosen is r for r in refined)
        for name in held_out:
            statuses[name] = "estimated" if bracketed else "not_determined"
        message = chosen.message
    else:
        for name in held_out:
            statuses[name] = "not_determined"
        for name in ("B", "G"):
            if name in statuses and statuses[name] not in ("fixed", "held"):
                statuses[name] = "not_determined"
        message = nbf._band_2_not_needed(quantities)
    if not net:
        message = (
            NO_NET + (f" ({refused})" if refused else "") + (f". {message}" if message else "")
        )
    determined = keep and all(statuses.get(n) == "estimated" for n in held_out)
    status = chosen.status
    if status == "converged" and not determined:
        status = "not_determined"
    return dataclasses.replace(
        chosen,
        status=status,
        message=message,
        held=tuple(h for h in chosen.held if h not in held_out),
        at_bounds=tuple(a for a in chosen.at_bounds if a not in held_out)
        + tuple(sorted(n for n in held_out if _on_user_bound(request, n, chosen.parameters[n]))),
        parameter_status=statuses,
    )


def install() -> None:
    """Swap the site's grid search for this one in the current process."""
    nbf.fit_nested = fit_dpb_neural

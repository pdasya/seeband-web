"""Fits by the core on held-out windows: start from the net vs the app's current path (plan 5-7).

Methods, each a fit of the same noisy window with the app's engine and default errors:

* `app`: what the app does now: Smart start (carrier type from S + pre-fit), then the fit with
  the nested grid for S + ρ (+ R_H) and the engine's multistart for S alone;
* `net:<variant>`: net candidates plus physical ones (one band far away, D = 0) and the app's own
  starts (the placed defaults that fill the fields, and Smart start's values), screened on S
  (+ R_H), then Refine of the best 3 from their values;
* `truth`: Refine from the true parameters (a check of the optimiser's path, not a ceiling).

Every attempt is logged in full (start after clipping, end values, status, the engine's iteration
and evaluation counts, time) and scored independently by `evaluation` (model at the measured
temperatures, σ fixed per window from the data, χ² per channel). A method's answer for a metric is
its best attempt by that metric; the reference is the best known vector over every method and the
unrefined truth (review of v3.2, §2). This module is torch free: workers get plain numbers.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace

import numpy as np
from seeband_core.explicit_transport import (
    density_at_potential,
    explicit_curves,
    fermi_energy_at_density,
    potential_at_density,
    zero_temperature_density,
)
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import ExplicitBands, FitRequest, Measurement
from seeband_core.model_scales import core_range
from seeband_core.smart_start import smart_start

from neural_start import evaluation
from neural_start.features import UNKNOWN_SLOPE
from neural_start.priors import K_PER_EV, mode_bounds

MODEL = "dpb"
REFINE_TOP = 3
REFINE_BUDGET_S = 120.0
FAR_GAP_EV = 2.5


@dataclass
class Window:
    """A noisy test window and the true structure it came from."""

    key: int
    structure: int
    configuration: str
    n1: int
    n2: int
    scattering: str
    mode: str
    measurements: dict[str, tuple[list[float], list[float]]]
    truth: dict[str, float]
    candidates: dict[str, list[dict[str, float]]] = field(default_factory=dict)
    # Band offset slope of the data (eV/K). With `held`, the net and truth arms fit with it held,
    # filled by μ at 300 K (core PR 445); the app arm fits as the site does now, α = 0 and E_F(0),
    # and so do nets labelled `*_unknown` (the user gives no slope).
    alpha: float = 0.0
    held: bool = False


def default_start(mode: str, scattering: str) -> dict[str, float]:
    description = explicit_dpb_description(fermi_energy=True)
    fit_mode = next(m for m in description.fit_modes if m.id == mode)
    start = {p.name: core_range(p).default for p in fit_mode.parameters}
    for law, overrides in fit_mode.parameter_overrides or ():
        if law == scattering and mode != "dpb_s":
            start |= {p.name: core_range(p).default for p in overrides}
    return start


def _fitted(mode: str, scattering: str) -> list[str]:
    description = explicit_dpb_description(fermi_energy=True)
    fit_mode = next(m for m in description.fit_modes if m.id == mode)
    names = [
        p.name
        for p in fit_mode.parameters
        if p.role == "fitted" and (not p.scattering or scattering in p.scattering)
    ]
    return names


def request(w: Window, start: dict[str, float], how: str, held: bool = False) -> FitRequest:
    bounds = mode_bounds(w.mode, w.scattering)
    fitted = set(_fitted(w.mode, w.scattering))
    bands = ExplicitBands(w.configuration)
    if held:
        # μ(300 K) has the bounds of E_F(0) (model_descriptions._reference_potential).
        bounds["mu_300_k"] = bounds.pop("fermi_energy")
        fitted = (fitted - {"fermi_energy"}) | {"mu_300_k"}
        bands = ExplicitBands(
            w.configuration,
            uses_chemical_potential=True,
            band_offset_slope_ev_per_k=w.alpha,
            band_offset_slope_status="zero" if w.alpha == 0 else "unknown",
        )
    return FitRequest(
        fit_mode=w.mode,
        measurements={
            q: Measurement(np.array(t), np.array(v)) for q, (t, v) in w.measurements.items()
        },
        start=start,
        bounds={k: b for k, b in bounds.items() if k in fitted},
        scattering=None if w.mode == "dpb_s" else w.scattering,
        band_1_degeneracy=float(w.n1),
        band_2_degeneracy=float(w.n2),
        algorithm="fit-engine-v1",
        explicit_bands=bands,
        band_parameters_from=how,
    )


def _two_step(mode: str) -> bool:
    return mode != "dpb_s"


def _clip(w: Window, values: dict[str, float]) -> dict[str, float]:
    out = dict(values)
    for name, b in mode_bounds(w.mode, w.scattering).items():
        if name in out and name in _fitted(w.mode, w.scattering):
            out[name] = min(max(out[name], b.lower), b.upper)
    return out


def _score(w: Window, values: dict[str, float] | None, alpha: float) -> dict[str, object]:
    return evaluation.score(w, values, evaluation.sigma(w.measurements), alpha)


def arm_alpha(w: Window, name: str) -> float:
    """The slope a net arm fits with: the window's where it is held, 0 for an `*_unknown` net,
    whose user gives none (so the true α must not reach its screening or projections either)."""
    return w.alpha if w.held and not name.endswith(UNKNOWN_SLOPE) else 0.0


def _band_part(values: dict[str, float]) -> dict[str, float]:
    """The band parameters that set n − p, m1 included: the core's density is in m⁻³."""
    return {
        "m1": values.get("m1", 1.0),
        "mass_ratio": values["mass_ratio"],
        "band_offset_k": values["band_offset_k"],
    }


def to_reference_potential(w: Window, values: dict[str, float]) -> dict[str, float]:
    """E_F(0) at the Δ₃₀₀ edges -> μ at 300 K of the same n − p (the stand keeps E_F(0) as its
    coordinate of the excess; a fit with a slope takes μ(300 K))."""
    p = _band_part(values)
    density = zero_temperature_density(
        w.configuration, p, values["fermi_energy"], w.n1, w.n2, resolve_compensation=True
    )
    mu = potential_at_density(w.configuration, p, density, 300.0, w.n1, w.n2)
    out = {k: v for k, v in values.items() if k != "fermi_energy"}
    return out | {"mu_300_k": mu}


def to_fermi_energy(
    w: Window, values: dict[str, float], density: float | None = None
) -> dict[str, float]:
    """The inverse of `to_reference_potential`; `density` is the fit's n − p where it has one."""
    p = _band_part(values)
    if density is None:
        density = density_at_potential(
            w.configuration, p, values["mu_300_k"], 300.0, w.n1, w.n2, resolve_compensation=True
        )
    fermi = fermi_energy_at_density(w.configuration, p, density, w.n1, w.n2)
    out = {k: v for k, v in values.items() if k != "mu_300_k"}
    return out | {"fermi_energy": fermi}


def _screen(w: Window, values: dict[str, float], alpha: float) -> float:
    """S (+ R_H) metric used to pick which candidates get a Refine, under the arm's slope."""
    m = _score(w, values, alpha)["metrics"]
    v = m["s_hall"] if w.mode == "dpb_s_rho_rh" else m["s"]
    return v if math.isfinite(v) else math.inf


_VIOLATIONS: list[dict[str, object]] = []


def _trace_bounds() -> None:
    """Record which engine start broke its bounds before the core's "Start values outside
    bounds" (verified_fit), with the parameter, value, bounds and stage (review 21.12: 224 such
    errors ended as `failed` with no detail). The engine itself is unchanged."""
    from seeband_core import verified_fit

    engine = verified_fit._Engine
    if getattr(engine.__init__, "_neural_start_trace", False):
        return
    original = engine.__init__

    def traced(self, *args, **kwargs):
        try:
            original(self, *args, **kwargs)
        except ValueError as error:
            if str(error) == "Start values outside bounds":
                for name in self.fitted:
                    b = self.bound(name)
                    value = float(self.values[name])
                    if not b.lower <= value <= b.upper:
                        _VIOLATIONS.append(
                            {
                                "parameter": name,
                                "value": value,
                                "lower": float(b.lower),
                                "upper": float(b.upper),
                                "held": sorted(self.request.held),
                                "fitted": list(self.fitted),
                                "quantities": list(self.mode.quantities),
                            }
                        )
            raise

    traced._neural_start_trace = True
    engine.__init__ = traced


def _fit(
    w: Window, start: dict[str, float], how: str, starts: int | None, held: bool = False
) -> dict[str, object]:
    """One fit by the core, logged: start, end values, status, counts, time. A `failed` fit
    returns its start; `failed` marks it so that the scores never count it as a result.

    `held`: fit with the window's band offset slope held, in μ(300 K); start and end values are
    logged in E_F(0) all the same, and `alpha` names the slope the vector belongs to."""
    _trace_bounds()
    _VIOLATIONS.clear()
    t0 = time.perf_counter()
    record: dict[str, object] = {
        "start": dict(start),
        "how": how,
        "starts": starts,
        "alpha": w.alpha if held else 0.0,
    }
    try:
        if held:
            start = to_reference_potential(w, start)
        r = replace(request(w, start, how, held), starts=starts)
        if starts == 0:
            r = replace(r, budget_s=REFINE_BUDGET_S)
        result = registry.get(MODEL).fit(r)
        values = {k: float(v) for k, v in result.parameters.items()}
        if held:
            values = to_fermi_energy(w, values, result.net_electron_density_per_m3)
        record["values"] = values
        record["status"] = str(result.status)
        record["iterations"] = result.iterations
        diagnostics = result.diagnostics
        record["evaluations"] = getattr(diagnostics, "evaluations", None)
        record["at_bounds"] = list(result.at_bounds)
    except Exception as error:
        record["values"] = None
        record["status"] = f"error: {type(error).__name__}"
    record["failed"] = record["status"] == "failed" or str(record["status"]).startswith("error")
    if _VIOLATIONS:
        record["bound_violations"] = list(_VIOLATIONS)
    record["seconds"] = time.perf_counter() - t0
    return record


def _curve_at_unit_scale(
    w: Window, values: dict[str, float], quantity: str, alpha: float = 0.0
) -> np.ndarray:
    t = np.array(w.measurements[quantity][0])
    p = {k: values[k] for k in values}
    settings = ExplicitBands(w.configuration, carrier_type=None)
    from seeband_core.explicit_transport import density_settings

    settings = density_settings(settings, p, float(w.n1), float(w.n2))
    if alpha:
        settings = replace(settings, band_offset_slope_ev_per_k=alpha)
    curves = explicit_curves(
        settings,
        w.mode,
        p,
        t,
        None if w.mode == "dpb_s" else w.scattering,
        float(w.n1),
        float(w.n2),
        kind="measured",
    )
    return np.asarray(curves[CURVE_NAMES[quantity]])


def _project(
    w: Window, values: dict[str, float], name: str, quantity: str, alpha: float = 0.0
) -> dict[str, float]:
    """The scale `name` (A, F or m1) that best matches `quantity` in log space, with the exponent
    measured, not assumed: y ∝ name^k at fixed E_F (plan section 1), under the slope `alpha` the
    vector will be fitted with."""
    if quantity not in w.measurements or name not in values:
        return values
    data = np.array(w.measurements[quantity][1])
    try:
        y1 = _curve_at_unit_scale(w, values | {name: 1.0}, quantity, alpha)
        y2 = _curve_at_unit_scale(w, values | {name: 2.0}, quantity, alpha)
    except Exception:
        return values
    # Signs compared, not products: products of large curves overflowed (review 21.12).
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
    log_x = float(np.median(np.log(data[ok] / y1[ok]))) / k
    return values | {name: math.exp(log_x)}


def physical_values(
    w: Window,
    theta: np.ndarray,
    zero_density: bool,
    zero_gap: bool,
    filling: str,
    alpha: float = 0.0,
) -> dict[str, float] | None:
    """Net targets -> app parameters: band offset, mass ratio, E_F(0), shape; scales projected
    under the slope `alpha` of the arm (`arm_alpha`)."""
    cfg = w.configuration
    deeper = -1.0 if cfg == "vb_vb" else 1.0
    offset = 0.0 if zero_gap else float(theta[0]) * deeper * K_PER_EV
    ratio = 10.0 ** float(theta[1])
    p = {"m1": 1.0, "mass_ratio": ratio, "band_offset_k": offset}
    n1, n2 = float(w.n1), float(w.n2)
    try:
        if zero_density and cfg == "vb_cb":
            density = 0.0
        elif filling == "a":
            f = 3.0 * math.sinh(float(theta[2]))
            if cfg == "vb_cb":
                mu = potential_at_density(cfg, p, 0.0, 300.0, n1, n2) + 300.0 * f
            elif cfg == "cb_cb":
                mu = min(0.0, offset) + 300.0 * f
            else:
                mu = max(0.0, offset) - 300.0 * f
            density = density_at_potential(cfg, p, mu, 300.0, n1, n2, resolve_compensation=True)
        else:
            density = 1e24 * math.sinh(float(theta[2]))
        if cfg != "vb_cb" and density == 0.0:
            return None
        fermi = fermi_energy_at_density(cfg, p, density, n1, n2)
    except Exception:
        return None
    values = default_start(w.mode, w.scattering) | {
        "mass_ratio": ratio,
        "band_offset_k": offset,
        "fermi_energy": fermi,
    }
    if w.mode != "dpb_s":
        shape = 10.0 ** float(theta[3])
        values["G" if w.scattering == "dis" else "B"] = shape
        if w.scattering == "acPhDis":
            values["C"] = 10.0 ** float(theta[4])
            values["D"] = 10.0 ** float(theta[5])
    if w.mode == "dpb_s_rho_rh":
        values = _project(w, values, "m1", "hall", alpha)
    if w.mode != "dpb_s":
        values = _project(w, values, "F" if w.scattering == "dis" else "A", "resistivity", alpha)
    return _clip(w, values)


# Shape parameters that change S at a given structure: two starts that differ only in one of
# them (B = 0.3 vs 3) can lie in different basins, so they are not duplicates (review v3.1).
SHAPE_PARAMETERS = ("B", "G", "C", "D")


def _distinct(a: dict[str, float], b: dict[str, float]) -> bool:
    shape = any(
        k in a and k in b and a[k] > 0 and b[k] > 0 and abs(math.log10(a[k] / b[k])) > 0.1
        for k in SHAPE_PARAMETERS
    )
    return (
        shape
        or abs(a["band_offset_k"] - b["band_offset_k"]) > 0.02 * K_PER_EV
        or abs(math.log10(a["mass_ratio"] / b["mass_ratio"])) > 0.05
        or abs(a["fermi_energy"] - b["fermi_energy"]) > 0.01 * K_PER_EV
    )


def one_band(w: Window, values: dict[str, float]) -> dict[str, float] | None:
    """The same carrier excess with band 2 far away: the one-band alternative. Band 1 stays at 0,
    so band 2 moves 2.5 eV above (VB+CB, CB+CB) or below (VB+VB), and E_F(0) follows the excess."""
    offset = FAR_GAP_EV * K_PER_EV * (-1.0 if w.configuration == "vb_vb" else 1.0)
    p = {"m1": 1.0, "mass_ratio": values["mass_ratio"], "band_offset_k": values["band_offset_k"]}
    try:
        d = zero_temperature_density(
            w.configuration, p, values["fermi_energy"], w.n1, w.n2, resolve_compensation=True
        )
        if d == 0.0:
            return None
        fermi = fermi_energy_at_density(
            w.configuration, p | {"band_offset_k": offset}, d, w.n1, w.n2
        )
    except Exception:
        return None
    return _clip(w, values | {"band_offset_k": offset, "fermi_energy": fermi})


def net_method(w: Window, name: str, app_starts: list[dict[str, float]]) -> dict[str, object]:
    t0 = time.perf_counter()
    alpha = arm_alpha(w, name)
    held = w.held and not name.endswith(UNKNOWN_SLOPE)
    pool: list[dict[str, float]] = [c for c in w.candidates.get(name, []) if c]
    extra: list[tuple[str, dict[str, float]]] = []
    if pool:
        far = one_band(w, pool[0])
        if far:
            extra.append(("one_band", far))
        if w.configuration == "vb_cb":
            p = {
                "m1": 1.0,
                "mass_ratio": pool[0]["mass_ratio"],
                "band_offset_k": pool[0]["band_offset_k"],
            }
            try:
                fermi = fermi_energy_at_density("vb_cb", p, 0.0, w.n1, w.n2)
                extra.append(("zero_density", _clip(w, pool[0] | {"fermi_energy": fermi})))
            except Exception:
                pass
    extra += [(f"app_start_{i}", _clip(w, s)) for i, s in enumerate(app_starts)]
    labelled = [(f"net_{i}", c) for i, c in enumerate(pool)] + extra
    scored = sorted(((_screen(w, c, alpha), lab, c) for lab, c in labelled), key=lambda x: x[0])
    chosen: list[tuple[str, dict[str, float], float]] = []
    for chi2, lab, c in scored:
        if math.isfinite(chi2) and all(_distinct(c, o) for _, o, _ in chosen):
            chosen.append((lab, c, chi2))
        if len(chosen) == REFINE_TOP:
            break
    screen_s = time.perf_counter() - t0
    out: dict[str, object] = {
        "candidates": len(labelled),
        "screen_seconds": screen_s,
        "chosen": [{"label": lab, "screen": chi2} for lab, _, chi2 in chosen],
        # Every candidate in screen order, so the fate of rank 4 and below is on record.
        "screened": [{"label": lab, "screen": chi2} for chi2, lab, _ in scored],
    }
    if not chosen:
        out["attempts"] = []
        out["status"] = "no_candidate"
        return out
    how = "seebeck" if _two_step(w.mode) else "joint"
    attempts = []
    for lab, c, _ in chosen:
        a = _fit(w, c, how, 0, held)
        a["label"] = lab
        attempts.append(a)
    out["attempts"] = attempts
    out["seconds"] = screen_s + sum(float(a["seconds"]) for a in attempts)
    out["parallel_seconds"] = screen_s + max(float(a["seconds"]) for a in attempts)
    return out


def app_start(w: Window) -> dict[str, float]:
    """The app's start before Smart start: defaults, with E_F placed for the band configuration
    as apps/web/src/model/parameters.ts does (the benchmark's `build` copies it)."""
    start = default_start(w.mode, w.scattering)
    description = explicit_dpb_description(fermi_energy=True)
    fit_mode = next(m for m in description.fit_modes if m.id == w.mode)
    energy = next(p for p in fit_mode.parameters if p.name == "fermi_energy")
    scale = abs(core_range(energy).default) or core_range(energy).step
    offset = start["band_offset_k"]
    lo, hi = min(0.0, offset), max(0.0, offset)
    if w.configuration == "cb_cb":
        start["fermi_energy"] = lo + scale
    elif w.configuration == "vb_vb":
        start["fermi_energy"] = hi - scale
    else:
        start["fermi_energy"] = lo - scale
    return start


def app_method(w: Window, smart_values: dict[str, float] | None) -> dict[str, object]:
    start = dict(smart_values) if smart_values else app_start(w)
    how = "nested" if _two_step(w.mode) else "joint"
    a = _fit(w, start, how, None)
    a["label"] = "smart_start" if smart_values else "placed_default"
    return {"attempts": [a], "seconds": a["seconds"]}


def truth_start(w: Window) -> dict[str, float]:
    """The true vector as the fit sees it: mode parameters only, other ones at defaults, clipped.
    `changed` in the record lists what the clipping or defaults moved away from the truth."""
    default = default_start(w.mode, w.scattering)
    return _clip(w, default | {k: v for k, v in w.truth.items() if k in default})


def truth_method(w: Window) -> dict[str, object]:
    how = "seebeck" if _two_step(w.mode) else "joint"
    start = truth_start(w)
    changed = [
        k
        for k, v in w.truth.items()
        if k in start and not math.isclose(start[k], v, rel_tol=1e-12, abs_tol=0.0)
    ]
    a = _fit(w, start, how, 0, w.held)
    a["label"] = "truth"
    return {"attempts": [a], "seconds": a["seconds"], "clipped": changed}


def run_window(w: Window) -> dict[str, object]:
    out: dict[str, object] = {
        "key": w.key,
        "structure": w.structure,
        "configuration": w.configuration,
        "mode": w.mode,
        "scattering": w.scattering,
        "points": {q: len(t) for q, (t, _) in w.measurements.items()},
    }
    t0 = time.perf_counter()
    placed = app_start(w)
    try:
        smart = dict(smart_start(MODEL, request(w, placed, "joint")).values)
    except Exception:
        smart = None
    out["smart_start_seconds"] = time.perf_counter() - t0
    out["truth"] = truth_method(w)
    out["app"] = app_method(w, smart)
    out["app"]["seconds"] = float(out["app"]["seconds"]) + float(out["smart_start_seconds"])
    app_starts = [placed] + ([smart] if smart else [])
    for name in w.candidates:
        # flow_c's pool stays free of ρ: Smart start pre-fits the whole request, ρ included,
        # so only the placed defaults join it (review v3.1, P0.1).
        starts = [placed] if name.startswith("flow_c") else app_starts
        out[f"net:{name}"] = net_method(w, name, starts)

    # Independent scores of every vector, the unrefined truth included.
    sig = evaluation.sigma(w.measurements)
    out["truth_start_score"] = evaluation.score(w, truth_start(w), sig, w.alpha)
    for method in list(out.values()):
        if isinstance(method, dict) and "attempts" in method:
            for a in method["attempts"]:
                # Each vector under the slope it was fitted with: the app's α = 0 is its own model.
                alpha = float(a.get("alpha", 0.0))
                a["score"] = evaluation.score(w, a.get("values"), sig, alpha)
                a["start_score"] = evaluation.score(w, a.get("start"), sig, alpha)
    out["nu"] = evaluation.dof(w, len(_fitted(w.mode, w.scattering)))
    return out

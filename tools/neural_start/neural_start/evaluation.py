"""Independent scoring of fit results on a test window (plan v3.3, review of v3.2 §2.1).

The fit check compares parameter vectors that different methods found. They are scored here, not
with the engine's own objective, so that every vector of a window is measured the same way:

* the model is calculated at each channel's own measured temperatures (no auxiliary grid and no
  interpolation);
* σ is fixed once per window from the data with the engine's documented default error model
  (`fit_engine.error_model`: ε 5 % S and ρ, 10 % R_H, with its floors), so it is the same for every
  candidate; the engine's internal σ from the model's own curves is not used here;
* χ² is kept per channel; the metrics are sums over the channels named in `METRICS`.

Each metric has its own degrees of freedom: ν = points in the metric's channels minus the parameters
that shape them (`METRIC_PARAMETERS`, an approximation stated in the report).
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from seeband_core.engine_search import error_model
from seeband_core.explicit_transport import density_settings, explicit_curves
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_interface import ExplicitBands

# Structure is judged by S (and R_H, plan §16.3); `all` is every loaded channel.
METRICS: dict[str, tuple[str, ...]] = {
    "s": ("seebeck",),
    "s_hall": ("seebeck", "hall"),
    "all": ("seebeck", "resistivity", "hall"),
}
# The channels each fit mode fits: a window can carry data the mode leaves out (R_H loaded but
# too few usable ρ points makes it S-only), and those are not scored.
MODE_CHANNELS = {
    "dpb_s": ("seebeck",),
    "dpb_s_rho": ("seebeck", "resistivity"),
    "dpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
}
# Parameters that shape each metric's curves: S depends on the band offset, mass ratio and E_F
# (not on A or m1); R_H adds m1; every fitted parameter shapes `all`.
METRIC_PARAMETERS = {"s": 3, "s_hall": 4}  # plus the shape parameters, see dof()


def sigma(window_measurements: dict[str, tuple[list[float], list[float]]]) -> dict[str, np.ndarray]:
    """σ per point from the data, the engine's default relative model: fixed for the window."""
    model = error_model(list(window_measurements), None, None)
    out = {}
    for q, (_, v) in window_measurements.items():
        y = np.asarray(v, dtype=float)
        out[q] = model.sigma(q, y, y)
    return out


def channel_chi2(
    w, values: dict[str, float], sig: dict[str, np.ndarray], alpha_ev_per_k: float = 0.0
) -> dict[str, float]:
    """χ² of `values` per measured channel, at the measured temperatures, with fixed σ.

    `values` give the filling as E_F(0) at the edges of `band_offset_k` (Δ₃₀₀); `alpha_ev_per_k`
    is the band offset slope the vector was fitted with (0: the constant model)."""
    out: dict[str, float] = {}
    try:
        settings = density_settings(
            ExplicitBands(w.configuration, carrier_type=None), values, float(w.n1), float(w.n2)
        )
        if alpha_ev_per_k:
            settings = replace(settings, band_offset_slope_ev_per_k=alpha_ev_per_k)
    except Exception:
        return {q: math.inf for q in w.measurements}
    for q, (t, v) in w.measurements.items():
        if q not in MODE_CHANNELS[w.mode]:
            continue
        try:
            curves = explicit_curves(
                settings,
                w.mode,
                values,
                np.asarray(t, dtype=float),
                None if w.mode == "dpb_s" else w.scattering,
                float(w.n1),
                float(w.n2),
                kind="measured",
            )
            model = np.asarray(curves[CURVE_NAMES[q]], dtype=float)
        except Exception:
            out[q] = math.inf
            continue
        with np.errstate(over="ignore", invalid="ignore"):
            r = (model - np.asarray(v, dtype=float)) / sig[q]
            total = float(np.sum(r * r)) if np.all(np.isfinite(r)) else math.inf
        out[q] = total if math.isfinite(total) else math.inf
    return out


def metrics(channels: dict[str, float]) -> dict[str, float]:
    """The metrics of `METRICS` over the channels the window has."""
    out = {}
    for name, qs in METRICS.items():
        have = [q for q in qs if q in channels]
        out[name] = float(sum(channels[q] for q in have)) if have else math.nan
    return out


def dof(w, fitted: int) -> dict[str, int]:
    """ν per metric: points of the metric's channels minus the parameters that shape them. S is
    shaped by offset, ratio, E_F and, where the mode has a law, the shape (B or G) and for
    acPhDis C and D; R_H adds m1 (review v3.1: B was not counted). `<name>_raw` keeps n − k
    unclipped, so a window with ν ≤ 0 is visible; the clipped value stays ≥ 1."""
    points = {q: len(t) for q, (t, _) in w.measurements.items() if q in MODE_CHANNELS[w.mode]}
    shape = 0
    if w.mode != "dpb_s":
        shape = 3 if w.scattering == "acPhDis" else 1
    out = {}
    for name, qs in METRICS.items():
        n = sum(points.get(q, 0) for q in qs)
        k = METRIC_PARAMETERS[name] + shape if name in METRIC_PARAMETERS else fitted
        out[name] = max(1, n - k)
        out[f"{name}_raw"] = n - k
    return out


def score(
    w, values: dict[str, float] | None, sig: dict[str, np.ndarray], alpha_ev_per_k: float = 0.0
) -> dict[str, object]:
    """Channel χ² and metrics of one parameter vector, under the slope it was fitted with."""
    if not values:
        channels = {q: math.inf for q in w.measurements if q in MODE_CHANNELS[w.mode]}
        return {"channels": channels, "metrics": metrics(channels)}
    channels = channel_chi2(w, values, sig, alpha_ev_per_k)
    return {"channels": channels, "metrics": metrics(channels)}

"""Report section for the fit check (plan v3.3, after the review of v3.2).

Input: the window records of `fitcheck.run_window`. Each attempt carries independent scores
(`evaluation`). For every metric (S, S + R_H, all channels):

* the reference is the best known value on the window: the lowest over every attempt of every
  method and the unrefined truth;
* a method's value is its best attempt by that metric;
* success: value ≤ reference + 4·max(1, reference/ν) (the nested grid's window), ν per metric.

Rates are given over all windows (an infinite value is a miss) and over windows with a finite
reference. Paired differences use a bootstrap over structures (windows of one structure resampled
together), with a fixed seed.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from neural_start.evaluation import METRICS

BOOTSTRAP = 2000
SEED = 20261218


def _best(method: dict, metric: str) -> float:
    vals = [
        float(a.get("score", {}).get("metrics", {}).get(metric, math.inf))
        for a in method.get("attempts", [])
    ]
    vals = [v for v in vals if math.isfinite(v)]
    return min(vals) if vals else math.inf


def methods_of(f: dict) -> list[str]:
    return sorted(k for k, v in f.items() if isinstance(v, dict) and "attempts" in v)


def outcomes(fits: list[dict], metric: str) -> dict[str, object]:
    """Per window: reference, window, and per method value and success, for one metric."""
    rows = []
    for f in fits:
        # A metric is scored where the mode fits all of its channels: S + R_H only with R_H
        # fitted, `all` only where it differs from S.
        if "error" in f or metric == "s_hall" and f["mode"] != "dpb_s_rho_rh":
            continue
        if metric == "all" and f["mode"] == "dpb_s":
            continue
        values = {m: _best(f[m], metric) for m in methods_of(f)}
        start = f.get("truth_start_score", {}).get("metrics", {}).get(metric, math.inf)
        pool = [v for v in [*values.values(), float(start)] if math.isfinite(v)]
        ref = min(pool) if pool else math.inf
        nu = f["nu"][metric]
        win = 4.0 * max(1.0, ref / nu) if math.isfinite(ref) else math.inf
        ok = {m: bool(math.isfinite(v) and v <= ref + win) for m, v in values.items()}
        rows.append({"f": f, "ref": ref, "win": win, "values": values, "ok": ok})
    return {"metric": metric, "rows": rows}


def _wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    z = 1.96
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def paired(rows: list[dict], a: str, b: str) -> dict[str, float]:
    """a minus b success difference, discordant counts, bootstrap CI over structures."""
    rows = [r for r in rows if a in r["ok"] and b in r["ok"]]
    if not rows:
        return {}
    by = defaultdict(list)
    for r in rows:
        by[r["f"].get("structure", r["f"]["key"])].append(int(r["ok"][a]) - int(r["ok"][b]))
    groups = list(by.values())
    sums = np.array([sum(g) for g in groups], float)
    sizes = np.array([len(g) for g in groups], float)
    rng = np.random.default_rng(SEED)
    picks = rng.integers(0, len(groups), size=(BOOTSTRAP, len(groups)))
    boot = sums[picks].sum(1) / sizes[picks].sum(1)
    return {
        "n": len(rows),
        "structures": len(groups),
        "diff": float(sums.sum() / sizes.sum()),
        "lo": float(np.quantile(boot, 0.025)),
        "hi": float(np.quantile(boot, 0.975)),
        "only_a": sum(1 for r in rows if r["ok"][a] and not r["ok"][b]),
        "only_b": sum(1 for r in rows if r["ok"][b] and not r["ok"][a]),
    }


def _times(fits: list[dict], m: str, key: str) -> str:
    t = [float(f[m][key]) for f in fits if m in f and key in f[m]]
    if not t:
        return "- | - | -"
    return f"{np.median(t):.1f} | {np.quantile(t, 0.95):.1f} | {max(t):.1f}"


def section(fits: list[dict]) -> list[str]:
    ok = [f for f in fits if "error" not in f]
    lines = [
        "## Fits by the core (start → fit), on test windows",
        "",
        f"{len(fits)} windows, {len(fits) - len(ok)} crashed in the check itself.",
        "",
        "Scores are independent of the engine: model at the measured temperatures, σ fixed per "
        "window from the data (engine default ε, same for every vector), χ² per channel. "
        "Reference = best known value (every attempt of every method and the unrefined truth). "
        "Success = value ≤ ref + 4·max(1, ref/ν), ν per metric (S: points − 3, S + R_H: − 4, "
        "all: − fitted parameters). 95 % Wilson intervals; paired differences with a bootstrap "
        f"over structures ({BOOTSTRAP} resamples).",
    ]
    methods = methods_of(ok[0]) if ok else []
    for metric in METRICS:
        out = outcomes(ok, metric)
        rows = out["rows"]
        if not rows:
            continue
        finite = [r for r in rows if math.isfinite(r["ref"])]
        lines += [
            "",
            f"### Metric {metric}: {len(rows)} windows, {len(finite)} with a finite reference",
            "",
            "| method | group | n | success (all windows) | 95 % CI | success (finite ref) |",
            "|---|---|---|---|---|---|",
        ]
        for m in methods:
            for g in ["all", *sorted({r["f"]["mode"] for r in rows})]:
                sel = [r for r in rows if g == "all" or r["f"]["mode"] == g]
                if not sel:
                    continue
                k = sum(r["ok"].get(m, False) for r in sel)
                lo, hi = _wilson(k, len(sel))
                fin = [r for r in sel if math.isfinite(r["ref"])]
                kf = sum(r["ok"].get(m, False) for r in fin)
                lines.append(
                    f"| {m} | {g} | {len(sel)} | {k / len(sel):.3f} | {lo:.3f}–{hi:.3f} | "
                    + (f"{kf / len(fin):.3f} |" if fin else "- |")
                )
        lines += ["", "Paired, net minus app (success difference, bootstrap 95 % CI):", ""]
        for m in methods:
            if m.startswith("net:"):
                p = paired(rows, m, "app")
                if p:
                    lines.append(
                        f"- {m}: {p['diff']:+.3f} ({p['lo']:+.3f} … {p['hi']:+.3f}); "
                        f"only net {p['only_a']}, only app {p['only_b']}; "
                        f"{p['n']} windows, {p['structures']} structures"
                    )
    lines += ["", "### Time (seconds per window: median | p95 | max)", ""]
    lines += [
        "| method | total median | p95 | max | parallel median | p95 | max |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in methods:
        par = _times(ok, m, "parallel_seconds") if m.startswith("net:") else "- | - | -"
        lines.append(f"| {m} | {_times(ok, m, 'seconds')} | {par} |")

    lines += ["", "### Refine from the truth (a check of the optimiser's path)", ""]
    worse = {k: 0 for k in METRICS}
    total = {k: 0 for k in METRICS}
    statuses: dict[str, int] = defaultdict(int)
    clipped = 0
    for f in ok:
        if "truth" not in f or not f["truth"].get("attempts"):
            continue
        a = f["truth"]["attempts"][0]
        statuses[str(a.get("status"))] += 1
        clipped += bool(f["truth"].get("clipped"))
        for k in METRICS:
            s0 = a.get("start_score", {}).get("metrics", {}).get(k, math.nan)
            s1 = a.get("score", {}).get("metrics", {}).get(k, math.nan)
            if math.isfinite(s0) and math.isfinite(s1):
                total[k] += 1
                worse[k] += s1 > s0 * (1 + 1e-9)
    lines.append(
        "Ended above its own start: "
        + ", ".join(f"{k} {worse[k]}/{total[k]}" for k in METRICS)
        + f". Truth moved by clipping or defaults in {clipped} windows. Status: "
        + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items()))
        + "."
    )

    lines += ["", "### Where the net path loses the best structure (S + R_H, else S)", ""]
    for m in methods:
        if not m.startswith("net:"):
            continue
        stage = defaultdict(int)
        n = 0
        for f in ok:
            metric = "s_hall" if f["mode"] == "dpb_s_rho_rh" else "s"
            rows = outcomes([f], metric)["rows"]
            if not rows or not math.isfinite(rows[0]["ref"]):
                continue
            r = rows[0]
            att = f[m].get("attempts", [])
            n += 1
            good_start = any(
                a.get("start_score", {}).get("metrics", {}).get(metric, math.inf)
                <= r["ref"] + r["win"]
                for a in att
            )
            stage["good start among the Refined"] += good_start
            stage["found after Refine"] += r["ok"].get(m, False)
            stage["good start lost by Refine"] += good_start and not r["ok"].get(m, False)
        lines.append(f"- {m}: " + ", ".join(f"{k} {v}/{n}" for k, v in stage.items()))
    return lines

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


def failed(a: dict) -> bool:
    """A fit with no result: the core returns its start on `failed`, so its score is the start's
    and must not count as a found minimum (review 21.12)."""
    status = str(a.get("status"))
    return bool(a.get("failed")) or status == "failed" or status.startswith("error")


def _q(a: dict, metric: str, key: str = "score") -> float:
    return float(a.get(key, {}).get("metrics", {}).get(metric, math.inf))


def _best(method: dict, metric: str) -> float:
    vals = [_q(a, metric) for a in method.get("attempts", []) if not failed(a)]
    vals = [v for v in vals if math.isfinite(v)]
    return min(vals) if vals else math.inf


def structural(f: dict) -> str:
    """The metric that picks a method's one answer: S + R_H where R_H is fitted, else S."""
    return "s_hall" if f["mode"] == "dpb_s_rho_rh" else "s"


def final(method: dict, metric: str, keep_start: bool = False) -> dict | None:
    """The one vector a method returns: its non-failed attempt lowest by `metric`. With
    `keep_start`, a Refine that ended above its own start returns the start instead (what the
    core should do, plan §16); the result is a dict with `score`, `status` and `label`."""
    best = None
    for a in method.get("attempts", []):
        options = [] if failed(a) else [(_q(a, metric), a.get("score"), a.get("status"))]
        if keep_start:
            options.append((_q(a, metric, "start_score"), a.get("start_score"), "kept_start"))
        for v, sc, status in options:
            if math.isfinite(v) and (best is None or v < best[0]):
                best = (v, {"score": sc, "status": str(status), "label": a.get("label")})
    return best[1] if best else None


def group_of(f: dict) -> str:
    """The mode, with S-only windows split by whether R_H was measured (the core has no S + R_H
    mode, so such windows fit S alone; review 21.12)."""
    if f["mode"] == "dpb_s" and f.get("points", {}).get("hall", 0) > 0:
        return "dpb_s (R_H measured, not fitted)"
    return f["mode"]


def _labels(f: dict) -> tuple[str, ...]:
    """Every group a window counts in: mode, configuration and its classes (slope, gap/offset,
    filling) where the run recorded them."""
    return (group_of(f), f["configuration"], *f.get("classes", []))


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
            groups = sorted(
                {group_of(r["f"]) for r in rows}
                | {r["f"]["configuration"] for r in rows}
                | {c for r in rows for c in r["f"].get("classes", [])}
            )
            for g in ["all", *groups]:
                sel = [r for r in rows if g in ("all", *_labels(r["f"]))]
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
    lines += _single_vector(ok, methods)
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


def _single_vector(fits: list[dict], methods: list[str]) -> list[str]:
    """Each method's one answer (picked by the structural metric), scored on every metric; also
    with the start kept where Refine made it worse, and the answers' statuses."""
    lines = [
        "",
        "### One answer per method (picked by S + R_H where fitted, else S)",
        "",
        "The tables above take each method's best attempt per metric, so different metrics can "
        "use different vectors. Here each method gives one vector and every metric scores it. "
        "Failed fits (the core returns the start) never count. `keep start` returns the start "
        "of an attempt when Refine ended above it.",
        "",
        "| method | variant | metric | n | success | 95 % CI |",
        "|---|---|---|---|---|---|",
    ]
    nonpositive = sum(1 for f in fits if f.get("nu", {}).get(f"{structural(f)}_raw", 1) <= 0)
    for metric in METRICS:
        rows = outcomes(fits, metric)["rows"]
        if not rows:
            continue
        for m in methods:
            for keep in (False, True):
                if keep and not m.startswith("net:"):
                    continue
                k = 0
                for r in rows:
                    a = final(r["f"][m], structural(r["f"]), keep)
                    v = _q(a, metric) if a else math.inf
                    k += math.isfinite(v) and v <= r["ref"] + r["win"]
                lo, hi = _wilson(k, len(rows))
                lines.append(
                    f"| {m} | {'keep start' if keep else 'as fitted'} | {metric} | {len(rows)} | "
                    f"{k / len(rows):.3f} | {lo:.3f}–{hi:.3f} |"
                )
    lines += ["", "Status of each method's answer:", ""]
    for m in methods:
        counts: dict[str, int] = defaultdict(int)
        for f in fits:
            a = final(f[m], structural(f)) if m in f else None
            counts[a["status"] if a else "no result"] += 1
        lines.append(f"- {m}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    violations: dict[str, int] = defaultdict(int)
    for f in fits:
        for m in methods:
            for a in f.get(m, {}).get("attempts", []):
                for v in a.get("bound_violations", []):
                    violations[f"{m} {v['parameter']}"] += 1
    lines += [
        "",
        f"Windows with ν ≤ 0 on the structural metric (more parameters than points): "
        f"{nonpositive}.",
        "Start outside bounds inside the core (parameter: count): "
        + (", ".join(f"{k} {v}" for k, v in sorted(violations.items())) or "none logged")
        + ".",
    ]
    return lines

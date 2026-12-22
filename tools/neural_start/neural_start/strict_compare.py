"""Stage 4 comparison: the strict structure step from physical starts alone and with flow_c
starts, on the same noisy synthetic windows, with one search setting and budget.

`python -m neural_start.strict_compare --run RUN --net NET_DIR --windows 40` reads a pilot run
folder (its data_test and examples_test_a.npz), takes acPh windows with usable R_H, holds each
window's α (status `zero` or `from_source`, so a net that reads α is told it), and refines:

* `physical`: the view's start (the app's placed defaults in μ(300 K)) and B at its bounds and
  centre, the strict step's own starts;
* `flow_c`: the same plus k net samples.

Each window's reference is the lowest Q either arm found; success is Q ≤ Q_ref + 4·max(1, Q_ref/ν)
(the stand's window). Results go to strict_compare.json and a Markdown table.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import time
from pathlib import Path

import numpy as np

SEARCH = {"refine": 3, "evaluations": 20_000, "refine_evaluations": 2000, "b_starts": True}


def _view_of(w):
    from seeband_core.model_interface import ExplicitBands, Measurement
    from seeband_core.structure_view import build_structure_view

    from neural_start.fitcheck import app_start, to_reference_potential

    status = "zero" if w.alpha == 0.0 else "from_source"
    settings = ExplicitBands(
        w.configuration,
        uses_chemical_potential=True,
        band_offset_slope_ev_per_k=w.alpha,
        band_offset_slope_status=status,
        band_offset_slope_source=None if status == "zero" else "synthetic window",
    )
    start = to_reference_potential(w, app_start(w))
    data = {q: Measurement(np.array(t), np.array(v)) for q, (t, v) in w.measurements.items()}
    return build_structure_view(data, settings, "acPh", start, n1=w.n1, n2=w.n2)


def _one(job) -> dict[str, object]:
    w, net_dir, k, seed = job
    from seeband_core.strict_refine import SearchSettings, refine_structure

    from neural_start.strict_bridge import candidates_for, load_checkpoint

    out: dict[str, object] = {"key": w.key, "configuration": w.configuration, "alpha": w.alpha}
    try:
        view = _view_of(w)
    except Exception as error:
        return out | {"refused": f"{type(error).__name__}: {error}"}
    out["nu"] = view.points - len(view.free)
    search = SearchSettings(**SEARCH)
    cp = load_checkpoint(Path(net_dir))
    arms = {"physical": (), "flow_c": candidates_for(view, checkpoint=cp, seed=seed, k=k)}
    for name, cands in arms.items():
        t0 = time.perf_counter()
        try:
            r = refine_structure(view, cands, search, profiles=False)
            winner = min(
                (a for a in r.attempts if a.end_q is not None), key=lambda a: a.end_q, default=None
            )
            out[name] = {
                "q": r.q if r.q is not None else math.inf,
                "values": dict(r.values),
                "complete": r.complete,
                "stopped_by": r.stopped_by,
                "branches": len(r.branches),
                "from": None if winner is None else winner.source,
                "candidates": len(cands),
                "seconds": time.perf_counter() - t0,
            }
        except Exception as error:
            out[name] = {"error": f"{type(error).__name__}: {error}", "q": math.inf}
    out["truth"] = {k2: w.truth.get(k2) for k2 in ("band_offset_k", "mass_ratio", "B", "m1")}
    return out


def _windows(run: Path, count: int, seed: int):
    from neural_start import evaluate, pilot
    from neural_start.generate import load

    test = load(run / "data_test")
    tex = pilot._examples(test, "a", run / "examples_test_a.npz")
    index = np.arange(len(tex.structure))
    noisy = evaluate.noisy_points(tex, index)
    windows = pilot._windows_for_fits(test, tex, index, noisy.numpy())
    keep = [
        w
        for w in windows
        if w.scattering == "acPh" and "hall" in w.measurements and w.mode == "dpb_s_rho_rh"
    ]
    rng = np.random.default_rng(seed)
    pick = sorted(rng.choice(len(keep), size=min(count, len(keep)), replace=False))
    return [keep[i] for i in pick]


def summarise(rows: list[dict]) -> str:
    done = [r for r in rows if "refused" not in r]
    ok = {"physical": 0, "flow_c": 0}
    for r in done:
        ref = min(r[a]["q"] for a in ok)
        nu = max(1, int(r.get("nu", 1)))
        window = 4.0 * max(1.0, ref / nu)
        for a in ok:
            ok[a] += int(r[a]["q"] <= ref + window)
    lines = [
        f"Windows: {len(rows)}, refused {len(rows) - len(done)}. Search: {SEARCH}.",
        "",
        "| arm | best-known Q reached | median s |",
        "|---|---|---|",
    ]
    for a in ok:
        secs = [r[a].get("seconds", math.nan) for r in done]
        lines.append(
            f"| {a} | {ok[a]}/{len(done)} | {np.nanmedian(secs) if secs else math.nan:.1f} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--net", type=Path, required=True)
    parser.add_argument("--windows", type=int, default=40)
    parser.add_argument("--k", type=int, default=32)
    parser.add_argument("--processes", type=int, default=4)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    windows = _windows(args.run, args.windows, 11)
    jobs = [(w, str(args.net), args.k, 3) for w in windows]
    with mp.get_context("spawn").Pool(args.processes) as pool:
        rows = list(pool.imap(_one, jobs))
    out = args.out or args.run / "strict_compare"
    out.mkdir(parents=True, exist_ok=True)
    (out / "strict_compare.json").write_text(json.dumps(rows, indent=1, default=float))
    text = summarise(rows)
    (out / "strict_compare.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()

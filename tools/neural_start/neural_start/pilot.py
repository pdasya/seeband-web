"""Phase 1 pilot for explicit DPB (plan v3.1, section 10): data, nets, ladder, evaluation, report.

Steps, each skipped where its output already exists, so a stopped run continues:

1. generate the training set (seed 1) and the test set (seed 2, other structures);
2. examples with filling variant a and b;
3. ladder: the flow on 10k, 30k, 100k, 300k structures (or the sizes given);
4. at the largest size: mlp, mdn, flow_no_rho and the flow with filling variant b;
5. recovery of the structure on the test windows, by group;
6. fits by the core on a subset of test windows: app path vs net starts vs truth;
7. report.md.
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import time
from pathlib import Path

import numpy as np

from neural_start.features import Examples, build_examples, split_by_structure
from neural_start.generate import OFFSET_CLASSES, generate, load
from neural_start.priors import CONFIGURATIONS, MODES, SCATTERING

TEST_SEED = 2
TRAIN_SEED = 1
VAL_FRACTION = 0.05
FIT_CANDIDATES = 32


def _say(text: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + text, flush=True)


def _dataset(path: Path, count: int, seed: int, processes: int) -> dict[str, np.ndarray]:
    if not (path / "index.json").exists():
        _say(f"Generating {count} structures (seed {seed}) on {processes} processes")
        generate(path, count, seed, processes)
    return load(path)


def _examples(data: dict[str, np.ndarray], variant: str, cache: Path) -> Examples:
    if cache.exists():
        with np.load(cache) as z:
            return Examples(**{k: z[k] for k in z.files})
    ex = build_examples(data, variant)
    np.savez(cache, **ex.__dict__)
    return ex


def _runs(
    sizes: list[int], budgets: dict[int, float], big_budget: float, variant_size: int
) -> list[dict[str, object]]:
    """Ladder of flow_a over sizes, then the other heads and fillings at `variant_size`."""
    runs = [
        {
            "name": f"flow_a_{s // 1000}k",
            "variant": "flow",
            "filling": "a",
            "size": s,
            "budget": budgets.get(s, big_budget),
        }
        for s in sorted(sizes)
    ]
    for variant, filling in (("mlp", "a"), ("mdn", "a"), ("flow_no_rho", "a"), ("flow", "b")):
        runs.append(
            {
                "name": f"{variant}_{filling}_{variant_size // 1000}k",
                "variant": variant,
                "filling": filling,
                "size": variant_size,
                "budget": budgets.get(variant_size, big_budget),
            }
        )
    return runs


def _windows_for_fits(
    test: dict[str, np.ndarray], ex: Examples, index: np.ndarray, noisy: np.ndarray
):
    from neural_start.features import BOLTZMANN_OVER_E_V_PER_K
    from neural_start.fitcheck import Window
    from neural_start.generate import QUANTITY_NAMES

    row_of = {int(i): r for r, i in enumerate(test["structure_index"].astype(np.int64))}
    out = []
    for k, e in enumerate(index):
        r = row_of[int(ex.structure[e])]
        config = CONFIGURATIONS[int(test["structure_configuration"][r])]
        mode = MODES[int(ex.mode[e])]
        law = SCATTERING[int(test["structure_scattering"][r])]
        meas = {}
        for qi, q in enumerate(QUANTITY_NAMES):
            m = noisy[k, qi, :, 2] > 0
            if not m.any():
                continue
            t = 10.0 ** noisy[k, qi, m, 0].astype(float)
            v = noisy[k, qi, m, 1].astype(float)
            if q == "seebeck":
                y = v * BOLTZMANN_OVER_E_V_PER_K
            elif q == "resistivity":
                y = 10.0 ** (v + ex.rho_scale[e])
            else:
                y = np.sinh(v) * ex.hall_scale[e]
            meas[q] = (np.round(t, 6).tolist(), y.tolist())
        truth = {
            "m1": float(test["structure_m1"][r]),
            "mass_ratio": float(test["structure_mass_ratio"][r]),
            "band_offset_k": float(test["structure_offset_k"][r]),
            "fermi_energy": float(test["structure_fermi_energy_k"][r]),
        }
        for name in ("A", "B", "C", "D", "F", "G"):
            value = float(test[f"structure_{name}"][r])
            if math.isfinite(value):
                truth[name] = value
        out.append(
            Window(
                int(e),
                config,
                int(test["structure_n1"][r]),
                int(test["structure_n2"][r]),
                law,
                mode,
                meas,
                truth,
            )
        )
    return out


def _group_table(keys: list[str], values: dict[str, np.ndarray], columns: list[str]) -> str:
    lines = ["| group | n | " + " | ".join(columns) + " |", "|---|---|" + "---|" * len(columns)]
    groups = sorted(set(keys))
    for g in ["all", *groups]:
        sel = np.ones(len(keys), bool) if g == "all" else np.array([k == g for k in keys])
        cells = []
        for c in columns:
            v = values[c][sel]
            v = v[np.isfinite(v)]
            cells.append(f"{np.median(v):.3g}" if v.size else "-")
        lines.append(f"| {g} | {int(sel.sum())} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    z = 1.96
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def run(
    out: Path,
    train_count: int,
    test_count: int,
    sizes: list[int],
    budgets: dict[int, float],
    big_budget: float,
    fit_windows: int,
    processes: int,
    variant_size: int | None = None,
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    # torch is loaded only after the data exist: worker processes forked from a parent that
    # had loaded torch ran at the speed of one process on the Linux box (pilot 17.12).
    train_data = _dataset(out / "data_train", train_count, TRAIN_SEED, processes)
    test_data = _dataset(out / "data_test", test_count, TEST_SEED, processes)

    import torch

    from neural_start import evaluate
    from neural_start.fitcheck import physical_values
    from neural_start.train import TrainConfig, load_net, train

    _say(
        f"torch {torch.__version__}, CUDA: {torch.cuda.is_available()}"
        + (f" ({torch.cuda.get_device_name(0)})" if torch.cuda.is_available() else "")
    )
    _say("Building examples")
    ex = {v: _examples(train_data, v, out / f"examples_train_{v}.npz") for v in ("a", "b")}
    tex = {v: _examples(test_data, v, out / f"examples_test_{v}.npz") for v in ("a", "b")}
    _say(f"{len(ex['a'].structure)} training windows, {len(tex['a'].structure)} test windows")

    variant_size = min(variant_size or max(sizes), max(sizes))
    runs = _runs(sizes, budgets, big_budget, variant_size)
    summaries = {}
    for spec in runs:
        net_dir = out / "nets" / str(spec["name"])
        e = ex[str(spec["filling"])]
        if not (net_dir / "train.json").exists():
            pool = e.structure < int(spec["size"])
            val = split_by_structure(e.structure, VAL_FRACTION, 0) & pool
            tr = pool & ~val
            _say(f"Training {spec['name']}: {int(tr.sum())} windows, budget {spec['budget']} min")
            train(
                e,
                np.flatnonzero(tr),
                np.flatnonzero(val),
                TrainConfig(
                    variant=str(spec["variant"]),
                    filling=str(spec["filling"]),
                    budget_min=float(spec["budget"]),
                    batch=1024,
                ),
                net_dir,
            )
        summaries[spec["name"]] = json.loads((net_dir / "train.json").read_text())

    _say("Evaluating structure recovery on the test windows")
    test_index = np.arange(len(tex["a"].structure))
    noisy = evaluate.noisy_points(tex["a"], test_index)
    recovery = {}
    predictions = {}
    for spec in runs:
        name = str(spec["name"])
        net, mean, std, _ = load_net(out / "nets" / name)
        te = tex[str(spec["filling"])]
        samples, probs = evaluate.predict(net, mean, std, te, test_index, noisy)
        recovery[name] = evaluate.metrics(te, test_index, samples, probs)
        predictions[name] = (samples, probs)

    _say(f"Fits by the core on {fit_windows} test windows ({processes} processes)")
    rng = np.random.default_rng(5)
    pick = np.sort(rng.choice(test_index, size=min(fit_windows, test_index.size), replace=False))
    windows = _windows_for_fits(test_data, tex["a"], pick, noisy[pick].numpy())
    largest = max(sizes)
    # flow_a at the largest size; flow_a at the variant size too when the ladder goes beyond
    # it (does more data help the fits?); flow_b at the variant size (filling a vs b)
    fit_nets = {"flow_a": f"flow_a_{largest // 1000}k"}
    if variant_size != largest:
        fit_nets[f"flow_a_{variant_size // 1000}k"] = f"flow_a_{variant_size // 1000}k"
    fit_nets["flow_b"] = f"flow_b_{variant_size // 1000}k"
    for w, e in zip(windows, pick, strict=True):
        for label, name in fit_nets.items():
            samples, probs = predictions[name]
            filling = "b" if label.endswith("_b") else "a"
            cands = []
            s = samples[e]
            count = 1 if label.startswith("mlp") else FIT_CANDIDATES
            zd = probs[e, 0] > 0.5 if w.configuration == "vb_cb" else False
            zg = probs[e, 1] > 0.5 if w.configuration == "vb_cb" else False
            for j in range(count):
                v = physical_values(w, s[j], bool(zd), bool(zg), filling)
                if v:
                    cands.append(v)
            w.candidates[label] = cands
    fit_results = []
    t0 = time.time()
    with mp.get_context("spawn").Pool(processes) as pool:
        for i, r in enumerate(pool.imap_unordered(_run_window_safe, windows)):
            fit_results.append(r)
            if (i + 1) % 20 == 0:
                _say(f"  {i + 1}/{len(windows)} windows, {(time.time() - t0) / 60:.1f} min")
    (out / "fits.json").write_text(json.dumps(fit_results, default=float))

    report = _report(out, runs, summaries, recovery, tex["a"], test_data, fit_results, started)
    (out / "report.md").write_text(report)
    _say(f"Report: {out / 'report.md'}")


def _run_window_safe(w):
    from neural_start.fitcheck import run_window

    try:
        return run_window(w)
    except Exception as error:  # noqa: BLE001 - counted in the report
        return {"key": w.key, "error": f"{type(error).__name__}: {error}"}


def _report(out, runs, summaries, recovery, te, test_data, fits, started) -> str:
    row_of = {int(i): r for r, i in enumerate(test_data["structure_index"].astype(np.int64))}
    rows = np.array([row_of[int(s)] for s in te.structure])
    config = [CONFIGURATIONS[int(c)] for c in test_data["structure_configuration"][rows]]
    offset = [OFFSET_CLASSES[int(c)] for c in test_data["structure_offset_class"][rows]]
    fill = ["exact_zero", "small", "nondegenerate", "degenerate"]
    fill = [fill[int(c)] for c in test_data["structure_fill_class"][rows]]
    mode = [MODES[int(c)] for c in te.mode]
    lines = [
        "# Neural start, phase 1 pilot (explicit DPB): report",
        "",
        f"Total time {(time.time() - started) / 60:.0f} min. Test: {len(te.structure)} windows of "
        f"{len(set(te.structure.tolist()))} structures never seen in training.",
        "",
        "## Training",
        "",
        "| net | windows | epochs | min | best val loss | parameters | device |",
        "|---|---|---|---|---|---|---|",
    ]
    for spec in runs:
        s = summaries[spec["name"]]
        lines.append(
            f"| {spec['name']} | {s['train_examples']} | {s['epochs']} | {s['minutes']:.1f} | "
            f"{s['best_val']:.4f} | {s['parameters']} | {s['device']} |"
        )
    lines += [
        "",
        "## Structure recovery (median |error| of the median sample)",
        "",
        "Columns: offset in eV, log10 m2/m1 in decades, filling in its asinh units; "
        "in90 = share of truths inside the central 90 % of samples (ideal 0.90); "
        "best8 = normalised error of the best of 8 samples.",
        "",
    ]
    names = [str(s["name"]) for s in runs]
    summary_rows = [
        "| net | offset | log ratio | filling | in90 offset | in90 ratio | in90 filling | best8 "
        "| Brier D=0 | Brier Eg=0 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name in names:
        m = recovery[name]
        e, c = m["error"], m["inside90"]
        summary_rows.append(
            f"| {name} | {np.nanmedian(e[:, 0]):.3g} | {np.nanmedian(e[:, 1]):.3g} | "
            f"{np.nanmedian(e[:, 2]):.3g} | "
            f"{np.nanmean(c[:, 0]):.2f} | {np.nanmean(c[:, 1]):.2f} | {np.nanmean(c[:, 2]):.2f} | "
            f"{np.nanmedian(m['best8']):.3g} | {np.nanmean(m['brier'][:, 0]):.3f} | "
            f"{np.nanmean(m['brier'][:, 1]):.3f} |"
        )
    lines += summary_rows
    main = next(
        n
        for n in names
        if n.startswith("flow_a_") and n == f"flow_a_{max(int(s['size']) for s in runs) // 1000}k"
    )
    m = recovery[main]
    values = {
        "offset eV": m["error"][:, 0],
        "log ratio": m["error"][:, 1],
        "filling": m["error"][:, 2],
        "best8": m["best8"],
    }
    for title, keys in (
        ("configuration", config),
        ("gap/offset class", offset),
        ("filling class", fill),
        ("mode", mode),
    ):
        lines += ["", f"### {main} by {title}", "", _group_table(keys, values, list(values))]

    lines += ["", "## Fits by the core (start → fit), on test windows", ""]
    ok = [f for f in fits if "error" not in f]
    none = sum(1 for f in ok if not math.isfinite(f["reference_chi2"]))
    lines.append(
        f"{len(ok)} windows fitted, {len(fits) - len(ok)} crashed, {none} where no method "
        "gave a finite χ² (left out below)."
    )
    methods = sorted({k for f in ok for k, v in f.items() if isinstance(v, dict) and "chi2" in v})
    lines += [
        "",
        "Success = χ² ≤ χ²_ref + 4·max(1, χ²_ref/ν), χ²_ref = lowest χ² of all methods. "
        "95 % Wilson intervals. Time: total CPU seconds per window (net: + parallel Refine).",
        "",
        "| method | group | n | success | 95 % CI | failed fits | median s | median parallel s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for meth in methods:
        for g in ["all", *MODES, *CONFIGURATIONS]:
            sel = [f for f in ok if g == "all" or f["mode"] == g or f["configuration"] == g]
            if not sel:
                continue
            sel = [f for f in sel if math.isfinite(f["reference_chi2"])]
            if not sel:
                continue
            hits = sum(1 for f in sel if f[meth]["chi2"] <= f["reference_chi2"] + f["window_chi2"])
            lo, hi = _wilson(hits, len(sel))
            failed = sum(
                1 for f in sel if str(f[meth].get("status", "")).startswith(("failed", "error"))
            )
            secs = [f[meth].get("seconds", math.nan) for f in sel]
            par = [f[meth].get("parallel_seconds", math.nan) for f in sel]
            lines.append(
                f"| {meth} | {g} | {len(sel)} | {hits / len(sel):.3f} | {lo:.3f}–{hi:.3f} | "
                f"{failed} | "
                f"{np.nanmedian(secs):.1f} | {np.nanmedian(par):.1f} |"
            )
    both = [f for f in ok if "net:flow_a" in f]
    if both:
        better = sum(f["net:flow_a"]["chi2"] < f["app"]["chi2"] - f["window_chi2"] for f in both)
        worse = sum(f["net:flow_a"]["chi2"] > f["app"]["chi2"] + f["window_chi2"] for f in both)
        lines += [
            "",
            f"Net (flow a) vs app path, outside the χ² window: net better in {better}, "
            f"app better in {worse}, of {len(both)} windows.",
        ]
    return "\n".join(lines) + "\n"

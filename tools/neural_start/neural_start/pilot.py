"""Phase 1 pilot for explicit DPB (plan v3.1, section 10): data, nets, ladder, evaluation, report.

Steps, each skipped where its output already exists, so a stopped run continues:

1. generate the training set (seed 1) and the test set (seed 2, other structures);
2. examples with filling variant a and b;
3. ladder: the flow on 10k, 30k, 100k, 300k structures (or the sizes given);
4. at the variant size: mlp, mdn, flow_no_rho and the flow with filling variant b; at the
   largest size flow_c (structure from S and R_H only, variant C of the strict scheme);
5. recovery of the structure on the test windows, by group;
6. fits by the core on a subset of test windows: app path vs net starts vs truth;
7. report.md.
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import sys
import time
from pathlib import Path

import numpy as np

from neural_start import GENERATOR_VERSION
from neural_start.features import (
    UNKNOWN_SLOPE,
    Examples,
    build_examples,
    held_out,
    structure_examples,
)
from neural_start.generate import OFFSET_CLASSES, generate, load
from neural_start.priors import (
    ALPHA_MAX_EV_PER_K,
    ALPHA_ZERO_SHARE,
    CONFIGURATIONS,
    MODES,
    SCATTERING,
)

TEST_SEED = 2
TRAIN_SEED = 1
VAL_FRACTION = 0.05
# Checkpoints are chosen on the held-out structures among the first VAL_BLOCK, the same set for
# every size from VAL_BLOCK up; the other held-out structures stay unused (dataset plan 21.12).
VAL_BLOCK = 300_000
SPLIT_VERSION = "hash-v1"
FIT_CANDIDATES = 32
BRANCH_SAMPLES = 8


def _say(text: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + text, flush=True)


def _dataset(path: Path, count: int, seed: int, processes: int) -> dict[str, np.ndarray]:
    index_path = path / "index.json"
    have = json.loads(index_path.read_text())["count"] if index_path.exists() else 0
    if have < count:
        # A smaller set of the same seed and generator is extended, not regenerated.
        _say(f"Generating structures {have}…{count - 1} (seed {seed}) on {processes} processes")
        generate(path, count, seed, processes)
    index = json.loads(index_path.read_text())
    found = (index["count"], index["seed"], index["generator_version"])
    if found != (count, seed, GENERATOR_VERSION):
        raise SystemExit(
            f"{path} holds (count, seed, generator) {found}; this run asks for "
            f"{(count, seed, GENERATOR_VERSION)}. Use another folder."
        )
    return load(path)


def _resources(out: Path, stage: str) -> None:
    """Peak memory of this process and of its finished workers, and the folder's disk use, logged
    after each stage into resources.json (pilot 3 asks for measured, not estimated, needs)."""
    import resource

    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    workers = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    # ru_maxrss is in kB on Linux and in bytes on macOS.
    unit = 1e3 if sys.platform == "darwin" else 1.0
    disk = sum(f.stat().st_size for f in out.rglob("*") if f.is_file() and not f.is_symlink())
    entry = {
        "stage": stage,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "peak_ram_gb": own / unit / 1e6,
        "peak_worker_ram_gb": workers / unit / 1e6,
        "disk_gb": disk / 1e9,
    }
    path = out / "resources.json"
    log = json.loads(path.read_text()) if path.exists() else []
    path.write_text(json.dumps([*log, entry], indent=2))
    _say(
        f"Resources after {stage}: RAM peak {entry['peak_ram_gb']:.1f} GB "
        f"(one worker {entry['peak_worker_ram_gb']:.1f} GB), disk {entry['disk_gb']:.1f} GB"
    )


def _manifest(out: Path, settings: dict[str, object]) -> None:
    """Refuse to continue a folder made with other settings: its cached examples and nets would
    be silently reused (review 21.12)."""
    path = out / "manifest.json"
    if path.exists():
        old = json.loads(path.read_text())
        changed = {k: (old.get(k), v) for k, v in settings.items() if old.get(k) != v}
        if changed:
            raise SystemExit(f"{out} was made with other settings {changed}. Use another folder.")
    else:
        path.write_text(json.dumps(settings, indent=2))


def _split(structure: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Train and validation masks for the first `size` structures."""
    pool = structure < size
    held = held_out(structure, VAL_FRACTION, TRAIN_SEED)
    return pool & ~held, held & (structure < min(size, VAL_BLOCK))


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
    largest = max(sizes)
    runs.append(
        {
            "name": f"flow_c_{largest // 1000}k",
            "variant": "flow_c",
            "filling": "a",
            "size": largest,
            "budget": budgets.get(largest, big_budget),
        }
    )
    return runs


def _a_fit_nets(largest: int, variant_size: int) -> dict[str, str]:
    # flow_a at the largest size; flow_a at the variant size too when the ladder goes beyond
    # it (does more data help the fits?); flow_b at the variant size (filling a vs b)
    fit_nets = {"flow_a": f"flow_a_{largest // 1000}k"}
    if variant_size != largest:
        fit_nets[f"flow_a_{variant_size // 1000}k"] = f"flow_a_{variant_size // 1000}k"
    fit_nets["flow_b"] = f"flow_b_{variant_size // 1000}k"
    # flow_c with the shape not given (the stand frees B where ρ is fitted, as the app does).
    fit_nets["flow_c"] = f"flow_c_{largest // 1000}k"
    return fit_nets


SNAPSHOTS_MIN = (30.0, 40.0, 60.0, 80.0, 100.0)


def _c_runs(
    sizes: list[int], budgets: dict[int, float], big_budget: float, alpha: bool = False
) -> list[dict]:
    """flow_c over the sizes (the dataset-size run, plan 21.12); `alpha`: the band offset slope is
    one of the conditions (sets generated with α)."""
    return [
        {
            "name": f"flow_c_{s // 1000}k",
            "variant": "flow_c",
            "filling": "a",
            "size": s,
            "budget": budgets.get(s, big_budget),
            "alpha": alpha,
            # The largest net keeps its best weights so far at these minutes: 30 as pilot 2's
            # budget, 40 as the 1.2M net's, then towards its own budget (Illia, 22.12).
            "snapshots": list(SNAPSHOTS_MIN) if s == max(sizes) else [],
        }
        for s in sorted(sizes)
    ]


def _placed_nets(out: Path) -> list[dict]:
    """Nets copied into nets/<name>_old before the run: evaluated and fitted, never trained."""
    found = []
    for d in sorted((out / "nets").glob("*_old")):
        if (d / "net.pt").exists() and (d / "train.json").exists():
            cfg = json.loads((d / "train.json").read_text())["config"]
            found.append(
                {
                    "name": d.name,
                    "variant": cfg["variant"],
                    "filling": cfg["filling"],
                    "size": 0,
                    "budget": 0.0,
                    "placed": True,
                    "alpha": bool(cfg.get("alpha_condition", False)),
                }
            )
    return found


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
        alpha = test.get("structure_alpha_ev_per_k")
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
                int(ex.structure[e]),
                config,
                int(test["structure_n1"][r]),
                int(test["structure_n2"][r]),
                law,
                mode,
                meas,
                truth,
                alpha=0.0 if alpha is None else float(alpha[r]),
                held=alpha is not None,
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
    ladder: str = "a",
) -> None:
    """`ladder` "a": flow_a over the sizes plus the other heads (pilots 1-2); "c": flow_c only,
    over the sizes, for the dataset-size run (plan 21.12). Nets placed in nets/<name>_old with a
    train.json before the run (an earlier flow_c as the control) are evaluated and fitted too."""
    out.mkdir(parents=True, exist_ok=True)
    _manifest(
        out,
        {
            "train_count": train_count,
            "test_count": test_count,
            "train_seed": TRAIN_SEED,
            "test_seed": TEST_SEED,
            "generator_version": GENERATOR_VERSION,
            "split": SPLIT_VERSION,
            "val_fraction": VAL_FRACTION,
            "val_block": VAL_BLOCK,
            "ladder": ladder,
            "alpha_zero_share": ALPHA_ZERO_SHARE,
            "alpha_max_ev_per_k": ALPHA_MAX_EV_PER_K,
        },
    )
    started = time.time()
    # torch is loaded only after the data exist: worker processes forked from a parent that
    # had loaded torch ran at the speed of one process on the Linux box (pilot 17.12).
    train_data = _dataset(out / "data_train", train_count, TRAIN_SEED, processes)
    test_data = _dataset(out / "data_test", test_count, TEST_SEED, processes)
    _resources(out, "data")

    import torch

    from neural_start import evaluate
    from neural_start.fitcheck import arm_alpha, physical_values
    from neural_start.train import TrainConfig, load_net, train

    _say(
        f"torch {torch.__version__}, CUDA: {torch.cuda.is_available()}"
        + (f" ({torch.cuda.get_device_name(0)})" if torch.cuda.is_available() else "")
    )
    _say("Building examples")
    # Ladder c needs only filling a (flow_c shares its points): one copy of the largest array.
    fillings = ("a", "b") if ladder == "a" else ("a",)
    ex = {v: _examples(train_data, v, out / f"examples_train_{v}.npz") for v in fillings}
    tex = {v: _examples(test_data, v, out / f"examples_test_{v}.npz") for v in fillings}
    _say(f"{len(ex['a'].structure)} training windows, {len(tex['a'].structure)} test windows")
    # flow_c reads its own inputs (no ρ); the points array is shared, not copied.
    ex["c"] = structure_examples(ex["a"], train_data)
    tex["c"] = structure_examples(tex["a"], test_data)
    sloped = "structure_alpha_ev_per_k" in train_data
    # The raw training set (~14 GB at 3M structures) is not needed past this point.
    del train_data
    _resources(out, "examples")

    variant_size = min(variant_size or max(sizes), max(sizes))
    runs = (
        _runs(sizes, budgets, big_budget, variant_size)
        if ladder == "a"
        else _c_runs(sizes, budgets, big_budget, sloped) + _placed_nets(out)
    )
    summaries = {}
    for spec in runs:
        net_dir = out / "nets" / str(spec["name"])
        e = ex["c" if spec["variant"] == "flow_c" else str(spec["filling"])]
        if not (net_dir / "train.json").exists():
            tr, val = _split(e.structure, int(spec["size"]))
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
                    alpha_condition=bool(spec.get("alpha", False)),
                    snapshots_min=tuple(spec.get("snapshots", ())),
                ),
                net_dir,
            )
        summaries[spec["name"]] = json.loads((net_dir / "train.json").read_text())

    _resources(out, "training")
    _say("Evaluating structure recovery on the test windows")
    test_index = np.arange(len(tex["a"].structure))
    noisy = evaluate.noisy_points(tex["a"], test_index)
    recovery = {}
    predictions = {}
    rho_check: dict[str, bool] = {}
    shape_given: dict[str, dict[str, list[float]]] = {}
    for spec in runs:
        name = str(spec["name"])
        net, mean, std, _ = load_net(out / "nets" / name)
        te = tex["c" if spec["variant"] == "flow_c" else str(spec["filling"])]
        samples, probs = evaluate.predict(net, mean, std, te, test_index, noisy)
        recovery[name] = evaluate.metrics(te, test_index, samples, probs)
        predictions[name] = (samples, probs)
        if spec.get("alpha"):
            # The same net with the slope not given (both α columns 0), as for a user without one.
            hidden = _alpha_hidden(te)
            samples, probs = evaluate.predict(net, mean, std, hidden, test_index, noisy)
            recovery[name + UNKNOWN_SLOPE] = evaluate.metrics(hidden, test_index, samples, probs)
            predictions[name + UNKNOWN_SLOPE] = (samples, probs)
        for snap in sorted((out / "nets" / name / "snapshots").glob("*min")):
            s_net, s_mean, s_std, _ = load_net(snap)
            samples, probs = evaluate.predict(s_net, s_mean, s_std, te, test_index, noisy)
            recovery[f"{name}@{snap.name}"] = evaluate.metrics(te, test_index, samples, probs)
        if spec["variant"] == "flow_c":
            rho_check[name] = _rho_invariance(net, te, noisy)
            _say(f"{name}: encoder drops ρ, samples bit for bit the same: {rho_check[name]}")
            shape_given[name] = _shape_given_recovery(evaluate, net, mean, std, te, noisy)

    _say(f"Fits by the core on {fit_windows} test windows ({processes} processes)")
    rng = np.random.default_rng(5)
    pick = np.sort(rng.choice(test_index, size=min(fit_windows, test_index.size), replace=False))
    windows = _windows_for_fits(test_data, tex["a"], pick, noisy[pick].numpy())
    largest = max(sizes)
    if ladder == "c":
        fit_nets = {
            ("flow_c" if s == largest else f"flow_c_{s // 1000}k"): f"flow_c_{s // 1000}k"
            for s in sorted(sizes)[-2:]
        } | {str(r["name"]): str(r["name"]) for r in runs if r.get("placed")}
        if runs[0].get("alpha"):
            fit_nets["flow_c" + UNKNOWN_SLOPE] = f"flow_c_{largest // 1000}k" + UNKNOWN_SLOPE
    else:
        fit_nets = _a_fit_nets(largest, variant_size)
    for w, e in zip(windows, pick, strict=True):
        for label, name in fit_nets.items():
            samples, probs = predictions[name]
            filling = "b" if label.endswith("_b") else "a"
            cands = []
            s = samples[e]
            count = 1 if label.startswith("mlp") else FIT_CANDIDATES
            # Discrete branches (D = 0, E_g = 0): the likelier one for every sample; while the
            # net is unsure (0.2-0.8), the other one too for the first samples (review v3.2).
            branches = [(False, False)]
            if w.configuration == "vb_cb":
                pd, pg = float(probs[e, 0]), float(probs[e, 1])
                branches = [(pd > 0.5, pg > 0.5)]
                if 0.2 < pd < 0.8:
                    branches.append((pd <= 0.5, pg > 0.5))
                if 0.2 < pg < 0.8:
                    branches.append((pd > 0.5, pg <= 0.5))
            for j in range(count):
                for b, (zd, zg) in enumerate(branches):
                    if b and j >= BRANCH_SAMPLES:
                        break
                    v = physical_values(w, s[j], zd, zg, filling, arm_alpha(w, label))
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
    _classes(fit_results, test_data)
    (out / "fits.json").write_text(json.dumps(fit_results, default=float))
    _resources(out, "fits")

    report = _report(out, runs, summaries, recovery, tex["a"], test_data, fit_results, started)
    for k, v in rho_check.items():
        report += (
            f"\n## {k}: no ρ in the output\n\n"
            f"- encoder drops ρ (samples with ρ changed bit for bit the same): "
            f"{'yes' if v else 'NO'}; the input builders are covered by the unit tests\n"
        )
    for k, v in shape_given.items():
        report += (
            f"\n### {k}: shape free vs given (windows with a law, median |error|)\n\n"
            "| shape | offset eV | log ratio | filling |\n|---|---|---|---|\n"
            + "".join(f"| {lab} | {a:.3f} | {b:.3f} | {c:.4f} |\n" for lab, (a, b, c) in v.items())
        )
    (out / "report.md").write_text(report)
    _say(f"Report: {out / 'report.md'}")


def _classes(fits: list[dict], test: dict[str, np.ndarray]) -> None:
    """Label each fit window with its slope, gap/offset and filling class, for the group tables:
    α = 0 / α ≠ 0, overlap (semimetal), touch, wide gap, exact compensation (D = 0) …"""
    from neural_start.generate import FILL_NAMES

    row_of = {int(i): r for r, i in enumerate(test["structure_index"].astype(np.int64))}
    alpha = test.get("structure_alpha_ev_per_k")
    for f in fits:
        if "structure" not in f:
            continue
        r = row_of[int(f["structure"])]
        labels = [
            f"offset: {OFFSET_CLASSES[int(test['structure_offset_class'][r])]}",
            f"filling: {FILL_NAMES[int(test['structure_fill_class'][r])]}",
        ]
        if alpha is not None:
            labels.append("α = 0" if alpha[r] == 0.0 else "α ≠ 0")
        f["classes"] = labels


def _alpha_hidden(te: Examples) -> Examples:
    from neural_start.features import ALPHA_GIVEN, ALPHA_SCALED

    cond = te.conditions.copy()
    cond[:, [ALPHA_GIVEN, ALPHA_SCALED]] = 0.0
    return Examples(**(te.__dict__ | {"conditions": cond}))


def _rho_invariance(net, te: Examples, noisy) -> bool:
    """flow_c on the first 512 noisy test windows, once as they are and once with ρ scaled,
    tilted and with its mask flipped: encoder output and samples at a fixed seed must be bit for
    bit equal. On the CPU, where torch runs these layers deterministically."""
    import torch

    net = net.to("cpu").eval()
    n = min(512, len(te.structure))
    glob = torch.from_numpy(te.globals_[:n])
    cond = torch.from_numpy(te.conditions[:n])
    plain = noisy[:n].cpu()
    changed = plain.clone()
    changed[:, 1, :, 1] = changed[:, 1, :, 1] * 3.0 + 2.0 + changed[:, 1, :, 0]
    changed[:, 1, :, 2] = 1.0 - changed[:, 1, :, 2]
    out = []
    state = torch.get_rng_state()
    for points in (plain, changed):
        with torch.no_grad():
            context = net.encoder(points, glob, cond)
        torch.manual_seed(11)
        samples, probs = net.sample(points, glob, cond, 16)
        out.append((context, samples, probs))
    torch.set_rng_state(state)
    return all(torch.equal(a, b) for a, b in zip(out[0], out[1], strict=True))


def _shape_given_recovery(evaluate, net, mean, std, te: Examples, noisy) -> dict[str, list[float]]:
    """flow_c recovery of offset, log ratio and filling on the windows with a law, three ways:
    shape free (as the fit stand uses it), shape given at its true value, and B = 1 given whatever
    the true value is (what holding B = 1 without Hall would feed; review 19.12: that is not the
    same conditional, so it is measured here before the app uses it)."""
    from neural_start.features import SHAPE_COLUMN, with_shape_given

    has_law = np.flatnonzero(te.target_mask[:, SHAPE_COLUMN])
    out: dict[str, list[float]] = {}
    for label, value in (("free", None), ("true", "true"), ("B=1", 0.0)):
        cond = te.conditions
        if value == "true":
            cond = with_shape_given(cond, te.targets[:, SHAPE_COLUMN])
        elif value is not None:
            cond = with_shape_given(cond, value)
        mask = te.target_mask.copy()
        if value is not None:
            mask[:, SHAPE_COLUMN] = False
        e = Examples(**(te.__dict__ | {"conditions": cond, "target_mask": mask}))
        samples, probs = evaluate.predict(net, mean, std, e, has_law, noisy[has_law])
        err = evaluate.metrics(e, has_law, samples, probs)["error"]
        out[label] = [float(np.nanmedian(err[:, k])) for k in range(3)]
    return out


def _run_window_safe(w):
    from neural_start.fitcheck import run_window

    try:
        return run_window(w)
    except Exception as error:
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
        "| net | windows | epochs | steps | min | best val loss | parameters | device | GPU GB |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for spec in runs:
        s = summaries[spec["name"]]
        gpu = s.get("peak_gpu_memory_gb")
        lines.append(
            f"| {spec['name']} | {s['train_examples']} | {s['epochs']} | "
            f"{s.get('optimizer_steps', '-')} | {s['minutes']:.1f} | {s['best_val']:.4f} | "
            f"{s['parameters']} | {s['device']} | {'-' if gpu is None else f'{gpu:.2f}'} |"
        )
    lines += ["", "## Data and resources", ""]
    for name in ("data_train", "data_test"):
        index_path = out / name / "index.json"
        if index_path.exists():
            index = json.loads(index_path.read_text())
            made = index["count"] - ([0, *index.get("extended_from", [])])[-1]
            lines.append(
                f"- {name}: {index['count']} structures, generator {index['generator_version']}, "
                f"{made / max(index['seconds'], 1e-9):.0f} structures/s on "
                f"{index['processes']} processes (extended from {index.get('extended_from', [])})"
            )
    resources = out / "resources.json"
    if resources.exists():
        lines += ["", "| after | RAM peak GB | one worker GB | disk GB |", "|---|---|---|---|"]
        lines += [
            f"| {r['stage']} | {r['peak_ram_gb']:.1f} | {r['peak_worker_ram_gb']:.1f} | "
            f"{r['disk_gb']:.1f} |"
            for r in json.loads(resources.read_text())
        ]
    lines += [
        "",
        "## Structure recovery (median |error| of the median sample)",
        "",
        "Columns: offset in eV, log10 m2/m1 in decades, filling in its asinh units; "
        "in90 = share of truths inside the central 90 % of samples (ideal 0.90); "
        "best8 = normalised error of the best of 8 samples.",
        "",
    ]
    names = [
        n
        for s in runs
        for n in (str(s["name"]), str(s["name"]) + UNKNOWN_SLOPE)
        + tuple(sorted(k for k in recovery if k.startswith(str(s["name"]) + "@")))
        if n in recovery
    ]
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
    big = max(int(s["size"]) for s in runs)
    main = next(
        (n for n in names if n == f"flow_a_{big // 1000}k"),
        next((n for n in names if n == f"flow_c_{big // 1000}k"), names[0]),
    )
    # All test windows, by class, for the main net and its controls: the overlap (semimetal),
    # wide-gap and compensated windows are all there, not only the 480 fitted ones.
    shown = [main, main + UNKNOWN_SLOPE, "flow_c_1200k", "flow_c_old"]
    for name in dict.fromkeys(n for n in shown if n in recovery):
        m = recovery[name]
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
            lines += ["", f"### {name} by {title}", "", _group_table(keys, values, list(values))]
    if "structure_alpha_ev_per_k" in test_data:
        slope = np.where(test_data["structure_alpha_ev_per_k"][rows] == 0.0, "α = 0", "α ≠ 0")
        lines += ["", "### Recovery by band offset slope (median |error|)", ""]
        for name in names:
            e = recovery[name]["error"]
            cols = {"offset eV": e[:, 0], "log ratio": e[:, 1], "filling": e[:, 2]}
            lines += [f"{name}:", "", _group_table(list(slope), cols, list(cols)), ""]

    from neural_start.fitstats import section

    lines += ["", *section(fits)]
    return "\n".join(lines) + "\n"

"""One night for the nets of the other band models (KPB, TPB): data, training, recovery report.

For each model: a training set (seed 1) and a test set (seed 2) of its own generator, the windows
as net inputs (cached), a `flow` net trained within a time budget, and how well it recovers the
structure of the test windows under one fixed draw of measurement noise (`evaluate.metrics`).
Fits on real samples are run afterwards in the cloud, with the nets brought back.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from neural_start import generator_version
from neural_start.composition_checks import check_site_model
from neural_start.features import Examples, held_out
from neural_start.generate import generate, load

if TYPE_CHECKING:
    from neural_start.train import TrainConfig

TRAIN_SEED, TEST_SEED = 1, 2
VAL_FRACTION, VAL_BLOCK = 0.05, 200_000


def _commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=Path(__file__).parent
        )
        return out.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def _say(text: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + text, flush=True)


def _features(model: str):
    if model == "kpb":
        from neural_start import kpb_features as f

        return f.kpb_examples, f.CONDITION_NAMES, f.TARGETS
    from neural_start import tpb_features as f

    return f.tpb_examples, f.CONDITION_NAMES, f.TARGETS


def _dataset(path: Path, model: str, count: int, seed: int, processes: int) -> dict:
    index_path = path / "index.json"
    have = json.loads(index_path.read_text())["count"] if index_path.exists() else 0
    if have < count:
        _say(f"{model}: generating structures {have}…{count - 1} (seed {seed}), {processes} proc")
        generate(path, count, seed, processes, model=model)
    index = json.loads(index_path.read_text())
    found = (index["count"], index["seed"], index["generator_version"], index.get("model"))
    if found != (count, seed, generator_version(model), model):
        wanted = (count, seed, generator_version(model), model)
        raise SystemExit(f"{path} holds {found}; this run asks for {wanted}")
    _say(
        f"{model}: {count} structures (seed {seed}) in {index['seconds'] / 60:.0f} min "
        f"on {index['processes']} processes"
    )
    return load(path)


def _examples(data: dict, build, cache: Path) -> Examples:
    if cache.exists():
        with np.load(cache) as z:
            return Examples(**{k: z[k] for k in z.files})
    ex = build(data)
    np.savez(cache, **ex.__dict__)
    return ex


def _same_training(net_dir: Path, config: TrainConfig) -> None:
    """A finished net is reused only for the training this run asks for."""
    wanted = json.loads(json.dumps(asdict(config)))
    found = json.loads((net_dir / "train.json").read_text())["config"]
    if found != wanted:
        raise SystemExit(f"{net_dir} holds a net trained with {found}; this run asks for {wanted}")


def _status_counts(data: dict) -> dict[str, int]:
    from neural_start.generate import STATUS

    codes, counts = np.unique(data["structure_status"].astype(int), return_counts=True)
    return {STATUS[c]: int(n) for c, n in zip(codes, counts, strict=True)}


def run_model(
    out: Path, model: str, train_count: int, test_count: int, budget_min: float, processes: int
) -> dict[str, object]:
    from neural_start.evaluate import NOISE_SEED, metrics, noisy_points, predict
    from neural_start.train import TrainConfig, load_net, train

    # Data, examples and nets of another generator version are never picked up.
    folder = out / model / generator_version(model)
    folder.mkdir(parents=True, exist_ok=True)
    build, conditions, targets = _features(model)
    check = check_site_model(model)
    _say(f"{model}: curves against the site's fit model: {check.summary}")
    if not check.passed:
        raise SystemExit(f"{model}: the generator differs from the site's fit model; no data made")
    tr_data = _dataset(folder / "data_train", model, train_count, TRAIN_SEED, processes)
    te_data = _dataset(folder / "data_test", model, test_count, TEST_SEED, processes)
    tr = _examples(tr_data, build, folder / f"examples_train_{train_count}.npz")
    te = _examples(te_data, build, folder / f"examples_test_{test_count}.npz")
    _say(f"{model}: {len(tr.structure)} training windows, {len(te.structure)} test windows")
    held = held_out(tr.structure, VAL_FRACTION, TRAIN_SEED)
    train_index = np.flatnonzero(~held)
    val_index = np.flatnonzero(held & (tr.structure < VAL_BLOCK))
    net_dir = folder / "nets" / f"flow_{train_count}"
    config = TrainConfig(
        variant="flow",
        budget_min=budget_min,
        max_epochs=500,
        patience=8,
        conditions=len(conditions),
        targets=len(targets),
        generator_version=generator_version(model),
    )
    if (net_dir / "net.pt").exists():
        _same_training(net_dir, config)
    else:
        _say(f"{model}: training flow for at most {budget_min:g} min")
        train(tr, train_index, val_index, config, net_dir)
    net, mean, std, _ = load_net(net_dir)
    index = np.arange(len(te.structure))
    samples, probs = predict(net, mean, std, te, index, noisy_points(te, index))
    m = metrics(te, index, samples, probs)
    summary = {
        "model": model,
        "train_status": _status_counts(tr_data),
        "test_status": _status_counts(te_data),
        "train_windows": int(len(train_index)),
        "test_windows": int(len(index)),
        "targets": list(targets),
        "median_error": [float(np.nanmedian(m["error"][:, k])) for k in range(len(targets))],
        "p90_error": [float(np.nanquantile(m["error"][:, k], 0.9)) for k in range(len(targets))],
        "inside90": [float(np.nanmean(m["inside90"][:, k])) for k in range(len(targets))],
        "best8_median": float(np.median(m["best8"])),
        "brier_zero_density": float(np.nanmean(m["brier"][:, 0])),
        "train": json.loads((net_dir / "train.json").read_text())["best_val"],
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))
    np.savez_compressed(folder / "test_predictions.npz", samples=samples, probs=probs)
    # Everything an independent check needs without regenerating the test set: truths, masks,
    # band types, structure and window ids, modes and branch labels, row for row with the samples.
    np.savez_compressed(
        folder / "test_truth.npz",
        targets=te.targets,
        target_mask=te.target_mask,
        target_names=np.array(targets),
        conditions=te.conditions,
        condition_names=np.array(conditions),
        structure=te.structure,
        window=te.window,
        mode=te.mode,
        zero_density=te.zero_density,
        zero_gap=te.zero_gap,
        inputs_sha256=np.array(
            hashlib.sha256(np.ascontiguousarray(te.points).tobytes()).hexdigest()
        ),
    )
    (folder / "test_manifest.json").write_text(
        json.dumps(
            {
                "model": model,
                "test_seed": TEST_SEED,
                "test_count": test_count,
                "generator_version": generator_version(model),
                "noise_seed": NOISE_SEED,
                "code_commit": _commit(),
            },
            indent=2,
        )
    )
    return summary


def report(summaries: list[dict]) -> str:
    lines = ["# Nets of KPB and TPB: recovery on synthetic test windows", ""]
    for s in summaries:
        lines += [
            f"## {s['model'].upper()}",
            "",
            f"Training windows {s['train_windows']}, test windows {s['test_windows']}.",
            f"Structures (train): {s['train_status']}.",
            "",
            "| target | median error | 90th percentile | truth inside central 90 % |",
            "|---|---|---|---|",
        ]
        for k, name in enumerate(s["targets"]):
            lines.append(
                f"| {name} | {s['median_error'][k]:.3f} | {s['p90_error'][k]:.3f} | "
                f"{s['inside90'][k]:.2f} |"
            )
        lines += [
            "",
            f"Best of the first 8 samples (first three targets, in spreads): median "
            f"{s['best8_median']:.3f}. Brier of D = 0: {s['brier_zero_density']:.3f}.",
            "",
        ]
    return "\n".join(lines)


def run(
    out: Path,
    models: tuple[str, ...],
    train_count: int,
    test_count: int,
    budget_min: float,
    processes: int,
) -> int:
    out.mkdir(parents=True, exist_ok=True)
    summaries = []
    for model in models:
        summaries.append(run_model(out, model, train_count, test_count, budget_min, processes))
        (out / "report.md").write_text(report(summaries))
        _say(f"{model}: done, report in {out / 'report.md'}")
    return 0

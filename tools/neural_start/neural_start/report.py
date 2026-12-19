"""Markdown report of a generated dataset: what was lost where, and how the targets spread.

Losses are counted by gap class, filling class, configuration, scattering law, mode and
temperature, so a class the generator cannot produce shows up before any net is trained on it.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np

from neural_start.generate import load
from neural_start.simulate import REASONS

T_BINS_K = (0, 10, 30, 100, 300, 600, 1000, 1400)


def _table(header: list[str], rows: list[list[object]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _status_by(d: dict[str, np.ndarray], key: str, names: list[str], statuses: list[str]) -> str:
    codes = d[f"structure_{key}"].astype(int)
    status = d["structure_status"].astype(int)
    rows = []
    for code, name in enumerate(names):
        mask = codes == code
        total = int(mask.sum())
        if total == 0:
            continue
        counts = Counter(status[mask].tolist())
        ok = counts.get(0, 0)
        rows.append(
            [name, total, f"{100 * ok / total:.1f} %"]
            + [counts.get(i, 0) for i in range(1, len(statuses))]
        )
    return _table([key, "structures", "kept"] + [f"rejected: {s}" for s in statuses[1:]], rows)


def _points(d: dict[str, np.ndarray], quantities: list[str]) -> str:
    t = d["point_temperature_k"]
    q = d["point_quantity"].astype(int)
    reason = d["point_reason"].astype(int)
    rows = []
    for qi, qname in enumerate(quantities):
        for lo, hi in zip(T_BINS_K[:-1], T_BINS_K[1:], strict=True):
            mask = (q == qi) & (t >= lo) & (t < hi)
            total = int(mask.sum())
            if total == 0:
                continue
            counts = Counter(reason[mask].tolist())
            rows.append(
                [qname, f"{lo}-{hi}", total, f"{100 * counts.get(0, 0) / total:.1f} %"]
                + [counts.get(i, 0) for i in range(1, len(REASONS))]
            )
    return _table(["quantity", "T, K", "points", "kept"] + list(REASONS[1:]), rows)


def _quantiles(values: np.ndarray) -> str:
    v = values[np.isfinite(values)]
    if v.size == 0:
        return "-"
    q = np.quantile(v, [0.0, 0.05, 0.5, 0.95, 1.0])
    return " / ".join(f"{x:.3g}" for x in q)


def build_report(data_dir: Path) -> str:
    index = json.loads((data_dir / "index.json").read_text())
    codes = index["codes"]
    d = load(data_dir)
    status = d["structure_status"].astype(int)
    n = status.size
    kept = status == 0
    parts = [
        "# Neural start, phase 0: generated dataset report",
        "",
        f"Generator {index['generator_version']}, commit `{index['commit'][:12]}`, seed "
        f"{index['seed']}, {n} structures in {index['seconds'] / 60:.1f} min on "
        f"{index['processes']} processes ({index['machine']['cpus']} CPUs, "
        f"Python {index['machine']['python']}).",
        "",
        f"Kept {int(kept.sum())} of {n} structures ({100 * kept.mean():.2f} %), "
        f"{int(d['window_usable'].sum())} of {d['window_usable'].size} windows usable, "
        f"{d['point_value'].size} points.",
        "",
        "## Structure status",
        "",
    ]
    for key in ("configuration", "offset_class", "fill_class", "scattering", "mode"):
        parts += [_status_by(d, key, codes[key], codes["status"]), ""]
    parts += ["## Points by quantity and temperature", "", _points(d, codes["quantity"]), ""]
    hall_windows = np.zeros(d["window_usable"].size, dtype=bool)
    hall_windows[np.unique(d["point_window"][d["point_quantity"] == 2])] = True
    sparse = d["window_hall_sparse"].astype(bool)
    parts += [
        "## Hall windows",
        "",
        f"{int(hall_windows.sum())} windows with R_H, {int((hall_windows & sparse).sum())} of them "
        "with 1-2 points (sparse Hall).",
        "",
        "## Targets (kept structures): min / 5 % / median / 95 % / max",
        "",
    ]
    rows = []
    config = d["structure_configuration"].astype(int)
    for ci, cname in enumerate(codes["configuration"]):
        mask = kept & (config == ci)
        rows.append(
            [
                cname,
                int(mask.sum()),
                _quantiles(d["structure_filling"][mask]),
                _quantiles(d["structure_d_tilde_asinh"][mask]),
                int(d["structure_exact_zero"][mask].sum()),
            ]
        )
    parts += [
        _table(
            ["configuration", "kept", "filling (μ300 coordinate)", "asinh(D~/1e24)", "exact D = 0"],
            rows,
        ),
        "",
        "Label round trip μ300 -> D: max residual "
        f"{np.nanmax(d['structure_roundtrip_relative']):.1e} of the carriers (bound ~3e-14).",
        "",
        "## Time per structure, s: min / 5 % / median / 95 % / max",
        "",
        _quantiles(d["structure_seconds"]),
        "",
    ]
    errors = Counter(e.split(":")[0][:80] for e in d["structure_error"].tolist() if e)
    if errors:
        parts += [
            "## Errors",
            "",
            _table(["error", "count"], [[k, v] for k, v in errors.most_common(20)]),
            "",
        ]
    return "\n".join(parts)

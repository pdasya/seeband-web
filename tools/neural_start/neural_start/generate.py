"""Generate a dataset of structures, windows and points into float64 npz shards.

Structure `i` of a run is drawn from its own generator seeded by (seed, i), so a dataset does not
depend on the number of processes or the order they finish in, and any structure can be redrawn
alone. Rejections are recorded with their reason, never dropped silently.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from neural_start import generator_version
from neural_start.labels import compute_labels
from neural_start.priors import (
    CONFIGURATIONS,
    GAP_CLASSES,
    MODES,
    SCATTERING,
    Structure,
    draw_alpha,
    draw_structure,
    mode_bounds,
)
from neural_start.simulate import ConfigurationError, simulate_window, window_is_usable

OFFSET_CLASSES = tuple(c[0] for c in GAP_CLASSES) + ("coincident", "far", "above", "below")
FILL_NAMES = ("exact_zero", "small", "nondegenerate", "degenerate")
QUANTITY_NAMES = ("seebeck", "resistivity", "hall")
PARAMETER_NAMES = ("A", "B", "C", "D", "F", "G")
# Codes are stable: new statuses go at the end.
STATUS = (
    "ok",
    "configuration",
    "label_error",
    "no_usable_window",
    "unexpected",
    "outside_bounds",
)
SHARD_SIZE = 500


@dataclass
class Generated:
    structure: dict[str, float]
    windows: list[tuple[int, int, int]] = field(default_factory=list)  # hall_sparse, usable, n
    points: list[tuple[int, int, float, float, int]] = field(default_factory=list)
    error: str = ""


def structure_rng(seed: int, index: int) -> np.random.Generator:
    return np.random.default_rng([seed, index])


def alpha_rng(seed: int, index: int) -> np.random.Generator:
    """α's own stream: every other draw of a structure is the same with or without a slope."""
    return np.random.default_rng([seed, index, 1])


def _structure_row(index: int, s: Structure) -> dict[str, float]:
    row: dict[str, float] = {
        "index": index,
        "configuration": CONFIGURATIONS.index(s.configuration),
        "n1": s.n1,
        "n2": s.n2,
        "m1": s.m1,
        "mass_ratio": s.mass_ratio,
        "offset_k": s.offset_k,
        "offset_class": OFFSET_CLASSES.index(s.offset_class),
        "fill_class": FILL_NAMES.index(s.fill_class),
        "density_per_m3": s.density,
        "scattering": SCATTERING.index(s.scattering),
        "mode": MODES.index(s.mode),
        "alpha_ev_per_k": s.alpha_ev_per_k,
    }
    for name in PARAMETER_NAMES:
        row[name] = s.parameters.get(name, np.nan)
    return row


def generate_one(seed: int, index: int, slope: bool = True) -> Generated:
    """`slope` False: the twin of the same structure with α = 0 (paired control)."""
    start = time.perf_counter()
    s = draw_structure(structure_rng(seed, index))
    if slope:
        s.alpha_ev_per_k = draw_alpha(alpha_rng(seed, index))
    out = Generated(_structure_row(index, s))
    row = out.structure
    row.update(
        status=0,
        fermi_energy_k=np.nan,
        mu300_k=np.nan,
        mu_intrinsic300_k=np.nan,
        filling=np.nan,
        d_tilde_asinh=np.nan,
        exact_zero=0,
        roundtrip_relative=np.nan,
        usable_windows=0,
    )
    try:
        labels = compute_labels(s)
        row.update(
            fermi_energy_k=labels.fermi_energy_k,
            mu300_k=labels.mu300_k,
            mu_intrinsic300_k=labels.mu_intrinsic300_k,
            filling=labels.filling,
            d_tilde_asinh=labels.d_tilde_asinh,
            exact_zero=int(labels.exact_zero),
            roundtrip_relative=labels.roundtrip_relative,
        )
        # The app cannot start or fit outside its own bounds (E_F(0) within ±3 eV): such a sample
        # is not one a user can fit, so it is rejected and counted, not clipped.
        bounds = mode_bounds(s.mode, s.scattering)["fermi_energy"]
        if not bounds.lower <= labels.fermi_energy_k <= bounds.upper:
            row["status"] = STATUS.index("outside_bounds")
            out.error = "E_F(0) outside the fit bounds"
    except Exception as error:
        row["status"] = STATUS.index("label_error")
        out.error = f"{type(error).__name__}: {error}"
    if row["status"] == 0:
        try:
            for number, window in enumerate(s.windows):
                results = simulate_window(s, window.temperatures)
                usable = window_is_usable(results, window.hall_sparse)
                n = 0
                for q, r in results.items():
                    code = QUANTITY_NAMES.index(q)
                    for t, v, reason in zip(r.temperature_k, r.value, r.reason, strict=True):
                        out.points.append((number, code, float(t), float(v), int(reason)))
                        n += 1
                out.windows.append((int(window.hall_sparse), int(usable), n))
                row["usable_windows"] += int(usable)
            if row["usable_windows"] == 0:
                row["status"] = STATUS.index("no_usable_window")
        except ConfigurationError as error:
            row["status"] = STATUS.index("configuration")
            out.error = str(error)
            out.windows.clear()
            out.points.clear()
        except Exception as error:
            row["status"] = STATUS.index("unexpected")
            out.error = f"{type(error).__name__}: {error}"
            out.windows.clear()
            out.points.clear()
    row["seconds"] = time.perf_counter() - start
    return out


def _generator(model: str):
    if model == "dpb":
        return generate_one
    from neural_start import kpb, tpb

    return {"kpb": kpb.generate_one, "tpb": tpb.generate_one}[model]


def _work(args: tuple[int, int, int, bool, str]) -> list[Generated]:
    seed, lo, hi, slope, model = args
    one = _generator(model)
    return [one(seed, i, slope) for i in range(lo, hi)]


def write_shard(path: Path, items: list[Generated]) -> dict[str, int]:
    structures = {
        k: np.array([g.structure[k] for g in items], dtype=np.float64) for k in items[0].structure
    }
    w_struct, w_number, w_sparse, w_usable, w_start, w_count = [], [], [], [], [], []
    p_window, p_quantity, p_t, p_value, p_reason = [], [], [], [], []
    for g in items:
        index = int(g.structure["index"])
        first_window = len(w_struct)
        cursor = len(p_t)
        for number, (sparse, usable, n) in enumerate(g.windows):
            w_struct.append(index)
            w_number.append(number)
            w_sparse.append(sparse)
            w_usable.append(usable)
            w_start.append(cursor)
            w_count.append(n)
            cursor += n
        for number, quantity, t, v, reason in g.points:
            p_window.append(first_window + number)
            p_quantity.append(quantity)
            p_t.append(t)
            p_value.append(v)
            p_reason.append(reason)
    errors = np.array([g.error for g in items])
    np.savez_compressed(
        path,
        **{f"structure_{k}": v for k, v in structures.items()},
        structure_error=errors,
        window_structure=np.array(w_struct, dtype=np.int64),
        window_number=np.array(w_number, dtype=np.int16),
        window_hall_sparse=np.array(w_sparse, dtype=np.int8),
        window_usable=np.array(w_usable, dtype=np.int8),
        window_point_start=np.array(w_start, dtype=np.int64),
        window_point_count=np.array(w_count, dtype=np.int32),
        point_window=np.array(p_window, dtype=np.int64),
        point_quantity=np.array(p_quantity, dtype=np.int8),
        point_temperature_k=np.array(p_t, dtype=np.float64),
        point_value=np.array(p_value, dtype=np.float64),
        point_reason=np.array(p_reason, dtype=np.int8),
    )
    return {"structures": len(items), "windows": len(w_struct), "points": len(p_t)}


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parent,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return os.environ.get("NEURAL_START_COMMIT", "unknown")


def generate(
    out_dir: Path,
    count: int,
    seed: int,
    processes: int,
    progress: bool = True,
    slope: bool = True,
    model: str = "dpb",
) -> dict[str, object]:
    """Structures 0 … count−1 into `out_dir`. A folder that already holds the first ones (same
    seed, generator and slope) is extended: only the new indices are generated, as new shards,
    so a larger set keeps the smaller one as its prefix."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if model != "dpb":
        slope = False
    old = _previous(out_dir, seed, slope, count, model)
    first = int(old["count"]) if old else 0
    chunk = 25
    tasks = [(seed, lo, min(lo + chunk, count), slope, model) for lo in range(first, count, chunk)]
    start = time.perf_counter()
    buffer: list[Generated] = []
    shards: list[dict[str, object]] = list(old["shards"]) if old else []
    done = 0

    def flush() -> None:
        name = f"shard_{len(shards):05d}.npz"
        counts = write_shard(out_dir / name, buffer)
        shards.append({"file": name, **counts})
        buffer.clear()

    # fork only on Linux and only while torch is not loaded (forking after torch made all
    # workers run at the speed of one on the Linux box); results do not depend on the method
    fork = platform.system() == "Linux" and "torch" not in sys.modules
    context = mp.get_context("fork" if fork else "spawn")
    with context.Pool(processes) as pool:
        for items in pool.imap(_work, tasks):
            buffer.extend(items)
            done += len(items)
            if len(buffer) >= SHARD_SIZE:
                flush()
            if progress:
                elapsed = time.perf_counter() - start
                rate = done / elapsed
                eta = (count - first - done) / rate if rate > 0 else float("inf")
                print(
                    f"\r  {first + done}/{count} structures, {rate:.1f}/s, "
                    f"~{eta / 60:.0f} min left   ",
                    end="",
                    flush=True,
                )
    if buffer:
        flush()
    if progress:
        print()
    index = {
        "generator_version": generator_version(model),
        "commit": _git_commit(),
        "seed": seed,
        "count": count,
        "slope": slope,
        "processes": processes,
        "seconds": time.perf_counter() - start,
        "machine": {
            "system": platform.platform(),
            "cpus": os.cpu_count(),
            "python": platform.python_version(),
        },
        "model": model,
        "codes": {**_codes(model), "quantity": QUANTITY_NAMES, "status": STATUS},
        "shards": shards,
        "extended_from": ([*old.get("extended_from", []), int(old["count"])] if old else []),
    }
    (out_dir / "index.json").write_text(json.dumps(index, indent=2))
    return index


def _codes(model: str) -> dict[str, tuple[str, ...]]:
    if model == "dpb":
        return {
            "configuration": CONFIGURATIONS,
            "offset_class": OFFSET_CLASSES,
            "fill_class": FILL_NAMES,
            "scattering": SCATTERING,
            "mode": MODES,
        }
    from neural_start import kpb, tpb

    return {"kpb": kpb.CODES, "tpb": tpb.CODES}[model]


def _previous(
    out_dir: Path, seed: int, slope: bool, count: int, model: str = "dpb"
) -> dict[str, object] | None:
    path = out_dir / "index.json"
    if not path.exists():
        return None
    old = json.loads(path.read_text())
    found = (
        old["seed"],
        old["generator_version"],
        old.get("slope", False),
        old.get("model", "dpb"),
    )
    wanted = (seed, generator_version(model), slope, model)
    if found != wanted or old["count"] > count:
        raise SystemExit(
            f"{out_dir} holds {old['count']} structures of (seed, generator, slope, model) "
            f"{found}; it can only be extended to more structures of {wanted}"
        )
    return old


def load(out_dir: Path) -> dict[str, np.ndarray]:
    """All shards of a dataset concatenated, window and point links made global."""
    index = json.loads((out_dir / "index.json").read_text())
    parts: dict[str, list[np.ndarray]] = {}
    window_offset = point_offset = 0
    for shard in index["shards"]:
        with np.load(out_dir / shard["file"]) as data:
            for key in data.files:
                value = data[key]
                if key == "point_window":
                    value = value + window_offset
                elif key == "window_point_start":
                    value = value + point_offset
                parts.setdefault(key, []).append(value)
            window_offset += len(data["window_structure"])
            point_offset += len(data["point_value"])
    return {k: np.concatenate(v) for k, v in parts.items()}

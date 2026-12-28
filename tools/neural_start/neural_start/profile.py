"""Speed of the generator at several process counts, to pick the count for the real run."""

from __future__ import annotations

import os
import resource
import shutil
import tempfile
import time
from pathlib import Path

from neural_start.generate import generate


def process_counts(cpus: int) -> list[int]:
    counts = sorted({1, *(c for c in (4, 8, 16, 24, 32) if c <= cpus), cpus})
    return counts


def profile(
    per_process: int = 30, seed: int = 99, counts: list[int] | None = None
) -> dict[str, object]:
    cpus = os.cpu_count() or 1
    rows = []
    for processes in counts or process_counts(cpus):
        work = Path(tempfile.mkdtemp(prefix="neural_start_profile_"))
        count = per_process * processes
        start = time.perf_counter()
        generate(work, count, seed, processes, progress=False)
        seconds = time.perf_counter() - start
        peak_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
        shutil.rmtree(work, ignore_errors=True)
        row = {
            "processes": processes,
            "structures": count,
            "seconds": round(seconds, 2),
            "structures_per_s": round(count / seconds, 2),
            "peak_child_rss_mb": round(peak_mb, 1),
        }
        rows.append(row)
        print(
            f"  {processes:3d} processes: {row['structures_per_s']:7.1f} structures/s, "
            f"peak {row['peak_child_rss_mb']:.0f} MB per process",
            flush=True,
        )
    best = max(rows, key=lambda r: r["structures_per_s"])
    return {"cpus": cpus, "rows": rows, "best_processes": best["processes"]}

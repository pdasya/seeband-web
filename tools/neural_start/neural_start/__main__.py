"""Command line: python -m neural_start {check,profile,generate,report,all}.

`all` is what the USB bundle runs: self-checks, speed profile, a dataset, its report and one
archive with everything to bring back. A failed self-check stops before generation.
"""

from __future__ import annotations

import os

# One BLAS thread per process: the generator parallelises over processes (plan v3.1, 10).
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import argparse  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import tarfile  # noqa: E402
import time  # noqa: E402
from dataclasses import asdict  # noqa: E402
from pathlib import Path  # noqa: E402


def _check(out: Path) -> bool:
    from neural_start.checks import run_all

    print("Self-checks:", flush=True)
    results = run_all()
    (out / "checks.json").write_text(
        json.dumps([asdict(r) for r in results], indent=2, default=str)
    )
    passed = all(r.passed for r in results)
    print("Self-checks passed." if passed else "A self-check FAILED: see checks.json.", flush=True)
    return passed


def _profile(out: Path) -> int:
    from neural_start.profile import profile

    print("Speed profile:", flush=True)
    result = profile()
    (out / "profile.json").write_text(json.dumps(result, indent=2))
    print(f"Fastest: {result['best_processes']} processes.", flush=True)
    return int(result["best_processes"])


def _generate(out: Path, count: int, seed: int, processes: int, model: str = "dpb") -> None:
    from neural_start.generate import generate

    print(f"Generating {count} {model} structures on {processes} processes:", flush=True)
    generate(out / "dataset", count, seed, processes, model=model)


def _report(out: Path) -> None:
    from neural_start.report import build_report

    text = build_report(out / "dataset")
    (out / "report.md").write_text(text)
    print(f"Report: {out / 'report.md'}", flush=True)


def _pack(out: Path) -> Path:
    archive = out.with_suffix(".tar.gz")
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(out, arcname=out.name)
    return archive


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="neural_start")
    parser.add_argument(
        "command",
        choices=("check", "profile", "generate", "report", "all", "pilot", "fitreport", "models"),
    )
    parser.add_argument("--out", type=Path, default=None, help="results folder")
    parser.add_argument("--count", type=int, default=10_000)
    parser.add_argument("--model", choices=("dpb", "kpb", "tpb"), default="dpb")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--processes", type=int, default=0, help="0: fastest from the profile")
    parser.add_argument("--train-count", type=int, default=300_000)
    parser.add_argument("--test-count", type=int, default=3_000)
    parser.add_argument("--sizes", default="10000,30000,100000,300000")
    parser.add_argument("--budgets", default="3,5,8", help="minutes per ladder step but the last")
    parser.add_argument(
        "--big-budget", type=float, default=15.0, help="minutes at the largest size"
    )
    parser.add_argument("--fit-windows", type=int, default=480)
    parser.add_argument("--models", default="kpb,tpb", help="models for the models command")
    parser.add_argument(
        "--variant-size", type=int, default=0, help="size for the other heads; 0: largest"
    )
    parser.add_argument(
        "--ladder",
        choices=("a", "c"),
        default="a",
        help="a: flow_a ladder and other heads; c: flow_c only over the sizes",
    )
    args = parser.parse_args(argv)

    out = args.out or Path("results") / time.strftime("run_%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    processes = args.processes or (os.cpu_count() or 1)

    if args.command == "check":
        return 0 if _check(out) else 1
    if args.command == "profile":
        _profile(out)
        return 0
    if args.command == "generate":
        _generate(out, args.count, args.seed, processes, args.model)
        return 0
    if args.command == "models":
        from neural_start.models_pilot import run as run_models

        return run_models(
            out,
            tuple(args.models.split(",")),
            args.train_count,
            args.test_count,
            args.big_budget,
            processes,
        )
    if args.command == "report":
        _report(out)
        return 0
    if args.command == "fitreport":
        from neural_start.fitstats import section

        fits = json.loads((out / "fits.json").read_text())
        (out / "fits_report.md").write_text("\n".join(section(fits)) + "\n")
        print(f"Report: {out / 'fits_report.md'}")
        return 0
    if args.command == "pilot":
        from neural_start.pilot import run

        sizes = [int(x) for x in args.sizes.split(",")]
        steps = sorted(sizes)[:-1]
        minutes = [float(x) for x in args.budgets.split(",")]
        run(
            out,
            args.train_count,
            args.test_count,
            sizes,
            dict(zip(steps, minutes, strict=False)),
            args.big_budget,
            args.fit_windows,
            processes,
            args.variant_size or None,
            args.ladder,
        )
        return 0

    started = time.time()
    ok = _check(out)
    if ok:
        best = args.processes or _profile(out)
        _generate(out, args.count, args.seed, best)
        _report(out)
    (out / "run.json").write_text(
        json.dumps(
            {
                "checks_passed": ok,
                "count": args.count,
                "seed": args.seed,
                "minutes": round((time.time() - started) / 60, 1),
            },
            indent=2,
        )
    )
    archive = _pack(out)
    print(f"\nDone. Bring back this file: {archive.resolve()}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""Capture the P20 model replay after the move to CODATA 2022 constants (#177, PH-12)."""

import hashlib
import json
import platform
import runpy
import warnings
from pathlib import Path

import numpy as np
import scipy
from capture_p8_results import serializable
from capture_p14_results import synthetic_hall
from seeband_core import __version__ as CORE_VERSION
from seeband_core import math_module as mm

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
TARGET = FIXTURES / "physics" / "p20.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    replay = runpy.run_path(str(ROOT / "tests" / "test_golden_regression.py"))
    results = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for identifier, (_, mode, scattering, _, call) in zip(
            replay["CALL_IDS"], replay["CALLS"], strict=True
        ):
            if not replay["affected_by_p14"](scattering, call):
                continue
            key = replay["p8_key"](identifier, call)
            if call["function"].endswith("_fit"):
                fitted = replay["replay_fit"](mode, call)
                results[key] = {
                    "status": fitted.status,
                    "parameters": dict(fitted.parameters),
                    "iterations": fitted.iterations,
                    "message": fitted.message,
                }
            else:
                try:
                    result = replay["replay"](mode, scattering, call)
                except ValueError as error:
                    results[key] = {"error_type": type(error).__name__, "error": str(error)}
                else:
                    results[key] = {"result": serializable(result)}
    TARGET.write_text(
        json.dumps(
            {
                "description": (
                    "P20 model replay and synthetic SPB Hall regressions with CODATA 2022 "
                    "constants. It replaces the P14 results for the same calls."
                ),
                "constants": {"k_B": mm.kB, "e": mm.e, "h": mm.h, "m_e": mm.me},
                "core_version": CORE_VERSION,
                "environment": {
                    "python": platform.python_version(),
                    "numpy": np.__version__,
                    "scipy": scipy.__version__,
                    "platform": platform.platform(),
                },
                "prior_sha256": {"p14.json": sha256(FIXTURES / "physics" / "p14.json")},
                "results": results,
                "synthetic": synthetic_hall(),
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

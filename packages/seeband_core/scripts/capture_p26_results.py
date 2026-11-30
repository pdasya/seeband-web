"""Capture the P26 replay of the recorded acPhDis calls (#249).

#230 removed acPhDis from the public interface, and from then on no test replayed its recorded
calls against expected values. P26 restored the option, so this records them again with the
current core, CODATA 2022 constants included. The test bounds the change from their last
expectations in P8, P11 and P13.
"""

import hashlib
import json
import platform
import runpy
import warnings
from pathlib import Path

import numpy as np
import scipy
from capture_p8_results import serializable
from seeband_core import __version__ as CORE_VERSION
from seeband_core import math_module as mm

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
TARGET = FIXTURES / "physics" / "p26.json"
PRIOR = ("p8.json", "p11.json", "p13.json", "p20.json")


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
            if not replay["affected_by_p26"](scattering, call):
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
                    "P26 model replay of the recorded acPhDis calls with CODATA 2022 constants. "
                    "It replaces their P8, P11 and P13 expectations."
                ),
                "constants": {"k_B": mm.kB, "e": mm.e, "h": mm.h, "m_e": mm.me},
                "core_version": CORE_VERSION,
                "environment": {
                    "python": platform.python_version(),
                    "numpy": np.__version__,
                    "scipy": scipy.__version__,
                    "platform": platform.platform(),
                },
                "inert_mixed_ratios": replay["INERT_MIXED_RATIOS"],
                "prior_sha256": {name: sha256(FIXTURES / "physics" / name) for name in PRIOR},
                "results": results,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

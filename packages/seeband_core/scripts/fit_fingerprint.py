"""Fingerprint of 45 fits, for a bit-exact check that a refactor moves no number.

Each case is a model and how its bands are fitted, on one of the three examples: a start from
`smart_start`, as `/api/start` gives it, then the model's fit, as `/api/fit` runs it, with fixed
seeds and `wall_clock_limits=False`, so the result does not depend on the machine's speed. Every
value of each result is written with `repr()`; timing fields are left out.

    python packages/seeband_core/scripts/fit_fingerprint.py before.txt
    ... change the code ...
    python packages/seeband_core/scripts/fit_fingerprint.py after.txt
    cmp before.txt after.txt

It takes about five minutes on eight processes.
"""

# ruff: noqa: T201 -- a command-line report.

import argparse
import dataclasses
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from enum import Enum
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "packages/seeband_core/tests/fixtures/examples"
NAMES = ["01_Fe2VAl09Si01", "02_SiP", "03_AWI32_SI"]
SKIP = {"elapsed_s", "budget_s"}


def walk(value, path, out):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        out.append(f"{path} <{type(value).__name__}>")
        for f in dataclasses.fields(value):
            if f.name in SKIP:
                continue
            walk(getattr(value, f.name), f"{path}.{f.name}", out)
    elif isinstance(value, dict) or hasattr(value, "items") and hasattr(value, "keys"):
        for k in sorted(value.keys(), key=repr):
            if k in SKIP:
                continue
            walk(value[k], f"{path}[{k!r}]", out)
    elif isinstance(value, (list, tuple, frozenset, set)):
        items = sorted(value, key=repr) if isinstance(value, (set, frozenset)) else value
        for i, v in enumerate(items):
            walk(v, f"{path}[{i}]", out)
    elif isinstance(value, np.ndarray):
        for i, v in enumerate(value.ravel().tolist()):
            out.append(f"{path}[{i}] = {v!r}")
    elif isinstance(value, (np.floating, np.integer, np.bool_)):
        out.append(f"{path} = {value.item()!r}")
    elif isinstance(value, Enum):
        out.append(f"{path} = {value!r}")
    else:
        out.append(f"{path} = {value!r}")


def cases():
    out = []
    for name in NAMES:
        for model, how in [
            ("spb", "joint"),
            ("spb", "seebeck"),
            ("spb-verified", "joint"),
            ("dpb-legacy", "joint"),
            ("dpb-explicit", "joint"),
            ("dpb-explicit", "seebeck"),
            ("dpb-explicit", "nested"),
            ("tpb", "joint"),
            ("tpb", "seebeck"),
            ("tpb", "nested"),
            ("kpb", "joint"),
            ("kpb", "seebeck"),
            ("kpb", "nested"),
            ("skb", "joint"),
            ("skb", "seebeck"),
        ]:
            out.append((name, model, how))
    return out


def run_case(case):
    name, model, how = case
    from seeband_core.data_parser import parse_table
    from seeband_core.model_catalog import registry
    from seeband_core.model_descriptions import explicit_dpb_description
    from seeband_core.model_interface import BandStructure, ExplicitBands, FitRequest
    from seeband_core.model_scales import default_start
    from seeband_core.smart_start import smart_start

    measurements = {
        q: parse_table((EXAMPLES / f"{name}_{suffix}.txt").read_text(), q).measurements[q]
        for q, suffix in (("seebeck", "see"), ("resistivity", "rho"), ("hall", "hall"))
    }
    model_id = model.split("-")[0]
    explicit = structure = None
    algorithm = "fit-engine-v1"
    if model == "dpb-explicit":
        explicit = ExplicitBands("vb_cb", None, None)
        description = explicit_dpb_description(True)
    else:
        description = registry.get(model_id).describe()
    if model in ("dpb-legacy", "spb-verified"):
        algorithm = "verified-sequential-v2"
    if model == "tpb":
        structure = BandStructure(("vb", "cb", "vb"), (4, 4, 12))
    if model == "kpb":
        structure = BandStructure(("vb", "vb"), (1, 4), ("kane", "parabolic"))
    mode_id = f"{model_id}_s_rho_rh"
    fit_mode = description.fit_mode(mode_id)
    scattering = fit_mode.default_scattering
    start = default_start(fit_mode, scattering)
    specs = list(fit_mode.parameters) + list(fit_mode.parameters_for(scattering))
    bounds = {
        sp.name: sp.fit_bounds
        for sp in specs
        if sp.fit_bounds is not None and (not sp.scattering or scattering in sp.scattering)
    }
    request = FitRequest(
        mode_id,
        measurements,
        start,
        bounds,
        scattering=scattering,
        algorithm=algorithm,
        explicit_bands=explicit,
        band_structure=structure,
        starts=2,
        seed=1,
        band_parameters_from=how,
        wall_clock_limits=False,
    )
    lines = [f"### {name} {model} {how}"]
    began = time.perf_counter()
    try:
        if algorithm == "fit-engine-v1":
            s = smart_start(model_id, request)
            walk(s, "start", lines)
            request = dataclasses.replace(request, start=dict(s.values))
        result = registry.get(model_id).fit(request)
        walk(result, "result", lines)
    except Exception as error:
        lines.append(f"error {type(error).__name__}: {error}")
    return lines, time.perf_counter() - began, case


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path, help="file to write the fingerprint to")
    parser.add_argument("--jobs", type=int, default=8, help="processes (default 8)")
    args = parser.parse_args()
    began = time.perf_counter()
    all_cases = cases()
    with ProcessPoolExecutor(args.jobs) as pool:
        results = list(pool.map(run_case, all_cases))
    text = []
    for lines, seconds, case in results:
        text.extend(lines)
        print(f"{seconds:8.1f}s {case}", file=sys.stderr)
    args.output.write_text("\n".join(text) + "\n")
    print(f"{len(all_cases)} cases, {time.perf_counter() - began:.1f}s wall", file=sys.stderr)


if __name__ == "__main__":
    main()

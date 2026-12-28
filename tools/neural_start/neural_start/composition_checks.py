"""The KPB and TPB generators against the site's own fit model, for every law and mode."""

from __future__ import annotations

import math

import numpy as np
from seeband_core import kane_parabolic_model, three_band_model
from seeband_core.engine_search import OutsideDomain
from seeband_core.model_interface import BandStructure, FitRequest, Measurement

from neural_start import kpb, tpb
from neural_start.checks import CHECK_SEED, CheckResult
from neural_start.composition_gen import (
    ConfigurationError,
    Drawn,
    fermi_energy_for,
    simulate_window,
)
from neural_start.generate import structure_rng
from neural_start.simulate import OK

MODELS = {
    "kpb": (kpb, kane_parabolic_model._EngineFit, kane_parabolic_model.describe_kane_parabolic),
    "tpb": (tpb, three_band_model._EngineFit, three_band_model.describe_three_bands),
}
PER_CELL = 5
MAX_DRAWS = 4000
RELATIVE_TOLERANCE = 1e-9
# Far below the noise, for S that crosses zero (V/K) and R_H between carrier types (share of the
# curve's median).
SEEBECK_TOLERANCE_V_PER_K = 1e-12
HALL_TOLERANCE_SHARE = 1e-9


def cells(model: str) -> set[tuple[str, str]]:
    """Every (law, mode) the generator can draw: S-only has no grain boundaries."""
    module = MODELS[model][0]
    return {
        (law, mode)
        for law in module.SCATTERING
        for mode in module.MODES
        if not (mode == f"{model}_s" and law.endswith("GB"))
    }


def site_curves(model: str, s: Drawn, window: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """The curves of `s` from the class the site's fit evaluates."""
    module, engine_fit, describe = MODELS[model]
    start = s.app_parameters()
    shapes = tuple("kane" if gap > 0 else "parabolic" for gap in s.kane_gaps_ev)
    data = {q: (t, np.ones_like(t)) for q, t in window.items()}
    request = FitRequest(
        s.mode,
        {q: Measurement(t, v) for q, (t, v) in data.items()},
        start,
        scattering=s.scattering,
        band_structure=BandStructure(s.types, s.valleys, shapes),
        algorithm="fit-engine-v1",
    )
    mode = next(m for m in describe().fit_modes if m.id == s.mode)
    fit = engine_fit(
        request, mode, s.scattering, start, [], module.mode_bounds(s.mode, s.scattering), data
    )
    return fit.predict(start)


def _tolerance(quantity: str, site: np.ndarray) -> np.ndarray:
    relative = RELATIVE_TOLERANCE * np.abs(site)
    if quantity == "seebeck":
        return relative + SEEBECK_TOLERANCE_V_PER_K
    if quantity == "hall":
        return relative + HALL_TOLERANCE_SHARE * float(np.median(np.abs(site)))
    return relative


def check_site_model(model: str, per_cell: int = PER_CELL) -> CheckResult:
    """S, ρ and R_H of at least `per_cell` structures of every law and mode, on their own windows.
    A law and mode without enough structures, or without one of its quantities, fails too."""
    module = MODELS[model][0]
    compared = dict.fromkeys(sorted(cells(model)), 0)
    quantities: dict[tuple[str, str], set[str]] = {cell: set() for cell in compared}
    worst: dict[str, float] = {}
    failures: list[str] = []
    for i in range(MAX_DRAWS):
        if min(compared.values()) >= per_cell:
            break
        s = module.draw_structure(structure_rng(CHECK_SEED, i))
        cell = (s.scattering, s.mode)
        if compared[cell] >= per_cell:
            continue
        try:
            s.fermi_energy_k = fermi_energy_for(s)
        except ConfigurationError:
            continue
        if module.check_bounds(s):
            continue
        seen = False
        for window in s.windows:
            results = simulate_window(s, window.temperatures)
            usable = {q: r.reason == OK for q, r in results.items()}
            grid = {q: r.temperature_k[usable[q]] for q, r in results.items() if usable[q].any()}
            if "seebeck" not in grid:
                continue
            seen = True
            try:
                site = site_curves(model, s, grid)
            except OutsideDomain:
                failures.append(f"structure {i}, {' '.join(cell)}: the site has no curves here")
                continue
            quantities[cell] |= grid.keys()
            for q in grid:
                value, reference = results[q].value[usable[q]], np.asarray(site[q])
                ratio = float(np.max(np.abs(value - reference) / _tolerance(q, reference)))
                key = f"{cell[0]} {cell[1]} {q}"
                worst[key] = max(worst.get(key, 0.0), ratio)
                if not ratio <= 1.0:
                    failures.append(f"structure {i}, {key}: {ratio:.1e} tolerances")
        compared[cell] += int(seen)
    missing = [
        " ".join(cell)
        for cell, n in compared.items()
        if n < per_cell or quantities[cell] != set(module.QUANTITIES[cell[1]])
    ]
    top = max(worst.values(), default=math.nan)
    return CheckResult(
        f"site_model_{model}",
        not failures and not missing,
        f"{len(compared)} laws and modes, worst difference {top:.1e} tolerances; "
        f"{len(failures)} curves differ, not covered: {missing or 'none'}",
        {"worst": worst, "failures": failures, "missing": missing},
    )

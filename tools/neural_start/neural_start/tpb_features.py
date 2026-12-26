"""Net inputs and targets of TPB windows, in the layout of `features.Examples` (variant a).

Conditions: the band types, the law, the fit mode and the valley counts. Targets, by column:

* for bands 2 and 3, against band 1: of band 1's type, how much deeper the band lies in eV; of the
  other type, the gap (CB edge − VB edge) in eV, negative for an overlap;
* log10 m2/m1, log10 m3/m1;
* filling: asinh(f / 3), f = (μ300 − reference) / 300 K (`composition_gen.labels`);
* log10 b2, log10 b3 where ρ is fitted.

Crossover ratios and grain-boundary terms are not predicted: the local fit starts them from the
app's defaults, as it does for DPB's acPhDis C and D in variant a. Branch: exact compensation D = 0
for mixed types; an exact touch is not a branch here (two possible pairs).
"""

from __future__ import annotations

import numpy as np

from neural_start.composition_gen import SIGN
from neural_start.features import Examples, window_inputs
from neural_start.priors import K_PER_EV
from neural_start.tpb import CONFIGURATIONS, MODES, SCATTERING, TYPE_SETS

CONDITION_NAMES = (
    *(f"configuration_{c}" for c in CONFIGURATIONS),
    *(f"scattering_{s}" for s in SCATTERING),
    *(f"mode_{m}" for m in MODES),
    "log_n1",
    "log_n2",
    "log_n3",
)
TARGETS = (
    "offset2_ev",
    "offset3_ev",
    "log_mass_ratio2",
    "log_mass_ratio3",
    "filling",
    "log_weight2",
    "log_weight3",
)


def offset_target(first: str, other: str, offset_k: np.ndarray) -> np.ndarray:
    sign = SIGN[first] if first == other else SIGN[other]
    return sign * offset_k / K_PER_EV


def effective_modes(mode: np.ndarray, has_rho: np.ndarray, has_hall: np.ndarray) -> np.ndarray:
    out = mode.copy()
    s_rho_rh, s_rho, s_only = (MODES.index(m) for m in ("tpb_s_rho_rh", "tpb_s_rho", "tpb_s"))
    out[(out == s_rho_rh) & ~has_hall] = s_rho
    out[(out != s_only) & ~has_rho] = s_only
    return out


def tpb_examples(d: dict[str, np.ndarray]) -> Examples:
    w = window_inputs(d)
    rows, glob = w.rows, w.globals_
    n = rows.size

    def col(name: str) -> np.ndarray:
        return d[f"structure_{name}"][rows]

    config = col("configuration").astype(int)
    scattering = col("scattering").astype(int)
    mode = effective_modes(col("mode").astype(int), glob[:, 0] > 0, glob[:, 1] > 0)
    nc, ns = len(CONFIGURATIONS), len(SCATTERING)
    cond = np.zeros((n, len(CONDITION_NAMES)), dtype=np.float32)
    cond[np.arange(n), config] = 1.0
    cond[np.arange(n), nc + scattering] = 1.0
    cond[np.arange(n), nc + ns + mode] = 1.0
    for k in range(3):
        cond[:, -3 + k] = np.log(col(f"n{k + 1}")) / np.log(12.0)

    targets = np.zeros((n, len(TARGETS)))
    mask = np.zeros((n, len(TARGETS)), dtype=bool)
    for k in (1, 2):
        offset = col(f"b{k + 1}.edge_offset_k")
        for c, types in enumerate(TYPE_SETS):
            sel = config == c
            targets[sel, k - 1] = offset_target(types[0], types[k], offset[sel])
        targets[:, 1 + k] = np.log10(col(f"b{k + 1}.mass_ratio"))
    targets[:, 4] = np.arcsinh(col("filling") / 3.0)
    mask[:, :5] = True
    has_rho = np.array(MODES)[mode] != "tpb_s"
    for k in (1, 2):
        targets[:, 4 + k] = np.log10(np.where(has_rho, col(f"b{k + 1}.weight"), 1.0))
        mask[:, 4 + k] = has_rho

    mixed = np.array([len(set(TYPE_SETS[c])) == 2 for c in config])
    zero_density = np.where(mixed, col("exact_zero").astype(np.int8), -1).astype(np.int8)
    mask[zero_density == 1, 4] = False
    targets[zero_density == 1, 4] = 0.0
    zero_gap = np.full(n, -1, dtype=np.int8)
    return Examples(
        w.points,
        glob,
        cond,
        targets,
        mask,
        zero_density,
        zero_gap,
        col("index").astype(np.int64),
        w.windows.astype(np.int64),
        w.rho_scale,
        w.hall_scale,
        mode.astype(np.int8),
    )

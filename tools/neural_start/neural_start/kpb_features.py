"""Net inputs and targets of KPB windows, in the layout of `features.Examples` (variant a).

Points and globals are DPB's (`features.window_inputs`). Conditions: the band types, whether band 1
is the Kane band, E_K (held from the literature in the app, so given, never predicted), the law,
the fit mode and the valley counts. Targets keep DPB's six columns, so the same net is used:

* offset: mixed types, the gap in eV (negative: overlap); same type, how much deeper band 2 lies;
* log10 m2/m1;
* filling: asinh(f / 3), f = (μ300 − reference) / 300 K (`kpb.labels`);
* log10 B (the constant weight b₂), log10 G and E_b / 0.1 eV of grain boundaries (acPhGB).

Branches: exact compensation D = 0 and exact touch for mixed types, as in DPB.
"""

from __future__ import annotations

import numpy as np

from neural_start.features import Examples, window_inputs
from neural_start.kpb import CONFIGURATIONS, MODES, SCATTERING
from neural_start.priors import K_PER_EV

CONDITION_NAMES = (
    *(f"configuration_{c}" for c in CONFIGURATIONS),
    "kane_first",
    "log_kane_gap",
    *(f"scattering_{s}" for s in SCATTERING),
    *(f"mode_{m}" for m in MODES),
    "log_n1",
    "log_n2",
)
TARGETS = ("offset_ev", "log_mass_ratio", "filling", "log_weight", "log_gb_ratio", "gb_barrier")
GB_BARRIER_SCALE_K = 0.1 * K_PER_EV
# log10 E_K / 1 eV, about −1.7 … 0.2 over the drawn gaps, centred and scaled to order one.
LOG_GAP_CENTRE, LOG_GAP_SCALE = -0.75, 1.0


def gap_condition(kane_gap_ev: np.ndarray | float) -> np.ndarray:
    return (np.log10(np.asarray(kane_gap_ev, dtype=float)) - LOG_GAP_CENTRE) / LOG_GAP_SCALE


def effective_modes(mode: np.ndarray, has_rho: np.ndarray, has_hall: np.ndarray) -> np.ndarray:
    out = mode.copy()
    s_rho_rh, s_rho, s_only = (MODES.index(m) for m in ("kpb_s_rho_rh", "kpb_s_rho", "kpb_s"))
    out[(out == s_rho_rh) & ~has_hall] = s_rho
    out[(out != s_only) & ~has_rho] = s_only
    return out


def kpb_examples(d: dict[str, np.ndarray]) -> Examples:
    w = window_inputs(d)
    rows, glob = w.rows, w.globals_
    n = rows.size

    def col(name: str) -> np.ndarray:
        return d[f"structure_{name}"][rows]

    config = col("configuration").astype(int)
    scattering = col("scattering").astype(int)
    mode = effective_modes(col("mode").astype(int), glob[:, 0] > 0, glob[:, 1] > 0)
    nc = len(CONFIGURATIONS)
    cond = np.zeros((n, len(CONDITION_NAMES)), dtype=np.float32)
    cond[np.arange(n), config] = 1.0
    cond[:, nc] = col("kane_first")
    cond[:, nc + 1] = gap_condition(col("kane_gap_ev"))
    cond[np.arange(n), nc + 2 + scattering] = 1.0
    cond[np.arange(n), nc + 2 + len(SCATTERING) + mode] = 1.0
    cond[:, -2] = np.log(col("n1")) / np.log(12.0)
    cond[:, -1] = np.log(col("n2")) / np.log(12.0)

    targets = np.zeros((n, len(TARGETS)))
    mask = np.zeros((n, len(TARGETS)), dtype=bool)
    offset_ev = col("offset_k") / K_PER_EV
    sign = np.select(
        [config == CONFIGURATIONS.index("cb_vb"), config == CONFIGURATIONS.index("vb_vb")],
        [-1.0, -1.0],
        1.0,
    )
    targets[:, 0] = offset_ev * sign
    targets[:, 1] = np.log10(col("mass_ratio"))
    targets[:, 2] = np.arcsinh(col("filling") / 3.0)
    mask[:, :3] = True
    has_rho = np.array(MODES)[mode] != "kpb_s"
    targets[:, 3] = np.log10(np.where(has_rho, col("b2.weight"), 1.0))
    mask[:, 3] = has_rho
    gb = has_rho & (np.array(SCATTERING)[scattering] == "acPhGB")
    targets[:, 4] = np.log10(np.where(gb, col("gb_ratio"), 1.0))
    targets[:, 5] = np.where(gb, col("gb_barrier_k") / GB_BARRIER_SCALE_K, 0.0)
    mask[:, 4] = mask[:, 5] = gb

    mixed = np.isin(config, [CONFIGURATIONS.index("vb_cb"), CONFIGURATIONS.index("cb_vb")])
    zero_density = np.where(mixed, col("exact_zero").astype(np.int8), -1).astype(np.int8)
    zero_gap = np.where(mixed, (col("offset_k") == 0.0).astype(np.int8), -1).astype(np.int8)
    mask[zero_density == 1, 2] = False
    targets[zero_density == 1, 2] = 0.0
    mask[zero_gap == 1, 0] = False
    targets[zero_gap == 1, 0] = 0.0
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

"""From generated windows to net inputs and targets (plan v3.1, sections 2 and 3.3), numpy only.

One example is one measurement window of one structure. Inputs keep the measured points as they
are (no resampling here): per quantity up to `MAX_POINTS` points of log T, a value and a mask.
Values are made free of the scales the net does not predict:

* S in units of k_B/e;
* log10 ρ minus its window mean (ρ ∝ 1/A), the mean kept as a separate input;
* asinh(R_H / R*) with R* the median |R_H| of the window (R_H ∝ m1^-3/2), log10 R* kept separately.

Clean values are stored; noise is drawn at every read (`neural_start.nets.add_noise`).

Targets, by column (`TARGETS`), with a mask where a column does not apply:

* offset: VB+CB gap in eV (negative: overlap); same-type bands: how much deeper band 2 lies, eV;
* log10 m2/m1;
* filling, variant a: asinh(f / 3) with f = (μ300 - reference) / 300 K (labels.py);
  variant b: asinh(D~ / 1e24 m^-3);
* log10 of the shape parameter of the law (B, or G for dis), log10 C, log10 D (acPhDis).

Two discrete branches (VB+CB only): exact compensation D = 0 and exact touch E_g = 0. Where a
branch holds, its continuous column is masked: it is set exactly, not regressed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from neural_start.generate import QUANTITY_NAMES
from neural_start.priors import CONFIGURATIONS, K_PER_EV, MODES, SCATTERING

BOLTZMANN_OVER_E_V_PER_K = 8.617333262e-5
MAX_POINTS = 80
TARGETS = ("offset_ev", "log_mass_ratio", "filling", "log_shape", "log_c", "log_d")
CONDITION_NAMES = (
    *(f"configuration_{c}" for c in CONFIGURATIONS),
    *(f"scattering_{s}" for s in SCATTERING),
    *(f"mode_{m}" for m in MODES),
    "log_n1",
    "log_n2",
)
GLOBAL_NAMES = ("has_rho", "has_hall", "log_rho_mean", "log_hall_scale", "log_t_min", "log_t_max")


@dataclass
class Examples:
    # `mode` holds the effective fit mode of each window (`effective_modes`).
    """Arrays of N windows. `points[n, q, p]` = (log10 T, value, mask) of point p of quantity q."""

    points: np.ndarray  # (N, 3, MAX_POINTS, 3) float32
    globals_: np.ndarray  # (N, len(GLOBAL_NAMES)) float32
    conditions: np.ndarray  # (N, len(CONDITION_NAMES)) float32
    targets: np.ndarray  # (N, len(TARGETS)) float64
    target_mask: np.ndarray  # (N, len(TARGETS)) bool
    zero_density: np.ndarray  # (N,) int8, -1 where the branch does not apply
    zero_gap: np.ndarray  # (N,) int8, -1 where the branch does not apply
    structure: np.ndarray  # (N,) int64 structure index
    window: np.ndarray  # (N,) int64 global window row
    rho_scale: np.ndarray  # (N,) float64 mean log10 ρ (to undo the shift)
    hall_scale: np.ndarray  # (N,) float64 R* in m^3/C
    mode: np.ndarray  # (N,) int8 effective fit mode


def _filling_target(d: dict[str, np.ndarray], variant: str) -> np.ndarray:
    if variant == "a":
        return np.arcsinh(d["structure_filling"] / 3.0)
    return d["structure_d_tilde_asinh"].copy()


def build_examples(d: dict[str, np.ndarray], variant: str = "a") -> Examples:
    """Every usable window of every kept structure."""
    kept = d["structure_status"] == 0
    row_of = {int(i): r for r, i in enumerate(d["structure_index"].astype(np.int64))}
    windows = np.flatnonzero(d["window_usable"] == 1)
    windows = windows[[kept[row_of[int(s)]] for s in d["window_structure"][windows]]]
    n = windows.size
    points = np.zeros((n, 3, MAX_POINTS, 3), dtype=np.float32)
    glob = np.zeros((n, len(GLOBAL_NAMES)), dtype=np.float32)
    rho_scale = np.zeros(n)
    hall_scale = np.ones(n)
    starts = d["window_point_start"][windows]
    counts = d["window_point_count"][windows]
    for k in range(n):
        sl = slice(int(starts[k]), int(starts[k] + counts[k]))
        q = d["point_quantity"][sl].astype(int)
        t = d["point_temperature_k"][sl]
        v = d["point_value"][sl]
        ok = d["point_reason"][sl] == 0
        t_ok = t[ok]
        glob[k, 4] = np.log10(t_ok.min())
        glob[k, 5] = np.log10(t_ok.max())
        for qi, name in enumerate(QUANTITY_NAMES):
            sel = (q == qi) & ok
            if not sel.any():
                continue
            tq, vq = t[sel][:MAX_POINTS], v[sel][:MAX_POINTS]
            m = tq.size
            points[k, qi, :m, 0] = np.log10(tq)
            points[k, qi, :m, 2] = 1.0
            if name == "seebeck":
                points[k, qi, :m, 1] = vq / BOLTZMANN_OVER_E_V_PER_K
            elif name == "resistivity":
                logs = np.log10(vq)
                rho_scale[k] = logs.mean()
                points[k, qi, :m, 1] = logs - rho_scale[k]
                glob[k, 0] = 1.0
                glob[k, 2] = rho_scale[k] / 3.0
            else:
                scale = float(np.median(np.abs(vq)))
                if not scale > 0:
                    scale = 1e-12
                hall_scale[k] = scale
                points[k, qi, :m, 1] = np.arcsinh(vq / scale)
                glob[k, 1] = 1.0
                glob[k, 3] = (np.log10(scale) + 3.0) / 3.0
    rows = np.array([row_of[int(s)] for s in d["window_structure"][windows]], dtype=np.int64)

    def col(name: str) -> np.ndarray:
        return d[f"structure_{name}"][rows]

    config = col("configuration").astype(int)
    scattering = col("scattering").astype(int)
    mode = effective_modes(col("mode").astype(int), glob[:, 0] > 0, glob[:, 1] > 0)
    conditions = np.zeros((n, len(CONDITION_NAMES)), dtype=np.float32)
    conditions[np.arange(n), config] = 1.0
    conditions[np.arange(n), 3 + scattering] = 1.0
    conditions[np.arange(n), 3 + len(SCATTERING) + mode] = 1.0
    conditions[:, -2] = np.log(col("n1")) / np.log(12.0)
    conditions[:, -1] = np.log(col("n2")) / np.log(12.0)

    targets = np.zeros((n, len(TARGETS)))
    mask = np.zeros((n, len(TARGETS)), dtype=bool)
    offset_ev = col("offset_k") / K_PER_EV
    deeper = np.where(config == CONFIGURATIONS.index("vb_vb"), -1.0, 1.0)
    targets[:, 0] = offset_ev * deeper
    mask[:, 0] = True
    targets[:, 1] = np.log10(col("mass_ratio"))
    mask[:, 1] = True
    targets[:, 2] = _filling_target(d, variant)[rows]
    mask[:, 2] = True
    law = np.array(SCATTERING)[scattering]
    has_scattering = np.array(MODES)[mode] != "dpb_s"
    shape = np.where(law == "dis", col("G"), col("B"))
    targets[:, 3] = np.log10(np.where(has_scattering, shape, 1.0))
    mask[:, 3] = has_scattering
    mixed = has_scattering & (law == "acPhDis")
    targets[:, 4] = np.log10(np.where(mixed, col("C"), 1.0))
    targets[:, 5] = np.log10(np.where(mixed, col("D"), 1.0))
    mask[:, 4] = mask[:, 5] = mixed

    vb_cb = config == CONFIGURATIONS.index("vb_cb")
    zero_density = np.where(vb_cb, col("exact_zero").astype(np.int8), -1).astype(np.int8)
    zero_gap = np.where(vb_cb, (col("offset_k") == 0.0).astype(np.int8), -1).astype(np.int8)
    mask[zero_density == 1, 2] = False
    targets[zero_density == 1, 2] = 0.0
    mask[zero_gap == 1, 0] = False
    targets[zero_gap == 1, 0] = 0.0
    return Examples(
        points,
        glob,
        conditions,
        targets,
        mask,
        zero_density,
        zero_gap,
        col("index").astype(np.int64),
        windows.astype(np.int64),
        rho_scale,
        hall_scale,
        mode.astype(np.int8),
    )


def effective_modes(mode: np.ndarray, has_rho: np.ndarray, has_hall: np.ndarray) -> np.ndarray:
    """The fit mode a user would choose for what the window holds: a window whose ρ points are all
    unmeasurable is an S-only window, one without usable Hall points an S + ρ window."""
    out = mode.copy()
    s_rho_rh, s_rho, s_only = (MODES.index(m) for m in ("dpb_s_rho_rh", "dpb_s_rho", "dpb_s"))
    out[(out == s_rho_rh) & ~has_hall] = s_rho
    out[(out != s_only) & ~has_rho] = s_only
    return out


def split_by_structure(structure: np.ndarray, fraction: float, seed: int) -> np.ndarray:
    """Boolean mask of the examples whose structure falls in the first `fraction` of a fixed
    permutation of structure indices: every window of a structure lands on one side."""
    unique = np.unique(structure)
    order = np.random.default_rng(seed).permutation(unique)
    chosen = set(order[: int(round(fraction * unique.size))].tolist())
    return np.array([s in chosen for s in structure.tolist()])

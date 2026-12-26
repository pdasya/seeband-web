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

# Variant C (structure from S and R_H only, strict scheme review 19.12): inputs that carry nothing
# of ρ. The mode is reduced to "Hall or not" (`has_hall`), the scattering law is shown only where
# the fit mode has one, and the shape parameter (B, or G for dis) can be given as a condition.
STRUCTURE_GLOBAL_NAMES = ("has_hall", "log_hall_scale", "log_t_min", "log_t_max")
STRUCTURE_CONDITION_NAMES = (
    *(f"configuration_{c}" for c in CONFIGURATIONS),
    *(f"scattering_{s}" for s in SCATTERING),
    "shape_given",
    "log_shape_given",
    "log_n1",
    "log_n2",
    # The band offset slope α (stage A, 21.12), given or unknown. Last, so a net trained before
    # it reads the columns in front (`ALPHA_FREE_CONDITIONS`).
    "alpha_given",
    "alpha_scaled",
)
ALPHA_FREE_CONDITIONS = len(STRUCTURE_CONDITION_NAMES) - 2
ALPHA_GIVEN = STRUCTURE_CONDITION_NAMES.index("alpha_given")
ALPHA_SCALED = STRUCTURE_CONDITION_NAMES.index("alpha_scaled")
ALPHA_INPUT_SCALE_EV_PER_K = 5e-4
# Name suffix of a net run with the band offset slope not given.
UNKNOWN_SLOPE = "_unknown"
LOG_N1 = STRUCTURE_CONDITION_NAMES.index("log_n1")
SHAPE_GIVEN = STRUCTURE_CONDITION_NAMES.index("shape_given")
LOG_SHAPE_GIVEN = STRUCTURE_CONDITION_NAMES.index("log_shape_given")
SHAPE_COLUMN = TARGETS.index("log_shape")
# The value is fed as log10(shape) / 2: B spans 0.1-10 for most laws, up to 1e-4-1e4 for ionized.
LOG_SHAPE_INPUT_SCALE = 0.5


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


@dataclass
class WindowInputs:
    windows: np.ndarray
    rows: np.ndarray
    points: np.ndarray
    globals_: np.ndarray
    rho_scale: np.ndarray
    hall_scale: np.ndarray


def window_inputs(d: dict[str, np.ndarray]) -> WindowInputs:
    """Points and globals of every usable window of every kept structure, for any model."""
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
    return WindowInputs(windows, rows, points, glob, rho_scale, hall_scale)


def build_examples(d: dict[str, np.ndarray], variant: str = "a") -> Examples:
    """Every usable window of every kept structure."""
    w = window_inputs(d)
    windows, rows, points, glob = w.windows, w.rows, w.points, w.globals_
    rho_scale, hall_scale = w.rho_scale, w.hall_scale
    n = windows.size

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


def structure_examples(examples: Examples, d: dict[str, np.ndarray]) -> Examples:
    """The same windows as net inputs for variant C: nothing of ρ goes in.

    * `points` is shared, not copied (memory: ~10 GB at 1.2M structures); the encoder of `flow_c`
      drops the ρ channel, and `tests/test_structure_inputs.py` checks that bit for bit;
    * globals: has Hall, log R*, and the temperature range of the S and R_H points only;
    * conditions: configuration, the law (zeros where the generated fit mode is S only, which has
      no law), shape not given (training draws it per batch), valley counts;
    * targets: the shape and C, D wherever the generated mode has a law; `effective_modes` masked
      them where ρ was unmeasurable, a ρ threshold, which would leak into what is learned.
    """
    row_of = {int(i): r for r, i in enumerate(d["structure_index"].astype(np.int64))}
    keys = examples.structure
    rows = np.fromiter((row_of[int(s)] for s in keys), np.int64, keys.size)
    n = rows.size

    def col(name: str) -> np.ndarray:
        return d[f"structure_{name}"][rows]

    law_applies = col("mode").astype(int) != MODES.index("dpb_s")
    scattering = col("scattering").astype(int)
    law = np.array(SCATTERING)[scattering]

    p = examples.points
    glob = np.zeros((n, len(STRUCTURE_GLOBAL_NAMES)), dtype=np.float32)
    # In chunks: temporaries of the whole 1.2M-structure set would take several GB.
    for lo in range(0, n, 100_000):
        sl = slice(lo, lo + 100_000)
        sh = p[sl][:, [0, 2]]  # S and R_H: (n, 2, P, 3)
        valid = sh[..., 2] > 0
        log_t = sh[..., 0]
        glob[sl, 2] = np.where(valid, log_t, np.inf).min(axis=(1, 2))
        glob[sl, 3] = np.where(valid, log_t, -np.inf).max(axis=(1, 2))
        glob[sl, 0] = valid[:, 1].any(axis=1)
    has_hall = glob[:, 0] > 0
    glob[:, 1] = np.where(has_hall, examples.globals_[:, GLOBAL_NAMES.index("log_hall_scale")], 0.0)

    cond = np.zeros((n, len(STRUCTURE_CONDITION_NAMES)), dtype=np.float32)
    cond[:, : len(CONFIGURATIONS)] = examples.conditions[:, : len(CONFIGURATIONS)]
    cond[np.arange(n), len(CONFIGURATIONS) + scattering] = law_applies
    cond[:, LOG_N1 : LOG_N1 + 2] = examples.conditions[:, -2:]
    # α is given here; training hides it per batch (`nets.draw_alpha_given`). Sets generated
    # before the slope have α = 0.
    alpha = col("alpha_ev_per_k") if "structure_alpha_ev_per_k" in d else np.zeros(n)
    cond[:, ALPHA_GIVEN] = 1.0
    cond[:, ALPHA_SCALED] = alpha / ALPHA_INPUT_SCALE_EV_PER_K

    targets = examples.targets.copy()
    mask = examples.target_mask.copy()
    shape = np.where(law == "dis", col("G"), col("B"))
    targets[:, SHAPE_COLUMN] = np.log10(np.where(law_applies, shape, 1.0))
    mask[:, SHAPE_COLUMN] = law_applies
    mixed = law_applies & (law == "acPhDis")
    targets[:, 4] = np.log10(np.where(mixed, col("C"), 1.0))
    targets[:, 5] = np.log10(np.where(mixed, col("D"), 1.0))
    mask[:, 4] = mask[:, 5] = mixed
    return Examples(
        p,
        glob,
        cond,
        targets,
        mask,
        examples.zero_density,
        examples.zero_gap,
        examples.structure,
        examples.window,
        examples.rho_scale,
        examples.hall_scale,
        examples.mode,
    )


def with_shape_given(conditions: np.ndarray, log10_shape: np.ndarray | float | None) -> np.ndarray:
    """Variant C conditions with the shape parameter given (the strict route without Hall holds
    B = 1, or the user's value), or cleared with None."""
    out = conditions.copy()
    if log10_shape is None:
        out[:, SHAPE_GIVEN] = 0.0
        out[:, LOG_SHAPE_GIVEN] = 0.0
    else:
        out[:, SHAPE_GIVEN] = 1.0
        out[:, LOG_SHAPE_GIVEN] = np.asarray(log10_shape, dtype=np.float32) * LOG_SHAPE_INPUT_SCALE
    return out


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


def held_out(structure: np.ndarray, fraction: float, seed: int) -> np.ndarray:
    """Boolean mask of the examples whose structure is held out, by a fixed hash of
    (seed, structure index): the choice of one structure does not depend on how many were
    generated, so every prefix of a larger set holds out the same structures (dataset plan
    21.12; `split_by_structure` permuted the whole set instead)."""
    x = structure.astype(np.uint64) + np.uint64(seed) * np.uint64(0x9E3779B97F4A7C15)
    with np.errstate(over="ignore"):
        x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        x = x ^ (x >> np.uint64(31))
    return (x >> np.uint64(11)).astype(np.float64) / float(1 << 53) < fraction


def measured_structure_inputs(
    measurements: dict[str, tuple[list[float], list[float]]],
    configuration: str,
    n1: float,
    n2: float,
    scattering: str | None,
    log10_shape_given: float | None = None,
    alpha_ev_per_k: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Variant C inputs of one measured window: (points, globals, conditions), batch of one.

    `alpha_ev_per_k`: the band offset slope where it is known (0 included), None where unknown.

    Only `seebeck` and `hall` are read; any `resistivity` entry is ignored, whatever it holds.
    `scattering` None means an S-only fit mode (no law). Points with a non-finite value or T ≤ 0
    are dropped. More than `MAX_POINTS` points of a quantity are thinned evenly over the window
    (the generator never draws more; the training builder keeps the first 80, which it never
    needs). When the shape is given, the net's sample of that column is filler noise: use the
    given value instead."""
    points = np.zeros((1, 3, MAX_POINTS, 3), dtype=np.float32)
    glob = np.zeros((1, len(STRUCTURE_GLOBAL_NAMES)), dtype=np.float32)
    log_t: list[np.ndarray] = []
    if scattering is None and log10_shape_given is not None:
        raise ValueError("an S-only fit mode has no shape parameter to give")
    for qi, name in enumerate(QUANTITY_NAMES):
        if name not in ("seebeck", "hall") or name not in measurements:
            continue
        t = np.asarray(measurements[name][0], dtype=float)
        v = np.asarray(measurements[name][1], dtype=float)
        ok = np.isfinite(t) & np.isfinite(v) & (t > 0)
        t, v = t[ok], v[ok]
        if t.size == 0:
            continue
        if t.size > MAX_POINTS:
            keep = np.unique(np.round(np.linspace(0, t.size - 1, MAX_POINTS)).astype(int))
            t, v = t[keep], v[keep]
        m = t.size
        points[0, qi, :m, 0] = np.log10(t)
        points[0, qi, :m, 2] = 1.0
        log_t.append(np.log10(t))
        if name == "seebeck":
            points[0, qi, :m, 1] = v / BOLTZMANN_OVER_E_V_PER_K
        else:
            scale = float(np.median(np.abs(v)))
            if not scale > 0:
                scale = 1e-12
            points[0, qi, :m, 1] = np.arcsinh(v / scale)
            glob[0, 0] = 1.0
            glob[0, 1] = (np.log10(scale) + 3.0) / 3.0
    if not log_t:
        raise ValueError("no Seebeck or Hall points")
    every = np.concatenate(log_t)
    glob[0, 2], glob[0, 3] = every.min(), every.max()
    cond = np.zeros((1, len(STRUCTURE_CONDITION_NAMES)), dtype=np.float32)
    cond[0, CONFIGURATIONS.index(configuration)] = 1.0
    if scattering is not None:
        cond[0, len(CONFIGURATIONS) + SCATTERING.index(scattering)] = 1.0
    cond[0, LOG_N1] = np.log(n1) / np.log(12.0)
    cond[0, LOG_N1 + 1] = np.log(n2) / np.log(12.0)
    if alpha_ev_per_k is not None:
        cond[0, ALPHA_GIVEN] = 1.0
        cond[0, ALPHA_SCALED] = alpha_ev_per_k / ALPHA_INPUT_SCALE_EV_PER_K
    if log10_shape_given is not None:
        cond = with_shape_given(cond, log10_shape_given)
    return points, glob, cond

"""How well a trained net recovers the structure of held-out windows (plan v3.1, 7.2).

Point estimate = per-column median of the samples (the output itself for `mlp`). Errors are in
the target units: offset in eV, log10 m2/m1 in decades, filling in its asinh units. For sampling
nets: the share of truths inside the central 90 % of the samples (calibration), and the error of
the best of the first 8 samples (how good a short list of candidates is). Branches: Brier score.
"""

from __future__ import annotations

import numpy as np
import torch

from neural_start.features import Examples
from neural_start.nets import StartNet, add_noise
from neural_start.train import device

SAMPLES = 64
NOISE_SEED = 777


def noisy_points(examples: Examples, index: np.ndarray, seed: int = NOISE_SEED) -> torch.Tensor:
    """The test windows with one fixed draw of measurement noise, the same for every net."""
    g = torch.Generator().manual_seed(seed)
    points = torch.from_numpy(examples.points[index])
    glob = torch.from_numpy(examples.globals_[index])
    return add_noise(points, glob, g)


@torch.no_grad()
def predict(
    net: StartNet,
    mean: np.ndarray,
    std: np.ndarray,
    examples: Examples,
    index: np.ndarray,
    points: torch.Tensor,
    count: int = SAMPLES,
) -> tuple[np.ndarray, np.ndarray]:
    """Samples (N, count, dim) in target units and branch probabilities (N, 2)."""
    dev = device()
    net = net.to(dev)
    out_s, out_p = [], []
    for lo in range(0, len(index), 1024):
        sl = slice(lo, lo + 1024)
        idx = index[sl]
        s, p = net.sample(
            points[sl].to(dev),
            torch.from_numpy(examples.globals_[idx]).to(dev),
            torch.from_numpy(examples.conditions[idx]).to(dev),
            count,
        )
        out_s.append(s.double().cpu().numpy() * std + mean)
        out_p.append(p.double().cpu().numpy())
    return np.concatenate(out_s), np.concatenate(out_p)


def metrics(
    examples: Examples, index: np.ndarray, samples: np.ndarray, probs: np.ndarray
) -> dict[str, np.ndarray]:
    truth = examples.targets[index]
    mask = examples.target_mask[index]
    median = np.median(samples, axis=1)
    error = np.where(mask, np.abs(median - truth), np.nan)
    lo, hi = np.quantile(samples, [0.05, 0.95], axis=1)
    inside = np.where(mask, (truth >= lo) & (truth <= hi), np.nan)
    scale = np.nanstd(np.where(mask, truth, np.nan), axis=0)
    first = samples[:, :8, :3]
    dist = np.sqrt((((first - truth[:, None, :3]) / scale[:3]) ** 2 * mask[:, None, :3]).sum(-1))
    best8 = dist.min(axis=1)
    branch = np.stack([examples.zero_density[index], examples.zero_gap[index]], axis=1)
    brier = np.where(branch >= 0, (probs - branch) ** 2, np.nan)
    return {"error": error, "inside90": inside, "best8": best8, "brier": brier}

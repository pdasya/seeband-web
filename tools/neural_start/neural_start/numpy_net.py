"""The `flow` start net (variant a) evaluated with numpy alone, for a server without torch.

`export` writes a trained net's weights into one .npz (float32, as trained, with the target mean
and std); `NumpyStartNet` reproduces `nets.StartNet.sample` for the `flow` variant from it:

* encoder: the Gaussian kernel grid over log10 T, four 1-D convolutions (kernel 5, padding 2) with
  exact (erf) GELU, a mean pool of 2, a linear layer, then the head on [body, globals, conditions];
* branch probabilities: a sigmoid of one linear layer;
* samples: base normal draws mapped through the inverse of five masked autoregressive transforms
  with monotonic rational-quadratic splines (zuko 1.6 NSF: 8 bins, bound 5, minimum slope 1e-3),
  each inverted in as many passes as features, as zuko does.

Arithmetic is float64 on the float32 weights, so values agree with torch's float32 to rounding
(checked by `tests` against torch on the same base draws), not to the bit. Draws come from numpy's
generator, so a seed gives other samples than torch's.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy.special import erf

FLOW_TRANSFORMS = 5
BINS = 8
BOUND = 5.0
MIN_SLOPE = 1e-3


def export(net_dir: Path, out: Path, model: str = "dpb") -> None:
    """Weights of a trained `flow` net (net.pt) as a numpy archive."""
    import torch

    saved = torch.load(net_dir / "net.pt", map_location="cpu", weights_only=False)
    if saved["config"]["variant"] != "flow":
        raise ValueError("only the flow variant is exported")
    arrays: dict[str, np.ndarray] = {}
    for key, value in saved["state"].items():
        tensor = value.detach().cpu()
        if key.endswith(".mask"):
            continue
        if key.endswith(".weight") and key.replace(".weight", ".mask") in saved["state"]:
            tensor = tensor * saved["state"][key.replace(".weight", ".mask")]
        arrays[key] = tensor.numpy().astype(np.float32 if tensor.is_floating_point() else np.int64)
    arrays["target_mean"] = np.asarray(saved["mean"], dtype=np.float64)
    arrays["target_std"] = np.asarray(saved["std"], dtype=np.float64)
    arrays |= {f"layout.{k}": np.asarray(v) for k, v in layout(model).items()}
    arrays["layout.generator_version"] = np.asarray(saved["config"].get("generator_version", ""))
    np.savez_compressed(out, **arrays)


def layout(model: str = "dpb") -> dict[str, object]:
    """How the net's inputs and targets are laid out, stored with the weights so that a reader
    outside this package (the core) takes them from the file instead of copying them."""
    from neural_start.features import CONDITION_NAMES, GLOBAL_NAMES, MAX_POINTS, TARGETS
    from neural_start.generate import QUANTITY_NAMES

    if model == "kpb":
        from neural_start.kpb_features import CONDITION_NAMES, TARGETS
    elif model == "tpb":
        from neural_start.tpb_features import CONDITION_NAMES, TARGETS

    return {
        "quantities": list(QUANTITY_NAMES),
        "globals": list(GLOBAL_NAMES),
        "conditions": list(CONDITION_NAMES),
        "targets": list(TARGETS),
        "max_points": MAX_POINTS,
    }


def _gelu(x: np.ndarray) -> np.ndarray:
    return 0.5 * x * (1.0 + erf(x / math.sqrt(2.0)))


def _conv1d(x: np.ndarray, weight: np.ndarray, bias: np.ndarray) -> np.ndarray:
    """(B, C, L) with kernel (O, C, K), padding K // 2, stride 1."""
    k = weight.shape[-1]
    pad = k // 2
    padded = np.pad(x, ((0, 0), (0, 0), (pad, pad)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, k, axis=2)  # (B, C, L, K)
    return np.einsum("bclk,ock->bol", windows, weight) + bias[None, :, None]


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def _rqs_inverse(y: np.ndarray, phi: np.ndarray) -> np.ndarray:
    """Inverse of zuko's MonotonicRQSTransform; y (..., D), phi (..., D, 3·BINS − 1)."""
    log_slope = math.log(MIN_SLOPE)
    w, h, d = phi[..., :BINS], phi[..., BINS : 2 * BINS], phi[..., 2 * BINS :]
    w = w / (1 + np.abs(2 * w / log_slope))
    h = h / (1 + np.abs(2 * h / log_slope))
    d = d / (1 + np.abs(d / log_slope))
    pad = [(0, 0)] * (w.ndim - 1)
    w = np.pad(_softmax(w), [*pad, (1, 0)])
    h = np.pad(_softmax(h), [*pad, (1, 0)])
    d = np.exp(np.pad(d, [*pad, (1, 1)]))
    xs = BOUND * (2 * np.cumsum(w, axis=-1) - 1)
    ys = BOUND * (2 * np.cumsum(h, axis=-1) - 1)
    k = np.sum(ys < y[..., None], axis=-1) - 1
    inside = (k >= 0) & (k < BINS)
    k = k % BINS

    def take(a: np.ndarray, i: np.ndarray) -> np.ndarray:
        return np.take_along_axis(a, i[..., None], axis=-1)[..., 0]

    x0, x1 = take(xs, k), take(xs, k + 1)
    y0, y1 = take(ys, k), take(ys, k + 1)
    d0, d1 = take(d, k), take(d, k + 1)
    s = (y1 - y0) / (x1 - x0)
    y_ = inside * (y - y0)
    a = (y1 - y0) * (s - d0) + y_ * (d0 + d1 - 2 * s)
    b = (y1 - y0) * d0 - y_ * (d0 + d1 - 2 * s)
    c = -s * y_
    with np.errstate(invalid="ignore", divide="ignore"):
        z = 2 * c / (-b - np.sqrt(b**2 - 4 * a * c))
    x = x0 + z * (x1 - x0)
    return np.where(inside, x, y)


class NumpyStartNet:
    def __init__(self, path: Path) -> None:
        with np.load(path) as z:
            self.p = {k: z[k].astype(np.float64) for k in z.files if not k.startswith("layout.")}
        self.mean = self.p["target_mean"]
        self.std = self.p["target_std"]
        self.dim = self.p["flow.base.loc"].shape[0]

    def _linear(self, name: str, x: np.ndarray) -> np.ndarray:
        return x @ self.p[f"{name}.weight"].T + self.p[f"{name}.bias"]

    def context(self, points: np.ndarray, glob: np.ndarray, cond: np.ndarray) -> np.ndarray:
        p = self.p
        t, v, m = points[..., 0], points[..., 1], points[..., 2]
        width = np.exp(p["encoder.grid.log_width"]).reshape(1, 3, 1, 1)
        diff = (t[..., None] - p["encoder.grid.nodes"].reshape(1, 1, 1, -1)) / width
        w = np.exp(-0.5 * diff**2) * m[..., None]
        total = w.sum(axis=2)
        mean = (w * v[..., None]).sum(axis=2) / (total + 1e-6)
        x = np.concatenate([mean, np.log1p(total)], axis=1)  # (B, 6, G)
        for i in (0, 2, 4, 6):
            x = _gelu(_conv1d(x, p[f"encoder.body.{i}.weight"], p[f"encoder.body.{i}.bias"]))
        b, ch, length = x.shape
        x = x[..., : length // 2 * 2].reshape(b, ch, length // 2, 2).mean(axis=-1)
        x = _gelu(self._linear("encoder.body.10", x.reshape(b, -1)))
        x = np.concatenate([x, glob, cond], axis=1)
        x = _gelu(self._linear("encoder.head.0", x))
        return _gelu(self._linear("encoder.head.2", x))

    def _hyper(self, t: int, x: np.ndarray) -> np.ndarray:
        name = f"flow.transform.transforms.{t}.hyper"
        h = np.maximum(self._linear(f"{name}.0", x), 0.0)
        h = np.maximum(self._linear(f"{name}.2", h), 0.0)
        return self._linear(f"{name}.4", h)

    def invert(self, z: np.ndarray, context: np.ndarray) -> np.ndarray:
        """Base draws z (..., D) to the target space, with context (..., C) broadcast to z."""
        y = z
        context = np.broadcast_to(context, (*z.shape[:-1], context.shape[-1]))
        for t in reversed(range(FLOW_TRANSFORMS)):
            x = np.zeros_like(y)
            for _ in range(self.dim):
                phi = self._hyper(t, np.concatenate([x, context], axis=-1))
                phi = phi.reshape(*phi.shape[:-1], self.dim, 3 * BINS - 1)
                x = _rqs_inverse(y, phi)
            y = x
        return y

    def sample(
        self,
        points: np.ndarray,
        glob: np.ndarray,
        cond: np.ndarray,
        count: int,
        rng: np.random.Generator | None = None,
        z: np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """(B, count, D) samples in target units and (B, 2) branch probabilities. `z` (count, B,
        D) gives the base draws instead of `rng` (to compare with torch on the same draws)."""
        c = self.context(points.astype(np.float64), glob.astype(np.float64), cond)
        probs = 1.0 / (1.0 + np.exp(-self._linear("branch", c)))
        if z is None:
            rng = rng or np.random.default_rng(0)
            z = rng.standard_normal((count, c.shape[0], self.dim))
        z = self.p["flow.base.loc"] + self.p["flow.base.scale"] * z
        standardized = self.invert(z, c[None]).transpose(1, 0, 2)
        return standardized * self.std + self.mean, probs

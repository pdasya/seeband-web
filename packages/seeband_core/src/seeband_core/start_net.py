"""The neural net that proposes explicit DPB band layouts from the measured curves, run with numpy.

The net is a normalising flow conditioned on the curves (neural posterior estimation): from S, ρ
and R_H against T, the configuration, the scattering law, the fit mode and the valley degeneracies
it draws band layouts (band offset, mass ratio, filling, scattering shape) that could have made
those curves, and gives the probability of the two discrete branches of VB + CB (no net carriers,
bands touching). It was trained on synthetic curves of this core's explicit DPB, with the noise and
masks of the training tool (`tools/neural_start`), and its weights are read from
`data/start_nets/dpb.npz`, with the layout of its inputs and targets stored beside them.

* encoder: a Gaussian kernel grid over log10 T per quantity, four 1-D convolutions (kernel 5,
  padding 2) with exact (erf) GELU, a mean pool of 2, a linear layer, then a head on the body,
  the global inputs and the conditions;
* branches: a sigmoid of one linear layer;
* samples: standard normal draws mapped through the inverse of five masked autoregressive
  transforms with monotonic rational-quadratic splines (zuko 1.6 NSF: 8 bins, bound 5, minimum
  slope 1e-3), each inverted in as many passes as targets.

Arithmetic is float64 on the float32 weights: values agree with the trained torch net on the same
draws to float32 rounding, not to the bit (`tests/test_start_net.py`). Draws are seeded, so the
same curves give the same samples.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources

import numpy as np
from scipy.special import erf

from seeband_core.model_interface import Measurement, Quantity

FLOW_TRANSFORMS = 5
BINS = 8
BOUND = 5.0
MIN_SLOPE = 1e-3
BOLTZMANN_OVER_E_V_PER_K = 8.617333262e-5
# The degeneracies are scaled by ln 12, the largest valley count the net was trained on.
LOG_DEGENERACY_SCALE = math.log(12)


@dataclass(frozen=True)
class NetInputs:
    """One window of curves as the net reads it."""

    points: np.ndarray  # (1, quantities, max points, 3): log10 T, value, mask
    globals_: np.ndarray  # (1, globals)
    conditions: np.ndarray  # (1, conditions)


def _gelu(x: np.ndarray) -> np.ndarray:
    out: np.ndarray = 0.5 * x * (1.0 + erf(x / math.sqrt(2.0)))
    return out


def _conv1d(x: np.ndarray, weight: np.ndarray, bias: np.ndarray) -> np.ndarray:
    """(B, C, L) with kernel (O, C, K), padding K // 2, stride 1."""
    k = weight.shape[-1]
    pad = k // 2
    padded = np.pad(x, ((0, 0), (0, 0), (pad, pad)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, k, axis=2)
    out: np.ndarray = np.einsum("bclk,ock->bol", windows, weight) + bias[None, :, None]
    return out


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    out: np.ndarray = e / e.sum(axis=-1, keepdims=True)
    return out


def _rqs_inverse(y: np.ndarray, phi: np.ndarray) -> np.ndarray:
    """Inverse of zuko's MonotonicRQSTransform; y (..., D), phi (..., D, 3·BINS − 1).

    Outside [−BOUND, BOUND] the spline is the identity."""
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


class StartNet:
    def __init__(self, arrays: dict[str, np.ndarray]) -> None:
        self.quantities = tuple(str(q) for q in arrays["layout.quantities"])
        self.globals = tuple(str(g) for g in arrays["layout.globals"])
        self.conditions = tuple(str(c) for c in arrays["layout.conditions"])
        self.targets = tuple(str(t) for t in arrays["layout.targets"])
        self.max_points = int(arrays["layout.max_points"])
        self.p = {k: v.astype(np.float64) for k, v in arrays.items() if not k.startswith("layout.")}
        self.mean = self.p["target_mean"]
        self.std = self.p["target_std"]
        self.dim = self.p["flow.base.loc"].shape[0]

    def inputs(
        self,
        measurements: Mapping[Quantity, Measurement],
        configuration: str,
        scattering: str,
        mode: str,
        n1: float,
        n2: float,
        extra: Mapping[str, float] | None = None,
    ) -> NetInputs:
        """The net's inputs for measured curves, as the training tool builds them: S in k_B/e, log ρ
        about its mean, R_H as asinh of R_H over its median magnitude; a law or mode outside the
        training set raises ValueError."""
        points = np.zeros((1, len(self.quantities), self.max_points, 3))
        glob = np.zeros((1, len(self.globals)))
        everything = np.concatenate([np.asarray(m.temperature_k) for m in measurements.values()])
        glob[0, self.globals.index("log_t_min")] = np.log10(everything.min())
        glob[0, self.globals.index("log_t_max")] = np.log10(everything.max())
        for qi, quantity in enumerate(self.quantities):
            measurement = next((m for q, m in measurements.items() if q == quantity), None)
            if measurement is None:
                continue
            t = np.asarray(measurement.temperature_k, dtype=np.float64)
            v = np.asarray(measurement.values, dtype=np.float64)
            if t.size > self.max_points:
                # Training never saw more points: an even subsample of the window.
                keep = np.unique(np.round(np.linspace(0, t.size - 1, self.max_points)).astype(int))
                t, v = t[keep], v[keep]
            if not (np.isfinite(v).all() and np.isfinite(t).all() and (t > 0).all()):
                raise ValueError(f"The neural net needs finite {quantity} points")
            if quantity == "resistivity" and not (v > 0).all():
                raise ValueError("The neural net needs positive resistivity")
            m = t.size
            points[0, qi, :m, 0] = np.log10(t)
            points[0, qi, :m, 2] = 1.0
            if quantity == "seebeck":
                points[0, qi, :m, 1] = v / BOLTZMANN_OVER_E_V_PER_K
            elif quantity == "resistivity":
                logs = np.log10(v)
                points[0, qi, :m, 1] = logs - logs.mean()
                glob[0, self.globals.index("has_rho")] = 1.0
                glob[0, self.globals.index("log_rho_mean")] = logs.mean() / 3
            else:
                scale = float(np.median(np.abs(v))) or 1e-12
                points[0, qi, :m, 1] = np.arcsinh(v / scale)
                glob[0, self.globals.index("has_hall")] = 1.0
                glob[0, self.globals.index("log_hall_scale")] = (np.log10(scale) + 3) / 3
        cond = np.zeros((1, len(self.conditions)))
        for name in (f"configuration_{configuration}", f"scattering_{scattering}", f"mode_{mode}"):
            if name not in self.conditions:
                raise ValueError(f"The neural net was not trained on {name.replace('_', ' ', 1)}")
            cond[0, self.conditions.index(name)] = 1.0
        cond[0, self.conditions.index("log_n1")] = math.log(n1) / LOG_DEGENERACY_SCALE
        cond[0, self.conditions.index("log_n2")] = math.log(n2) / LOG_DEGENERACY_SCALE
        # Model-specific conditions, already scaled as in training (KPB: kane_first, log_kane_gap).
        for name, value in (extra or {}).items():
            cond[0, self.conditions.index(name)] = value
        # The trained net read float32 inputs.
        return NetInputs(
            points.astype(np.float32), glob.astype(np.float32), cond.astype(np.float32)
        )

    def _linear(self, name: str, x: np.ndarray) -> np.ndarray:
        return x @ self.p[f"{name}.weight"].T + self.p[f"{name}.bias"]

    def context(self, points: np.ndarray, glob: np.ndarray, cond: np.ndarray) -> np.ndarray:
        p = self.p
        t, v, m = points[..., 0], points[..., 1], points[..., 2]
        width = np.exp(p["encoder.grid.log_width"]).reshape(1, -1, 1, 1)
        diff = (t[..., None] - p["encoder.grid.nodes"].reshape(1, 1, 1, -1)) / width
        w = np.exp(-0.5 * diff**2) * m[..., None]
        total = w.sum(axis=2)
        mean = (w * v[..., None]).sum(axis=2) / (total + 1e-6)
        x = np.concatenate([mean, np.log1p(total)], axis=1)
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

    def _invert(self, z: np.ndarray, context: np.ndarray) -> np.ndarray:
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
        self, inputs: NetInputs, count: int, seed: int = 0, base: np.ndarray | None = None
    ) -> tuple[np.ndarray, np.ndarray]:
        """(B, count, targets) samples in target units and (B, 2) branch probabilities. `base`
        (count, B, targets) gives the standard normal draws instead of the seed."""
        c = self.context(
            inputs.points.astype(np.float64),
            inputs.globals_.astype(np.float64),
            inputs.conditions.astype(np.float64),
        )
        probabilities = 1.0 / (1.0 + np.exp(-self._linear("branch", c)))
        if base is None:
            base = np.random.default_rng(seed).standard_normal((count, c.shape[0], self.dim))
        z = self.p["flow.base.loc"] + self.p["flow.base.scale"] * base
        standardized = self._invert(z, c[None]).transpose(1, 0, 2)
        return standardized * self.std + self.mean, probabilities


def _load(name: str) -> StartNet:
    path = resources.files("seeband_core") / "data" / "start_nets" / f"{name}.npz"
    with resources.as_file(path) as file, np.load(file, allow_pickle=False) as z:
        return StartNet({k: z[k] for k in z.files})


@cache
def dpb_start_net() -> StartNet:
    return _load("dpb")


@cache
def kpb_start_net() -> StartNet:
    """Kane + parabolic, trained on the KPB generator (fp4kor ad667157, export 76fda2d0)."""
    return _load("kpb")


__all__ = ["NetInputs", "StartNet", "dpb_start_net", "kpb_start_net"]

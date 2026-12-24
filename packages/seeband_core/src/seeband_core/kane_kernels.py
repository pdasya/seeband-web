"""Compiled loops behind `kane_band`'s quadrature, to the last bit of the numpy code.

A Kane band's density and moments integrate over four Gauss–Legendre panels of 64 nodes at every
temperature, and a fit asks for them some hundred thousand times. Here each temperature takes the
numpy code's operations one node at a time:

- `exp` and `pow` from libm, which numpy's equal on macOS and Linux arm64;
- squares as products and the clip as `min(max(…))`, as numpy computes them;
- every sum over a row's nodes in numpy's pairwise order (`_pairwise`), which a plain loop would
  not repeat in the last bit.

`tanh`, which the density's slope needs, stays numpy's: it differs from libm's in the last bit
on macOS. `kane_band._density_terms` therefore takes the grid from here, numpy's `tanh` of it, and
the sums from here. `tests/test_kane_kernels.py` compares both with the numpy code.
"""

import math
from typing import Any

import numpy as np
from numba import njit, types

from seeband_core.kernel_cache import CACHE

_ROW = types.float64[::1]
_GRID = types.float64[:, ::1]
_FIXED = types.Array(types.float64, 1, "C", readonly=True)
_GRID_SIGNATURE: Any = types.UniTuple(_GRID, 3)(  # type: ignore[no-untyped-call]
    _ROW, _FIXED, _FIXED, _FIXED
)
_DENSITY_SIGNATURE: Any = types.UniTuple(_ROW, 2)(  # type: ignore[no-untyped-call]
    _GRID, _GRID, _GRID, _ROW, _ROW
)
_MOMENTS_SIGNATURE: Any = types.UniTuple(_ROW, 6)(  # type: ignore[no-untyped-call]
    _ROW, _ROW, _FIXED, _FIXED, _FIXED
)
# numpy's pairwise summation: below this many values eight partial sums, above it two halves.
_BLOCK = 128


@njit(cache=CACHE, error_model="numpy")
def _block(values: np.ndarray, start: int, count: int) -> float:
    """numpy's `pairwise_sum` of at most `_BLOCK` values: eight partial sums above seven."""
    if count < 8:
        total = 0.0
        for i in range(count):
            total += values[start + i]
        return total
    partial = values[start : start + 8].copy()
    i = 8
    while i < count - count % 8:
        for k in range(8):
            partial[k] += values[start + i + k]
        i += 8
    total = ((partial[0] + partial[1]) + (partial[2] + partial[3])) + (
        (partial[4] + partial[5]) + (partial[6] + partial[7])
    )
    while i < count:
        total += values[start + i]
        i += 1
    return float(total)


@njit(cache=CACHE, error_model="numpy")
def _pairwise(values: np.ndarray, start: int, count: int) -> float:
    """numpy's `pairwise_sum` of `count` values from `start`, the order `np.sum` adds a row in.

    Above `_BLOCK` values numpy adds the sums of two halves, the first a multiple of eight long.
    The halves are walked with a stack, not by recursion, which numba cannot load from a cache.
    """
    starts = np.empty(64, dtype=np.int64)
    counts = np.empty(64, dtype=np.int64)
    stages = np.zeros(64, dtype=np.int64)
    lefts = np.empty(64)
    starts[0], counts[0] = start, count
    top = 0
    result = 0.0
    while top >= 0:
        here, size = starts[top], counts[top]
        if size <= _BLOCK:
            result = _block(values, here, size)
            top -= 1
            continue
        half = size // 2
        half -= half % 8
        if stages[top] == 0:
            stages[top] = 1
            top += 1
            starts[top], counts[top], stages[top] = here, half, 0
        elif stages[top] == 1:
            lefts[top] = result
            stages[top] = 2
            top += 1
            starts[top], counts[top], stages[top] = here + half, size - half, 0
        else:
            result = lefts[top] + result
            top -= 1
    return result


@njit(cache=CACHE, error_model="numpy")
def _grid_row(
    eta: float,
    nodes: np.ndarray,
    weights: np.ndarray,
    splits: np.ndarray,
    x: np.ndarray,
    w: np.ndarray,
    offset: np.ndarray,
) -> None:
    """`kane_band._grid` at one temperature, into `x`, `w` and `offset`."""
    if math.isnan(eta):
        lower = upper = math.nan
    else:
        lower = math.sqrt(max(0.0, eta - 60.0))
        upper = math.sqrt(max(80.0, eta + 60.0))
    low, high = lower * lower, upper * upper
    edges = np.empty(splits.size + 2)
    edges[0] = lower
    for k in range(splits.size):
        value = eta + splits[k]
        if value < low:
            value = low
        if value > high:
            value = high
        edges[k + 1] = math.sqrt(value)
    edges[-1] = upper
    edges.sort()
    scale = min(eta, 0.0)
    count = nodes.size
    for panel in range(edges.size - 1):
        width = edges[panel + 1] - edges[panel]
        for j in range(count):
            t = edges[panel] + (nodes[j] + 1.0) * width / 2.0
            node = t * t
            apart = node - eta
            tail = math.exp(-abs(apart))
            shifted = 1.0 + tail
            i = panel * count + j
            x[i] = node
            w[i] = (weights[j] * width) * t * (math.exp(-abs(apart) - scale) / (shifted * shifted))
            offset[i] = apart


@njit(_GRID_SIGNATURE, cache=CACHE, error_model="numpy")  # type: ignore[untyped-decorator]
def grid(
    eta: np.ndarray, nodes: np.ndarray, weights: np.ndarray, splits: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """`kane_band._grid` without its last array: x, the weights and x − η, each (n, nodes)."""
    size = (splits.size + 1) * nodes.size
    x = np.empty((eta.size, size))
    w = np.empty((eta.size, size))
    offset = np.empty((eta.size, size))
    for r in range(eta.size):
        _grid_row(eta[r], nodes, weights, splits, x[r], w[r], offset[r])
    return x, w, offset


@njit(_DENSITY_SIGNATURE, cache=CACHE, error_model="numpy")  # type: ignore[untyped-decorator]
def density_sums(
    x: np.ndarray, w: np.ndarray, slope: np.ndarray, eta: np.ndarray, eps: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """The sums of `kane_band._density_terms`: ln V unscaled and d ln V/dη."""
    rows, size = x.shape
    log_v = np.empty(rows)
    dlog_v = np.empty(rows)
    density = np.empty(size)
    derivative = np.empty(size)
    for r in range(rows):
        for i in range(size):
            z = x[r, i] * (1.0 + eps[r] * x[r, i])
            power = z**1.5
            density[i] = w[r, i] * power
            derivative[i] = w[r, i] * slope[r, i] * power
        v = _pairwise(density, 0, size)
        log_v[r] = np.log(v) + min(eta[r], 0.0)
        dlog_v[r] = _pairwise(derivative, 0, size) / v
    return log_v, dlog_v


@njit(_MOMENTS_SIGNATURE, cache=CACHE, error_model="numpy")  # type: ignore[untyped-decorator]
def moments(
    eta: np.ndarray, eps: np.ndarray, nodes: np.ndarray, weights: np.ndarray, splits: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """`kane_band.moments`: J₀, mean, variance, Hall factor, ln V and ln J₀."""
    rows = eta.size
    size = (splits.size + 1) * nodes.size
    x, w, offset = np.empty(size), np.empty(size), np.empty(size)
    longitudinal, term = np.empty(size), np.empty(size)
    q, z = np.empty(size), np.empty(size)
    j0, mean, variance = np.empty(rows), np.empty(rows), np.empty(rows)
    hall, log_v, log_j0 = np.empty(rows), np.empty(rows), np.empty(rows)
    for r in range(rows):
        _grid_row(eta[r], nodes, weights, splits, x, w, offset)
        e = eps[r]
        for i in range(size):
            z[i] = x[i] * (1.0 + e * x[i])
            spread = 1.0 + 2.0 * e * x[i]
            q[i] = spread * spread + 2.0
            longitudinal[i] = w[i] * z[i] / q[i]
        total = _pairwise(longitudinal, 0, size)
        for i in range(size):
            term[i] = longitudinal[i] * offset[i]
        centre = _pairwise(term, 0, size) / total
        for i in range(size):
            apart = offset[i] - centre
            term[i] = longitudinal[i] * (apart * apart)
        spread_sum = _pairwise(term, 0, size)
        for i in range(size):
            term[i] = w[i] * math.sqrt(z[i]) / (q[i] * q[i])
        u = _pairwise(term, 0, size)
        for i in range(size):
            term[i] = w[i] * z[i] ** 1.5
        v = _pairwise(term, 0, size)
        scale = min(eta[r], 0.0)
        j0[r] = total
        mean[r] = centre
        variance[r] = spread_sum / total
        hall[r] = u * v / (total * total)
        log_v[r] = np.log(v) + scale
        log_j0[r] = np.log(total) + scale
    return j0, mean, variance, hall, log_v, log_j0

"""The Newton loop of `band_composition.ChargeBalance.solve_newton`, compiled.

The loop runs over a few dozen temperatures of two or three bands, and in numpy each of its steps
was some forty array operations on arrays that small, which cost far more than the arithmetic. Here
each temperature takes the numpy code's operations one value at a time:

- the integrals through `fermi_kernels`, the tables where they apply and the rules elsewhere;
- `exp`, `log` and `log1p` from libm, which numpy's equal on macOS and Linux arm64 but not on
  x86-64 with AVX-512;
- sums over a temperature's bands in band order, as numpy sums two values; on Linux arm64 numpy
  adds three otherwise, and three-band roots differ in their last bits (up to 2.9e-14 of μ).

So two bands give the numpy loop's bits on macOS and Linux arm64 (production), and otherwise the
roots agree to their last bits and pass the same charge check; `tests/test_charge_kernels.py`
compares both. The owner accepted this last-bit shift (#477).
- numpy's `minimum`, `maximum` and `clip` as they treat NaN and equal values.

Only the case without Kane bands and with a net carrier excess runs here: numpy's `tanh`, which the
intrinsic case needs, differs from libm's in the last bit, and the Kane density has a solve of its
own. `solve_newton` runs those in numpy.
"""

import math

import numpy as np
from numba import njit, types

from seeband_core.fermi_kernels import _scaled_integral
from seeband_core.kernel_cache import CACHE

_V = types.float64[::1]
_M = types.float64[:, ::1]
_TABLE = types.Array(types.float64, 2, "C", readonly=True)


@njit(cache=CACHE, error_model="numpy")
def _minimum(a: float, b: float) -> float:
    return a if (a <= b or math.isnan(a)) else b


@njit(cache=CACHE, error_model="numpy")
def _maximum(a: float, b: float) -> float:
    return a if (a >= b or math.isnan(a)) else b


@njit(cache=CACHE, error_model="numpy")
def _tabulated(
    value: float,
    coefficients: np.ndarray,
    low: float,
    high: float,
    degree: int,
    order: float,
    boltzmann_limit: float,
    edge_x: np.ndarray,
    edge_w: np.ndarray,
    negative_boltzmann: np.ndarray,
    negative_w: np.ndarray,
    unit_x: np.ndarray,
    unit_w: np.ndarray,
    window_x: np.ndarray,
    window_w: np.ndarray,
) -> float:
    if low < value < high:
        index = min(int(math.floor(value - low)), int(high - low) - 1)
        u = 2.0 * (value - (low + index)) - 1.0
        b1 = 0.0
        b2 = 0.0
        for k in range(degree, 0, -1):
            b1, b2 = 2.0 * u * b1 - b2 + coefficients[index, k], b1
        return math.exp(u * b1 - b2 + coefficients[index, 0])
    return _scaled_integral(
        order,
        value,
        boltzmann_limit,
        edge_x,
        edge_w,
        negative_boltzmann,
        negative_w,
        unit_x,
        unit_w,
        window_x,
        window_w,
    )


@njit(cache=CACHE, error_model="numpy")
def _logsumexp(row: np.ndarray) -> float:
    """`band_composition.logsumexp_rows` of one row."""
    n = row.size
    total = 0.0
    for j in range(n):
        total += math.exp(row[j])
    direct = np.log(total)
    largest = row[0]
    for j in range(1, n):
        if math.isnan(largest):
            break
        if math.isnan(row[j]) or row[j] > largest:
            largest = row[j]
    count = 0.0
    rest = 0.0
    for j in range(n):
        if row[j] == largest:
            count += 1.0
            # Not 0.0: exp(-inf - largest) is NaN where largest is +inf, as in the numpy code.
            rest += math.exp(-math.inf - largest)
        else:
            rest += math.exp(row[j] - largest)
    if rest != 0:
        rest = rest / count
    sign = np.sign(rest + 1) * np.sign(count)
    if rest < -1:
        rest = -rest - 2
    out = np.log1p(rest) + np.log(abs(count)) + largest
    if sign < 0:
        out = math.nan
    return float(out if math.isfinite(out) else direct)


@njit(
    types.boolean(
        _V,
        _M,
        _V,
        _V,
        _V,
        types.float64,
        types.float64,
        _V,
        _TABLE,
        _TABLE,
        types.float64,
        types.float64,
        types.int64,
        types.float64,
        _V,
        _V,
        _V,
        _V,
        types.float64,
        _V,
        _V,
        _V,
        _V,
        _V,
        _V,
        _V,
        _V,
        types.float64,
        types.float64,
        types.int64,
    ),
    cache=CACHE,
    error_model="numpy",
)
def newton_balance(  # noqa: C901, PLR0912, PLR0915 - one Newton loop, as in band_composition
    t: np.ndarray,
    edges: np.ndarray,
    signs: np.ndarray,
    prefactors: np.ndarray,
    log_temperature: np.ndarray,
    target_log: float,
    excess_sign: float,
    mu: np.ndarray,
    half_table: np.ndarray,
    minus_half_table: np.ndarray,
    low: float,
    high: float,
    degree: int,
    half_limit: float,
    half_edge_x: np.ndarray,
    half_edge_w: np.ndarray,
    half_negative_boltzmann: np.ndarray,
    half_negative_w: np.ndarray,
    minus_half_limit: float,
    minus_half_edge_x: np.ndarray,
    minus_half_edge_w: np.ndarray,
    minus_half_negative_boltzmann: np.ndarray,
    minus_half_negative_w: np.ndarray,
    unit_x: np.ndarray,
    unit_w: np.ndarray,
    window_x: np.ndarray,
    window_w: np.ndarray,
    half_lgamma: float,
    tolerance: float,
    polish_steps: int,
) -> bool:
    """The loop of `solve_newton` without Kane bands or an intrinsic balance; `mu` is the guess,
    and holds the roots on return. False where `solve_newton` returns None from its loop."""
    count, bands = edges.shape
    lower = np.full(count, -math.inf)
    upper = np.full(count, math.inf)
    done = np.zeros(count, dtype=np.bool_)
    polish = np.zeros(count, dtype=np.int64)
    logs = np.empty(bands)
    slope = np.empty(bands)
    weights = np.empty(bands)
    value = np.empty(count)
    step = np.empty(count)
    for _ in range(80):
        finite = True
        for i in range(count):
            for j in range(bands):
                eta = signs[j] * (mu[i] - edges[i, j]) / t[i]
                half = _tabulated(
                    eta,
                    half_table,
                    low,
                    high,
                    degree,
                    0.5,
                    half_limit,
                    half_edge_x,
                    half_edge_w,
                    half_negative_boltzmann,
                    half_negative_w,
                    unit_x,
                    unit_w,
                    window_x,
                    window_w,
                )
                minus_half = _tabulated(
                    eta,
                    minus_half_table,
                    low,
                    high,
                    degree,
                    -0.5,
                    minus_half_limit,
                    minus_half_edge_x,
                    minus_half_edge_w,
                    minus_half_negative_boltzmann,
                    minus_half_negative_w,
                    unit_x,
                    unit_w,
                    window_x,
                    window_w,
                )
                ratio = minus_half / half
                log_half = eta + half_lgamma if eta < -36 else _minimum(eta, 0.0) + np.log(half)
                logs[j] = (prefactors[j] + log_temperature[i]) + log_half
                slope[j] = 0.5 * ratio / t[i]
            total = _logsumexp(logs)
            scale = target_log if target_log > total else total
            signed = 0.0
            weighted_slope = 0.0
            for j in range(bands):
                weights[j] = math.exp(logs[j] - scale)
                signed += weights[j] * signs[j]
                weighted_slope += weights[j] * slope[j]
            target = math.exp(target_log - scale)
            value[i] = signed - excess_sign * target
            step[i] = -value[i] / weighted_slope
            if not (math.isfinite(value[i]) and math.isfinite(step[i])):
                finite = False
        if not finite:
            return False
        all_done = True
        for i in range(count):
            converged = abs(value[i]) <= tolerance / 4
            done[i] = converged and polish[i] >= polish_steps
            all_done = all_done and done[i]
        if all_done:
            break
        stuck_open = False
        for i in range(count):
            converged = abs(value[i]) <= tolerance / 4
            if converged:
                polish[i] += 1
            if value[i] < 0:
                lower[i] = _maximum(lower[i], mu[i])
            if value[i] > 0:
                upper[i] = _minimum(upper[i], mu[i])
            limit = 20 * t[i]
            clipped = _minimum(_maximum(step[i], -limit), limit)
            new = mu[i] + clipped
            outside = not (new > lower[i] and new < upper[i])
            both = math.isfinite(lower[i]) and math.isfinite(upper[i])
            middle = 0.5 * (lower[i] + upper[i])
            if outside and both and not converged:
                new = middle
            if converged and outside:
                new = mu[i]
            base = abs(mu[i]) + t[i]
            stuck = both and (upper[i] - lower[i] <= 4 * (np.nextafter(base, math.inf) - base))
            if stuck and not converged:
                stuck_open = True
            if not (done[i] or (stuck and converged)):
                mu[i] = new
        if stuck_open:
            return False
    for i in range(count):
        if not done[i]:
            return False
    return True

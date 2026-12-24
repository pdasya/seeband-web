"""Compiled loops behind the vectorised Fermi integrals, to the last bit of the numpy code.

`scaled_fermi_integrals` and `fast_scaled_fermi_integrals` are called hundreds of thousands of
times per fit on a few values each, so numpy's per-call overhead dominates. Numba compiles one loop
per function, which takes each value through the same floating-point operations as the numpy code:

- exponentials through `math.exp`, which numba also gives, and the logistic function as
  1 / (1 + exp(-x)), as `scipy.special.expit` computes it;
- powers through `pow`, except where numpy's array power takes a shortcut, x**2 as x*x and x**0.5
  as a square root, which `_power` repeats;
- each dot product through `np.dot`, which numba hands to BLAS `ddot`, as numpy does. A plain loop
  would sum in another order and differ in the last bit. numba's `ddot` is scipy's BLAS, numpy's
  its own: one library on macOS (Accelerate), two OpenBLAS builds on Linux, where they agree only
  as far as their `ddot` kernels do.

numpy's own SIMD `exp` and `pow`, as on x86-64 with AVX-512, can differ from libm in the last bit;
`tests/test_fermi_kernels.py` fails wherever they do, as the numbers then differ from numpy's.

The signatures are given, so every function compiles when this module is imported, once per
process, or loads from the image's cache (`kernel_cache`): a fork server that imports the core
gives each calculation and fit it forks the compiled code, and no request waits for a compilation.
`tests/test_fermi_kernels.py` compares both with the numpy code they replace, value by value.
"""

import math
from typing import Any

import numpy as np
from numba import njit, types

from seeband_core.kernel_cache import CACHE

_VECTOR = "float64[::1]"
# The tables are immutable, and numba types a read-only array apart from a writable one.
_TABLE = types.Array(types.float64, 2, "C", readonly=True)
_TABULATED: Any = types.Tuple((types.float64[::1], types.boolean[::1]))(  # type: ignore[no-untyped-call]
    types.float64[::1], _TABLE, types.float64, types.float64, types.int64
)


@njit(f"{_VECTOR}({_VECTOR})", cache=CACHE, error_model="numpy")
def _expit(values: np.ndarray) -> np.ndarray:
    out = np.empty_like(values)
    for i in range(values.size):
        out[i] = 1.0 / (1.0 + math.exp(-values[i]))
    return out


@njit(f"{_VECTOR}({_VECTOR}, float64)", cache=CACHE, error_model="numpy")
def _power(values: np.ndarray, exponent: float) -> np.ndarray:
    out = np.empty_like(values)
    for i in range(values.size):
        value = values[i]
        if exponent == 2.0:
            out[i] = value * value
        elif exponent == 0.5:
            # Correctly rounded, as numpy's square root is.
            out[i] = math.sqrt(value)
        elif exponent == 1.0:
            out[i] = value
        else:
            out[i] = value**exponent
    return out


@njit(
    f"float64(float64, float64, float64, {', '.join([_VECTOR] * 8)})",
    cache=CACHE,
    error_model="numpy",
)
def _scaled_integral(
    order: float,
    value: float,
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
    power = order + 1.0
    if value <= -38.0:
        return boltzmann_limit
    if order == 0.0:
        fugacity = math.exp(-abs(value))
        log = math.log1p(fugacity)
        return log / fugacity if value < 0.0 else value + log
    if value < 0.0:
        occupation = (1.0 + math.exp(value) * negative_boltzmann) ** -2.0
        return float(np.dot(occupation, negative_w))
    if value >= 48.0:
        return float(np.dot(_power(value + window_x, power), window_w) / power)
    width = value + 48.0 - 8.0
    x = 8.0 + width * unit_x
    edge = edge_x - value
    centered = x - value
    edge_moment = np.dot(_expit(edge) * _expit(-edge), edge_w)
    moment = np.dot(_power(x, power) * _expit(centered) * _expit(-centered), unit_w)
    return float((edge_moment + width * moment) / power)


@njit(
    f"{_VECTOR}(float64, {_VECTOR}, float64, {', '.join([_VECTOR] * 8)})",
    cache=CACHE,
    error_model="numpy",
)
def scaled_integrals(
    order: float,
    eta: np.ndarray,
    boltzmann_limit: float,
    edge_x: np.ndarray,
    edge_w: np.ndarray,
    negative_boltzmann: np.ndarray,
    negative_w: np.ndarray,
    unit_x: np.ndarray,
    unit_w: np.ndarray,
    window_x: np.ndarray,
    window_w: np.ndarray,
) -> np.ndarray:
    """`fermi_integrals.scaled_fermi_integrals` for one order, given that order's rules."""
    out = np.empty(eta.size)
    for i in range(eta.size):
        out[i] = _scaled_integral(
            order,
            eta[i],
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
    return out


# A signature built from numba's types, which mypy cannot follow.
@njit(_TABULATED, cache=CACHE, error_model="numpy")  # type: ignore[untyped-decorator]
def tabulated_integrals(
    eta: np.ndarray, coefficients: np.ndarray, low: float, high: float, degree: int
) -> tuple[np.ndarray, np.ndarray]:
    """`fermi_tables.fast_scaled_fermi_integrals` where the tables apply, and where that is."""
    out = np.empty(eta.size)
    inside = np.zeros(eta.size, dtype=np.bool_)
    last = int(high - low) - 1
    for i in range(eta.size):
        value = eta[i]
        if low < value < high:
            inside[i] = True
            index = min(int(math.floor(value - low)), last)
            u = 2.0 * (value - (low + index)) - 1.0
            # Clenshaw's recurrence.
            b1 = 0.0
            b2 = 0.0
            for k in range(degree, 0, -1):
                b1, b2 = 2.0 * u * b1 - b2 + coefficients[index, k], b1
            out[i] = math.exp(u * b1 - b2 + coefficients[index, 0])
    return out, inside

"""Fast scaled Fermi–Dirac integrals for fits: piecewise Chebyshev tables of their logarithm.

`scaled_fermi_integrals` integrates every value by quadrature, which is most of the cost of a
three-band forward calculation. A fit evaluates the same few orders millions of times, so here
log F_j(η)·exp(−min(η, 0)) is tabulated once per order on unit intervals of η between
`_LOW` and `_HIGH`, as a Chebyshev series of degree `_DEGREE` fitted at the Chebyshev points of
each interval from `scaled_fermi_integrals` itself. The integrand's poles lie at η = ±iπ, so on a
unit interval the series converges like (2π)^−n: degree 17 is far below double rounding.
Outside the tabulated range the exact rules are used unchanged: below `_LOW` the integral is its
Boltzmann limit Γ(j + 1) to double precision, and at or above `_HIGH` the degenerate rule is
already a short sum.

`TABLE_RELATIVE_ERROR` is the largest relative difference from `scaled_fermi_integrals` that
`tests/test_fermi_tables.py` accepts on a dense grid of every tabulated order.
"""

from functools import lru_cache

import numpy as np
from numpy.polynomial import chebyshev

from seeband_core.fermi_integrals import scaled_fermi_integrals

_LOW = -38.0
_HIGH = 48.0
_DEGREE = 17
TABLE_RELATIVE_ERROR = 1e-13


@lru_cache(maxsize=16)
def _table(order: float) -> np.ndarray:
    """Chebyshev coefficients of log scaled F_order on each unit interval, lowest first."""
    starts = np.arange(_LOW, _HIGH)
    nodes = np.cos(np.pi * (np.arange(_DEGREE + 1) + 0.5) / (_DEGREE + 1))
    eta = starts[:, None] + (nodes[None, :] + 1.0) / 2.0
    values = np.log(scaled_fermi_integrals(order, eta.ravel())).reshape(eta.shape)
    vandermonde = chebyshev.chebvander(nodes, _DEGREE)
    coefficients = np.linalg.solve(vandermonde, values.T).T
    coefficients.setflags(write=False)
    return coefficients


def fast_scaled_fermi_integrals(order: float, reduced_mu: np.ndarray) -> np.ndarray:
    """`scaled_fermi_integrals` to `TABLE_RELATIVE_ERROR`, from the tables where they apply."""
    eta = np.asarray(reduced_mu, dtype=float)
    flat = eta.ravel()
    inside = (flat > _LOW) & (flat < _HIGH)
    result = np.empty_like(flat)
    if (~inside).any():
        result[~inside] = scaled_fermi_integrals(order, flat[~inside])
    if inside.any():
        x = flat[inside]
        index = np.minimum(np.floor(x - _LOW).astype(int), int(_HIGH - _LOW) - 1)
        u = 2.0 * (x - (_LOW + index)) - 1.0
        c = _table(order)[index]
        # Clenshaw's recurrence for every point at once.
        b1 = np.zeros_like(u)
        b2 = np.zeros_like(u)
        for k in range(_DEGREE, 0, -1):
            b1, b2 = 2.0 * u * b1 - b2 + c[:, k], b1
        result[inside] = np.exp(u * b1 - b2 + c[:, 0])
    return result.reshape(eta.shape)

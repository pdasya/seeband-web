"""Stationarity and binding-bound checks of a bounded least-squares solution, shared by the fits.

`projected_optimality` is the largest scaled gradient a bound does not absorb; `bound_binds` tells
which bounds hold a solution away from its unconstrained optimum (#325).
"""

import numpy as np

# The stationarity certificate must resolve a smaller derivative error than its
# acceptance threshold. Half-step refinement checks that condition explicitly.
STATIONARITY_TOL = float(np.finfo(float).eps ** 0.25)


def projected_optimality(
    jac: np.ndarray, residual: np.ndarray, x: np.ndarray, lower: np.ndarray, upper: np.ndarray
) -> float:
    gradient = jac.T @ residual
    norms = np.linalg.norm(jac, axis=0)
    distance = np.where(gradient > 0.0, x - lower, upper - x)
    projected = np.abs(gradient) * np.minimum(1.0, np.maximum(0.0, distance))
    denominator = norms * max(1.0, float(np.linalg.norm(residual)))
    return float(
        np.max(
            np.divide(projected, denominator, out=np.zeros_like(projected), where=denominator > 0)
        )
    )


def bound_binds(
    jac: np.ndarray, residual: np.ndarray, x: np.ndarray, lower: np.ndarray, upper: np.ndarray
) -> list[bool]:
    """#325: whether each coordinate's bound holds the stage away from its unconstrained optimum,
    with a gradient at that edge above `STATIONARITY_TOL`."""
    gradient = jac.T @ residual
    norms = np.linalg.norm(jac, axis=0)
    denominator = norms * max(1.0, float(np.linalg.norm(residual)))
    measure = np.divide(
        np.abs(gradient), denominator, out=np.zeros_like(gradient), where=denominator > 0
    )
    # Descent lowers a coordinate with a positive gradient, so it presses on the lower edge. The
    # caller keeps only parameters at a public bound, by the tolerance of `at_bounds`, so here it is
    # enough that this edge is finite and the nearer one: a coordinate tolerance would disagree with
    # that public one in log coordinates of bounds below 1.
    edge = np.where(gradient > 0.0, lower, upper)
    other = np.where(gradient > 0.0, upper, lower)
    with np.errstate(invalid="ignore"):
        touching = np.isfinite(edge) & (np.abs(x - edge) <= np.abs(x - other))
    return [bool(t and m > STATIONARITY_TOL) for t, m in zip(touching, measure, strict=True)]

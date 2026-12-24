"""The compiled Kane quadrature gives the numpy code's values to the last bit (#448)."""

import numpy as np
import pytest
from seeband_core import kane_band, kane_kernels

# The numpy reference warns on the NaN and infinite rows; the compiled code does not.
pytestmark = pytest.mark.filterwarnings("ignore::RuntimeWarning")

RNG = np.random.default_rng(448)
# The panels' splits and the window's edges, both signs, and the nondegenerate depth.
EDGES = [-60.0, -40.0, -16.0, 0.0, -0.0, 16.0, 20.0, 60.0, 80.0, 140.0, 1e-300, -1e-300]
CASES = [(RNG.uniform(-80.0, 160.0, 31), 10 ** RNG.uniform(-5.0, 0.5, 31)) for _ in range(150)]
CASES += [(np.array(EDGES), np.full(len(EDGES), 0.03)), (np.array(EDGES), np.zeros(len(EDGES)))]
CASES += [(np.array([np.nan, np.inf, -np.inf, 5.0]), np.array([0.01, 0.01, 0.01, np.nan]))]
# Outputs that cross zero (the mean, in units of k_BT, and the logarithms) take this floor too.
ABSOLUTE = [0.0, 1e-11, 0.0, 0.0, 1e-11, 1e-11]


def _grid(eta: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The numpy grid the compiled one replaced."""
    nodes, weights, splits = kane_band._NODES, kane_band._WEIGHTS, kane_band._SPLITS
    lower = np.sqrt(np.maximum(0.0, eta - 60.0))
    upper = np.sqrt(np.maximum(80.0, eta + 60.0))
    inner = np.sqrt(
        np.clip(eta[:, None] + splits[None, :], (lower**2)[:, None], (upper**2)[:, None])
    )
    edges = np.sort(np.column_stack([lower, inner, upper]), axis=1)
    lo = edges[:, :-1, None]
    width = np.diff(edges, axis=1)[:, :, None]
    t = (lo + (nodes + 1.0) * width / 2.0).reshape(eta.size, -1)
    jacobian = (weights * width).reshape(eta.size, -1) * t
    x = t * t
    offset = x - eta[:, None]
    tail = np.exp(-np.abs(offset))
    occupancy = np.exp(-np.abs(offset) - np.minimum(eta, 0.0)[:, None]) / (1.0 + tail) ** 2
    return x, jacobian * occupancy, np.tanh(offset / 2.0)


def _density(eta: np.ndarray, eps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x, w, slope = _grid(eta)
    z = x * (1.0 + eps[:, None] * x)
    v = np.sum(w * z**1.5, axis=1)
    dv = np.sum(w * slope * z**1.5, axis=1)
    return np.log(v) + np.minimum(eta, 0.0), dv / v


def _moments(eta: np.ndarray, eps: np.ndarray) -> list[np.ndarray]:
    x, w, _ = _grid(eta)
    e = eps[:, None]
    z = x * (1.0 + e * x)
    q = (1.0 + 2.0 * e * x) ** 2 + 2.0
    longitudinal = w * z / q
    j0 = np.sum(longitudinal, axis=1)
    offset = x - eta[:, None]
    mean = np.sum(longitudinal * offset, axis=1) / j0
    variance = np.sum(longitudinal * (offset - mean[:, None]) ** 2, axis=1) / j0
    u = np.sum(w * np.sqrt(z) / q**2, axis=1)
    v = np.sum(w * z**1.5, axis=1)
    scale = np.minimum(eta, 0.0)
    return [j0, mean, variance, u * v / j0**2, np.log(v) + scale, np.log(j0) + scale]


def _same(actual: np.ndarray, expected: np.ndarray, bits: bool, absolute: float = 0.0) -> bool:
    nan = np.isnan(expected)
    if not np.array_equal(np.isnan(actual), nan):
        return False
    if not bits:
        # numpy's exp and pow differ from libm's in the last bit on x86-64 with AVX-512.
        return bool(np.allclose(actual, expected, rtol=1e-12, atol=absolute, equal_nan=True))
    # NaN's payload is not compared: numpy and libm make different ones.
    return actual[~nan].tobytes() == expected[~nan].tobytes()


@pytest.mark.parametrize("case", range(len(CASES)))
def test_the_density_is_the_numpy_code(case: int, numpy_is_libm: bool) -> None:
    eta, eps = CASES[case]
    found, expected = kane_band.density_terms(eta, eps), _density(eta, eps)
    for actual, value, absolute in zip(found, expected, [1e-11, 1e-11], strict=True):
        assert _same(actual, value, numpy_is_libm, absolute)


@pytest.mark.parametrize("case", range(len(CASES)))
def test_the_moments_are_the_numpy_code(case: int, numpy_is_libm: bool) -> None:
    eta, eps = CASES[case]
    found = kane_band.moments(eta, eps)
    actual = [found.j0, found.mean, found.variance, found.hall_factor, found.log_v, found.log_j0]
    for value, expected, absolute in zip(actual, _moments(eta, eps), ABSOLUTE, strict=True):
        assert _same(value, expected, numpy_is_libm, absolute)


@pytest.mark.parametrize("count", [1, 5, 7, 8, 9, 15, 16, 127, 128, 129, 255, 256, 257, 1000])
def test_the_pairwise_sum_is_numpys(count: int) -> None:
    values = RNG.standard_normal(count) * 10 ** RNG.uniform(-8.0, 8.0, count)

    assert kane_kernels._pairwise(values, 0, count) == np.sum(values.reshape(1, -1), axis=1)[0]


def test_every_row_of_a_grid_is_summed_as_numpy_sums_it() -> None:
    values = RNG.standard_normal((31, 256)) * 10 ** RNG.uniform(-8.0, 8.0, (31, 256))
    rows = [kane_kernels._pairwise(row, 0, row.size) for row in values]

    assert np.array_equal(np.array(rows), np.sum(values, axis=1))


def test_a_density_needs_one_eps_per_eta() -> None:
    with pytest.raises(ValueError, match="per temperature"):
        kane_band._density_terms(np.zeros(3), np.zeros(1))


def test_any_shape_and_layout_is_taken() -> None:
    eta = np.linspace(-30.0, 50.0, 12).reshape(3, 4)
    eps = np.full((3, 4), 0.02)
    flat = kane_band.moments(eta.ravel(), eps.ravel())

    assert kane_band.moments(eta, eps).j0.shape == (3, 4)
    assert np.array_equal(kane_band.moments(eta, 0.02).j0.ravel(), flat.j0)
    log_v, _ = kane_band.density_terms(eta[:, 1], eps[:, 1])
    assert np.array_equal(log_v, kane_band.density_terms(eta[:, 1].copy(), 0.02)[0])


@pytest.mark.parametrize(
    "kernel", [kane_kernels.grid, kane_kernels.density_sums, kane_kernels.moments]
)
def test_every_kernel_takes_numpy_errors(kernel: object) -> None:
    assert kernel.targetoptions["error_model"] == "numpy"  # type: ignore[attr-defined]

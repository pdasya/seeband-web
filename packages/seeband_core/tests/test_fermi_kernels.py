"""The compiled Fermi integral loops give the numpy code's values to the last bit (#448)."""

import numpy as np
import pytest
from seeband_core import fermi_tables
from seeband_core.fermi_integrals import scaled_fermi_integral, scaled_fermi_integrals
from seeband_core.fermi_tables import fast_scaled_fermi_integrals

ORDERS = [0.0, -0.5, 0.25, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0]
RNG = np.random.default_rng(448)
# Every branch and its edges: the Boltzmann limit, the negative rule, the window, the degenerate
# rule, and the values where each starts.
ETA = np.concatenate(
    [
        RNG.uniform(-60.0, 80.0, 4000),
        np.linspace(-40.0, 50.0, 901),
        [-38.0, np.nextafter(-38.0, 0.0), -0.0, 0.0, 8.0, np.nextafter(48.0, 0.0), 48.0, 700.0],
        [1e-300, -1e-300, np.nan, np.inf, -np.inf, np.nextafter(-38.0, -np.inf)],
        # The integer edges of the tables' unit intervals.
        np.arange(-37.0, 48.0),
    ]
)


def _same(actual: np.ndarray, expected: np.ndarray, bits: bool) -> bool:
    if not bits:
        # numpy's exp and pow differ from libm's in the last bit on x86-64 with AVX-512.
        return bool(np.allclose(actual, expected, rtol=1e-14, atol=0.0, equal_nan=True))
    return bool(np.all((actual == expected) | (np.isnan(actual) & np.isnan(expected))))


@pytest.mark.parametrize("order", ORDERS)
def test_the_vectorised_integrals_are_the_scalar_rule_at_each_value(
    order: float, numpy_is_libm: bool
) -> None:
    expected = np.array([scaled_fermi_integral(order, float(value)) for value in ETA])

    assert _same(scaled_fermi_integrals(order, ETA), expected, numpy_is_libm)


def test_the_shape_of_the_values_is_kept() -> None:
    eta = ETA[:12].reshape(3, 4)

    assert scaled_fermi_integrals(1.5, eta).shape == (3, 4)
    assert fast_scaled_fermi_integrals(1.5, eta).shape == (3, 4)


def _clenshaw(order: float, eta: np.ndarray) -> np.ndarray:
    """The numpy evaluation of the tables that the compiled loop replaced."""
    low, high, degree = fermi_tables._LOW, fermi_tables._HIGH, fermi_tables._DEGREE
    inside = (eta > low) & (eta < high)
    result = np.empty_like(eta)
    result[~inside] = scaled_fermi_integrals(order, eta[~inside])
    x = eta[inside]
    index = np.minimum(np.floor(x - low).astype(int), int(high - low) - 1)
    u = 2.0 * (x - (low + index)) - 1.0
    c = fermi_tables._table(order)[index]
    b1 = np.zeros_like(u)
    b2 = np.zeros_like(u)
    for k in range(degree, 0, -1):
        b1, b2 = 2.0 * u * b1 - b2 + c[:, k], b1
    # numpy's own exp, as the replaced code had: where it differs from libm's, this fails.
    result[inside] = np.exp(u * b1 - b2 + c[:, 0])
    return result


@pytest.mark.parametrize("order", [order for order in ORDERS if order != 0.0])
def test_the_tables_give_the_numpy_recurrence_to_the_last_bit(
    order: float, numpy_is_libm: bool
) -> None:
    assert _same(fast_scaled_fermi_integrals(order, ETA), _clenshaw(order, ETA), numpy_is_libm)


@pytest.mark.parametrize(
    "values",
    [
        ETA[:6].copy(),
        ETA[:12:2],
        np.array(1.5),
        np.array([], dtype=float),
        np.array([1, -3, 60]),
        [0.5, -3.0, 60.0],
    ],
    ids=["read-only", "strided", "0-d", "empty", "integers", "list"],
)
def test_any_array_like_is_taken_as_before(values: object, numpy_is_libm: bool) -> None:
    if isinstance(values, np.ndarray) and values.size == 6 and values.flags.c_contiguous:
        values.setflags(write=False)
    eta = np.asarray(values, dtype=float)
    expected = np.array([scaled_fermi_integral(1.5, float(v)) for v in eta.ravel()])

    assert _same(scaled_fermi_integrals(1.5, values).ravel(), expected, numpy_is_libm)
    fast = fast_scaled_fermi_integrals(1.5, values).ravel()
    assert _same(fast, _clenshaw(1.5, eta.ravel()), numpy_is_libm)
    assert scaled_fermi_integrals(1, values).shape == eta.shape


def test_numba_does_not_vectorise_through_svml() -> None:
    # With SVML, numba would vectorise exp and pow through other approximations.
    import numba

    assert not numba.config.USING_SVML


def test_an_order_outside_the_rules_is_refused() -> None:
    with pytest.raises(ValueError, match="order"):
        scaled_fermi_integrals(4.5, ETA)

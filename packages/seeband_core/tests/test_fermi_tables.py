"""Tabulated scaled Fermi–Dirac integrals against the quadrature they are fitted from."""

import numpy as np
import pytest
from seeband_core.fermi_integrals import scaled_fermi_integrals
from seeband_core.fermi_tables import (
    _HIGH,
    _LOW,
    TABLE_RELATIVE_ERROR,
    fast_scaled_fermi_integrals,
)

# Every order the fit path asks for: μ(T) (±½) and transport for λ = 0 and λ = 2.
ORDERS = (-0.5, 0.5, 1.0, 2.0, 3.0, 4.0, 3.5)


@pytest.mark.parametrize("order", ORDERS)
def test_tables_match_the_quadrature_on_a_dense_grid(order):
    eta = np.concatenate(
        [
            np.linspace(_LOW - 5.0, _HIGH + 5.0, 20_011),
            np.arange(_LOW, _HIGH + 1.0),  # interval ends
            np.nextafter(np.arange(_LOW, _HIGH + 1.0), np.inf),
            np.nextafter(np.arange(_LOW, _HIGH + 1.0), -np.inf),
        ]
    )
    exact = scaled_fermi_integrals(order, eta)
    fast = fast_scaled_fermi_integrals(order, eta)
    assert np.max(np.abs(fast / exact - 1.0)) <= TABLE_RELATIVE_ERROR


def test_outside_the_tables_the_exact_rule_is_used_to_the_bit():
    eta = np.array([-400.0, _LOW - 1e-9, _LOW, _HIGH, _HIGH + 3.0, 1e4])
    for order in ORDERS:
        assert (
            fast_scaled_fermi_integrals(order, eta).tobytes()
            == scaled_fermi_integrals(order, eta).tobytes()
        )


def test_shape_is_kept_and_input_is_not_mutated():
    eta = np.linspace(-10.0, 10.0, 12).reshape(3, 4)
    before = eta.copy()
    out = fast_scaled_fermi_integrals(0.5, eta)
    assert out.shape == (3, 4)
    assert np.array_equal(eta, before)

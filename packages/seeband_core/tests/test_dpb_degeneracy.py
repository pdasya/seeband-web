"""P6: public DPB S mass ratios must describe the optimized and drawn curve alike."""

import numpy as np
import pytest
from seeband_core import fit_module, math_module


def independent_seebeck(temperature, ratio, gap, fermi_energy, degeneracy):
    """Quadrature and a signed charge root, independent of the core tables and fsolve."""
    from scipy.integrate import quad
    from scipy.optimize import brentq
    from scipy.special import expit

    def integral(order, eta):
        return quad(lambda x: x**order * expit(eta - x), 0, np.inf)[0]

    density_weight = degeneracy * abs(ratio) ** 1.5
    charge_at_zero = (2 / 3) * (
        -(max(-fermi_energy, 0) ** 1.5) + density_weight * max(fermi_energy - gap, 0) ** 1.5
    )
    result = []
    for temp in temperature:

        def charge(mu, temp=temp):
            return (
                temp**1.5
                * (-integral(0.5, -mu / temp) + density_weight * integral(0.5, (mu - gap) / temp))
                - charge_at_zero
            )

        mu = brentq(charge, -5000, 5000)
        eta1, eta2 = -mu / temp, (mu - gap) / temp
        f0_1, f0_2 = np.logaddexp(0, eta1), np.logaddexp(0, eta2)
        # Use the core's kB/e to isolate degeneracy from constant updates.
        kb_over_e = math_module.kB / math_module.e
        thermopower1 = kb_over_e * (2 * integral(1, eta1) - eta1 * f0_1)
        thermopower2 = -kb_over_e * (2 * integral(1, eta2) - eta2 * f0_2)
        transport_weight = degeneracy / ratio
        result.append(
            (thermopower1 + transport_weight * thermopower2) / (f0_1 + transport_weight * f0_2)
        )
    return np.array(result)


# The core reads F_1/2 from a table with steps of 1e-3 in the reduced potential, interpolated
# linearly, which puts its charge root up to 1.2e-5 K off; fsolve's root matches the table's. Over
# N in {1/3, 0.5, 1, 1.5, 3, 6}, three parameter sets and 31 temperatures from 50 to 800 K, S then
# differs from quadrature by at most 4.3e-11 V/K.
TABLE_TOLERANCE_V_PER_K = 1e-10


@pytest.mark.parametrize("n1,n2", [(1, 3), (2, 6), (0.5, 1.5)])
def test_equal_degeneracy_ratios_have_equal_model_curves(n1, n2):
    from seeband_core.model_catalog import registry
    from seeband_core.model_interface import CurveRequest

    model = registry.get("dpb")
    parameters = {"m_eff": 1.2, "band_gap": 800.0, "fermi_energy": -150.0}
    result = model.calculate(
        CurveRequest("dpb_s", parameters, 100, 800, 20, band_1_degeneracy=n1, band_2_degeneracy=n2)
    )
    _, expected = fit_module.PB_fit().dpb_see_calc(100, 800, 20, list(parameters.values()), 3.0)
    np.testing.assert_array_equal(result.curves["seebeck_v_per_k"], expected)

"""Training targets of a structure (plan v3.1, sections 2 and 13.1), in float64.

The net never learns the T = 0 Fermi energy as its filling target: inside a gap many E_F(0) give
the same excess 0, so E_F(0) is degenerate there (second review). The filling target is μ at
300 K, measured from a reference that exists for the configuration:

* VB + CB: (μ300 - μ_int300) / 300 K, with μ_int300 the intrinsic μ (excess 0) at 300 K, plus
  asinh(D~ / 1e24 m^-3) and a flag for an exact zero excess (a discrete branch of the net).
* CB + CB: (μ300 - lowest CB edge) / 300 K. D > 0 always; D = 0 is not a state.
* VB + VB: (highest VB edge - μ300) / 300 K. D < 0 always.

Every label is checked by a round trip μ300 -> D' with `resolve_compensation=True`, the call the
compensation fix (PR #411) added; the residual relative to the carriers is stored for the report.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from seeband_core.explicit_transport import (
    density_at_potential,
    fermi_energy_at_density,
    potential_at_density,
)

from neural_start.priors import Structure

REFERENCE_T_K = 300.0
D_TILDE_SCALE_PER_M3 = 1e24


@dataclass(frozen=True)
class Labels:
    fermi_energy_k: float
    mu300_k: float
    mu_intrinsic300_k: float
    filling: float
    d_tilde_asinh: float
    exact_zero: bool
    roundtrip_relative: float


def d_tilde(structure: Structure) -> float:
    return structure.density / structure.m1**1.5


def _band_parameters(structure: Structure) -> dict[str, float]:
    return {
        "m1": structure.m1,
        "mass_ratio": structure.mass_ratio,
        "band_offset_k": structure.offset_k,
    }


def compute_labels(structure: Structure) -> Labels:
    p = _band_parameters(structure)
    c, n1, n2 = structure.configuration, float(structure.n1), float(structure.n2)
    density = structure.density
    fermi = fermi_energy_at_density(c, p, density, n1, n2)
    mu300 = potential_at_density(c, p, density, REFERENCE_T_K, n1, n2)
    back = density_at_potential(c, p, mu300, REFERENCE_T_K, n1, n2, resolve_compensation=True)
    # Residual relative to the carriers, not to |D|: a small excess over many intrinsic carriers
    # is resolved only to the solver's ~3e-15 of the carriers (PR #411). The carrier scale is
    # T dD/dμ, which is n + p for nondegenerate bands.
    step = 0.01 * REFERENCE_T_K
    upper = density_at_potential(c, p, mu300 + step, REFERENCE_T_K, n1, n2)
    lower = density_at_potential(c, p, mu300 - step, REFERENCE_T_K, n1, n2)
    carriers = abs(upper - lower) / 0.02
    scale = max(abs(density), carriers)
    roundtrip = abs(back - density) / scale if scale > 0 else math.inf
    mu_int = math.nan
    if c == "vb_cb":
        mu_int = potential_at_density(c, p, 0.0, REFERENCE_T_K, n1, n2)
        filling = (mu300 - mu_int) / REFERENCE_T_K
    elif c == "cb_cb":
        filling = (mu300 - min(0.0, structure.offset_k)) / REFERENCE_T_K
    else:
        filling = (max(0.0, structure.offset_k) - mu300) / REFERENCE_T_K
    return Labels(
        fermi_energy_k=fermi,
        mu300_k=mu300,
        mu_intrinsic300_k=mu_int,
        filling=filling,
        d_tilde_asinh=math.asinh(d_tilde(structure) / D_TILDE_SCALE_PER_M3),
        exact_zero=density == 0.0,
        roundtrip_relative=roundtrip,
    )

"""E_F at T = 0 converted to μ at 300 K of the same bands: the same carrier excess, so the same
curves. Energies are in K from the edge of the band, or of band 1.

With more bands μ(300 K) also depends on the other bands, so only the value converts. In one band it
depends on E_F, the sign of the mass and the Kane gap alone, so bounds and a standard error convert
too, at that sign and gap.
"""

from collections.abc import Mapping

import numpy as np

from seeband_core import band_filling, explicit_transport
from seeband_core.band_composition import chemical_potentials
from seeband_core.model_catalog import composition_of
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    BandStructure,
    Bounds,
    ExplicitBands,
)

# The step in μ of the slope's central difference, small beside 300 K, the scale of E_F(μ).
_SLOPE_STEP_K = 0.3


def explicit_potential(
    configuration: ExplicitBands, parameters: Mapping[str, float], n1: float, n2: float
) -> float:
    """μ(300 K) in K of explicit DPB bands filled to `parameters["fermi_energy"]` at T = 0."""
    filled = explicit_transport.density_settings(configuration, parameters, n1, n2)
    density = filled.net_electron_density_per_m3
    assert density is not None
    return explicit_transport.potential_at_density(
        configuration.band_configuration, parameters, density, REFERENCE_TEMPERATURE_K, n1, n2
    )


def composition_potential(
    fit_mode_id: str, structure: BandStructure | None, parameters: Mapping[str, float]
) -> float:
    """μ(300 K) in K of KPB or TPB bands filled to `parameters["fermi_energy"]` at T = 0."""
    composition = composition_of(fit_mode_id, structure, parameters)
    return float(chemical_potentials(composition, [REFERENCE_TEMPERATURE_K]).mu_k[0])


def potential_bounds(
    bounds: Bounds, band_mass: float, kane_gap_ev: float | None = None
) -> Bounds | None:
    """The bounds of μ(300 K) that allow the band what `bounds` of E_F allow it.

    A band is empty at T = 0 with E_F on its other side, which no finite μ matches, so a bound there
    becomes the end of the default range of μ. None where no E_F in `bounds` fills the band.
    """
    limit = band_filling.POTENTIAL_LIMIT_K
    sign = float(np.sign(band_mass))

    def converted(end: float) -> float:
        if sign * end <= 0:
            return -sign * limit
        return band_filling.potential_at_fermi_energy(end, band_mass, kane_gap_ev)

    lower, upper = converted(bounds.lower), converted(bounds.upper)
    return Bounds(lower, upper) if lower < upper else None


def potential_per_fermi_energy(
    mu_300_k: float, band_mass: float, kane_gap_ev: float | None = None
) -> float:
    """dμ(300 K)/dE_F(0) of one band: the standard error of μ over that of E_F."""
    ends = [
        band_filling.fermi_energy_at_potential(mu_300_k + step, band_mass, kane_gap_ev)
        for step in (-_SLOPE_STEP_K, _SLOPE_STEP_K)
    ]
    return 2 * _SLOPE_STEP_K / (ends[1] - ends[0])


__all__ = [
    "composition_potential",
    "explicit_potential",
    "potential_bounds",
    "potential_per_fermi_energy",
]

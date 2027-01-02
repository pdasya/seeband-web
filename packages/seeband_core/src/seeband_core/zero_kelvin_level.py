"""μ at T → 0 of a fit whose input was μ at 300 K: its Fermi energy, a result and never an input."""

import dataclasses
import logging

from seeband_core import band_filling, explicit_transport
from seeband_core.band_composition import zero_kelvin_potential
from seeband_core.composition_model import CompositionModel
from seeband_core.model_interface import FitRequest, FitResult, Model

logger = logging.getLogger(__name__)


def _explicit_level(request: FitRequest, result: FitResult) -> float | None:
    bands, density = request.explicit_bands, result.net_electron_density_per_m3
    # A line for the band offset is a fit to the measured temperatures, not a band layout at 0 K.
    if bands is None or density is None or bands.band_offset_slope_ev_per_k != 0:
        return None
    return explicit_transport.fermi_energy_at_density(
        bands.band_configuration,
        result.parameters,
        density,
        request.band_1_degeneracy,
        request.band_2_degeneracy,
    )


def _level(model: Model, request: FitRequest, result: FitResult) -> float | None:
    if request.explicit_bands is not None:
        return _explicit_level(request, result)
    if not band_filling.uses_potential(result.parameters):
        return None
    if isinstance(model, CompositionModel):
        composition = model.composition(request.band_structure, result.parameters)
        return None if composition.sloped else zero_kelvin_potential(composition)
    parameters = band_filling.with_fermi_energy(model.describe().id, result.parameters)
    return parameters.get(band_filling.FERMI_ENERGY)


def with_zero_kelvin_level(model: Model, request: FitRequest, result: FitResult) -> FitResult:
    """`result` with `derived_mu_0_k`, None for a failed fit and one whose input was E_F."""
    if result.status == "failed":
        return result
    try:
        level = _level(model, request, result)
    except (ArithmeticError, ValueError) as error:
        logger.warning("No level at 0 K for a %s fit: %s", request.fit_mode, type(error).__name__)
        # A by-product must not cost the fit.
        level = None
    return result if level is None else dataclasses.replace(result, derived_mu_0_k=level)

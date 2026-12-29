"""Numerical SPB initial estimates from Seebeck measurements.

S determines carrier sign and Fermi energy, but not absolute band mass.
The returned mass is a signed unit reference; clients preserve its magnitude.
"""

from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from scipy.optimize import least_squares

from seeband_core import band_filling, grain_boundary, math_module
from seeband_core.model_catalog import registry
from seeband_core.model_interface import REFERENCE_TEMPERATURE_K, Measurement
from seeband_core.model_scales import control_value, core_range

EstimateWarning = Literal["estimate_at_bound", "large_estimate_residual"]
EstimateReason = Literal["too_few_temperatures", "sign_change", "zero_seebeck"]


@dataclass
class NumericalEstimate:
    start_values: dict[str, float] = field(default_factory=dict)
    warnings: list[EstimateWarning] = field(default_factory=list)
    reason: EstimateReason | None = None
    rmse_v_per_k: float | None = None

    def __getitem__(self, name: str) -> float:
        return self.start_values[name]


def _spb_seebeck(at: np.ndarray, ef: float, sign: float, scattering: str | None) -> np.ndarray:
    if scattering == "ionized":
        from seeband_core.transport import ionized_transport

        return ionized_transport(at, {"fermi_energy": ef, "band_mass": sign}, "spb_s")["seebeck"]
    # Grain boundaries change ρ alone, not one band's S.
    if scattering not in (None, "acPh", "dis", "acPhDis", *grain_boundary.GB_SCATTERING):
        raise ValueError("Unknown scattering mechanism")
    return math_module.spb_see_vs_temp(at, ef, sign)


def single_band_guess(
    model_id: str,
    temperature_k: np.ndarray,
    seebeck_v_per_k: np.ndarray,
    scattering: str | None = None,
    *,
    chemical_potential: bool = False,
) -> NumericalEstimate:
    """Estimate E_F, or with `chemical_potential` μ at 300 K, on up to 24 measured points.

    E_F is searched on a logarithmic scale and μ, which may lie on either side of the band edge,
    on a linear one."""
    if model_id != "spb":
        raise ValueError("An SPB model is required")
    Measurement(temperature_k, seebeck_v_per_k).check("seebeck")
    order = np.argsort(temperature_k, kind="stable")
    t, s = temperature_k[order], seebeck_v_per_k[order]
    # Every row is used: the Fermi integrals are scaled, so S stays finite and Mott-like down to
    # well below 1 K at the largest E_F, for phonons and ionized impurities alike.
    warnings: list[EstimateWarning] = []
    if len(np.unique(t)) < 3:
        return NumericalEstimate(reason="too_few_temperatures", warnings=warnings)
    if np.any(s > 0) and np.any(s < 0):
        return NumericalEstimate(reason="sign_change", warnings=warnings)
    if not np.any(s):
        return NumericalEstimate(reason="zero_seebeck", warnings=warnings)
    sign = -1.0 if np.mean(s) > 0 else 1.0
    indexes = np.unique(np.linspace(0, len(t) - 1, min(len(t), 24)).astype(int))
    t, s = t[indexes], s[indexes]
    description = registry.get(model_id).describe()
    if chemical_potential:
        description = band_filling.potential_description(description)
    level = band_filling.POTENTIAL if chemical_potential else "fermi_energy"
    specs = {p.name: p for p in description.fit_modes[0].parameters}
    limits = core_range(specs[level])

    def fermi_energy(depth: float) -> float:
        """E_F of the level `depth` K inside the band."""
        if chemical_potential:
            return band_filling.fermi_energy_at_potential(sign * depth, sign)
        return sign * depth

    def depth_of(x: np.ndarray) -> float:
        coordinate = float(x[0])
        return REFERENCE_TEMPERATURE_K * coordinate if chemical_potential else np.exp(coordinate)

    def residual(x: np.ndarray) -> np.ndarray:
        predicted = _spb_seebeck(t, fermi_energy(depth_of(x)), sign, scattering)
        residuals: np.ndarray = (predicted - s) * 1e6
        return residuals

    if chemical_potential:
        start, reach = 0.0, limits.maximum / REFERENCE_TEMPERATURE_K
        bounds = ([-reach], [reach])
    else:
        start, bounds = np.log(300.0), ([0.0], [np.log(limits.maximum)])
    result = least_squares(residual, [start], bounds=bounds, max_nfev=60)
    if not result.success or not np.all(np.isfinite(result.fun)):
        raise ValueError("No finite SPB estimate")
    values = {"band_mass": sign, level: sign * float(depth_of(result.x))}
    values = {name: control_value(specs[name], value) for name, value in values.items()}
    full_t, full_s = temperature_k, seebeck_v_per_k
    order = np.argsort(full_t)
    energy = fermi_energy(sign * values[level])
    errors = _spb_seebeck(full_t[order], energy, sign, scattering) - full_s[order]
    rmse = float(np.sqrt(np.mean(errors**2)))
    end = control_value(specs[level], limits.maximum)
    at_ends = (end,) if chemical_potential else (1, end)
    if np.any(result.active_mask) or abs(values[level]) in at_ends:
        warnings.append("estimate_at_bound")
    # A descriptive residual heuristic, not a diagnosis of band count.
    if rmse > 0.2 * float(np.sqrt(np.mean(full_s**2))):
        warnings.append("large_estimate_residual")
    return NumericalEstimate(values, warnings, rmse_v_per_k=rmse)

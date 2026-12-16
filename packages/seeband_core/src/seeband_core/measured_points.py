"""Points derived from measured data alone, with no model, for a client to draw beside a curve."""

import math
from collections.abc import Sequence

import numpy as np

# The column of each kind of point, named with its unit as a curve's is.
CONDUCTIVITY_COLUMN = "electrical_conductivity_s_per_m"


def conductivity_points(resistivity_ohm_m: Sequence[float]) -> list[float | None]:
    """Return sigma = 1/rho in S/m for each measured rho in ohm*m.

    A rho of 0 or below, or one that is not finite, has no conductivity, so its point is None
    rather than an error or an infinite value. The input is not changed.
    """
    return [
        1.0 / value if math.isfinite(value) and value > 0 else None for value in resistivity_ohm_m
    ]


def resistivity_from_conductivity(conductivity_s_per_m: np.ndarray) -> np.ndarray:
    """Return rho = 1/sigma in ohm*m for each measured sigma in S/m.

    This is the one place a loaded conductivity becomes the resistivity that fits, curves and the
    RMSE use. Each value is the float nearest 1/sigma, as one division by hand gives it, so a fit
    from sigma is the fit from 1/sigma loaded as rho. A sigma of 0 or below, one that is not finite,
    or one so small that 1/sigma is not, raises ValueError, as it has no resistivity. The input is
    not changed.
    """
    sigma = np.asarray(conductivity_s_per_m, dtype=np.float64)
    with np.errstate(divide="ignore", over="ignore"):
        resistivity = 1.0 / sigma
    if not np.all((sigma > 0) & np.isfinite(sigma) & np.isfinite(resistivity)):
        raise ValueError(
            "A conductivity of 0 or below, not finite or under about 6e-309 S/m has no resistivity"
        )
    return resistivity


# Points that pair two measured quantities: μ_H = |R_H|/ρ, Snyder's μ_w from S and ρ, and S²/ρ.
HALL_MOBILITY_COLUMN = "hall_mobility_cm2_per_v_s"
SNYDER_MOBILITY_COLUMN = "weighted_mobility_snyder_cm2_per_v_s"
POWER_FACTOR_COLUMN = "power_factor_w_per_m_k2"


def values_at(
    temperature_k: Sequence[float],
    other_temperature_k: Sequence[float],
    other_values: Sequence[float],
) -> list[float | None]:
    """Another measured quantity at these temperatures: its own value where it was measured at the
    same T, linear interpolation between its two nearest temperatures inside its range, and None
    outside that range, which is never extrapolated. The inputs are not changed."""
    t = np.asarray(other_temperature_k, dtype=float)
    v = np.asarray(other_values, dtype=float)
    order = np.argsort(t, kind="stable")
    t, v = t[order], v[order]
    found: list[float | None] = []
    for temperature in temperature_k:
        if t.size == 0 or not t[0] <= temperature <= t[-1]:
            found.append(None)
            continue
        value = float(np.interp(temperature, t, v))
        found.append(value if math.isfinite(value) else None)
    return found


def paired_points(
    seebeck: tuple[Sequence[float], Sequence[float]] | None,
    resistivity: tuple[Sequence[float], Sequence[float]],
    hall: tuple[Sequence[float], Sequence[float]] | None,
) -> dict[str, list[float | None]]:
    """At the ρ temperatures, each (temperatures, values) pair in SI: μ_H = |R_H|/ρ in cm²/(V·s),
    Snyder's μ_w in cm²/(V·s) and S²/ρ in W/(m·K²), with S and R_H interpolated onto those
    temperatures where they were measured at others (`values_at`). None where a value is missing
    or ρ is not positive."""
    from seeband_core.derived_curves import snyder_weighted_mobility

    t_rho, rho = list(resistivity[0]), list(resistivity[1])
    out: dict[str, list[float | None]] = {}

    def good(index: int) -> bool:
        return math.isfinite(rho[index]) and rho[index] > 0

    if hall is not None:
        r_h = values_at(t_rho, *hall)
        out[HALL_MOBILITY_COLUMN] = [
            abs(r) / rho[i] * 1e4 if r is not None and good(i) else None for i, r in enumerate(r_h)
        ]
    if seebeck is not None:
        s = values_at(t_rho, *seebeck)
        out[POWER_FACTOR_COLUMN] = [
            v**2 / rho[i] if v is not None and good(i) else None for i, v in enumerate(s)
        ]
        snyder = snyder_weighted_mobility([np.nan if v is None else v for v in s], rho, t_rho)
        out[SNYDER_MOBILITY_COLUMN] = [float(x) if math.isfinite(x) else None for x in snyder]
    return out

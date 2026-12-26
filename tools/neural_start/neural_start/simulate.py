"""Curves of a structure at measured temperatures, as a fit evaluates them, with a reason per point.

Each quantity is computed at its own temperatures and of the kind `band_engine_fit` asks for (S
alone for S), through `explicit_curves`, the reference the fit's fast model agrees with to ~1e-10.
A failing call is split in halves until the failing points are found, so one point (5 K of an
intrinsic semiconductor) does not cost the whole window (third review, 3.2). A configuration error
is not a missing point: it rejects the structure.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from seeband_core import math_module as mm
from seeband_core.explicit_transport import explicit_curves
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_interface import ExplicitBands
from seeband_core.verified_fit import NonFiniteModelError

from neural_start.priors import Structure

OK, SOLVER, NO_CARRIERS, UNMEASURABLE, OVERFLOW = 0, 1, 2, 3, 4
REASONS = ("ok", "solver", "no_carriers", "unmeasurable", "overflow")
# Generator thresholds accepted by the project owner on 2026-12-17 (plan v3.1, section 11).
RHO_MAX_OHM_M = 10.0
SEEBECK_MAX_V_PER_K = 2e-3
MIN_POINTS = 3
_DOMAIN = (
    mm.ChemicalPotentialError,
    NonFiniteModelError,
    OverflowError,
    ZeroDivisionError,
    FloatingPointError,
)


class ConfigurationError(ValueError):
    """The structure is outside what the core accepts; it is rejected, not masked."""


@dataclass
class QuantityResult:
    temperature_k: np.ndarray
    value: np.ndarray
    reason: np.ndarray

    @property
    def usable(self) -> int:
        return int(np.count_nonzero(self.reason == OK))


def _call(structure: Structure, quantity: str, temperatures: np.ndarray) -> np.ndarray:
    settings = slope_bands(structure)
    with np.errstate(all="ignore"):
        curves = explicit_curves(
            settings,
            structure.mode,
            structure.core_parameters(),
            temperatures,
            structure.scattering,
            float(structure.n1),
            float(structure.n2),
            kind="seebeck" if quantity == "seebeck" else "measured",
        )
    return np.asarray(curves[CURVE_NAMES[quantity]], dtype=float)


def slope_bands(structure: Structure) -> ExplicitBands:
    """The structure's bands at its fixed n − p, with its band offset slope."""
    alpha = structure.alpha_ev_per_k
    return ExplicitBands(
        structure.configuration,
        structure.density,
        band_offset_slope_ev_per_k=alpha,
        band_offset_slope_status="zero" if alpha == 0 else "unknown",
    )


def _single_reason(error: Exception) -> int:
    return NO_CARRIERS if isinstance(error, mm.NoCarriersError) else SOLVER


def _evaluate(
    structure: Structure, quantity: str, temperatures: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    values = np.full(temperatures.shape, np.nan)
    reasons = np.zeros(temperatures.shape, dtype=np.uint8)

    def solve(lo: int, hi: int) -> None:
        try:
            values[lo:hi] = _call(structure, quantity, temperatures[lo:hi])
        except _DOMAIN as error:
            if hi - lo == 1:
                reasons[lo] = _single_reason(error)
                return
            mid = (lo + hi) // 2
            solve(lo, mid)
            solve(mid, hi)
        except ValueError as error:
            raise ConfigurationError(str(error)) from error

    solve(0, len(temperatures))
    return values, reasons


def _measurability(quantity: str, values: np.ndarray, reasons: np.ndarray) -> None:
    ok = reasons == OK
    reasons[ok & ~np.isfinite(values)] = OVERFLOW
    ok = reasons == OK
    if quantity == "resistivity":
        reasons[ok & ((values <= 0) | (values > RHO_MAX_OHM_M))] = UNMEASURABLE
    elif quantity == "seebeck":
        reasons[ok & (np.abs(values) > SEEBECK_MAX_V_PER_K)] = UNMEASURABLE
    # Hall: a zero or weak R_H is a measurement, kept with its sign (third review, 3.3).


def simulate_window(
    structure: Structure, temperatures: dict[str, np.ndarray]
) -> dict[str, QuantityResult]:
    out: dict[str, QuantityResult] = {}
    for quantity, t in temperatures.items():
        values, reasons = _evaluate(structure, quantity, t)
        _measurability(quantity, values, reasons)
        out[quantity] = QuantityResult(t, values, reasons)
    return out


def window_is_usable(results: dict[str, QuantityResult], hall_sparse: bool) -> bool:
    """S needs MIN_POINTS usable points; other quantities may drop out of the window."""
    return results["seebeck"].usable >= MIN_POINTS


def quantity_is_usable(quantity: str, result: QuantityResult, hall_sparse: bool) -> bool:
    if quantity == "hall" and hall_sparse:
        return result.usable >= 1
    return result.usable >= MIN_POINTS

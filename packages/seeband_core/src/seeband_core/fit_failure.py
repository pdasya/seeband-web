"""What a user and the log are told of a failed fit: fixed texts, never a solver's own message."""

import logging
import traceback
from pathlib import Path

from seeband_core import math_module as mm

logger = logging.getLogger(__name__)

_NO_ROOT_FAILURE = "The fit encountered band parameters with no finite chemical potential."
# Optimizer trials in a no-root domain are rejected, so one reaching here is a stage start,
# normally the supplied start values. Each text names the analytic domain it violates.
_NO_ROOT_FAILURES = {
    "chemical_potential_zero_mass": (
        "The fit started from a zero band mass, which has no finite chemical potential."
    ),
    "chemical_potential_spb_fermi_energy": (
        "The fit started from a Fermi energy outside the band selected by the mass sign, "
        "which has no finite chemical potential."
    ),
    "chemical_potential_dpb_fermi_energy": (
        "The fit started from a Fermi energy at or above the higher edge of two valence bands, "
        "which has no finite chemical potential."
    ),
    "chemical_potential_carrier_mismatch": (
        "The chemical potential at 300 K gives carriers of the other type than the one chosen, "
        "with the bands of the start."
    ),
    "chemical_potential_bounds_carrier_mismatch": (
        "No chemical potential at 300 K within its bounds gives carriers of the type chosen."
    ),
}


def failure_message(error: Exception) -> str:
    """Return fixed text for a failed fit, because solver messages are not written for users."""
    if isinstance(error, mm.NoFiniteChemicalPotentialError):
        return _NO_ROOT_FAILURES.get(error.code or "", _NO_ROOT_FAILURE)
    if isinstance(error, mm.ChemicalPotentialError):
        return "The chemical-potential balance could not be verified during the fit."
    text = str(error)
    if isinstance(error, ValueError) and "finite lower gap bound" in text:
        return "A gap fit with the Fermi energy held needs a finite lower bound of the gap."
    if isinstance(error, ValueError) and "bounds" in text:
        return "The start values do not fit the bounds."
    if isinstance(error, ValueError) and "contradicts the sign of R_H" in text:
        return "The sign of the start band mass does not match the sign of R_H."
    if isinstance(error, ValueError) and "not finite" in text:
        return "The model gave values that are not finite during the fit."
    if isinstance(error, RuntimeError) and "Optimal parameters not found" in text:
        return "The fit reached its limit of function evaluations."
    return "The fit failed with an internal error."


def log_failure(error: Exception) -> None:
    """Log where a fit failed, without the error's text, which could hold measured values."""
    frames = traceback.extract_tb(error.__traceback__)
    place = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "unknown"
    logger.warning("A fit failed with %s at %s", type(error).__name__, place)

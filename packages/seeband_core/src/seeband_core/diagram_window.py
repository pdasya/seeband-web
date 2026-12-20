"""The window every band diagram is drawn in: an energy span and a wavevector extent.

The diagram is a sketch, not a plot to read k from. With Δ the spread of the band edges and the
Fermi energy, the window runs h = max(Δ, 0.1 eV) beyond them, so the gap takes about a third of
the height; the margin stops at −5 and 10 eV. A band of 1 mₑ (a Kane band in a model with one)
rises by h at the end of the k axis, unless the lightest band is lighter than 1/4 mₑ, so that a
very light band does not become a needle at k = 0.
"""

from collections.abc import Iterable
from math import isfinite, sqrt

from seeband_core import math_module as mm

BOLTZMANN_EV_PER_K = mm.kB / mm.e
_EV_K = 1.0 / BOLTZMANN_EV_PER_K
#: The least room above and below the levels, so that a narrow gap is not drawn as a hairline.
MIN_MARGIN_K = 0.1 * _EV_K
#: Where the margin stops: the energies these models are used at. A level past it stays in view.
ENERGY_LIMIT_K = (-5.0 * _EV_K, 10.0 * _EV_K)
#: The mass whose band rises by the margin at the end of the k axis, in mₑ.
REFERENCE_MASS_ME = 1.0
#: The lightest band reaches the window's edge at k_max / √(this) or further out.
LIGHT_BAND_REACH = 4.0


def _finite(levels_k: Iterable[float]) -> list[float]:
    levels = [float(level) for level in levels_k if isfinite(level)]
    if not levels:
        raise ValueError("The band diagram needs at least one finite band edge")
    return levels


def margin_k(levels_k: Iterable[float]) -> float:
    """h, in K: the spread of the levels, at least `MIN_MARGIN_K`."""
    levels = _finite(levels_k)
    return max(max(levels) - min(levels), MIN_MARGIN_K)


def energy_window_k(levels_k: Iterable[float]) -> tuple[float, float]:
    """The energy span, in K, for band edges and Fermi levels in K."""
    levels = _finite(levels_k)
    margin = margin_k(levels)
    lowest, highest = ENERGY_LIMIT_K
    low, high = min(levels), max(levels)
    bottom = min(max(low - margin, lowest), low - MIN_MARGIN_K)
    top = max(min(high + margin, highest), high + MIN_MARGIN_K)
    return bottom, top


def reference_mass_me(masses_me: Iterable[float]) -> float:
    """The mass that sets the k extent, from the bands' masses in mₑ (signs and zeros ignored)."""
    sizes = [abs(float(mass)) for mass in masses_me if isfinite(mass) and mass != 0]
    if not sizes:
        return REFERENCE_MASS_ME
    return min(REFERENCE_MASS_ME, LIGHT_BAND_REACH * min(sizes))


def wavevector_extent_per_m(
    levels_k: Iterable[float], masses_me: Iterable[float], kane_gap_k: float | None = None
) -> float:
    """k_max in m⁻¹: where a band of the reference mass has risen by the margin h.

    With `kane_gap_k`, the band is a Kane band of that gap, E(1 + E/E_K) = ħ²k²/2m, which needs
    γ = h(1 + h/E_K) to rise by h."""
    margin = margin_k(levels_k)
    rise = margin if kane_gap_k is None else margin * (1.0 + margin / kane_gap_k)
    mass = reference_mass_me(masses_me)
    return sqrt(2.0 * mass * mm.me * mm.kB * rise) / mm.hbar


__all__ = [
    "ENERGY_LIMIT_K",
    "LIGHT_BAND_REACH",
    "MIN_MARGIN_K",
    "REFERENCE_MASS_ME",
    "energy_window_k",
    "margin_k",
    "reference_mass_me",
    "wavevector_extent_per_m",
]

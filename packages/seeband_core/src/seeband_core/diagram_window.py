"""The window every band diagram is drawn in: an energy span and a wavevector extent.

The diagram is a sketch of how the bands sit against each other, not a plot to read k from, so the
web draws k without numbers. Two rules keep it readable for any parameters (project owner,
2026-12-16):

- Energy. The levels that matter are the band edges and the Fermi energy (or the interval the
  Fermi energy lies in). With Δ their spread, usually the gap, the window runs from the lowest of
  them minus h to the highest plus h, where h = max(Δ, 0.1 eV): the gap takes about a third of the
  height and a narrow gap still gets 0.1 eV on each side. The window never leaves −5 to 10 eV.
  Curves beyond it are cut by the chart, so one very light band no longer stretches the energy axis
  over tens of eV.
- Wavevector. A band of the reference mass, 1 mₑ, rises by h at the end of the k axis, so k no
  longer follows the heaviest band and every mass, m₁ included, changes how steep its band looks.
  Only when even the lightest band is lighter than 1/4 mₑ is the reference that band's mass × 4, so
  that it still reaches the window's edge no closer than half way out, not as a needle at k = 0.
  There, as all masses scale with m₁ at fixed ratios, m₁ again changes only the scale of k.
"""

from collections.abc import Iterable
from math import isfinite, sqrt

from seeband_core import math_module as mm

BOLTZMANN_EV_PER_K = mm.kB / mm.e
_EV_K = 1.0 / BOLTZMANN_EV_PER_K
#: The least room above and below the levels, so that a narrow gap is not drawn as a hairline.
MIN_MARGIN_K = 0.1 * _EV_K
#: The span the window always stays in: the energies these models are used at.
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
    bottom = min(max(min(levels) - margin, lowest), highest)
    top = max(min(max(levels) + margin, highest), lowest)
    return bottom, top


def reference_mass_me(masses_me: Iterable[float]) -> float:
    """The mass that sets the k extent, from the bands' masses in mₑ (signs and zeros ignored)."""
    sizes = [abs(float(mass)) for mass in masses_me if isfinite(mass) and mass != 0]
    if not sizes:
        return REFERENCE_MASS_ME
    return min(REFERENCE_MASS_ME, LIGHT_BAND_REACH * min(sizes))


def wavevector_extent_per_m(levels_k: Iterable[float], masses_me: Iterable[float]) -> float:
    """k_max in m⁻¹: where a band of the reference mass has risen by the margin h."""
    mass = reference_mass_me(masses_me)
    return sqrt(2.0 * mass * mm.me * mm.kB * margin_k(levels_k)) / mm.hbar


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

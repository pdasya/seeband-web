"""The density-of-states mass of all equivalent valleys of Band 1, from its single-valley mass.

The models take the positive single-valley DOS mass m_b,1 at the Band 1 edge (`m1` of explicit DPB,
`b1.mass_me` of three bands). With N₁ equivalent valleys, the DOS mass of all of them is
m_DOS,1 = N₁^(2/3) m_b,1 (TDD §15.5, field glossary `mass_reporting`). It is derived, never fitted.
"""

import math
from collections.abc import Mapping

SINGLE_VALLEY_MASSES = ("m1", "b1.mass_me")


def all_valley_dos_mass_me(single_valley_mass_me: float, valleys: float) -> float:
    """m_DOS = N^(2/3) |m_b|, in free-electron masses."""
    return float(valleys ** (2.0 / 3.0) * abs(single_valley_mass_me))


def derived_masses(
    parameters: Mapping[str, float | None], band_1_valleys: float | None
) -> dict[str, float]:
    """`dos_mass_1_me` for a result with a Band 1 single-valley mass and a known N₁, else none."""
    if band_1_valleys is None or not math.isfinite(band_1_valleys) or band_1_valleys <= 0:
        return {}
    for name in SINGLE_VALLEY_MASSES:
        value = parameters.get(name)
        if value is not None and math.isfinite(value):
            return {"dos_mass_1_me": all_valley_dos_mass_me(value, band_1_valleys)}
    return {}

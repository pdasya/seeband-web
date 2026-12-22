"""The doping sweep as it runs in a worker process of the calculation pool."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from seeband_core.doping_sweep import SEEBECK, doping_sweep, spb_comparison
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest


class SweepFailed(Exception):
    """No point of the sweep had a result."""


@dataclass(frozen=True, eq=False)
class SweepOutcome:
    curves: Mapping[str, np.ndarray]
    spb: Mapping[str, np.ndarray]
    spb_band: int | None


def sweep(model_id: str, request: CurveRequest, temperature_k: float, points: int) -> SweepOutcome:
    model = registry.get(model_id)
    try:
        curves = doping_sweep(model, request, temperature_k, points)
    except (ArithmeticError, ValueError) as error:
        raise SweepFailed(type(error).__name__) from error
    if not np.isfinite(curves[SEEBECK]).any():
        raise SweepFailed("no point")
    spb: Mapping[str, np.ndarray] = {}
    band: int | None = None
    try:
        own = model.calculate(request).curves["seebeck_v_per_k"]
        sign = int(np.sign(float(np.asarray(own)[0])))
        if sign != 0:
            band, spb = spb_comparison(model, request, temperature_k, sign)
    except (ArithmeticError, ValueError, KeyError):
        spb, band = {}, None
    return SweepOutcome(curves, spb, band)

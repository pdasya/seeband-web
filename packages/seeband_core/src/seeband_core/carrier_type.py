"""The carrier type the sign of S gives in its coolest lobe, a data heuristic several fits share.

Each caller keeps its own rule for where this gives no type.
"""

from collections.abc import Sequence

import numpy as np

from seeband_core.model_interface import CarrierType, FitRequest


def carrier_type_from_seebeck(
    temperature_k: "Sequence[float] | np.ndarray", seebeck: "Sequence[float] | np.ndarray"
) -> CarrierType | None:
    """The carrier type the sign of S gives in its coolest lobe, a run of points of one sign.

    At low temperature the extrinsic carriers dominate S in a gapped semiconductor; a sign change
    higher up means carriers across the gap took over. The lobe counts when its largest |S| stands
    above three times the noise; a single point below that is passed over as noise, while a longer
    lobe below it, or fewer than four points, gives None, never the type of a hotter lobe. The noise
    is each inner point's distance from the line through its neighbours over √(1 + w₁² + w₂²), as a
    median absolute value over 0.6745, robust to uneven spacing."""
    t = np.asarray(temperature_k, dtype=float)
    s = np.asarray(seebeck, dtype=float)
    keep = np.isfinite(t) & np.isfinite(s)
    order = np.argsort(t[keep], kind="stable")
    t, s = t[keep][order], s[keep][order]
    if s.size < 4 or np.any(np.diff(t) <= 0):
        return None
    left, right = t[2:] - t[1:-1], t[1:-1] - t[:-2]
    w_before, w_after = left / (left + right), right / (left + right)
    residual = s[1:-1] - (w_before * s[:-2] + w_after * s[2:])
    noise = float(np.median(np.abs(residual) / np.sqrt(1.0 + w_before**2 + w_after**2)) / 0.6745)
    signs = np.sign(s)
    start = 0
    for end in range(1, s.size + 1):
        if end == s.size or signs[end] != signs[start]:
            if signs[start] != 0:
                if float(np.max(np.abs(s[start:end]))) > 3.0 * noise:
                    return "p" if signs[start] > 0 else "n"
                if end - start > 1:
                    return None
            start = end
    return None


def carrier_type_from_measurements(request: FitRequest) -> CarrierType | None:
    """The type the sign of the measured S gives; None without S or where its points are
    interpolated, as those carry no noise of their own to judge a lobe by."""
    seebeck = request.measurements.get("seebeck")
    if seebeck is None:
        return None
    counted = (request.measured_points or {}).get("seebeck")
    if counted is not None and counted < len(seebeck.values):
        return None
    return carrier_type_from_seebeck(seebeck.temperature_k, seebeck.values)

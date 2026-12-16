"""Start values from the data, for any model: the carrier type from S, then a quick pre-fit.

On loading data, the curve on screen should start close to it, and a fit should start no worse
than from the default values. Two steps, the same for every model:

1. The carrier type comes from the sign of S in its coolest lobe (`carrier_type_from_seebeck`), or
   from the carrier type the user chose. It puts a one-band model's band of that type
   (`band_mass` > 0 for a CB, < 0 for a VB). In a multiband model it places E_F just past the
   innermost band of that type and every band of the other type, so that at T = 0 only bands of
   that type hold carriers, also where a VB and a CB overlap; an E_F already there stays. A model
   with no band of that type keeps its E_F, so the fit shows the mismatch rather than hiding it.
2. A pre-fit of the selected fit mode on a few evenly spread points of each quantity in the fit
   range, on the fit engine with a short budget. S sets the band parameters first, as the full
   fit does, where the mode has two steps.

The answer is whichever of the given start, the placed start and the pre-fit has the lowest χ² on
every point in the fit range, with the engine's default errors. So it is never worse there than
what it was given. Held parameters keep their values. Nothing here changes the full fit.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from math import isfinite
from typing import Literal

import numpy as np

from seeband_core.band_engine_fit import carrier_type_from_seebeck
from seeband_core.fit_engine import error_model
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    CarrierType,
    CurveRequest,
    FitRequest,
    Measurement,
    Quantity,
)
from seeband_core.two_step_fit import two_step_mode

# Points of each quantity in the pre-fit, evenly spread over the fit range, ends included.
PREFIT_POINTS = 5
# The pre-fit's time budget in seconds, and its Latin-hypercube starts beside the placed start.
PREFIT_BUDGET_S = 4.0
PREFIT_STARTS = 2
# How far past the last band edge E_F is placed when the carrier type moves it, in K: degenerate
# enough that the band holds the carriers, close enough to its edge for a lightly doped sample.
PLACEMENT_K = 100.0
# Curve points for the χ² comparison, interpolated to the measured temperatures.
_CURVE_POINTS = 241

StartSource = Literal["prefit", "carrier_type", "given"]

_CURVE_NAMES: Mapping[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}


@dataclass(frozen=True)
class SmartStart:
    """`values` holds every parameter of the start, in core units. `chi2` is its χ² on every point
    in the fit range, `chi2_given` that of the start it was given (None where it has no curve)."""

    values: dict[str, float]
    source: StartSource
    carrier_type: CarrierType | None
    carrier_type_from_s: bool
    chi2: float | None
    chi2_given: float | None
    hall_sign_conflict: bool = False


def hall_sign_conflict(carrier: CarrierType | None, hall: Measurement | None) -> bool:
    """Whether R_H has the other sign than the carrier type in its coolest lobe, by the same
    rule as S (`carrier_type_from_seebeck`): a measured R_H > 0 on n-type S, or R_H < 0 on
    p-type. Bands of one type give R_H the sign of their carriers, so such data cannot be fitted
    with them as they are; often the file holds |R_H| or another sign convention. Bands of both
    types can give S and R_H opposite signs (R_H weighs each band by n μ², S by σ), so
    `smart_start` asks this only of bands of one type. It says so, and leaves the data to the
    user."""
    if carrier is None or hall is None:
        return False
    hall_type = carrier_type_from_seebeck(hall.temperature_k, hall.values)
    return hall_type is not None and hall_type != carrier


def carrier_type_of(request: FitRequest) -> tuple[CarrierType | None, bool]:
    """The user's carrier type where they chose one, else the one S gives, and whether S gave it.

    S gives it from its coolest lobe (`carrier_type_from_seebeck`), never from interpolated points;
    where no lobe stands above the noise but S keeps one sign throughout, that sign."""
    explicit = request.explicit_bands
    if explicit is not None and explicit.carrier_type is not None:
        return explicit.carrier_type, False
    seebeck = request.measurements.get("seebeck")
    if seebeck is None:
        return None, False
    counted = (request.measured_points or {}).get("seebeck")
    if counted is not None and counted < len(seebeck.values):
        return None, False
    values = np.asarray(seebeck.values, dtype=float)
    carrier = carrier_type_from_seebeck(seebeck.temperature_k, values)
    if carrier is None and values.size and (np.all(values > 0) or np.all(values < 0)):
        carrier = "p" if values[0] > 0 else "n"
    return carrier, carrier is not None


def _band_signs_and_edges(
    request: FitRequest, start: Mapping[str, float]
) -> tuple[list[float], list[float]] | None:
    """Each band's sign (VB −1, CB +1) and edge in K, relative to band 1, or None for one band."""
    if request.explicit_bands is not None:
        signs = {"vb_vb": (-1.0, -1.0), "vb_cb": (-1.0, 1.0), "cb_cb": (1.0, 1.0)}.get(
            request.explicit_bands.band_configuration
        )
        offset = start.get("band_offset_k")
        if signs is None or offset is None:
            return None
        return list(signs), [0.0, float(offset)]
    structure = request.band_structure
    if structure is not None:
        edges = [0.0] + [
            float(start.get(f"b{i + 1}.edge_offset_k", np.nan))
            for i in range(1, len(structure.types))
        ]
        if not all(isfinite(e) for e in edges):
            return None
        return [1.0 if t == "cb" else -1.0 for t in structure.types], edges
    return None


def _one_type(request: FitRequest, start: Mapping[str, float]) -> bool:
    """Whether every band of the start is of one type: one band, or VBs alone, or CBs alone."""
    if "band_mass" in start:
        return True
    bands = _band_signs_and_edges(request, start)
    return bands is not None and len(set(bands[0])) == 1


def placed_start(request: FitRequest, carrier: CarrierType | None) -> dict[str, float]:
    """The start with its bands set for `carrier`: the sign of a one-band mass and its E_F, or E_F
    where only bands of that type hold carriers at T = 0. A held value stays; so does the whole
    one-band start where a held value has the other sign, an E_F already on that side, and one
    with no band of that type."""
    start = dict(request.start)
    if carrier is None:
        return start
    sign = 1.0 if carrier == "n" else -1.0
    if "band_mass" in start:
        # One band: E_F has the sign of the mass, as the band's own energy axis turns with it. Both
        # turn or neither, as a mass and E_F of opposite signs have no μ root.
        names = [name for name in ("band_mass", "fermi_energy") if name in start]
        if any(name in request.held and start[name] * sign < 0 for name in names):
            return start
        for name in names:
            if name not in request.held:
                start[name] = sign * abs(start[name])
        return start
    bands = _band_signs_and_edges(request, start)
    if bands is None or "fermi_energy" not in start or "fermi_energy" in request.held:
        return start
    signs, edges = bands
    own = [edge for s, edge in zip(signs, edges, strict=True) if s == sign]
    other = [edge for s, edge in zip(signs, edges, strict=True) if s != sign]
    if not own:
        return start
    # n: above the lowest CB edge and every VB edge, so that at T = 0 only CBs hold carriers, even
    # where bands overlap; p: below the highest VB edge and every CB edge.
    if carrier == "n":
        limit = max([min(own), *other])
        if start["fermi_energy"] <= limit:
            start["fermi_energy"] = limit + PLACEMENT_K
    else:
        limit = min([max(own), *other])
        if start["fermi_energy"] >= limit:
            start["fermi_energy"] = limit - PLACEMENT_K
    return start


def _thinned(measurement: Measurement, count: int) -> Measurement:
    t = np.asarray(measurement.temperature_k, dtype=float)
    y = np.asarray(measurement.values, dtype=float)
    order = np.argsort(t, kind="stable")
    if t.size <= count:
        return Measurement(t[order], y[order])
    keep = order[np.unique(np.round(np.linspace(0, t.size - 1, count)).astype(int))]
    return Measurement(t[keep], y[keep])


def chi2_in_range(model_id: str, request: FitRequest, values: Mapping[str, float]) -> float | None:
    """χ² of `values` on every point of `request` with the engine's default relative errors, or
    None where the model has no finite curve there."""
    model = registry.get(model_id)
    measurements = request.measurements
    low = min(float(np.min(m.temperature_k)) for m in measurements.values())
    high = max(float(np.max(m.temperature_k)) for m in measurements.values())
    if not high > low:
        return None
    try:
        curves = model.calculate(
            CurveRequest(
                fit_mode=request.fit_mode,
                parameters=values,
                min_temperature_k=low,
                max_temperature_k=high,
                points=_CURVE_POINTS,
                scattering=request.scattering,
                band_1_degeneracy=request.band_1_degeneracy,
                band_2_degeneracy=request.band_2_degeneracy,
                explicit_bands=request.explicit_bands,
                band_structure=request.band_structure,
            )
        )
    except (ArithmeticError, ValueError):
        return None
    errors = error_model(list(measurements), request.relative_errors, request.error_scales)
    total = 0.0
    for quantity, measurement in measurements.items():
        curve = curves.curves.get(_CURVE_NAMES[quantity])
        if curve is None:
            return None
        data = np.asarray(measurement.values, dtype=float)
        predicted = np.interp(measurement.temperature_k, curves.temperature_k, curve)
        if not np.all(np.isfinite(predicted)):
            return None
        sigma = errors.sigma(quantity, predicted, data)
        total += float(np.sum(((predicted - data) / sigma) ** 2))
    return total if isfinite(total) else None


def prefit(model_id: str, request: FitRequest, start: Mapping[str, float]) -> dict[str, float]:
    """The selected mode fitted on `PREFIT_POINTS` points of each quantity, from `start`; raises
    `ValueError` where it gives nothing to use."""
    quick = replace(
        request,
        measurements={q: _thinned(m, PREFIT_POINTS) for q, m in request.measurements.items()},
        start=dict(start),
        algorithm="fit-engine-v1",
        budget_s=PREFIT_BUDGET_S,
        starts=PREFIT_STARTS,
        seed=1,
        measured_points=None,
        extrapolated=False,
        band_parameters_from="seebeck" if two_step_mode(request.fit_mode) else "joint",
    )
    result = registry.get(model_id).fit(quick)
    if result.status == "failed":
        raise ValueError("The pre-fit failed")
    values = {name: float(value) for name, value in result.parameters.items()}
    if not all(isfinite(v) for v in values.values()):
        raise ValueError("The pre-fit has no finite values")
    return dict(start) | values


def smart_start(
    model_id: str, request: FitRequest, hall_check: Measurement | None = None
) -> SmartStart:
    """Start values for `request`, whose measurements hold only the points in the fit range.
    `hall_check` is R_H in the fit range where the mode does not fit it, for the sign check."""
    carrier, from_s = carrier_type_of(request)
    given = dict(request.start)
    # Asked only where S gave the type, and of bands of one type, which cannot fit such data.
    conflict = (
        from_s
        and _one_type(request, given)
        and hall_sign_conflict(carrier, request.measurements.get("hall", hall_check))
    )
    candidates: list[tuple[StartSource, dict[str, float]]] = [("given", given)]
    placed = placed_start(request, carrier)
    if placed != given:
        candidates.append(("carrier_type", placed))
    try:
        candidates.append(("prefit", prefit(model_id, request, placed)))
    except (ArithmeticError, ValueError):
        pass
    scored = [(chi2_in_range(model_id, request, v), source, v) for source, v in candidates]
    chi2_given = scored[0][0]
    finite = [(chi2, source, v) for chi2, source, v in scored if chi2 is not None]
    if not finite:
        # No candidate has a curve to compare: the carrier type alone still sets the bands.
        fallback: StartSource = "carrier_type" if placed != given else "given"
        return SmartStart(placed, fallback, carrier, from_s, None, None, conflict)
    chi2, source, values = min(finite, key=lambda item: item[0])
    return SmartStart(values, source, carrier, from_s, chi2, chi2_given, conflict)

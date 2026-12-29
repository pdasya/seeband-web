"""Start values from the data, for any model: the carrier type from S, then the neural net's best
layout for explicit DPB or a quick pre-fit for the other models.

The carrier type (the user's, or S in its coolest lobe) places E_F so that at T = 0 only bands of
that type hold carriers; a model with no band of that type keeps its E_F, so the fit shows the
mismatch. The answer is the lowest χ² on every point in the fit range of the given start, the
placed start and the net's layout or the pre-fit, so it is never worse than what it was given.
Nothing here changes the full fit.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from math import isfinite
from typing import Any, Literal

import numpy as np

from seeband_core.band_composition import net_excess
from seeband_core.band_models import DpbModel
from seeband_core.carrier_type import carrier_type_from_seebeck
from seeband_core.engine_search import error_model
from seeband_core.explicit_transport import density_at_potential
from seeband_core.grain_boundary import base_scattering
from seeband_core.model_catalog import composition_of, registry
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    Bounds,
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

StartSource = Literal["net", "prefit", "carrier_type", "given"]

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
    """Whether R_H has the other sign than the carrier type of S in its coolest lobe.

    Bands of one type give R_H the sign of their carriers, so such data cannot be fitted with them;
    often the file holds |R_H| or another sign convention. Bands of both types can give S and R_H
    opposite signs (R_H weighs each band by n μ², S by σ)."""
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
    if "band_mass" in start:
        return True
    bands = _band_signs_and_edges(request, start)
    return bands is not None and len(set(bands[0])) == 1


def _one_band_placed(
    start: dict[str, float],
    held: Collection[str],
    sign: float,
    potential_bounds: Bounds | None,
) -> dict[str, float]:
    # One band: E_F has the sign of the mass, as the band's own energy axis turns with it. Both
    # turn or neither, as a mass and E_F of opposite signs have no μ root.
    if "mu_300_k" in start:
        # μ may lie on either side of the edge: with the other type it keeps its depth, mirrored,
        # as far as its bounds allow.
        if start["band_mass"] * sign < 0 and not {"band_mass", "mu_300_k"} & set(held):
            mu = -start["mu_300_k"]
            if potential_bounds is not None:
                mu = min(max(mu, potential_bounds.lower), potential_bounds.upper)
            start |= {"band_mass": -start["band_mass"], "mu_300_k": mu}
        return start
    names = [name for name in ("band_mass", "fermi_energy") if name in start]
    if any(name in held and start[name] * sign < 0 for name in names):
        return start
    for name in names:
        if name not in held:
            start[name] = sign * abs(start[name])
    return start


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
        return _one_band_placed(start, request.held, sign, request.bounds.get("mu_300_k"))
    bands = _band_signs_and_edges(request, start)
    # E_F(0), or μ at 300 K, which starts on the same side of the same edges.
    level = "mu_300_k" if "mu_300_k" in start else "fermi_energy"
    if bands is None or level not in start or level in request.held:
        return start
    signs, edges = bands
    own = [edge for s, edge in zip(signs, edges, strict=True) if s == sign]
    other = [edge for s, edge in zip(signs, edges, strict=True) if s != sign]
    if not own:
        return start
    # n: above the lowest CB edge and every VB edge, so that at T = 0 only CBs hold carriers, even
    # where bands overlap; p: below the highest VB edge and every CB edge.
    given = start[level]
    if carrier == "n":
        limit = max([min(own), *other])
        if start[level] <= limit:
            start[level] = limit + PLACEMENT_K
    else:
        limit = min([max(own), *other])
        if start[level] >= limit:
            start[level] = limit - PLACEMENT_K
    if start[level] != given:
        start[level] = _checked_level(request, start, level, sign, given)
    return start


def _excess_at_potential(request: FitRequest, start: Mapping[str, float]) -> float:
    """The net electron density that μ(300 K) gives the bands of `start`."""
    explicit = request.explicit_bands
    if explicit is not None:
        return density_at_potential(
            explicit.band_configuration,
            start,
            start["mu_300_k"],
            REFERENCE_TEMPERATURE_K,
            request.band_1_degeneracy,
            request.band_2_degeneracy,
            resolve_compensation=True,
        )
    return net_excess(composition_of(request.fit_mode, request.band_structure, start))


def _checked_level(
    request: FitRequest, start: dict[str, float], level: str, sign: float, given: float
) -> float:
    """The placed `level` of `start` moved into its bounds. For μ(300 K), the `given` one where that
    has no net carriers of the `sign`: at 300 K a much heavier band can outweigh the one μ is placed
    in. E_F(0) is only clipped: its bounds can leave no carriers of that sign."""
    limits = request.bounds.get(level)
    mu = start[level]
    if limits is not None:
        mu = min(max(mu, limits.lower), limits.upper)
    if level != "mu_300_k":
        return mu
    try:
        excess = _excess_at_potential(request, start | {level: mu})
    except (ArithmeticError, ValueError):
        return given
    return mu if sign * excess > 0 else given


def _thinned(measurement: Measurement, count: int) -> Measurement:
    t = np.asarray(measurement.temperature_k, dtype=float)
    y = np.asarray(measurement.values, dtype=float)
    order = np.argsort(t, kind="stable")
    if t.size <= count:
        return Measurement(t[order], y[order])
    keep = order[np.unique(np.round(np.linspace(0, t.size - 1, count)).astype(int))]
    return Measurement(t[keep], y[keep])


def _curves(model_id: str, request: FitRequest, values: Mapping[str, float]) -> Any:
    """The model's curves over the fit range of `request`, or None where it has none."""
    measurements = request.measurements
    low = min(float(np.min(m.temperature_k)) for m in measurements.values())
    high = max(float(np.max(m.temperature_k)) for m in measurements.values())
    if not high > low:
        return None
    try:
        return registry.get(model_id).calculate(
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


def _predicted(curves: Any, quantity: Quantity, measurement: Measurement) -> np.ndarray | None:
    curve = curves.curves.get(_CURVE_NAMES[quantity])
    if curve is None:
        return None
    predicted = np.interp(measurement.temperature_k, curves.temperature_k, curve)
    return predicted if np.all(np.isfinite(predicted)) else None


def _chi2(request: FitRequest, curves: Any, quantities: Collection[Quantity]) -> float | None:
    measurements = request.measurements
    errors = error_model(list(measurements), request.relative_errors, request.error_scales)
    total = 0.0
    for quantity in quantities:
        measurement = measurements[quantity]
        predicted = _predicted(curves, quantity, measurement)
        if predicted is None:
            return None
        data = np.asarray(measurement.values, dtype=float)
        sigma = errors.sigma(quantity, predicted, data)
        total += float(np.sum(((predicted - data) / sigma) ** 2))
    return total if isfinite(total) else None


def chi2_in_range(model_id: str, request: FitRequest, values: Mapping[str, float]) -> float | None:
    """χ² of `values` on every point of `request` with the engine's default relative errors, or
    None where the model has no finite curve there."""
    curves = _curves(model_id, request, values)
    return None if curves is None else _chi2(request, curves, list(request.measurements))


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
    model = registry.get(model_id)
    # The type S names is enough for a start, and is the one shown with it; the fit tries both.
    result = model.fit_one_type(quick) if isinstance(model, DpbModel) else model.fit(quick)
    if result.status == "failed":
        raise ValueError("The pre-fit failed")
    values = {name: float(value) for name, value in result.parameters.items()}
    if not all(isfinite(v) for v in values.values()):
        raise ValueError("The pre-fit has no finite values")
    return dict(start) | values


def _structure_chi2(
    model_id: str, request: FitRequest, values: dict[str, float], scale: str | None
) -> tuple[float, dict[str, float]] | None:
    """χ² on S (and R_H) alone, with ρ setting only `scale` (A or F): ρ ∝ 1/scale exactly and S
    and R_H do not depend on it, so the scale that matches ρ in log space is closed-form. Band
    structure comes from S and R_H, never from ρ. None where the model has no finite curve."""
    structural = [q for q in request.measurements if q != "resistivity"]
    if not structural:
        return None
    probe = values | {scale: 1.0} if scale is not None and scale in values else values
    curves = _curves(model_id, request, probe)
    if curves is None:
        return None
    chi2 = _chi2(request, curves, structural)
    if chi2 is None:
        return None
    rho = request.measurements.get("resistivity")
    if rho is not None and probe is not values and scale is not None:
        predicted = _predicted(curves, "resistivity", rho)
        data = np.asarray(rho.values, dtype=float)
        if predicted is not None and np.all(predicted > 0) and np.all(data > 0):
            log_scale = float(np.mean(np.log(predicted / data)))
            bounds = request.bounds.get(scale)
            if bounds is None:
                return chi2, values | {scale: float(np.exp(log_scale))}
            log_scale = min(max(log_scale, np.log(bounds.lower)), np.log(bounds.upper))
            # Again after exp: exp(log(bound)) can lie one rounding step outside the bound.
            inside = min(max(float(np.exp(log_scale)), bounds.lower), bounds.upper)
            return chi2, values | {scale: inside}
    return chi2, values


def net_start(model_id: str, request: FitRequest, start: Mapping[str, float]) -> dict[str, float]:
    """The neural net's best layout for explicit DPB, merged into `start`: the sample with the
    lowest χ² on S (and R_H), ρ setting only its scale. Held values stay. Raises `ValueError`
    where the net gives no usable sample."""
    from seeband_core.neural_band_fit import net_proposals

    level = "mu_300_k" if "mu_300_k" in start else "fermi_energy"
    proposals, reason = net_proposals(replace(request, start=dict(start)), level, refill=True)
    if not proposals:
        raise ValueError(reason or "The neural net gave no usable start")
    name = "F" if base_scattering(request.scattering) == "dis" else "A"
    scale = None if name in request.held else name
    best: tuple[float, dict[str, float]] | None = None
    for proposal in proposals:
        # Only the mode's own parameters: a proposal also carries E_F where the mode has none.
        values = dict(start) | {
            k: v for k, v in proposal.items() if k in start and k not in request.held
        }
        try:
            scored = _structure_chi2(model_id, request, values, scale)
        except (ArithmeticError, ValueError, KeyError):
            continue
        if scored is not None and (best is None or scored[0] < best[0]):
            best = scored
    if best is None:
        raise ValueError("No neural net sample has a finite curve")
    return best[1]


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
    # Explicit DPB starts from the neural net and has no pre-fit; other models keep the pre-fit.
    net = isinstance(registry.get(model_id), DpbModel) and request.explicit_bands is not None
    try:
        if net:
            candidates.append(("net", net_start(model_id, request, placed)))
        else:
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

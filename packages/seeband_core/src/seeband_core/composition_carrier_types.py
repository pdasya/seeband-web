"""Which carrier type a nested KPB or TPB fit in μ(300 K) ends on, where both were fitted.

Near n = p, few electrons and few holes can fit S almost equally well, and S need not have the sign
of the majority carriers. The fits are compared as those of explicit DPB (`both_carrier_types`): by
the χ² of S (+ R_H), where that ties by the χ² of all data, and a tie in both is not determined.
"""

from collections.abc import Mapping
from dataclasses import replace

from seeband_core.band_composition import compensated_potential, net_excess
from seeband_core.band_filling import POTENTIAL
from seeband_core.both_carrier_types import better_type, clearly_better
from seeband_core.model_catalog import composition_of
from seeband_core.model_interface import (
    Bounds,
    CarrierType,
    FitRequest,
    FitResult,
    NestedGrid,
    ParameterStatus,
)
from seeband_core.nested_grid import grid_score

Range = tuple[float, float]
_AT_THE_CUT_K = 0.01


def carrier_type(request: FitRequest, values: Mapping[str, float]) -> CarrierType:
    """The majority carriers of the bands of `values`; p at n = p."""
    composition = composition_of(request.fit_mode, request.band_structure, values)
    return "n" if net_excess(composition) > 0 else "p"


def _compensated(request: FitRequest, values: Mapping[str, float]) -> float | None:
    composition = composition_of(request.fit_mode, request.band_structure, values)
    return compensated_potential(composition) if composition.mixed else None


def bounds_of_type(
    request: FitRequest, user: Bounds, values: Mapping[str, float], carrier: CarrierType
) -> Bounds:
    """The `user` bounds of μ(300 K), cut at n = p of the bands of `values` to `carrier`."""
    middle = _compensated(request, values)
    if middle is None or not user.lower < middle < user.upper:
        return user
    return Bounds(middle, user.upper) if carrier == "n" else Bounds(user.lower, middle)


def has_type(request: FitRequest, values: Mapping[str, float], carrier: CarrierType) -> bool:
    """Whether the bands of `values` have majority carriers `carrier`, or n = p to rounding."""
    middle = _compensated(request, values)
    if middle is None:
        return carrier_type(request, values) == carrier
    side = 1.0 if carrier == "n" else -1.0
    return side * (values[POTENTIAL] - middle) >= -_AT_THE_CUT_K


def without_cut(request: FitRequest, result: FitResult) -> FitResult:
    """`result`, with a μ(300 K) that stopped at n = p (`bounds_of_type`) not determined: that cut
    is the search's, no bound of the user's."""
    if POTENTIAL not in result.at_bounds:
        return result
    middle, value = _compensated(request, result.parameters), result.parameters[POTENTIAL]
    user = request.bounds.get(POTENTIAL)
    if middle is None or user is None:
        return result
    if min(abs(value - user.lower), abs(value - user.upper)) < abs(value - middle):
        return result
    statuses: dict[str, ParameterStatus] = dict(result.parameter_status)
    statuses[POTENTIAL] = "not_determined"
    diagnostics = result.diagnostics
    if diagnostics is not None:
        diagnostics = replace(
            diagnostics,
            unidentified=tuple(dict.fromkeys((*diagnostics.unidentified, POTENTIAL))),
            bound_limited=tuple(n for n in diagnostics.bound_limited if n != POTENTIAL),
        )
    return replace(
        result,
        status="not_determined" if result.status == "converged" else result.status,
        at_bounds=tuple(name for name in result.at_bounds if name != POTENTIAL),
        parameter_status=statuses,
        diagnostics=diagnostics,
    )


def improved(request: FitRequest, result: FitResult, candidate: FitResult) -> FitResult:
    """`candidate`, another fit of the same carrier type, where it is clearly better than `result`,
    and by the search's own threshold where it needs more bands. What `result` could not determine
    stays not determined."""
    if candidate.status == "failed":
        return result
    if result.status == "failed":
        return candidate
    if clearly_better(request, result, candidate, _band_parameters(request)) is not candidate:
        return result
    grid, own = _nested(result), _nested(candidate)
    if grid is not None and own is not None and len(own.bands_kept) > len(grid.bands_kept):
        if grid_score(result) - grid_score(candidate) <= own.chi2_threshold:
            return result
    statuses: dict[str, ParameterStatus] = dict(candidate.parameter_status)
    statuses.update({n: s for n, s in result.parameter_status.items() if s == "not_determined"})
    uncertain = candidate.status == "converged" and "not_determined" in statuses.values()
    return replace(
        candidate,
        status="not_determined" if uncertain else candidate.status,
        parameter_status=statuses,
    )


def with_grid_of(fit: FitResult, searched: FitResult) -> FitResult:
    """`fit`, made from the result `searched` with the same bands, with the grid report of that
    search, its windows widened to where `fit` ended."""
    diagnostics, grid = fit.diagnostics, _nested(searched)
    if diagnostics is None or diagnostics.engine is None or grid is None:
        return fit
    window = {
        name: (min(low, fit.parameters[name]), max(high, fit.parameters[name]))
        for name, (low, high) in grid.window.items()
    }
    nested = replace(grid, chi2_chosen=grid_score(fit), window=window)
    engine = replace(diagnostics.engine, nested=nested)
    return replace(fit, diagnostics=replace(diagnostics, engine=engine))


def _band_parameters(request: FitRequest) -> int:
    """Those a nested fit finds from S (+ R_H): offsets and mass ratios, with m₁ and the filling."""
    assert request.band_structure is not None
    return 2 * len(request.band_structure.types)


def _nested(result: FitResult) -> NestedGrid | None:
    engine = None if result.diagnostics is None else result.diagnostics.engine
    return None if engine is None else engine.nested


def _with_both_windows(result: FitResult, other: FitResult) -> FitResult:
    """`result` with the χ² windows of its bands widened to those of a fit that ties with it."""
    diagnostics, own, more = result.diagnostics, _nested(result), _nested(other)
    if diagnostics is None or diagnostics.engine is None or own is None or more is None:
        return result
    window: dict[str, Range] = {**more.window, **own.window}
    opened: dict[str, tuple[bool, bool]] = {**more.window_open, **own.window_open}
    for name in set(own.window) & set(more.window):
        (a, b), (c, d) = own.window[name], more.window[name]
        (open_a, open_b), (open_c, open_d) = own.window_open[name], more.window_open[name]
        window[name] = min(a, c), max(b, d)
        opened[name] = open_a if a <= c else open_c, open_b if b >= d else open_d
    engine = replace(diagnostics.engine, nested=replace(own, window=window, window_open=opened))
    return replace(result, diagnostics=replace(diagnostics, engine=engine))


def better_of_types(
    request: FitRequest, fits: Mapping[CarrierType, FitResult], of_s: CarrierType
) -> FitResult:
    """The better of a fit with each carrier type, `of_s` being the one S shows."""
    other: CarrierType = "p" if of_s == "n" else "n"
    # The comparison reads the types from the sign of n − p, which rounding sets at n = p.
    first, second = (
        replace(fits[kind], net_electron_density_per_m3=1.0 if kind == "n" else -1.0)
        for kind in (of_s, other)
    )
    chosen = better_type(request, first, second, other, _band_parameters(request))
    if chosen.net_electron_density_per_m3 is None:
        # Neither type is preferred.
        rival = second if chosen.parameters == first.parameters else first
        chosen = _with_both_windows(chosen, rival)
    return replace(chosen, net_electron_density_per_m3=None)

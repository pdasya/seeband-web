"""An explicit DPB fit for both carrier types, where the sign of S may name the wrong one.

With VB + CB and no carrier type chosen, a fit in μ(300 K) takes the type from the sign of S in its
coolest lobe. A gap that opens with temperature (α > 0) can be closed or overlapped there, and in
overlapping bands the lighter carriers can set the sign of S against the net doping: in 150
synthetic samples whose edges cross within 100–800 K the sign named the wrong type in 19, with
α < 0 in none of 300. So with α > 0 the fit runs for the type S names and then for the other, and
χ² decides as it does within the fit: that of all data in a joint fit; with the bands from S, that
of S (+ R_H) and then, where it ties, that of all data. Within the χ² window of both the data do
not tell the types apart: what differs is not determined, and the other solution is reported.
"""

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import replace

from seeband_core.carrier_type import carrier_type_from_measurements
from seeband_core.engine_search import ALTERNATIVE_DELTA_CHI2, DEFAULT_BUDGET_S
from seeband_core.math_module import NoFiniteChemicalPotentialError
from seeband_core.model_interface import (
    CarrierType,
    FitAlternative,
    FitRequest,
    FitResult,
    FitStatus,
    IterationCallback,
    IterationUpdate,
    ParameterStatus,
)
from seeband_core.nested_grid import grid_score, points_of

# The first fit's share of the time limit; the second has what is left, so that both stay within it.
_FIRST_SHARE = 2 / 3
# A nested fit limits each grid point, not the whole. Past this time in all, in s, the second one
# is dropped, as the server ends a fit at 300 s and would lose both.
NESTED_LIMIT_S = 120.0
_FINISHED: tuple[FitStatus, ...] = ("converged", "not_determined")


class OutOfTimeError(Exception):
    """The second nested fit has used up the time for both."""


def sign_may_mislead(request: FitRequest) -> bool:
    """Whether the fit would read the type from S in bands that may overlap where S is read."""
    bands = request.explicit_bands
    return (
        bands is not None
        and bands.band_configuration == "vb_cb"
        and bands.uses_chemical_potential
        and bands.carrier_type is None
        and bands.band_offset_slope_ev_per_k > 0
        and request.algorithm == "fit-engine-v1"
        and "mu_300_k" not in request.held
    )


def type_is_fitted_twice(request: FitRequest) -> bool:
    """Whether this may be one of the two fits of `fit_both_types`: the second names its type, as
    does a request whose user chose one."""
    bands = request.explicit_bands
    return bands is not None and sign_may_mislead(
        replace(request, explicit_bands=replace(bands, carrier_type=None))
    )


def fit_both_types(
    request: FitRequest,
    fit: Callable[[FitRequest, IterationCallback | None], FitResult],
    on_iteration: IterationCallback | None,
) -> FitResult:
    """The better of the fit as asked, whose type S names, and the fit for the other type."""
    feed = _Feed(on_iteration)
    result = _better(request, fit, feed)
    feed.result(result)
    return result


def _better(
    request: FitRequest,
    fit: Callable[[FitRequest, IterationCallback | None], FitResult],
    feed: "_Feed",
) -> FitResult:
    nested = request.band_parameters_from == "nested"
    budget = DEFAULT_BUDGET_S if request.budget_s is None else request.budget_s
    first = fit(
        request if nested else replace(request, budget_s=_FIRST_SHARE * budget), feed.step()
    )
    named = carrier_type_from_measurements(request)
    if named is None:
        # No type was read from S.
        return first
    other: CarrierType = "p" if named == "n" else "n"
    if not nested and _type_of(first) == other:
        # The fit dropped the type S names, and searched both.
        return first
    assert request.explicit_bands is not None
    asked = replace(
        request,
        explicit_bands=replace(request.explicit_bands, carrier_type=other),
        budget_s=request.budget_s if nested else max(budget - feed.elapsed(), 0.05 * budget),
    )
    limit = NESTED_LIMIT_S if nested and request.wall_clock_limits else None
    if limit is not None:
        # The last steps of the first fit, which have limits of their own, take no time from the
        # second.
        limit += feed.last_steps_s()
    if limit is not None and feed.elapsed() > limit:
        return not_compared(first, other)
    try:
        second = fit(asked, feed.step(limit))
    except OutOfTimeError:
        return not_compared(first, other)
    except NoFiniteChemicalPotentialError:
        # Bounds that leave the other type out are no fault of the request.
        return _noted(first, f"carrier type {other} is outside the bounds")
    return better_type(request, first, second, other)


def better_type(
    request: FitRequest,
    first: FitResult,
    second: FitResult,
    other: CarrierType,
    band_parameters: int = 4,
) -> FitResult:
    """`first`, of the type S names, or `second`, of the `other` one: the better by χ², and a tie
    not determined. `band_parameters` are those a nested fit finds from S (+ R_H): for one band
    beside the first its offset and mass ratio, with m₁ and the filling."""
    if second.status == "failed":
        return not_compared(first, other, "had no result")
    if first.status == "failed":
        return _noted(second, f"carrier type {other}: the fit for the one S names had no result")
    chosen = clearly_better(request, first, second, band_parameters)
    if chosen is not None:
        if chosen is first and second.status not in _FINISHED:
            return not_compared(first, other)
        kept = "worse" if chosen is first else "better, against the sign of S"
        return _noted(chosen, f"carrier type {other} fitted too: {kept}")
    if _type_of(first) == _type_of(second):
        # One solution, found twice.
        return min((first, second), key=lambda r: (r.status not in _FINISHED, chi2_of_all_data(r)))
    if first.status not in _FINISHED and second.status in _FINISHED:
        return _undecided(second, first, "p" if other == "n" else "n")
    return _undecided(first, second, other)


def clearly_better(
    request: FitRequest, first: FitResult, second: FitResult, band_parameters: int
) -> FitResult | None:
    """The fit whose χ² is lower by more than the window: that of S (+ R_H), else of all data."""
    for score, dof in _scores(request, first, second, band_parameters):
        window = ALTERNATIVE_DELTA_CHI2 * max(1.0, min(score) / max(dof, 1))
        if abs(score[0] - score[1]) > window:
            return first if score[0] < score[1] else second
    return None


def _scores(
    request: FitRequest, first: FitResult, second: FitResult, band_parameters: int
) -> list[tuple[tuple[float, float], int]]:
    """The χ² of both fits, with its degrees of freedom, in the order they decide."""
    engines = [r.diagnostics.engine if r.diagnostics else None for r in (first, second)]
    dof = 1 if engines[0] is None else engines[0].dof
    of_all_data = ((chi2_of_all_data(first), chi2_of_all_data(second)), dof)
    if any(e is None or e.band_parameters_from == "joint" for e in engines):
        return [of_all_data]
    # As the nested fit counts them.
    band_dof = points_of(request, ("seebeck", "hall")) - band_parameters
    return [((grid_score(first), grid_score(second)), band_dof), of_all_data]


def chi2_of_all_data(result: FitResult) -> float:
    engine = None if result.diagnostics is None else result.diagnostics.engine
    return math.inf if engine is None else engine.chi2


def _type_of(result: FitResult) -> CarrierType | None:
    density = result.net_electron_density_per_m3
    return None if not density else ("n" if density > 0 else "p")


def not_compared(
    first: FitResult,
    other: CarrierType,
    reason: str = "did not finish",
    basis: str = "the type rests on the sign of S",
) -> FitResult:
    note = f"The fit for carrier type {other} {reason}, so {basis}"
    return _noted(
        replace(first, message=f"{first.message}. {note}" if first.message else note),
        f"the fit for carrier type {other} {reason}",
    )


def _undecided(first: FitResult, second: FitResult, other: CarrierType) -> FitResult:
    """`first` with the parameters that differ in `second` not determined, and `second` kept as an
    alternative."""
    varies = tuple(
        name
        for name in first.parameters
        if name == "mu_300_k" or _differs(name, first, second) and name not in first.held
    )
    statuses: dict[str, ParameterStatus] = dict(first.parameter_status)
    statuses.update({name: "not_determined" for name in varies})
    errors = {n: e for n, e in first.parameter_errors.items() if n not in varies}
    diagnostics = first.diagnostics
    if diagnostics is not None and diagnostics.engine is not None:
        engine = diagnostics.engine
        spans = dict(engine.span_between_minima)
        for name in varies:
            ends = (first.parameters[name], second.parameters[name], *spans.get(name, ()))
            spans[name] = (min(ends), max(ends))
        engine = replace(
            engine,
            alternatives=(
                *engine.alternatives,
                FitAlternative(
                    second.parameters,
                    chi2_of_all_data(second),
                    "converged" if second.status in _FINISHED else second.status,
                    f"type {other}",
                ),
            ),
            varies_between_minima=tuple(dict.fromkeys((*engine.varies_between_minima, *varies))),
            span_between_minima=spans,
            # A profile follows one solution only, so it would leave the other out.
            profiles={n: p for n, p in engine.profiles.items() if n not in varies},
        )
        diagnostics = replace(
            diagnostics,
            engine=engine,
            unidentified=tuple(dict.fromkeys((*diagnostics.unidentified, *varies))),
        )
    note = f"The data do not tell the carrier types apart: type {other} fits as well"
    return replace(
        first,
        status="not_determined" if first.status in _FINISHED else first.status,
        message=f"{first.message}. {note}" if first.message else note,
        parameter_errors=errors,
        parameter_status=statuses,
        net_electron_density_per_m3=None,
        diagnostics=diagnostics,
    )


def _differs(name: str, first: FitResult, second: FitResult) -> bool:
    """By more than twice the standard error, or by more than 10 % where none is known."""
    a, b = first.parameters[name], second.parameters[name]
    error = first.parameter_errors.get(name)
    return abs(a - b) > (0.1 * max(abs(a), abs(b)) if error is None else 2.0 * error)


def _noted(result: FitResult, note: str) -> FitResult:
    if result.diagnostics is None:
        return result
    termination = f"{result.diagnostics.termination}; {note}"
    return replace(result, diagnostics=replace(result.diagnostics, termination=termination))


# The starts of a nested fit's updates that name no new fit.
_PROGRESS_ONLY = ("refining ", "range ")
# The updates of a nested fit's last steps, which have time limits of their own: refining a cut
# layout again, and the check of the ranges.
REFINING_LEAD = "refining lead "
_LAST_STEPS = (REFINING_LEAD, "range ")


class _Feed:
    """The updates of both fits as one run: iterations count on, and one result ends it."""

    def __init__(self, callback: IterationCallback | None) -> None:
        self.callback = callback
        self.began = time.monotonic()
        self.iteration = 0
        self._last_steps_began: float | None = None

    def step(self, limit_s: float | None = None) -> IterationCallback | None:
        """The callback for one fit, which ends that fit once both have taken `limit_s`."""
        callback, offset = self.callback, self.iteration
        self._last_steps_began = None

        def forward(update: IterationUpdate) -> None:
            # A fit past its search is let finish: what it says of its progress there does not
            # decide whether the types are compared.
            searching = not (update.start or "").startswith(_PROGRESS_ONLY)
            if (update.start or "").startswith(_LAST_STEPS) and self._last_steps_began is None:
                self._last_steps_began = time.monotonic()
            if limit_s is not None and searching and self.elapsed() > limit_s:
                raise OutOfTimeError
            if callback is None or update.stage == "result":
                return
            self.iteration = offset + update.iteration
            callback(
                replace(
                    update,
                    iteration=self.iteration,
                    elapsed_s=None if update.elapsed_s is None else self.elapsed(),
                )
            )

        return forward

    def last_steps_s(self) -> float:
        """How long the last steps of the fit that has just ended took."""
        return 0.0 if self._last_steps_began is None else time.monotonic() - self._last_steps_began

    def result(self, result: FitResult) -> None:
        if self.callback is None or result.status == "failed":
            return
        engine = None if result.diagnostics is None else result.diagnostics.engine
        parameters: Mapping[str, float] = result.parameters
        self.callback(
            IterationUpdate(
                self.iteration,
                dict(parameters),
                chi2=None if engine is None else engine.chi2,
                stage="result",
                elapsed_s=self.elapsed(),
            )
        )

    def elapsed(self) -> float:
        return time.monotonic() - self.began

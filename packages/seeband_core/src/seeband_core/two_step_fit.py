"""Two-step fits on `fit-engine-v1`: S sets the bands, the other quantities the scattering.

Desktop SeeBand fits S + ρ (+ R_H) in this order: S is far less sensitive to the sample's
microstructure than ρ. One pass, no alternation: alternating with the weights free drifts along the
trade-off between a band's distance and its weight. The S step holds every band scattering alike
(`equal_weights`), or as nearly alike as the user's bounds allow. Ionized impurities keep their
started channel factors instead, so their band parameters are conditional on those; bᵢ = Mᵢ² (#247)
has not been chosen by a physicist.

Where S cannot tell band solutions apart within the engine's Δχ² window, the second step runs from
the best and up to `TIE_CANDIDATES` − 1 alternatives, and ρ (and R_H) choose: on n-PbTe, S fits a
band overlap with a heavy valence band and the one-band solution about equally.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from seeband_core import grain_boundary
from seeband_core.engine_result import PROFILE_BUDGET_S, EngineFit
from seeband_core.engine_search import DEFAULT_BUDGET_S
from seeband_core.model_interface import (
    Bounds,
    EngineReport,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    ParameterStatus,
    ProfileRange,
    Quantity,
)

# The fit modes of each model that a two-step fit applies to: S with ρ, and S with ρ and R_H.
TWO_STEP_MODES = (
    "spb_s_rho",
    "spb_s_rho_rh",
    "dpb_s_rho",
    "dpb_s_rho_rh",
    "tpb_s_rho",
    "tpb_s_rho_rh",
    "skb_s_rho",
    "skb_s_rho_rh",
    "kpb_s_rho",
    "kpb_s_rho_rh",
)
# The band parameters S sets, by model (the prefix of the fit mode's id). Explicit DPB names its
# parameters as `explicit_transport` does.
_BAND_PARAMETERS = {
    "spb": ("fermi_energy", "mu_300_k"),
    "dpb": ("mass_ratio", "band_offset_k", "fermi_energy", "mu_300_k"),
    "tpb": (
        "fermi_energy",
        "mu_300_k",
        "b2.edge_offset_k",
        "b3.edge_offset_k",
        "b2.mass_ratio",
        "b3.mass_ratio",
    ),
    "skb": ("fermi_energy", "mu_300_k", "kane_gap_ev"),
    "kpb": ("fermi_energy", "mu_300_k", "b2.edge_offset_k", "b2.mass_ratio", "kane_gap_ev"),
}
# The scattering of the S step, every band alike, for every law but ionized impurities. With one
# band (SPB, SKB) the scattering does not enter S at all. DPB: B = G = 1 and, for acPhDis, C = D;
# TPB and Kane + parabolic: bᵢ = 1 and, for acPhDis, equal crossovers rᵢ. Equal crossovers cancel
# between the bands; their common value does not enter S.
_EQUAL_WEIGHTS = {
    "spb": {},
    "dpb": {"B": 1.0, "G": 1.0, "C": 1.0, "D": 1.0},
    "tpb": {
        "b2.weight": 1.0,
        "b3.weight": 1.0,
        "b1.crossover_ratio": 1.0,
        "b2.crossover_ratio": 1.0,
        "b3.crossover_ratio": 1.0,
    },
    "skb": {},
    "kpb": {"b2.weight": 1.0},
}
# Crossover ratios that scatter alike at a common value: where the user holds one, the others of
# its group take its value in the S step.
_CROSSOVER_GROUPS = (
    ("C", "D"),
    ("b1.crossover_ratio", "b2.crossover_ratio", "b3.crossover_ratio"),
)
TWO_STEP_REFUSAL = (
    "Band parameters from S alone need an S + ρ or S + ρ + R_H fit on fit-engine-v1, in the"
    " explicit parameterization for DPB"
)
# The share of the budget the S step may use.
SEEBECK_STEP_SHARE = 0.3
# How a band offset's χ² profile says it found a lower χ² than the fit (`EngineFit.run`).
_MISSED_MINIMUM = "The scan of a band offset found a lower χ²"
# Where the time budget left the band offsets' ranges unscanned or cut short.
_PROFILES_MISSING = "The time budget cut the scan of the band offsets' ranges short"
# How many of the S step's equally good band solutions the second step tries (`fit_in_two_steps`).
TIE_CANDIDATES = 3
# The most time the refit of S at a chosen minimum other than the best may take, in s.
TIE_REFIT_S = 10.0
# A band value the refit of S moves by more than this, relative (or absolute below 1), is reported
# not determined: the second step was fitted at the value before that move.
_TIE_DRIFT = 1e-3
# Said where ρ (and R_H) chose the bands among S solutions S could not tell apart.
_TIE_CHOSEN = (
    "S fits several band solutions about equally well; ρ and R_H chose one that is not the best of"
    " S"
)
# Worse statuses first: a two-step fit has the worse of its steps' statuses.
_STATUS_ORDER = (
    "failed",
    "stopped",
    "budget_reached",
    "iteration_limit",
    "stalled",
    "not_determined",
    "converged",
)


@dataclass(frozen=True)
class StepOptions:
    """How a model runs one step of a two-step fit: the quantities it fits (None for all of the
    mode's), whether it reports the band offsets' χ² profiles and runs its subset fits
    (`EngineFit.profile_offsets`, `use_subsets`), and extra starts (`EngineFit.hints`)."""

    quantities: tuple[Quantity, ...] | None = None
    profiles: bool = True
    subsets: bool = True
    hints: tuple[Mapping[str, float], ...] = ()
    # Where the step puts its result's χ² with σ from the data (`EngineFit.score_sink`).
    score_sink: list[float] | None = None

    def apply(self, fit: EngineFit) -> None:
        fit.profile_offsets = self.profiles
        fit.use_subsets = self.subsets
        fit.hints = self.hints
        fit.score_sink = self.score_sink


WHOLE_FIT = StepOptions()
StepFit = Callable[[FitRequest, IterationCallback | None, StepOptions], FitResult]


def two_step_mode(mode_id: str) -> bool:
    return mode_id in TWO_STEP_MODES


def band_parameters(mode_id: str) -> tuple[str, ...]:
    return _BAND_PARAMETERS[mode_id.split("_", 1)[0]]


def equal_weights(mode_id: str, scattering: str | None) -> Mapping[str, float]:
    if scattering == "ionized":
        return {}
    weights = _EQUAL_WEIGHTS[mode_id.split("_", 1)[0]]
    if grain_boundary.has_grain_boundary(scattering):
        # The S step runs without grain boundaries: G = 0 leaves the bulk law alone, so S, not
        # the boundary term, sets the bands. E_b then does not enter, and keeps its start.
        return {**weights, grain_boundary.GB_RATIO: 0.0}
    return weights


def fit_in_two_steps(
    request: FitRequest,
    mode_id: str,
    fitted: Sequence[str],
    step_fit: StepFit,
    joint_fit: Callable[[], FitResult],
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """A fit of S + ρ (+ R_H) in desktop SeeBand's order, in one pass.

    The S step fits the band parameters to S alone with every band scattering alike; the second step
    fits the rest to every quantity with the band parameters held. Where it moves the weights away
    from equal, its S curve differs from the S step's, which the S residuals show. The second step's
    values are conditional on the band parameters; the status is the worse of the two steps'."""

    names = band_parameters(mode_id)
    band = [n for n in names if n in fitted and n not in request.held]
    rest = [n for n in fitted if n not in names and n not in request.held]
    if not band or not rest:
        # Nothing for S to set, or nothing for ρ to set: one fit of every quantity is the fit, so
        # that ρ (and R_H) are never left out of it. It reports itself as joint.
        return joint_fit()
    budget = DEFAULT_BUDGET_S if request.budget_s is None else float(request.budget_s)
    clock = _Clock(budget, time.monotonic())
    relay = _Relay(on_iteration)
    values = dict(request.start)
    equal = _equal_weights_start(request, mode_id, values)
    offsets = [n for n in band if "offset" in n]
    # The profiles take up to `PROFILE_BUDGET_S` after the second step; keep that time for them.
    reserve = min(PROFILE_BUDGET_S, 0.5 * budget) if offsets else 0.0
    s_request = _seebeck_request(request, values, equal, band, rest, budget)
    # The band offsets' χ² profiles (`EngineFit._profile`) report no iterations, so the S step
    # leaves them to the end: the live feed keeps moving through the second step, and only the
    # wait after its result remains, as in a joint fit.
    s_result = step_fit(
        s_request,
        _with_user_values(relay("S:", (0, 0.0)), request, equal),
        StepOptions(quantities=("seebeck",), profiles=False),
    )
    if s_result.status in ("failed", "stopped"):
        return _two_step_result(request, s_result, None, band)

    s_engine = None if s_result.diagnostics is None else s_result.diagnostics.engine
    candidates = _band_candidates(request, s_result, s_engine, band)
    # The refit of S at a minimum other than the best gets its own slice, set aside first.
    refit_s = min(TIE_REFIT_S, 0.1 * budget) if len(candidates) > 1 else 0.0
    other, chosen = _second_steps(
        request, values, band, candidates, step_fit, relay, clock, reserve + refit_s
    )
    notes: list[str] = []
    if chosen > 0 and other.status not in ("failed", "stopped"):
        s_result, s_engine, note = _seebeck_at_choice(
            s_request, s_result, s_engine, candidates[chosen], band, step_fit, relay, clock, reserve
        )
        notes.append(note)
    values |= {n: float(s_result.parameters[n]) for n in band}
    profiles = None
    if other.status not in ("failed", "stopped") and offsets and s_engine is not None:
        profiles = _offset_profiles(
            s_request, s_result, s_engine, chosen, band, step_fit, clock, notes
        )
    return _two_step_result(request, s_result, other, band, profiles, notes)


@dataclass(frozen=True)
class _Clock:
    """A two-step fit's budget, in seconds, and the monotonic time it began."""

    budget: float
    began: float

    def left(self, keep: float = 0.0) -> float:
        return max(self.budget - keep - (time.monotonic() - self.began), 1e-3)

    def elapsed(self) -> float:
        return time.monotonic() - self.began


class _Relay:
    """Forwards each step's iterations as one feed, numbered on from the steps before it."""

    def __init__(self, on_iteration: IterationCallback | None) -> None:
        self.on_iteration = on_iteration
        self.counted = 0  # iterations of the steps before this one

    def __call__(
        self, label: str | None, offset: tuple[int, float], quick: bool = True
    ) -> IterationCallback | None:
        if self.on_iteration is None:
            return None
        callback = self.on_iteration

        def forward(update: IterationUpdate) -> None:
            moved = replace(
                update,
                iteration=offset[0] + update.iteration,
                elapsed_s=None if update.elapsed_s is None else offset[1] + update.elapsed_s,
            )
            self.counted = max(self.counted, moved.iteration)
            if label is not None:
                moved = replace(moved, start=f"{label}{update.start}")
                if quick:
                    moved = replace(moved, stage="quick")
            callback(moved)

        return forward


def _with_user_values(
    on_iteration: IterationCallback | None, request: FitRequest, equal: Mapping[str, float]
) -> IterationCallback | None:
    """The S step's feed with the start values in place of the equal weights that lie outside the
    user's bounds, as G = 0 does: S is fitted with it, but nothing has been fitted for G yet."""
    outside = {
        n: float(request.start[n])
        for n, v in equal.items()
        if n in request.bounds and not request.bounds[n].lower <= v <= request.bounds[n].upper
    }
    if on_iteration is None or not outside:
        return on_iteration
    return lambda update: on_iteration(
        replace(update, parameters=dict(update.parameters) | outside)
    )


def _equal_weights_start(
    request: FitRequest, mode_id: str, values: Mapping[str, float]
) -> dict[str, float]:
    """The S step's equal weights. Weights the user holds keep their value in both steps; a held
    crossover sets its group's. Where the user's bounds leave out an equal weight, the nearest one
    they allow; for crossovers, S depends on their being equal and not on the value, so the nearest
    one that the bounds of all fitted ones allow, if there is one. A held one may be a band the
    search put out of reach, so the fitted ones agree among themselves first."""
    equal = {
        n: v
        for n, v in equal_weights(mode_id, request.scattering).items()
        if n in values and n not in request.held
    }
    for group in _CROSSOVER_GROUPS:
        held = [n for n in group if n in request.held and n in values]
        for n in group:
            if held and n in equal:
                equal[n] = float(values[held[0]])
        limits = [request.bounds[n] for n in group if n in equal and n in request.bounds]
        if limits:
            # Sorted: where the bounds share no value, one between them, clipped to each below.
            low, high = sorted((max(b.lower for b in limits), min(b.upper for b in limits)))
            equal |= {n: min(max(equal[n], low), high) for n in group if n in equal}
    for n in equal:
        # G = 0 is no value of G: it switches grain boundaries off.
        if n in request.bounds and n != grain_boundary.GB_RATIO:
            equal[n] = min(max(equal[n], request.bounds[n].lower), request.bounds[n].upper)
    return equal


def _seebeck_request(
    request: FitRequest,
    values: Mapping[str, float],
    equal: Mapping[str, float],
    band: Sequence[str],
    rest: Sequence[str],
    budget: float,
) -> FitRequest:
    """The S step: the band parameters on S alone, every other one held at equal scattering."""
    return replace(
        request,
        start=dict(values) | dict(equal),
        held=frozenset(request.held | set(rest)),
        # Held parameters keep the request's bounds, which their start values are checked
        # against (the mode's defaults otherwise: a start inside wider bounds the user set failed).
        # G = 0 switches grain boundaries off; it lies below G's search bounds, held here.
        bounds=dict(request.bounds)
        | (
            {grain_boundary.GB_RATIO: Bounds(0.0, grain_boundary.RATIO_BOUNDS[1])}
            if grain_boundary.GB_RATIO in equal
            else {}
        ),
        # The error maps stay whole: the engine checks them against the mode's quantities and uses
        # only those it is given data for.
        measured_points=_only_seebeck(request.measured_points),
        budget_s=max(SEEBECK_STEP_SHARE * budget, 1e-3),
        band_parameters_from="joint",
    )


def _band_candidates(
    request: FitRequest,
    s_result: FitResult,
    s_engine: EngineReport | None,
    band: Sequence[str],
) -> list[Mapping[str, float]]:
    """The band solutions the second step starts from.

    S sets the bands; where S cannot tell band solutions apart (the S step's refined alternatives,
    within its Δχ² window), the second step runs from each of the best few and ρ (and R_H) choose
    by the χ² of every quantity, with σ from the data for all of them
    (`EngineFit.chi2_on_data_sigma`), not from each fit's own curves."""
    candidates: list[Mapping[str, float]] = [s_result.parameters]
    if s_engine is not None:
        t_max = max(float(max(m.temperature_k)) for m in request.measurements.values())
        found_alternatives = [
            a.parameters
            for a in s_engine.alternatives
            # A refined minimum: a coarse witness (`not_refined`) or a point the budget cut is not
            # one. `stalled` and `not_determined` are kept: a one-band minimum is flat along the
            # band out of reach, which the refit at a chosen minimum reports.
            if a.status not in ("not_refined", "budget_reached")
            and all(n in a.parameters for n in band)
        ]
        for a in found_alternatives:
            if len(candidates) < TIE_CANDIDATES and all(
                _another_band_solution(a, c, band, t_max) for c in candidates
            ):
                candidates.append(a)
    return candidates


def _second_steps(
    request: FitRequest,
    values: Mapping[str, float],
    band: Sequence[str],
    candidates: Sequence[Mapping[str, float]],
    step_fit: StepFit,
    relay: _Relay,
    clock: _Clock,
    kept_s: float,
) -> tuple[FitResult, int]:
    """The second step from each candidate, with `kept_s` of the budget left over; the chosen
    one, by the χ² of every quantity, and its index."""
    other: FitResult | None = None
    best_score = float("inf")
    chosen = 0
    for i, candidate in enumerate(candidates):
        tried = dict(values) | {n: float(candidate[n]) for n in band}
        scores: list[float] = []
        attempt = step_fit(
            replace(
                request,
                start=tried,
                held=frozenset(request.held | set(band)),
                # The band parameters keep the request's bounds although held: without them the
                # held S-step values are checked against the mode's default bounds, and a fit
                # whose S step went past those (with wider bounds the user set) failed.
                bounds=dict(request.bounds),
                budget_s=max(clock.left(kept_s) / (len(candidates) - i), 1e-3),
                band_parameters_from="joint",
            ),
            relay(
                None if i == 0 else f"S tie {i + 1}:",
                (relay.counted, clock.elapsed()),
                quick=False,
            ),
            StepOptions(score_sink=scores) if len(candidates) > 1 else WHOLE_FIT,
        )
        score = scores[-1] if scores and attempt.status not in ("failed", "stopped") else None
        if score is None:
            score = 0.0 if len(candidates) == 1 else float("inf")
        if other is None or score < best_score:
            other, chosen, best_score = attempt, i, score
        if attempt.status in ("failed", "stopped"):
            # A stop or failure ends the fit, as in a single second step.
            other, chosen = attempt, i
            break
    assert other is not None
    return other, chosen


def _seebeck_at_choice(
    s_request: FitRequest,
    s_result: FitResult,
    s_engine: EngineReport | None,
    candidate: Mapping[str, float],
    band: Sequence[str],
    step_fit: StepFit,
    relay: _Relay,
    clock: _Clock,
    reserve: float,
) -> tuple[FitResult, EngineReport | None, str]:
    """The S step's result at the minimum ρ chose over the best of S, its engine report and the
    note that says so."""
    best_s_chi2 = None if s_engine is None else s_engine.chi2
    # The S step's own result at the chosen minimum, for its status and errors: a refit from
    # it with no other starts, which ends there within the engine's tolerance.
    refit = step_fit(
        replace(
            s_request,
            start=dict(s_request.start) | {n: float(candidate[n]) for n in band},
            starts=0,
            budget_s=max(min(clock.left(reserve), TIE_REFIT_S), 1e-3),
        ),
        relay("S refit:", (relay.counted, clock.elapsed())),
        StepOptions(quantities=("seebeck",), subsets=False, profiles=False),
    )
    if refit.status in ("failed", "stopped"):
        # No S result at the chosen minimum: its band values are the result, and nothing
        # says how well S determines them.
        unknown: dict[str, ParameterStatus] = {n: "not_determined" for n in band}
        refit = replace(
            s_result,
            parameter_status=unknown
            | {n: v for n, v in s_result.parameter_status.items() if n not in band},
            parameter_errors={n: e for n, e in s_result.parameter_errors.items() if n not in band},
        )
    # The second step was fitted at the chosen minimum itself, so its band values are the
    # result. A band parameter the refit moved off it lies along a flat direction of S: its
    # error does not describe the value reported, so it is not determined.
    parameter_status = dict(refit.parameter_status)
    for n in band:
        value, moved = float(candidate[n]), float(refit.parameters[n])
        if abs(moved - value) > _TIE_DRIFT * max(abs(value), 1.0):
            parameter_status[n] = "not_determined"
    s_result = replace(
        refit,
        parameters=dict(refit.parameters) | {n: float(candidate[n]) for n in band},
        parameter_status=parameter_status,
    )
    s_engine = None if s_result.diagnostics is None else s_result.diagnostics.engine
    given_up = (
        ""
        if best_s_chi2 is None or s_engine is None
        else f" (S χ² {s_engine.chi2:.3g} against {best_s_chi2:.3g})"
    )
    return s_result, s_engine, _TIE_CHOSEN + given_up


def _offset_profiles(
    s_request: FitRequest,
    s_result: FitResult,
    s_engine: EngineReport,
    chosen: int,
    band: Sequence[str],
    step_fit: StepFit,
    clock: _Clock,
    notes: list[str],
) -> Mapping[str, ProfileRange] | None:
    """The band offsets' χ² profiles, adding to `notes` where they are missing or found a lower χ².

    They come from a silent refit of S at the S step's solution with its other minima as starts,
    so that they enter the ranges. Where ρ chose another S minimum, those passed over are not
    starts: the refit would return to the best of S."""
    profiles = None
    alternatives = tuple(dict(a.parameters) for a in s_engine.alternatives) if chosen == 0 else ()
    profiled = step_fit(
        replace(
            s_request,
            start=dict(s_request.start) | {n: float(s_result.parameters[n]) for n in band},
            starts=0,
            budget_s=clock.left(),
        ),
        None,
        StepOptions(quantities=("seebeck",), subsets=False, hints=alternatives),
    )
    found = None if profiled.diagnostics is None else profiled.diagnostics.engine
    if found is None or profiled.status == "budget_reached":
        # Said, so that no range shown does not read as offsets the data pin down.
        notes.append(_PROFILES_MISSING)
    if found is not None:
        profiles = found.profiles
    if found is not None and chosen == 0:
        # A scan or refit that found a lower χ² says so, as in a one-step fit. Where ρ chose
        # another S minimum, the lower S χ² is the one it passed over, which the tie note gives.
        notes += [m for m in (profiled.message or "").split(". ") if m.startswith(_MISSED_MINIMUM)]
        if not any(n.startswith(_MISSED_MINIMUM) for n in notes) and found.chi2 < (
            s_engine.chi2 - 1e-6 * (1.0 + s_engine.chi2)
        ):
            notes.append(_MISSED_MINIMUM + " than the fit: a better minimum exists")
    return profiles


def _another_band_solution(
    values: Mapping[str, float], best: Mapping[str, float], band: Sequence[str], t_max: float
) -> bool:
    """Whether `values` puts a band parameter elsewhere than `best`: an energy (in K) by more than
    a tenth of its value or of T_max, whichever is larger, as the engine counts minima apart, any
    other by more than a tenth of its value. A minimum that differs only in the parameters S
    leaves to the second step is the same band solution."""
    for n in band:
        a, b = float(values[n]), float(best[n])
        energy = "energy" in n or "offset" in n or n == "mu_300_k"
        if abs(a - b) > 0.1 * max(abs(b), t_max if energy else 0.0):
            return True
    return False


def _only_seebeck[V](mapping: Mapping[Quantity, V] | None) -> dict[Quantity, V] | None:
    return None if mapping is None else {q: v for q, v in mapping.items() if q == "seebeck"}


def _two_step_result(
    request: FitRequest,
    s_result: FitResult,
    other: FitResult | None,
    band: Sequence[str],
    profiles: Mapping[str, ProfileRange] | None = None,
    notes: Sequence[str] = (),
) -> FitResult:
    """One result from a two-step fit's S step and other step (`fit_in_two_steps`), with the S
    step's band-offset `profiles` and their `notes` where they were computed apart from it."""
    if other is None or other.status in ("failed", "stopped"):
        # A failed or stopped step ends the fit: the start values with what the step reached.
        base = s_result if other is None else other
        parameters = dict(request.start) | (
            dict(base.parameters) if base.status != "failed" else {}
        )
        if other is None and grain_boundary.GB_RATIO in request.start:
            # The S step's G = 0 only switched grain boundaries off for it; keep the start's G.
            parameters[grain_boundary.GB_RATIO] = request.start[grain_boundary.GB_RATIO]
        return replace(base, parameters=parameters, held=tuple(sorted(request.held)))
    statuses = [s_result.status, other.status]
    status = min(statuses, key=lambda s: _STATUS_ORDER.index(s) if s in _STATUS_ORDER else 0)
    parameters = dict(other.parameters) | {n: float(s_result.parameters[n]) for n in band}
    parameter_status = dict(other.parameter_status) | {
        n: s_result.parameter_status[n] for n in band if n in s_result.parameter_status
    }
    errors = {n: e for n, e in other.parameter_errors.items() if n not in band} | {
        n: e for n, e in s_result.parameter_errors.items() if n in band
    }
    at_bounds = tuple(
        dict.fromkeys(
            (
                *(n for n in s_result.at_bounds if n in band),
                *(n for n in other.at_bounds if n not in band),
            )
        )
    )
    diagnostics = other.diagnostics
    first = s_result.diagnostics
    if diagnostics is not None:
        engine = diagnostics.engine
        first_engine = None if first is None else first.engine
        if engine is not None:
            # The band parameters were fitted to S, part of these data: count them in the
            # degrees of freedom. Their spread between minima is the S step's.
            dof = engine.dof - len(band)
            spans = dict(engine.span_between_minima) | {
                n: span
                for n, span in (first_engine.span_between_minima if first_engine else {}).items()
                if n in band
            }
            varies = tuple(
                dict.fromkeys(
                    (
                        *(n for n in engine.varies_between_minima if n not in band),
                        *(
                            n
                            for n in (first_engine.varies_between_minima if first_engine else ())
                            if n in band
                        ),
                    )
                )
            )
            curve = engine.curve_chi2
            engine = replace(
                engine,
                dof=max(dof, 0),
                curve_chi2=None
                if curve is None
                else replace(curve, reduced_chi2=curve.chi2 / dof if dof > 0 else None),
                reduced_chi2=(
                    engine.chi2 / dof if engine.reduced_chi2 is not None and dof > 0 else None
                ),
                span_between_minima=spans,
                varies_between_minima=varies,
                band_parameters_from="seebeck",
                seebeck_step=first_engine,
                profiles=dict(
                    profiles
                    if profiles is not None
                    else (first_engine.profiles if first_engine is not None else {})
                ),
                conditional_on=tuple(band),
            )
        unidentified = tuple(
            dict.fromkeys(
                (
                    *(n for n in (first.unidentified if first else ()) if n in band),
                    *(n for n in diagnostics.unidentified if n not in band),
                )
            )
        )
        diagnostics = replace(
            diagnostics,
            engine=engine,
            unidentified=unidentified,
            termination=f"S step: {first.termination if first else 'none'};"
            f" other step: {diagnostics.termination}",
            stage_consistent=diagnostics.stage_consistent
            and (first is None or first.stage_consistent),
        )
    # The second step holds the band parameters, so its issues read E_K as held: the S step
    # fitted it unless the user held it.
    issues = other.known_issues
    if s_result.status not in ("converged", "not_determined"):
        # The band parameters come from an S step cut short: residuals then say where it
        # stopped, not what the model misses (`fit_warnings.quality_issues`).
        issues = tuple(i for i in issues if not i.startswith("misses_trend_"))
    if "kane_gap_ev" in band:
        from seeband_core.kane_model import with_fitted_gap

        issues = with_fitted_gap(issues, fitted=True)
    messages = [m for m in (s_result.message, other.message, *notes) if m]
    if status == "not_determined" and not messages:
        messages.append("Parameters not uniquely determined")
    return replace(
        other,
        parameters=parameters,
        status=status,
        message=". ".join(dict.fromkeys(part for m in messages for part in m.split(". ") if part))
        or None,
        parameter_errors=errors,
        parameter_status=parameter_status,
        at_bounds=at_bounds,
        known_issues=issues,
        held=tuple(sorted(request.held)),
        diagnostics=diagnostics,
    )


__all__ = [
    "SEEBECK_STEP_SHARE",
    "TWO_STEP_REFUSAL",
    "TWO_STEP_MODES",
    "band_parameters",
    "equal_weights",
    "fit_in_two_steps",
    "two_step_mode",
]

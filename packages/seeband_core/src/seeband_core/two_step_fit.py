"""Two-step fits on `fit-engine-v1`: S sets the bands, the other quantities the scattering.

Desktop SeeBand fits S + ρ (+ R_H) in this order, and the project owner chose it for every band
model (2026-12-11 for DPB, 2026-12-12 for SPB, TPB and the Kane models): S is far less sensitive
to the sample's microstructure than ρ, so S alone sets the band picture, and ρ (and R_H) set the
scattering and normalisation with that picture held. One pass, no alternation: alternating the
steps with the weights free drifts along the trade-off between a band's distance and its weight.

Which parameters are band parameters is each model's (`band_parameters`): the Fermi energy, the
band offsets and mass ratios, and the Kane gap, the parameters that set S at equal scattering.
They exclude the band-1 mass, which only sets n and so R_H, and the amplitudes, weights and
crossovers of scattering. The S step holds the scattering at the S-only modes' default
assumption, every band scattering alike (`equal_weights`), which leaves the weights out of S.
Ionized impurities keep their started channel factors instead, so their band parameters are
conditional on those, as in the S-only mode; equal impurities in isotropic valleys would mean
bᵢ = Mᵢ² (#247), which a physicist has yet to choose for this step. Weights the user holds keep
their value in both steps, and a held crossover sets the others of its group.

Where S cannot tell band solutions apart, the S step's alternatives (its other minima within the
engine's Δχ² window), the second step runs from the best and up to `TIE_CANDIDATES` − 1 of them,
and ρ (and R_H) choose by the χ² of every quantity (project owner, 2026-12-12): on n-PbTe, S fits
a band overlap with a heavy valence band and the one-band solution about equally, and only ρ and
R_H separate them. Where S separates them by more than the window, S alone decides.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from seeband_core import grain_boundary
from seeband_core.fit_engine import DEFAULT_BUDGET_S
from seeband_core.model_interface import (
    Bounds,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    ParameterIdentifiability,
    ParameterStatus,
    ProfileRange,
    Quantity,
)

if TYPE_CHECKING:
    from seeband_core.engine_fit import EngineFit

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
    "spb": ("fermi_energy",),
    "dpb": ("mass_ratio", "band_offset_k", "fermi_energy"),
    "tpb": (
        "fermi_energy",
        "b2.edge_offset_k",
        "b3.edge_offset_k",
        "b2.mass_ratio",
        "b3.mass_ratio",
    ),
    "skb": ("fermi_energy", "kane_gap_ev"),
    "kpb": ("fermi_energy", "b2.edge_offset_k", "b2.mass_ratio", "kane_gap_ev"),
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
# Why a request for a two-step fit is refused.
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

    def apply(self, fit: "EngineFit") -> None:
        fit.profile_offsets = self.profiles
        fit.use_subsets = self.subsets
        fit.hints = self.hints
        fit.score_sink = self.score_sink


# A fit that is not a step of a two-step fit.
WHOLE_FIT = StepOptions()
# One step's fit: the request for the step, its iteration callback and how to run it.
StepFit = Callable[[FitRequest, IterationCallback | None, StepOptions], FitResult]


@dataclass(frozen=True)
class EmptyBandMove:
    """At a band solution with a band no data see (`fit_in_two_steps`): the band parameters the
    second step fits in place of S (`freed`), the other parameters it holds at their start instead
    (`held`), and those whose fitted value then follows the held start (`follows`)."""

    freed: tuple[str, ...] = ()
    held: tuple[str, ...] = ()
    follows: tuple[str, ...] = ()


# At a set of values: what an empty band changes, or nothing (an empty `EmptyBandMove`).
EmptyBand = Callable[[Mapping[str, float]], EmptyBandMove]


def two_step_mode(mode_id: str) -> bool:
    """Whether a fit in `mode_id` can take its band parameters from S alone."""
    return mode_id in TWO_STEP_MODES


def band_parameters(mode_id: str) -> tuple[str, ...]:
    """The parameters that S sets in a two-step fit in `mode_id`."""
    return _BAND_PARAMETERS[mode_id.split("_", 1)[0]]


def equal_weights(mode_id: str, scattering: str | None) -> Mapping[str, float]:
    """The scattering parameters the S step sets so that every band scatters alike."""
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
    empty_band: EmptyBand | None = None,
) -> FitResult:
    """A fit of S + ρ (+ R_H) in desktop SeeBand's order, in one pass.

    The S step fits the band parameters among `fitted` to S alone with the mode's own model and
    every band scattering alike (`equal_weights`), every other parameter held, within
    `SEEBECK_STEP_SHARE` of the budget. The second step fits the other parameters to all of the
    mode's quantities, S included, with the band parameters held, from the request's start; where it
    moves the weights away from equal, the S curve it ends with differs from the S step's, which the
    S residuals show. `joint_fit` is the fit when the user holds every band parameter, or every
    other one, so that no fit leaves ρ (and R_H) out.

    The result has the S step's values, statuses, errors and profiles for the band parameters and
    the second step's for the others, which are conditional on the band parameters
    (`EngineReport.conditional_on`); its status is the worse of the two steps'. The S step reaches
    `on_iteration` as the quick pass, labelled "S:" and carrying every parameter.

    Where a band solution leaves a band empty at μ(T) over the measured temperatures, S sees
    neither that band's mass nor the mass ratio that carries the other band's mass on it, and the
    S step ends the ratio anywhere. `empty_band` names, at that solution, the band parameters the
    second step fits in place of S and the parameters it holds at their start instead, so that the
    data set the occupied band's mass along one direction. Where the band is still unseen at the
    result, the freed and held parameters and those that follow the held start are reported not
    determined (the data fix only combinations of them), unless at a bound; where the second step
    made the band visible, the held start is a condition of the result (`conditional_on`)."""
    from seeband_core.engine_fit import PROFILE_BUDGET_S

    names = band_parameters(mode_id)
    band = [n for n in names if n in fitted and n not in request.held]
    rest = [n for n in fitted if n not in names and n not in request.held]
    if not band or not rest:
        # Nothing for S to set, or nothing for ρ to set: one fit of every quantity is the fit, so
        # that ρ (and R_H) are never left out of it. It reports itself as joint.
        return joint_fit()
    budget = DEFAULT_BUDGET_S if request.budget_s is None else float(request.budget_s)
    began = time.monotonic()
    counted = [0]  # iterations of the steps before this one

    def relay(
        label: str | None, offset: tuple[int, float], quick: bool = True
    ) -> IterationCallback | None:
        if on_iteration is None:
            return None
        callback = on_iteration

        def forward(update: IterationUpdate) -> None:
            moved = replace(
                update,
                iteration=offset[0] + update.iteration,
                elapsed_s=None if update.elapsed_s is None else offset[1] + update.elapsed_s,
            )
            counted[0] = max(counted[0], moved.iteration)
            if label is not None:
                moved = replace(moved, start=f"{label}{update.start}")
                if quick:
                    moved = replace(moved, stage="quick")
            callback(moved)

        return forward

    values = dict(request.start)
    # Weights the user holds keep their value in both steps; a held crossover sets its group's.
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
    offsets = [n for n in band if "offset" in n]
    # The profiles take up to `PROFILE_BUDGET_S` after the second step; keep that time for them.
    reserve = min(PROFILE_BUDGET_S, 0.5 * budget) if offsets else 0.0
    s_request = replace(
        request,
        start=values | equal,
        held=frozenset(request.held | set(rest)),
        bounds={n: b for n, b in request.bounds.items() if n in band}
        # G = 0 switches grain boundaries off; it lies below G's search bounds, held here.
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
    # The band offsets' χ² profiles (`EngineFit._profile`) report no iterations, so the S step
    # leaves them to the end: the live feed keeps moving through the second step, and only the
    # wait after its result remains, as in a joint fit.
    s_result = step_fit(
        s_request, relay("S:", (0, 0.0)), StepOptions(quantities=("seebeck",), profiles=False)
    )
    if s_result.status in ("failed", "stopped"):
        return _two_step_result(request, s_result, None, band)

    def left(keep: float = 0.0) -> float:
        return max(budget - keep - (time.monotonic() - began), 1e-3)

    s_engine = None if s_result.diagnostics is None else s_result.diagnostics.engine
    # S sets the bands; where S cannot tell band solutions apart (the S step's refined
    # alternatives, within its Δχ² window), the second step runs from each of the best few and ρ
    # (and R_H) choose by the χ² of every quantity, with σ from the data for all of them
    # (`EngineFit.chi2_on_data_sigma`), not from each fit's own curves.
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
    # The refit of S at a minimum other than the best gets its own slice, set aside first.
    refit_s = min(TIE_REFIT_S, 0.1 * budget) if len(candidates) > 1 else 0.0
    other: FitResult | None = None
    best_score = float("inf")
    chosen = 0
    # Per candidate: the band parameters its second step fits and the others it holds instead.
    released: list[tuple[list[str], list[str], tuple[str, ...]]] = []
    for i, candidate in enumerate(candidates):
        tried = values | {n: float(candidate[n]) for n in band}
        move = empty_band(tried) if empty_band is not None else EmptyBandMove()
        freed = [n for n in move.freed if n in band]
        kept = [n for n in move.held if n in rest] if freed else []
        released.append((freed, kept, move.held))
        step_held = (set(band) - set(freed)) | set(kept)
        scores: list[float] = []
        attempt = step_fit(
            replace(
                request,
                start=tried,
                held=frozenset(request.held | step_held),
                bounds={n: b for n, b in request.bounds.items() if n not in step_held},
                budget_s=max(left(reserve + refit_s) / (len(candidates) - i), 1e-3),
                band_parameters_from="joint",
            ),
            relay(
                None if i == 0 else f"S tie {i + 1}:",
                (counted[0], time.monotonic() - began),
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
    notes: list[str] = []
    if chosen > 0 and other.status not in ("failed", "stopped"):
        best_s_chi2 = None if s_engine is None else s_engine.chi2
        # The S step's own result at the chosen minimum, for its status and errors: a refit from
        # it with no other starts, which ends there within the engine's tolerance.
        refit = step_fit(
            replace(
                s_request,
                start=dict(s_request.start) | {n: float(candidates[chosen][n]) for n in band},
                starts=0,
                budget_s=max(min(left(reserve), TIE_REFIT_S), 1e-3),
            ),
            relay("S refit:", (counted[0], time.monotonic() - began)),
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
                parameter_errors={
                    n: e for n, e in s_result.parameter_errors.items() if n not in band
                },
            )
        # The second step was fitted at the chosen minimum itself, so its band values are the
        # result. A band parameter the refit moved off it lies along a flat direction of S: its
        # error does not describe the value reported, so it is not determined.
        parameter_status = dict(refit.parameter_status)
        for n in band:
            value, moved = float(candidates[chosen][n]), float(refit.parameters[n])
            if abs(moved - value) > _TIE_DRIFT * max(abs(value), 1.0):
                parameter_status[n] = "not_determined"
        s_result = replace(
            refit,
            parameters=dict(refit.parameters) | {n: float(candidates[chosen][n]) for n in band},
            parameter_status=parameter_status,
        )
        s_engine = None if s_result.diagnostics is None else s_result.diagnostics.engine
        given_up = (
            ""
            if best_s_chi2 is None or s_engine is None
            else f" (S χ² {s_engine.chi2:.3g} against {best_s_chi2:.3g})"
        )
        notes.append(_TIE_CHOSEN + given_up)
    freed, kept, conditions = released[chosen]
    s_band = [n for n in band if n not in freed]
    values |= {n: float(s_result.parameters[n]) for n in s_band}
    profiles = None
    if other.status not in ("failed", "stopped") and offsets and s_engine is not None:
        # The profiles, from a refit of S at the S step's solution with its other minima as starts,
        # so that they enter the ranges: it starts at that minimum, so it ends there within the
        # engine's tolerance, and only its profiles are used. Silent, as its updates would draw
        # the S step's curves over the result.
        # Where ρ chose another S minimum, the S minima it passed over are not starts here: the
        # refit would return to the best of S.
        alternatives = (
            tuple(dict(a.parameters) for a in s_engine.alternatives) if chosen == 0 else ()
        )
        profiled = step_fit(
            replace(
                s_request,
                start=dict(s_request.start) | {n: float(s_result.parameters[n]) for n in band},
                starts=0,
                budget_s=left(),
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
            notes += [
                m for m in (profiled.message or "").split(". ") if m.startswith(_MISSED_MINIMUM)
            ]
            if not any(n.startswith(_MISSED_MINIMUM) for n in notes) and found.chi2 < (
                s_engine.chi2 - 1e-6 * (1.0 + s_engine.chi2)
            ):
                notes.append(_MISSED_MINIMUM + " than the fit: a better minimum exists")
    result = _two_step_result(request, s_result, other, s_band, profiles, notes)
    if freed and empty_band is not None and result.status not in ("failed", "stopped"):
        result = _with_empty_band(result, freed, kept, conditions, empty_band(result.parameters))
    return result


def _with_empty_band(
    result: FitResult,
    freed: Sequence[str],
    kept: Sequence[str],
    conditions: Sequence[str],
    at_result: EmptyBandMove,
) -> FitResult:
    """`result` of a second step that fitted `freed` in place of S with `kept` held at its start.

    Where the band is still unseen at the result and a start was held, the data fix only
    combinations of the freed, held and following parameters: each is not determined, without an
    error (a parameter at a bound stays at_bound, since the bound then limits the combination), and
    the result is not determined. Otherwise the freed parameters keep the second step's statuses,
    conditional on what was held: the user's own hold, or a start the second step made matter."""
    held = [n for n in conditions if n in result.held or n in kept]
    unseen = bool(at_result.freed) and bool(kept)
    engine = None if result.diagnostics is None else result.diagnostics.engine
    if not unseen:
        if engine is None or result.diagnostics is None or not held:
            return result
        engine = replace(
            engine, conditional_on=tuple(dict.fromkeys((*engine.conditional_on, *held)))
        )
        status = dict(result.parameter_status)
        for n in kept:
            status[n] = "not_determined"
        return replace(
            result,
            parameter_status=status,
            diagnostics=replace(result.diagnostics, engine=engine),
        )
    split = list(
        dict.fromkeys((*freed, *kept, *(n for n in at_result.follows if n in result.parameters)))
    )
    split = [n for n in split if n not in result.held]
    status = dict(result.parameter_status)
    for n in split:
        status[n] = "at_bound" if n in result.at_bounds else "not_determined"
    diagnostics = result.diagnostics
    if diagnostics is not None:
        identifiability = diagnostics.identifiability
        if identifiability is not None:
            unseen_entry = ParameterIdentifiability("not_determined", ("band_unseen",))
            identifiability = replace(
                identifiability,
                by_parameter=dict(identifiability.by_parameter)
                | {n: unseen_entry for n in split if n not in result.at_bounds},
            )
        diagnostics = replace(
            diagnostics,
            unidentified=tuple(dict.fromkeys((*diagnostics.unidentified, *split))),
            identifiability=identifiability,
        )
    return replace(
        result,
        status="not_determined" if result.status == "converged" else result.status,
        parameter_status=status,
        parameter_errors={n: e for n, e in result.parameter_errors.items() if n not in split},
        diagnostics=diagnostics,
    )


def _another_band_solution(
    values: Mapping[str, float], best: Mapping[str, float], band: Sequence[str], t_max: float
) -> bool:
    """Whether `values` puts a band parameter elsewhere than `best`: an energy (in K) by more than
    a tenth of its value or of T_max, whichever is larger, as the engine counts minima apart, any
    other by more than a tenth of its value. A minimum that differs only in the parameters S
    leaves to the second step is the same band solution."""
    for n in band:
        a, b = float(values[n]), float(best[n])
        energy = "energy" in n or "offset" in n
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
            engine = replace(
                engine,
                dof=max(dof, 0),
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

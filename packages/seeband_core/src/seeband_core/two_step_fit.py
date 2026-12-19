"""Two-step fits on `fit-engine-v1`: S (and R_H) set the bands, the other quantities the scattering.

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

Where the mode fits R_H and Hall data are loaded, the S step fits S and R_H (project owner,
2026-12-15: masses and gaps come from S and R_H, never from ρ), with band 1's mass free as well,
since at a fitted E_F it scales R_H and leaves S unchanged; the second step refits that mass from
there. With S alone, a heavy band can run to its mass-ratio bound while S still improves; R_H,
which weighs each band by its conductivity squared and so sees the carrier densities, makes such
a band less likely. The equal-weights assumption of the S step then holds for R_H as well, which
weighs it more heavily than S does. Explicit DPB at a fixed net density has no E_F: band 1's mass
then sets S, so it is a band parameter. A band parameter the S step leaves on a bound is reported
not determined, and the fit with it: the data do not bracket it within the bounds.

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
# Band 1's mass, by model: at a fitted E_F it leaves S unchanged and scales R_H. Where R_H is
# fitted, the S step frees it with the band parameters, so that R_H, not a held start mass, takes
# part in choosing the bands; the second step refits it from there with every quantity (at a fitted
# E_F, ρ does not depend on it, its amplitude A does that).
_HALL_MASS = {
    "spb": "band_mass",
    "dpb": "m1",
    "tpb": "b1.mass_me",
    "skb": "band_mass",
    "kpb": "b1.mass_me",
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
# Said where the S step left band parameters on a bound (`_two_step_result`).
_AT_BOUND = "Band parameters on a bound, not determined by {}: "
# Where the bound holds the fit back (`FitDiagnostics.bound_limited`): the data want a value past
# it.
_HELD_BACK = "held back by the bound: {}"
# Where the curves are flat along the parameter at the bound.
_FLAT = "flat at the bound: {}"
# Said where a band offset ends on a bound: the band may not be needed at all.
_OFFSET_AT_BOUND = "A band offset on its bound may mean the band is not needed"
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
    `on_iteration` as the quick pass, labelled "S:" and carrying every parameter."""
    from seeband_core.engine_fit import PROFILE_BUDGET_S

    names = band_parameters(mode_id)
    mass = _HALL_MASS[mode_id.split("_", 1)[0]]
    if "fermi_energy" in names and "fermi_energy" not in fitted and mass in fitted:
        # Explicit DPB at a fixed net density D has no E_F: band 1's mass then sets the Fermi level
        # and so S, which makes it a band parameter, set in the S step and held after it.
        names = (*names, mass)
    band = [n for n in names if n in fitted and n not in request.held]
    rest = [n for n in fitted if n not in names and n not in request.held]
    quantities = structure_quantities(mode_id, request)
    # Where R_H takes part, band 1's mass, which scales R_H and leaves S unchanged at a fitted E_F,
    # is free in the S step too: a held start mass would make R_H judge the bands at an arbitrary
    # carrier density.
    helper = [mass] if "hall" in quantities and mass in rest else []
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
        held=frozenset(request.held | (set(rest) - set(helper))),
        bounds={n: b for n, b in request.bounds.items() if n in band or n in helper}
        # G = 0 switches grain boundaries off; it lies below G's search bounds, held here.
        | (
            {grain_boundary.GB_RATIO: Bounds(0.0, grain_boundary.RATIO_BOUNDS[1])}
            if grain_boundary.GB_RATIO in equal
            else {}
        ),
        # The error maps stay whole: the engine checks them against the mode's quantities and uses
        # only those it is given data for.
        measured_points=_only(request.measured_points, quantities),
        budget_s=max(SEEBECK_STEP_SHARE * budget, 1e-3),
        band_parameters_from="joint",
    )
    # The band offsets' χ² profiles (`EngineFit._profile`) report no iterations, so the S step
    # leaves them to the end: the live feed keeps moving through the second step, and only the
    # wait after its result remains, as in a joint fit.
    s_result = step_fit(
        s_request, relay("S:", (0, 0.0)), StepOptions(quantities=quantities, profiles=False)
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
    for i, candidate in enumerate(candidates):
        # The second step starts band 1's mass where the S step left it, and refits it.
        tried = values | {n: float(candidate[n]) for n in (*band, *helper) if n in candidate}
        scores: list[float] = []
        attempt = step_fit(
            replace(
                request,
                start=tried,
                held=frozenset(request.held | set(band)),
                bounds={n: b for n, b in request.bounds.items() if n not in band},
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
                start=dict(s_request.start)
                | {
                    n: float(candidates[chosen][n])
                    for n in (*band, *helper)
                    if n in candidates[chosen]
                },
                starts=0,
                budget_s=max(min(left(reserve), TIE_REFIT_S), 1e-3),
            ),
            relay("S refit:", (counted[0], time.monotonic() - began)),
            StepOptions(quantities=quantities, subsets=False, profiles=False),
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
    values |= {n: float(s_result.parameters[n]) for n in band}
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
                start=dict(s_request.start)
                | {
                    n: float(s_result.parameters[n])
                    for n in (*band, *helper)
                    if n in s_result.parameters
                },
                starts=0,
                budget_s=left(),
            ),
            None,
            StepOptions(quantities=quantities, subsets=False, hints=alternatives),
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
    return _two_step_result(request, s_result, other, band, profiles, notes, quantities, helper)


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


def structure_quantities(mode_id: str, request: FitRequest) -> tuple[Quantity, ...]:
    """The quantities the S step of a two-step fit in `mode_id` fits: S, and R_H where the mode
    fits R_H and the request has it, unless a nested grid runs the fit (`FitRequest.nested_step`).
    Mass and gap come from S and R_H, never from ρ (project owner, 2026-12-15): R_H sees the
    carrier densities, which S alone leaves free along the trade-off of a heavy band."""
    if mode_id.endswith("_rh") and "hall" in request.measurements and not request.nested_step:
        return ("seebeck", "hall")
    return ("seebeck",)


def _only[V](
    mapping: Mapping[Quantity, V] | None, quantities: Sequence[Quantity]
) -> dict[Quantity, V] | None:
    return None if mapping is None else {q: v for q, v in mapping.items() if q in quantities}


def _two_step_result(
    request: FitRequest,
    s_result: FitResult,
    other: FitResult | None,
    band: Sequence[str],
    profiles: Mapping[str, ProfileRange] | None = None,
    notes: Sequence[str] = (),
    quantities: Sequence[Quantity] = ("seebeck",),
    hall_mass: Sequence[str] = (),
) -> FitResult:
    """One result from a two-step fit's S step and other step (`fit_in_two_steps`), with the S
    step's band-offset `profiles` and their `notes` where they were computed apart from it.
    `quantities` are the S step's, and `hall_mass` band 1's mass where the S step freed it."""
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
    # A band parameter the S step left on a bound is where the search stopped, not a value the
    # data choose: they do not bracket a minimum inside the bounds. It is not determined, and so is
    # the fit, whatever the second step's convergence (parameter convergence is not a band
    # picture). It stays listed at its bound. So is band 1's mass where the S step freed it for
    # R_H (`hall_mass`) and the fit ends with it on a bound.
    # A nested grid's own fits (`FitRequest.nested_step`) take bounds from its cells: the grid
    # judges where its choice lies.
    # Band 1's mass freed for R_H counts where either step left it on a bound: the bands were
    # chosen at the S step's value.
    pinned = (
        []
        if request.nested_step
        else [n for n in band if n in s_result.at_bounds]
        + [
            n
            for n in hall_mass
            if (n in other.at_bounds or n in s_result.at_bounds) and n not in band
        ]
    )
    for n in pinned:
        parameter_status[n] = "not_determined"
        errors.pop(n, None)
    if pinned and status == "converged":
        status = "not_determined"
    if pinned:
        by = "S and R_H" if "hall" in quantities else "S"
        limited = set(s_result.diagnostics.bound_limited if s_result.diagnostics else ()) | set(
            other.diagnostics.bound_limited if other.diagnostics else ()
        )
        kinds = [
            text.format(", ".join(names))
            for text, names in (
                (_HELD_BACK, [n for n in pinned if n in limited]),
                (_FLAT, [n for n in pinned if n not in limited]),
            )
            if names
        ]
        notes = (*notes, _AT_BOUND.format(by) + "; ".join(kinds))
        if any("offset" in n for n in pinned):
            notes = (*notes, _OFFSET_AT_BOUND)
        at_bounds = tuple(dict.fromkeys((*at_bounds, *pinned)))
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
                    *pinned,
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

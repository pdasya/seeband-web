"""A band model's fit on `fit-engine-v1`, from the engine's outcome to a `FitResult`.

A converged fit reports `not_determined` for a parameter that is rank-deficient, has a relative
error above 100 %, differs at another minimum, is a free E_F on an exact in-gap plateau, or is a
free band offset past 15 k_B·T_max on the empty side of E_F, or of μ(T), whose band, moved
100 k_B·T_max further out, raises χ² by less than max(1, χ²/ν). Errors are at least the stated ones,
scaled up by χ²/n of each quantity.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import isfinite

import numpy as np

from seeband_core.engine_search import (
    ALTERNATIVE_DELTA_CHI2,
    BOUND_LIMITED_DELTA_CHI2,
    DEFAULT_BUDGET_S,
    DEFAULT_SEED,
    DEFAULT_STARTS,
    RELATIVE_FLOOR_FRACTION,
    EngineOptions,
    EngineOutcome,
    FitProblem,
    OutsideDomain,
    Progress,
    Solution,
    error_model,
    log_scaled,
    refine_held,
    runs_test,
    to_unit_coordinate,
)
from seeband_core.engine_search import run as run_engine
from seeband_core.fit_warnings import quality_issues
from seeband_core.identifiability import assess, scaled_rise
from seeband_core.model_interface import (
    QUANTITY_UNITS,
    Bounds,
    CurveChi2,
    EngineReport,
    FitAlgorithm,
    FitAlternative,
    FitDiagnostics,
    FitMode,
    FitRequest,
    FitResult,
    FitStatus,
    Identifiability,
    Identification,
    IdentificationReason,
    IterationCallback,
    IterationUpdate,
    ParameterIdentifiability,
    ProfileLimit,
    ProfileRange,
    Quantity,
    QuantityAdequacy,
    ResidualDiagnostics,
)
from seeband_core.parameter_status import parameter_statuses

ALGORITHM: FitAlgorithm = "fit-engine-v1"


class CallbackFailed(Exception):
    def __init__(self, error: Exception) -> None:
        super().__init__(error)
        self.error = error


MAX_STARTS = 64
# Without a standard error, a parameter differs between minima above this fraction of its scale.
_VARIES_RELATIVE = 0.10
_VARIES_UNIT = 0.10
_EXACT_CHI2_PER_POINT = 1e-12
# Shorter far-band probes, as fractions of the full push, tried where the full one fails:
# 100, 30 and 15 k_B·T_max with `DISTANT_BAND_PUSH`.
_PROBE_FRACTIONS = (1.0, 0.3, 0.15)
# A twin moves a parameter when it changes it by more than this, relative.
_TWIN_MOVES = 1e-9


def check_engine_options(request: FitRequest, quantities: Sequence[Quantity]) -> None:
    error_model(quantities, request.relative_errors, request.error_scales)
    if request.budget_s is not None and not (isfinite(request.budget_s) and request.budget_s > 0):
        raise ValueError("The time budget must be finite and positive")
    if request.starts is not None and not 0 <= request.starts <= MAX_STARTS:
        raise ValueError(f"The number of starts must be between 0 and {MAX_STARTS}")
    for quantity, count in (request.measured_points or {}).items():
        if (
            quantity not in quantities
            or not isinstance(count, int)
            or isinstance(count, bool)
            or count < 1
        ):
            raise ValueError(f"Measured points of {quantity} must be a positive count")


def unit_coordinate(bound: Bounds, value: float) -> float:
    """`value` on [0, 1] over `bound`, logarithmic for an interval of one sign over a decade, as
    the engine's coordinates."""
    return to_unit_coordinate(bound, value, log_scaled(bound))


# A band offset's χ² profile (`EngineFit._profile`) doubles its step from the best while within the
# threshold, then bisects the edge to 1/16 of the last step, within `PROFILE_BUDGET_S`.
_PROFILE_FIRST_STEP = 0.25
_PROFILE_LARGEST_STEP = 16.0
_PROFILE_BISECTIONS = 4
_PROFILE_MAX_POINTS = 40
# A profile point's χ² need only be good to well below the threshold, not to the fit's own stop.
_PROFILE_TOLERANCE = 1e-8
PROFILE_BUDGET_S = 20.0

# The share of a fit's budget its subset fits (`EngineFit.subsets`) use together.
SUBSET_BUDGET_SHARE = 0.3

# Steps k along a bound's trade-off (`EngineFit.bound_partner_moves`): a partner the curves do not
# see moved by 1/2 is not determined (about the 100 % of `UNDETERMINED_RELATIVE_ERROR`); one they do
# not see moved by 0.9 is weakly determined (`WEAK_RELATIVE_ERROR`), its error conditional on the
# bound withheld.
_PARTNER_FAR = 0.5
_PARTNER_NEAR = 0.9


class _Feed:
    """A fit's iteration feed: the callback's errors wrapped, the last update kept, and the runs
    one after another numbered as one."""

    def __init__(self, on_iteration: IterationCallback | None) -> None:
        self.on_iteration = on_iteration
        self.last: list[IterationUpdate] = []
        self.reported = [0, 0]  # iterations of the runs before this one, the last of this run

    def tell(self, update: IterationUpdate) -> None:
        assert self.on_iteration is not None
        self.last[:] = [update]
        try:
            self.on_iteration(update)
        except Exception as error:
            # Wrapped also so that the solver cannot take a StopIteration for its own halt.
            raise CallbackFailed(error) from error

    def progress(self, step: Progress) -> None:
        self.tell(
            IterationUpdate(
                step.iteration,
                dict(step.values),
                chi2=step.chi2,
                stage=step.stage,
                elapsed_s=step.elapsed_s,
                start=step.start,
            )
        )

    def relay(self, offset: float, label: str | None) -> Callable[[Progress], None]:
        reported = self.reported

        def forward(step: Progress) -> None:
            reported[1] = max(reported[1], step.iteration)
            if label is None:
                stage, start = step.stage, step.start
            elif step.stage == "quick":
                stage, start = "quick", f"{label}:{step.start}"
            else:
                stage, start = "quick", f"{label}:{step.stage}:{step.start}"
            self.progress(
                replace(
                    step,
                    iteration=reported[0] + step.iteration,
                    elapsed_s=offset + step.elapsed_s,
                    stage=stage,
                    start=start,
                )
            )

        return forward


@dataclass
class _Assessment:
    """What a fit's result says of each parameter, as `EngineFit.run` builds it up."""

    identifiability: Identifiability | None = None
    undetermined: tuple[str, ...] = ()
    weak: tuple[str, ...] = ()
    errors: dict[str, float] = field(default_factory=dict)
    unprobed: tuple[str, ...] = ()


def _message(status: FitStatus, missed_minimum: list[str], cut: bool) -> str | None:
    messages: dict[str, str] = {
        "not_determined": "Parameters not uniquely determined",
        "budget_reached": "The time budget ran out; this is the best point reached",
    }
    message = messages.get(status)
    if missed_minimum:
        missed = "The scan of a band offset found a lower χ² than the fit: a better minimum exists"
        message = f"{message}. {missed}" if message else missed
    if cut and status != "budget_reached":
        cut_text = "Some starts were not refined within the time budget; a better minimum may exist"
        message = f"{message}. {cut_text}" if message else cut_text
    return message


class EngineFit:
    """A model's fit as a `engine_search.FitProblem`, and the engine's outcome as a result.

    `data` holds each fitted quantity's temperatures and values. `energies` names the parameters in
    kelvin, whose scale is at least the highest fitted temperature where a value is near 0.
    """

    energies: tuple[str, ...] = ()
    # The fine refinements' relative stop (`FitProblem.fine_tolerance`); exact models keep 1e-12.
    fine_tolerance: float = 1e-12

    def __init__(
        self,
        request: FitRequest,
        fit_mode: FitMode,
        scattering: str | None,
        start: dict[str, float],
        free: list[str],
        bounds: Mapping[str, Bounds],
        data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    ) -> None:
        self.request, self.mode, self.scattering = request, fit_mode, scattering
        self.start, self.free, self.bounds, self.data = start, free, bounds, data
        self.errors = error_model(
            fit_mode.quantities, request.relative_errors, request.error_scales
        )
        self.options = EngineOptions(
            self.errors,
            DEFAULT_BUDGET_S if request.budget_s is None else float(request.budget_s),
            DEFAULT_STARTS if request.starts is None else int(request.starts),
            DEFAULT_SEED if request.seed is None else int(request.seed),
            request.wall_clock_limits,
        )
        self.energy_floor = float(max(np.max(t) for t, _ in data.values()))

    def predict(
        self,
        values: Mapping[str, float],
        subset: Mapping[Quantity, np.ndarray] | None = None,
    ) -> dict[Quantity, np.ndarray]:
        """Each quantity at its measured temperatures, or at the indices in `subset`; raises
        `OutsideDomain` where the model has no result."""
        raise NotImplementedError

    def reported(self, values: Mapping[str, float]) -> dict[str, float]:
        """`values` in the parameters the fit reports, where the search uses others for some of
        them (explicit DPB searches μ(300 K) for E_F(0)). The same curves."""
        return dict(values)

    def profile_start(self, values: Mapping[str, float]) -> dict[str, float]:
        """Of the search points with the same curves, the one a profile step starts from, where
        the search space folds onto itself (explicit DPB with a carrier type). Identity here."""
        return dict(values)

    def reported_identifiability(
        self, identifiability: Identifiability, values: Mapping[str, float]
    ) -> Identifiability:
        """`identifiability`, assessed in the search's coordinates at `values`, for the reported
        parameters."""
        del values
        return identifiability

    def folds(self) -> bool:
        """Whether the model folds a part of the search box onto the rest (`unfolded`)."""
        return False

    def unfolded(self, values: Mapping[str, float]) -> Mapping[str, float]:
        """`values`, or the point off the fold with the same curves."""
        return values

    def canonical_labelling(self) -> bool:
        return False

    def canonical(self, values: Mapping[str, float]) -> Mapping[str, float]:
        return values

    def exact_twins(self, values: Mapping[str, float]) -> list[dict[str, float]]:
        """Other parameters with the same curves exactly, which the data cannot tell apart."""
        del values
        return []

    def fermi_energy_in_gap(self, values: Mapping[str, float]) -> bool:
        """Whether E_F sits on an exact plateau of every curve in a gap of mixed bands."""
        del values
        return False

    def distant_offsets(self, values: Mapping[str, float]) -> dict[str, float]:
        """The free band offsets whose band lies past `DISTANT_BAND_REACH`·T_max on its empty side
        of the filling level, E_F or μ(T) (`band_composition.distant_bands`), each with the offset
        that moves that band `DISTANT_BAND_PUSH`·T_max further out. The fit then checks that the
        curves do not see the move."""
        del values
        return {}

    def bound_partner_moves(
        self, values: Mapping[str, float], active: Sequence[str]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        """Directions inward from a parameter at its bound that the curves may not see, each with
        the free parameters it would leave set by that bound and the power of the step k that
        scales each parameter it moves. Those are reported not determined if k = 1/2 raises χ² by
        less than 1, as for an unseen band, and weakly determined, without an error, if
        k = 0.9 does."""
        del values, active
        return []

    def distant_shifts(
        self, values: Mapping[str, float]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        """Far bands whose edge only a joint move of several free parameters can push further
        out, such as band 1 of an explicit DPB, whose edge is the zero of E_F and the offset: each
        with the parameters it leaves undetermined if the curves do not see the move, and the
        moved values. Checked as `distant_offsets` is."""
        del values
        return []

    def issues(self, values: Mapping[str, float]) -> tuple[str, ...]:
        del values
        return ()

    # One band, with no carriers of another band or type (`fit_warnings.DATA_SUGGEST_BIPOLAR`).
    single_band: bool = False

    # Whether a result reports the χ² profiles of its band offsets (`profiled`); a caller that
    # refits the same problem again, such as a two-step fit's rounds, can leave them to the last.
    profile_offsets: bool = True
    # Whether `run` starts with the subset fits (`subsets`); a refit from a known solution, such as
    # the one a two-step fit profiles its S step from, leaves them out.
    use_subsets: bool = True
    # Extra starts the multistart refines beside its own, such as the other minima of an earlier
    # fit of the same problem.
    hints: tuple[Mapping[str, float], ...] = ()

    def profile_bounds(self, name: str) -> Bounds:
        """The interval a profile of `name` scans: its bounds, or less where the model's canonical
        labelling keeps the search to one side."""
        return self.bounds[name]

    label: str = ""
    # Where `run` puts the best solution's `chi2_on_data_sigma`, for a caller that compares fits
    # with different curves (`two_step_fit.fit_in_two_steps`); None leaves it out.
    score_sink: list[float] | None = None

    def chi2_on_data_sigma(self, values: Mapping[str, float]) -> float:
        """χ² of `values` over every quantity with σ from the measured values rather than from the
        curves, so that fits with different curves are scored alike: the engine's own χ² takes a
        relative σ from each fit's own curves, which favours curves that overshoot. inf outside
        the domain."""
        try:
            predicted = self.predict(values)
        except OutsideDomain:
            return float("inf")
        total = 0.0
        for q, (_, y) in self.data.items():
            sigma = self.errors.sigma(q, y, y)
            total += float(np.sum(((np.asarray(predicted[q]) - y) / sigma) ** 2))
        return total if np.isfinite(total) else float("inf")

    def subsets(self) -> list["EngineFit"]:
        """Smaller fits of the same model whose best solutions start this one, such as the two-band
        subsets of a three-band fit with the third band moved out of reach, so that a fit which
        contains them has a start in each of their basins. A start only: it is screened and
        competes for the fine refinements like any other, so the result is not guaranteed to be
        at or below a subset's χ²."""
        return []

    def problem(self, hints: tuple[Mapping[str, float], ...] = ()) -> FitProblem:
        return FitProblem(
            free=tuple(self.free),
            bounds=self.bounds,
            start=self.start,
            data={q: y for q, (_, y) in self.data.items()},
            temperatures={q: t for q, (t, _) in self.data.items()},
            predict=self.predict,
            canonical=self.canonical if self.canonical_labelling() else None,
            unfolded=self.unfolded if self.folds() else None,
            measured=self.request.measured_points,
            fine_tolerance=self.fine_tolerance,
            hints=hints,
        )

    def run(self, on_iteration: IterationCallback | None = None) -> FitResult:
        """Fit. An error the callback raises, `FitStopped` included, reaches the caller as
        `CallbackFailed`, so that it is told apart from the model's own errors."""
        began = time.monotonic()
        feed = _Feed(on_iteration)
        outcome, subsets_cut = self._search(feed, began)
        best = outcome.best
        if best is None:
            return self._failed()
        values = dict(best.values)
        # The best solution's own status: `budget_reached` only when the budget cut it. Starts the
        # budget left out are reported below, not as the fit's status.
        # The best is always a refined solution; a witness is never chosen as best.
        status: FitStatus = (
            "stalled"
            if best.status == "not_refined" or best.status == "exact_twin"
            else best.status
        )
        active = tuple(n for n in self.free if n in best.active)
        sigma = outcome.sigma
        weight = outcome.point_weight

        def whitened(parameters: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
            predicted = self.predict(parameters)
            return {
                q: (predicted[q] - self.data[q][1]) / sigma[q] * weight.get(q, 1.0)
                for q in self.data
            }

        found = self._local_assessment(best, values, active, whitened, sigma, weight)
        alternatives, varies, span = self._between_minima(best, outcome, values, found)
        incomplete = bool(
            outcome.starts.not_reached or outcome.starts.refinements_not_reached or subsets_cut
        )
        if incomplete:
            # Starts the budget left out may hold another minimum: no parameter is fully identified.
            found.weak = tuple(
                dict.fromkeys(
                    (
                        *found.weak,
                        *(
                            n
                            for n in found.errors
                            if n not in found.undetermined and n not in active
                        ),
                    )
                )
            )
        in_gap = self.fermi_energy_in_gap(values)
        if "fermi_energy" in self.free and in_gap:
            # A free E_F in the gap of mixed bands sits on an exact plateau of every curve, which a
            # local assessment at the plateau's noise floor need not see.
            found.undetermined = tuple(dict.fromkeys((*found.undetermined, "fermi_energy")))
        self._unseen_and_bound_partners(best, outcome, values, active, whitened, found)
        if status == "converged" and found.undetermined:
            status = "not_determined"
        delta_chi2, profiles, missed_minimum = self._offset_profiles(
            best, outcome, values, found, began
        )
        final = self.residuals(values)
        residuals = self._residual_diagnostics(final)
        points = {q: len(v) for q, (_, v) in self.data.items()}
        statuses = parameter_statuses(
            self.mode,
            self.scattering,
            self.start,
            values,
            status="converged" if status == "not_determined" else status,
            held=self.request.held,
            at_bounds=active,
            undetermined=found.undetermined,
            reached=None,
            points=points,
            weak=found.weak,
            unassessed=found.unprobed,
            fermi_energy_in_gap_of_bands=in_gap,
        )
        chi2_by_quantity, adequacy, interpolated, ordered = self._adequacy(final, sigma, weight)
        report = self._engine_report(
            best,
            outcome,
            adequacy,
            delta_chi2,
            alternatives,
            varies,
            span,
            incomplete,
            profiles,
            self._curve_chi2(final, weight, outcome.dof),
        )
        issues = self.issues(values) + quality_issues(
            self.data,
            ordered,
            {q: self.errors.sigma(q, y, y) for q, (_, y) in self.data.items()},
            chi2_by_quantity,
            {q: a.runs_z for q, a in adequacy.items()},
            {q: a.points for q, a in adequacy.items()},
            interpolated,
            self.single_band,
            at_minimum=status in ("converged", "not_determined"),
        )
        return FitResult(
            parameters=values,
            status=status,
            message=_message(status, missed_minimum, outcome.budget_reached or subsets_cut),
            parameter_errors=found.errors,
            at_bounds=active,
            known_issues=issues,
            held=tuple(sorted(self.request.held)),
            algorithm=ALGORITHM,
            diagnostics=FitDiagnostics(
                termination=f"{best.status} from {best.start}",
                stage_consistent=status not in ("iteration_limit", "budget_reached", "stalled"),
                objectives={"joint": best.chi2} | chi2_by_quantity,
                optimality={} if best.stationarity is None else {"joint": best.stationarity},
                evaluations=sum(s.evaluations for s in outcome.solutions),
                recoveries=outcome.starts.outside_domain,
                residuals=residuals,
                unidentified=found.undetermined,
                identifiability=found.identifiability,
                bound_limited=tuple(n for n in active if n in outcome.bound_limited),
                engine=report,
            ),
            parameter_status=statuses,
        )

    def _search(self, feed: "_Feed", began: float) -> tuple[EngineOutcome, bool]:
        """The subset fits, then the engine on this fit with their best solutions as hints; the
        outcome and whether the budget cut a subset fit."""
        # Subset fits first; their best solutions become this fit's hints. Their iterations are
        # reported under their own start labels, so that the feed never joins two problems in one
        # line.
        hints: list[Mapping[str, float]] = list(self.hints)
        subsets = self.subsets() if self.use_subsets else []
        subsets_cut = False
        for i, subset in enumerate(subsets):
            subset.options = replace(
                subset.options, budget_s=SUBSET_BUDGET_SHARE * self.options.budget_s / len(subsets)
            )
            forward = feed.relay(time.monotonic() - began, subset.label or f"subset[{i}]")
            found = run_engine(
                subset.problem(), subset.options, None if feed.on_iteration is None else forward
            )
            feed.reported[:] = [feed.reported[0] + feed.reported[1], 0]
            # A cut subset gives a partial start: the multistart is then incomplete too.
            subsets_cut = subsets_cut or bool(
                found.budget_reached
                or (found.best is not None and found.best.status == "budget_reached")
            )
            if found.best is not None:
                hints.append(dict(found.best.values))
        options = replace(
            self.options, budget_s=max(0.0, self.options.budget_s - (time.monotonic() - began))
        )
        outcome = run_engine(
            self.problem(tuple(hints)),
            options,
            None if feed.on_iteration is None else feed.relay(time.monotonic() - began, None),
        )
        outcome = replace(outcome, elapsed_s=time.monotonic() - began)
        best = outcome.best
        if self.score_sink is not None:
            self.score_sink.append(
                float("inf") if best is None else self.chi2_on_data_sigma(best.values)
            )
        if feed.on_iteration is not None and best is not None:
            # The result can differ from the last iteration reported: errors taken from the best
            # curves rescore it, a canonical labelling swaps bands, a budget cut keeps a point that
            # was never an accepted step. The client is told of the result it will get.
            values = dict(best.values)
            before = feed.last[0] if feed.last else None
            if before is None or before.chi2 != best.chi2 or dict(before.parameters) != values:
                feed.tell(
                    IterationUpdate(
                        before.iteration if before is not None else 0,
                        values,
                        chi2=best.chi2,
                        stage="result",
                        elapsed_s=time.monotonic() - began,
                        start=best.start,
                    )
                )
        return outcome, subsets_cut

    def _local_assessment(
        self,
        best: Solution,
        values: Mapping[str, float],
        active: tuple[str, ...],
        whitened: Callable[[Mapping[str, float]], dict[Quantity, np.ndarray]],
        sigma: Mapping[Quantity, np.ndarray],
        weight: Mapping[Quantity, float],
    ) -> "_Assessment":
        """The local identifiability at a converged best solution, of the parameters not at a
        bound, with the model's own reading of it (`reported_identifiability`)."""
        found = _Assessment()
        assessed = [n for n in self.free if n not in active]
        if best.status == "converged" and assessed:
            identifiability = assess(
                whitened,
                values,
                assessed,
                self.bounds,
                {q: y / sigma[q] * weight.get(q, 1.0) for q, (_, y) in self.data.items()},
                domain_errors=(OutsideDomain,),
                scale_floors={n: self.energy_floor for n in self.energies if n in assessed},
                noise_floor=1.0,
                counts=self.request.measured_points,
                # Interpolated values all depend on every measurement, so leaving a range of
                # them out would not leave out data.
                temperatures=None
                if self.request.measured_points
                else {q: t for q, (t, _) in self.data.items()},
            )
            identifiability = self.reported_identifiability(identifiability, values)
            found.identifiability = identifiability
            found.undetermined = identifiability.not_determined
            found.weak = identifiability.weakly_identified
            found.errors = {
                n: p.standard_error
                for n, p in identifiability.by_parameter.items()
                if p.standard_error is not None
            }
        return found

    def _between_minima(
        self,
        best: Solution,
        outcome: EngineOutcome,
        values: Mapping[str, float],
        found: "_Assessment",
    ) -> tuple[tuple[Solution, ...], tuple[str, ...], dict[str, tuple[float, float]]]:
        """The alternatives with the exact twins, the parameters that vary between them (not
        determined, `found` updated) and the span each covers."""
        # Exact twins have the same curves, so they are alternatives the search need not find.
        twins = tuple(
            Solution(t, best.chi2, "exact_twin", None, (), 0, best.start)
            for t in self.exact_twins(values)
        )
        alternatives = (*outcome.alternatives, *twins)
        # Minima are compared in the reported parameters, whose errors these are.
        reported_values = self.reported(values)
        alternatives_reported = tuple(
            replace(a, values=self.reported(a.values)) for a in alternatives
        )
        # The error of a μ that reaches the intrinsic level sets no scale for a difference.
        assessed = found.identifiability.by_parameter if found.identifiability is not None else {}
        scales = {
            n: e
            for n, e in found.errors.items()
            if n not in assessed or "doping_level_undetermined" not in assessed[n].reasons
        }
        varies = self._varies(reported_values, alternatives_reported, scales)
        # An exact twin has the same curves, so any parameter it moves is not determined, however
        # small the move next to the bounds: the data cannot choose between the two.
        varies = tuple(
            dict.fromkeys(
                (
                    *varies,
                    *(
                        n
                        for n in self.free
                        if any(
                            abs(float(t.values[n]) - float(values[n]))
                            > _TWIN_MOVES * max(abs(float(values[n])), 1.0)
                            for t in twins
                        )
                    ),
                )
            )
        )
        found.undetermined = tuple(dict.fromkeys((*found.undetermined, *varies)))
        # Where minima disagree, a local standard error understates what the data leave open: the
        # span between minima is reported instead.
        span = {
            n: (
                min(
                    float(reported_values[n]), *(float(a.values[n]) for a in alternatives_reported)
                ),
                max(
                    float(reported_values[n]), *(float(a.values[n]) for a in alternatives_reported)
                ),
            )
            for n in varies
        }
        found.errors = {n: e for n, e in found.errors.items() if n not in varies}
        return alternatives, varies, span

    def _unseen_and_bound_partners(
        self,
        best: Solution,
        outcome: EngineOutcome,
        values: Mapping[str, float],
        active: tuple[str, ...],
        whitened: Callable[[Mapping[str, float]], dict[Quantity, np.ndarray]],
        found: "_Assessment",
    ) -> None:
        """Bands the curves do not see, and partners of a parameter at a bound, in `found`.

        A band the curves do not see leaves its edge undetermined, even where the local
        assessment, flat in that direction to rounding, gives a small error. A far band is one
        only if moving it much further out raises χ² by less than 1; one whose probe fails is not
        assessed."""
        noise: Mapping[Quantity, float] = (
            found.identifiability.noise
            if found.identifiability is not None
            else dict.fromkeys(self.data, float(np.sqrt(max(1.0, best.chi2 / max(outcome.dof, 1)))))
        )
        probed: dict[str, bool | None] = {
            n: self._unseen(whitened, values, n, far, noise)
            for n, far in self.distant_offsets(values).items()
        }
        for names, moved in self.distant_shifts(values):
            unseen = self._unseen_move(whitened, values, moved, noise)
            for n in names:
                # Unseen by any probe wins; a failed probe beats one that saw the band.
                earlier = probed.get(n, False)
                probed[n] = (
                    True
                    if True in (earlier, unseen)
                    else (None if None in (earlier, unseen) else False)
                )
        # A parameter at a bound drops out of the assessment, so a partner it trades off with
        # gets an error conditional on that bound. Where the curves do not see a move along the
        # trade-off, or it cannot be calculated, the partner is not determined.
        # A failed probe flags its partners, the cautious side.
        partners: tuple[str, ...] = ()
        loose: tuple[str, ...] = ()
        for names, powers in self.bound_partner_moves(values, active):

            def scaled(k: float, powers: Mapping[str, float] = powers) -> dict[str, float]:
                return {n: float(values[n]) * k**e for n, e in powers.items()}

            if self._unseen_move(whitened, values, scaled(_PARTNER_FAR), noise) is not False:
                partners = tuple(dict.fromkeys((*partners, *names)))
            elif self._unseen_move(whitened, values, scaled(_PARTNER_NEAR), noise) is not False:
                loose = tuple(dict.fromkeys((*loose, *names)))
        loose = tuple(n for n in loose if n not in partners and n not in found.undetermined)
        found.undetermined = tuple(dict.fromkeys((*found.undetermined, *partners)))
        found.weak = tuple(dict.fromkeys((*found.weak, *loose)))
        found.errors = {
            n: e for n, e in found.errors.items() if n not in partners and n not in loose
        }
        distant = tuple(n for n, unseen in probed.items() if unseen)
        found.unprobed = tuple(n for n, unseen in probed.items() if unseen is None)
        found.undetermined = tuple(dict.fromkeys((*found.undetermined, *distant)))
        found.errors = {
            n: e for n, e in found.errors.items() if n not in distant and n not in found.unprobed
        }
        if found.identifiability is not None and (distant or found.unprobed or partners or loose):
            found.identifiability = _with_far_offsets(
                found.identifiability, distant, found.unprobed, partners, loose
            )

    def _offset_profiles(
        self,
        best: Solution,
        outcome: EngineOutcome,
        values: Mapping[str, float],
        found: "_Assessment",
        began: float,
    ) -> tuple[float, dict[str, ProfileRange], list[str]]:
        """Δχ² of the alternatives, the χ² profiles of the band offsets the data do not pin down
        (the range of values they allow under the best solution's errors, within that Δχ²), and
        the offsets whose profile found a lower χ² than the fit."""
        delta_chi2 = ALTERNATIVE_DELTA_CHI2 * max(1.0, best.chi2 / max(outcome.dof, 1))
        profiled = [
            n
            for n in self.profiled()
            if self.profile_offsets
            and n in self.free
            and (n in found.undetermined or n in found.weak)
        ]
        # Each profile has its share of the time, so a first one cannot use all of it.
        profile_end = min(
            self.options.deadline(began),
            time.monotonic() + PROFILE_BUDGET_S if self.options.wall_clock_limits else float("inf"),
        )
        seeds = tuple((dict(a.values), a.chi2) for a in outcome.alternatives)
        profiles: dict[str, ProfileRange] = {}
        for i, n in enumerate(profiled):
            share = (profile_end - time.monotonic()) / (len(profiled) - i)
            profiles[n] = self._profile(
                n,
                values,
                best.chi2,
                delta_chi2,
                outcome.sigma,
                outcome.point_weight,
                seeds,
                time.monotonic() + share,
            )
        missed_minimum = [
            n for n, p in profiles.items() if p.lower_chi2 < best.chi2 - 1e-6 * (1.0 + best.chi2)
        ]
        return delta_chi2, profiles, missed_minimum

    def _residual_diagnostics(
        self, final: dict[Quantity, np.ndarray]
    ) -> dict[Quantity, ResidualDiagnostics]:
        """RMSE and relative L2 of each quantity's residuals, in its SI unit."""
        return {
            q: ResidualDiagnostics(
                float(np.linalg.norm(d) / np.sqrt(len(d))),
                float(np.linalg.norm(d) / np.linalg.norm(self.data[q][1]))
                if np.linalg.norm(self.data[q][1])
                else None,
                QUANTITY_UNITS[q],
            )
            for q, d in final.items()
        }

    def _adequacy(
        self,
        final: dict[Quantity, np.ndarray],
        sigma: Mapping[Quantity, np.ndarray],
        weight: Mapping[Quantity, float],
    ) -> tuple[
        dict[Quantity, float],
        dict[Quantity, QuantityAdequacy],
        dict[Quantity, bool],
        dict[Quantity, np.ndarray],
    ]:
        """χ² of each quantity, its runs test, whether it was interpolated, and its residuals in
        temperature order."""
        chi2_by_quantity = {
            q: float(np.sum((d / sigma[q] * weight.get(q, 1.0)) ** 2)) for q, d in final.items()
        }
        adequacy = {}
        interpolated: dict[Quantity, bool] = {}
        ordered: dict[Quantity, np.ndarray] = {}
        for q, d in final.items():
            order = np.argsort(self.data[q][0], kind="stable")
            ordered[q] = np.asarray(d)[order]
            runs, expected, z = runs_test(ordered[q])
            interpolated[q] = (self.request.measured_points or {}).get(q, len(d)) < len(d)
            if interpolated[q]:
                z = None  # interpolated residuals are not independent signs
            if chi2_by_quantity[q] <= _EXACT_CHI2_PER_POINT * len(d):
                z = None  # the signs of round-off carry no information
            counted = min(len(d), (self.request.measured_points or {}).get(q, len(d)))
            adequacy[q] = QuantityAdequacy(chi2_by_quantity[q], counted, runs, expected, z)
        return chi2_by_quantity, adequacy, interpolated, ordered

    def _curve_chi2(
        self,
        final: Mapping[Quantity, np.ndarray],
        weight: Mapping[Quantity, float],
        dof: int,
    ) -> CurveChi2:
        by_quantity: dict[Quantity, float] = {}
        for q, d in final.items():
            y = self.data[q][1]
            sigma = self.errors.sigma(q, y + d, y)
            by_quantity[q] = float(np.sum((d / sigma * weight.get(q, 1.0)) ** 2))
        chi2 = sum(by_quantity.values())
        return CurveChi2(chi2, chi2 / dof if dof > 0 else None, by_quantity)

    def _engine_report(
        self,
        best: Solution,
        outcome: EngineOutcome,
        adequacy: dict[Quantity, QuantityAdequacy],
        delta_chi2: float,
        alternatives: tuple[Solution, ...],
        varies: tuple[str, ...],
        span: dict[str, tuple[float, float]],
        incomplete: bool,
        profiles: dict[str, ProfileRange],
        curve_chi2: CurveChi2,
    ) -> EngineReport:
        dof = outcome.dof
        return EngineReport(
            error_model=self.errors.kind,
            errors=dict(self.errors.values),
            relative_floor_fraction=RELATIVE_FLOOR_FRACTION
            if self.errors.kind == "relative"
            else None,
            error_floors={q: self.errors.floor(q, y) for q, (_, y) in self.data.items()},
            sigma_from="model" if self.errors.kind == "relative" else "stated",
            chi2=best.chi2,
            dof=dof,
            reduced_chi2=best.chi2 / dof if dof > 0 else None,
            adequacy=adequacy,
            seed=self.options.seed,
            budget_s=self.options.budget_s,
            elapsed_s=outcome.elapsed_s,
            starts_requested=outcome.starts.requested,
            starts_outside_domain=outcome.starts.outside_domain,
            starts_refined=outcome.starts.refined,
            starts_not_reached=outcome.starts.not_reached,
            refinements_not_reached=outcome.starts.refinements_not_reached,
            best_start=best.start,
            relabelled=best.relabelled,
            delta_chi2=delta_chi2,
            alternatives=tuple(
                FitAlternative(dict(s.values), s.chi2, s.status, s.start) for s in alternatives
            ),
            varies_between_minima=varies,
            span_between_minima=span,
            multistart_incomplete=incomplete,
            refinements_outside_domain=outcome.starts.refinements_outside_domain,
            profiles=profiles,
            curve_chi2=curve_chi2,
        )

    @staticmethod
    def _unseen(
        whitened: Callable[[Mapping[str, float]], dict[Quantity, np.ndarray]],
        values: Mapping[str, float],
        name: str,
        far: float,
        noise: Mapping[Quantity, float],
    ) -> bool | None:
        """Whether moving `name` to `far` raises χ² by less than 1, each quantity's part divided
        by its squared `noise` factor (`identifiability.scaled_rise`); None where neither that
        push nor the shorter ones of `_PROBE_FRACTIONS` can be evaluated."""
        return EngineFit._unseen_move(whitened, values, {name: far}, noise)

    @staticmethod
    def _unseen_move(
        whitened: Callable[[Mapping[str, float]], dict[Quantity, np.ndarray]],
        values: Mapping[str, float],
        far: Mapping[str, float],
        noise: Mapping[Quantity, float],
    ) -> bool | None:
        """`_unseen` for a joint move of every parameter in `far` to its value there, each the same
        fraction of the way."""
        try:
            here = whitened(values)
        except (OutsideDomain, ArithmeticError, ValueError):
            return None
        if not all(np.all(np.isfinite(r)) for r in here.values()):
            return None
        for fraction in _PROBE_FRACTIONS:
            moved = {
                **values,
                **{n: float(values[n]) + fraction * (v - float(values[n])) for n, v in far.items()},
            }
            try:
                there = whitened(moved)
            except (OutsideDomain, ArithmeticError, ValueError):
                continue
            if all(np.all(np.isfinite(r)) for r in there.values()):
                return scaled_rise(here, there, noise) < BOUND_LIMITED_DELTA_CHI2
        return None

    def profiled(self) -> tuple[str, ...]:
        """The parameters whose χ² profile a fit reports where they are not fully identified: the
        band offsets, the energies other than E_F or μ."""
        return tuple(n for n in self.energies if n not in ("fermi_energy", "mu_300_k"))

    def _profile(  # noqa: C901, PLR0915 - one profile-likelihood loop; splitting it would reorder floating-point steps
        self,
        name: str,
        values: Mapping[str, float],
        best_chi2: float,
        threshold: float,
        sigma: Mapping[Quantity, np.ndarray],
        weight: Mapping[Quantity, float],
        seeds: Sequence[tuple[Mapping[str, float], float]],
        deadline: float,
    ) -> ProfileRange:
        """`name`'s χ² profile on both sides (`ProfileRange`). The alternatives in `seeds`, each
        with its χ², within `threshold` of the best are points of the range as they are; each side
        goes on out from the furthest of them, or from the best, holding `name` at each point and
        refitting every other free parameter from the previous point."""
        rest = [n for n in self.free if n != name]
        bound = self.profile_bounds(name)
        scale = self.energy_floor

        def whitened(parameters: Mapping[str, float]) -> np.ndarray:
            predicted = self.predict(parameters)
            parts = []
            for q, (_, y) in self.data.items():
                r = (np.asarray(predicted[q], dtype=float) - y) / sigma[q] * weight.get(q, 1.0)
                if not (np.isfinite(r).all() and np.max(np.abs(r), initial=0.0) < 1e100):
                    raise OutsideDomain
                parts.append(r)
            return np.concatenate(parts)

        points: dict[float, float] = {float(values[name]): best_chi2}
        within = [(dict(values), best_chi2)]
        for seed, chi2 in seeds:
            if chi2 - best_chi2 <= threshold and isfinite(float(seed[name])):
                points[float(seed[name])] = min(chi2, points.get(float(seed[name]), chi2))
                within.append((dict(seed), chi2))

        def at(value: float, near: Mapping[str, float]) -> tuple[float, dict[str, float], bool]:
            """χ² with `name` held at `value`, the refitted values and whether the time ran out;
            χ² is inf where no start has a model result."""
            start = self.profile_start({**near, name: value})
            if time.monotonic() >= deadline:
                return float("inf"), dict(near), True
            try:
                if rest:
                    found = refine_held(
                        rest, self.bounds, start, whitened, deadline, _PROFILE_TOLERANCE
                    )
                    chi2, there = found.chi2, dict(found.values)
                    cut = found.status == "budget_reached"
                else:
                    r = whitened(start)
                    chi2, there, cut = float(r @ r), start, False
            except (OutsideDomain, ArithmeticError, ValueError):
                return float("inf"), dict(near), False
            points[value] = chi2
            return chi2, there, cut

        ends: list[tuple[float, ProfileLimit]] = []
        for direction in (-1.0, 1.0):
            edge = bound.lower if direction < 0 else bound.upper
            inside_values = dict(max(within, key=lambda w: direction * float(w[0][name]))[0])
            inside = float(inside_values[name])
            step = _PROFILE_FIRST_STEP * scale
            limit: ProfileLimit | None = None
            outside = inside
            while limit is None:
                if inside == edge:
                    limit = "bound"
                    break
                if len(points) >= _PROFILE_MAX_POINTS:
                    limit = "budget"
                    break
                target = float(np.clip(inside + direction * step, bound.lower, bound.upper))
                chi2, there, cut = at(target, inside_values)
                if chi2 - best_chi2 <= threshold:
                    inside, inside_values = target, there
                    step = min(2.0 * step, _PROFILE_LARGEST_STEP * scale)
                    continue
                if cut:
                    limit = "budget"
                    break
                outside, kind = target, "chi2" if isfinite(chi2) else "domain"
                for _ in range(_PROFILE_BISECTIONS):
                    middle = 0.5 * (inside + outside)
                    chi2, there, cut = at(middle, inside_values)
                    if chi2 - best_chi2 <= threshold:
                        inside, inside_values = middle, there
                    elif cut:
                        break
                    else:
                        outside, kind = middle, "chi2" if isfinite(chi2) else "domain"
                limit = "budget" if cut else ("chi2" if kind == "chi2" else "domain")
            ends.append((inside, limit))
        ordered = tuple(sorted(points.items()))
        return ProfileRange(
            lower=ends[0][0],
            upper=ends[1][0],
            lower_limit=ends[0][1],
            upper_limit=ends[1][1],
            threshold=threshold,
            points=ordered,
            lower_chi2=min(c for _, c in ordered),
        )

    def residuals(self, values: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
        predicted = self.predict(values)
        return {q: predicted[q] - self.data[q][1] for q in self.data}

    def _varies(
        self,
        values: Mapping[str, float],
        alternatives: tuple[Solution, ...],
        errors: Mapping[str, float],
    ) -> tuple[str, ...]:
        """Free parameters another minimum within Δχ² puts elsewhere: twice the standard error,
        or 10 % of the value's scale where there is none."""
        found: list[str] = []
        for name in self.free:
            if name in errors:
                limit = 2 * errors[name]
                apart = any(
                    abs(float(a.values[name]) - float(values[name])) > limit for a in alternatives
                )
            else:
                # Without an error, the change must also be a tenth of the bound interval, so that
                # round-off at a bound of 0 is not a difference. An energy's scale is already at
                # least T_max, and a tenth of its interval (E_F ±3 eV) would hide minima eV apart,
                # so an energy needs only the change in kelvin.
                energy = name in self.energies
                scale = max(abs(float(values[name])), self.energy_floor if energy else 0.0)
                b = self.bounds[name]
                apart = any(
                    abs(float(a.values[name]) - float(values[name]))
                    > _VARIES_RELATIVE * (scale or 1.0)
                    and (
                        energy
                        or abs(
                            unit_coordinate(b, float(a.values[name]))
                            - unit_coordinate(b, float(values[name]))
                        )
                        > _VARIES_UNIT
                    )
                    for a in alternatives
                )
            if apart:
                found.append(name)
        return tuple(found)

    def _failed(self) -> FitResult:
        # The message holds fixed text only, with no measured values.
        statuses = parameter_statuses(
            self.mode,
            self.scattering,
            self.start,
            self.start,
            status="failed",
            held=self.request.held,
            at_bounds=(),
            undetermined=(),
            reached=None,
            points={q: len(v) for q, (_, v) in self.data.items()},
        )
        return FitResult(
            parameters=self.start,
            status="failed",
            message="The model has no result at any start",
            held=tuple(sorted(self.request.held)),
            algorithm=ALGORITHM,
            parameter_status=statuses,
        )


__all__ = ["ALGORITHM", "MAX_STARTS", "EngineFit", "check_engine_options", "unit_coordinate"]


def _with_far_offsets(
    found: Identifiability,
    distant: Sequence[str],
    unprobed: Sequence[str],
    partners: Sequence[str] = (),
    loose: Sequence[str] = (),
) -> Identifiability:
    """`found`, with each offset the data do not see not determined, each one whose probe
    failed not assessed and each partner of a parameter at its bound not determined, none with a
    standard error, as the parameter statuses say."""
    by_parameter = dict(found.by_parameter)
    cases: tuple[tuple[Sequence[str], Identification, IdentificationReason], ...] = (
        (distant, "not_determined", "band_unseen"),
        (unprobed, "not_assessed", "band_probe_failed"),
        (partners, "not_determined", "partner_at_bound"),
        (loose, "weakly_identified", "partner_loose_at_bound"),
    )
    for names, identification, reason in cases:
        for name in names:
            if name in by_parameter:
                before = by_parameter[name]
                by_parameter[name] = ParameterIdentifiability(
                    identification, (*before.reasons, reason), None, None
                )
    return replace(found, by_parameter=by_parameter)

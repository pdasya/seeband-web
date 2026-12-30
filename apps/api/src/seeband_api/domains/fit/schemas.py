"""Request and response models and stream events of `POST /api/fit`, with examples."""

from typing import Annotated, Any, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator
from seeband_core import __version__ as CORE_VERSION
from seeband_core.model_interface import (
    BandParametersFrom,
    CarrierType,
    FitAlgorithm,
    FitDiagnostics,
    FitStatus,
    ParameterStatus,
    Quantity,
)

from seeband_api.domains.fit.runner import (
    FIT_FAILED_MESSAGE,
    FIT_PROCESS_DIED_MESSAGE,
    FIT_TIMEOUT_MESSAGE,
)
from seeband_api.shared.errors import ErrorResponse
from seeband_api.shared.request_checks import (
    MAX_PARAMETERS,
    BandInputs,
    BoundsInput,
    MeasurementInput,
    Measurements,
    ParameterValues,
    PositiveFloat,
    bounded,
)
from seeband_api.shared.schemas import BoundsResponse

# More names than any mode has parameters.
MAX_HELD = 20
# fit-engine-v1: the starts stay a number one budget can refine.
MAX_BUDGET_S = 170.0
# A fit whose carrier type from S gives no result is fitted again with at least a quarter of the
# budget (`spb_dpb_engine.py`), so the engine can search for 1.25 times its budget. The final
# assessment, the process's start and its events come on top with no deadline of their own; the
# margin for them is a generous guess, not a measurement.
ENGINE_BUDGET_ALLOWANCE = 1.25
FINAL_ASSESSMENT_MARGIN_S = 60.0
LONGEST_ENGINE_FIT_S = ENGINE_BUDGET_ALLOWANCE * MAX_BUDGET_S + FINAL_ASSESSMENT_MARGIN_S
MAX_STARTS = 64


class FitApiRequest(BandInputs):
    """What to fit.

    `start` holds every parameter of the mode in core units, including those of other scattering
    types. C and D are required only for mixed transport.
    `bounds` holds the bounds the researcher accepted for every fitted parameter that is not held,
    in core units. A request must name them all, even where they equal the description's
    `fit_bounds`, so that no fit runs on bounds nobody chose; a bound the description does not let
    change must be sent as it stands there. `band_1_degeneracy` and `band_2_degeneracy`, the valley
    multiplicities N1 and N2, are required by a mode with `degeneracy` for the same reason, and a
    mode without one takes only 1 or none. Accepting them says what the fit assumes, not that the
    model describes the sample.
    `measurements` holds each quantity of the mode, and only points from `min_temperature_k` to
    `max_temperature_k`, inclusive, enter the fit. `extrapolated` says that interpolation made up
    some of these points, so that the result says so too.

    `held` names fitted parameters to keep at their start values: the fit finds only the others.
    A name the mode does not fit, for the scattering type, or every fitted parameter, is refused.

    Every model fits with `fit-engine-v1`, the default. Explicit DPB with a fixed n − p also takes
    `verified-sequential-v2`, which does not fit `mu_300_k`. The engine solves one bounded
    least-squares problem over every quantity of the mode, each residual divided by the stated error
    of its point. The error is relative by default, `relative_errors` (S 0.05, rho 0.05, R_H 0.10 of
    the model's value, added in quadrature to an absolute floor: 1 µV/K for S, 2 % of the largest
    |R_H|, and 1 % of the largest magnitude times ε); a quantity left out takes its default. These
    errors are treated as independent on every point. With interpolated data, `measured_points`
    gives each quantity's measured point count in the range, and the fit counts the quantity as that
    many points; `verified-sequential-v2` takes it too, for its identifiability check and
    `diagnostics.stated_errors`. `error_scales` instead gives absolute errors in SI units, for every
    quantity of the mode. The engine refines the researcher's start and `starts` Latin-hypercube
    points (default 8, seed `seed`, default 1) within one time budget of `budget_s` seconds (default
    150), and reports `budget_reached` with the best point reached when it runs out. `accepted`
    records the error model, budget, starts and seed; `diagnostics.engine` holds χ², χ²/dof,
    residual runs per quantity, the start counts, other minima within the stated Δχ², and for each
    band offset that is not fully identified the range of values within that Δχ² from its χ²
    profile, which takes up to 20 s more of the budget. `band_parameters_from` `seebeck` fits an S +
    ρ or S + ρ + R_H on the engine in two steps, in desktop SeeBand's order: S alone sets the band
    parameters with every band scattering alike, and their statuses, errors and profiles come from
    that step; then all quantities set the rest with those held. The band parameters are the filling
    (SPB), m₂/m₁, the band offset and the filling (explicit DPB, with B = G = 1 and C = D in the S
    step), the filling, the band offsets and mass ratios (TPB, with bᵢ = 1 and equal rᵢ), the
    filling and the Kane gap (SKB), and the filling, the offset, the mass ratio
    and the Kane gap (Kane + parabolic, with b₂ = 1); ionized
    impurities keep the start's weights, held weights keep their value, and where the bounds exclude
    an equal weight the S step takes the nearest allowed one. Band masses that only
    set n come from R_H. `nested` (explicit DPB S + ρ or S + ρ + R_H on the engine) fits band 1
    alone with band 2 far away, then runs the two-step fit from each band 2 layout that the neural
    start net proposes from the curves (`neural_band_fit`), refines the best, and keeps the one
    with the lowest χ² of S and R_H, or the one-band fit when band 2 does not pay for itself; its
    `diagnostics.engine.nested.search` is `net`. TPB S + ρ (+ R_H) does the same on a grid of band
    offsets and mass ratios for bands 2 and 3, one band at a time, and KPB S + ρ (+ R_H) for the
    band that is not the anchor (the band of the majority type), with E_K as requested
    (`nested_three_band_fit`). It streams one event per layout or grid point, with no stage. With
    the filling held it searches no layouts, as they would move it: it fits and streams as
    `seebeck`, and `diagnostics.engine` reports the fit that ran, `seebeck` or, with no band
    parameter left to fit, `joint`. `joint`, the default, fits every quantity at once,
    and is the only choice for other fits (S-only, other algorithms). Other algorithms
    take none of these but `measured_points`."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "dpb",
                    "fit_mode": "dpb_s",
                    "parameterization": "explicit_potential_v1",
                    "band_configuration": "vb_cb",
                    "start": {
                        "mass_ratio": 1.01,
                        "band_offset_k": 1000.0,
                        "mu_300_k": 372.6,
                        "m1": 1.0,
                    },
                    "bounds": {
                        "mass_ratio": {"lower": 0.1, "upper": 10.0},
                        "band_offset_k": {"lower": 0.0, "upper": 4000.0},
                        "mu_300_k": {"lower": -23209.0, "upper": 23209.0},
                    },
                    "min_temperature_k": 100.0,
                    "max_temperature_k": 500.0,
                    "band_1_degeneracy": 1.0,
                    "band_2_degeneracy": 1.0,
                    "measurements": {
                        "seebeck": {
                            "temperature_k": [100.0, 200.0, 300.0, 400.0, 500.0],
                            "values": [2.0e-4, 2.3e-4, 8.9e-5, 3.8e-5, 2.1e-5],
                        }
                    },
                }
            ]
        }
    )

    fit_mode: str
    scattering: str | None = None
    start: ParameterValues
    bounds: Annotated[dict[str, BoundsInput], *bounded(MAX_PARAMETERS)] = Field(
        default_factory=dict
    )
    min_temperature_k: PositiveFloat
    max_temperature_k: PositiveFloat
    band_1_degeneracy: PositiveFloat | None = None
    band_2_degeneracy: PositiveFloat | None = None
    extrapolated: Annotated[bool, Field(strict=True)] = False
    held: list[str] = Field(default_factory=list, max_length=MAX_HELD)
    measurements: Measurements
    algorithm: FitAlgorithm = "fit-engine-v1"
    error_scales: (
        Annotated[dict[Quantity, PositiveFloat], *bounded(len(get_args(Quantity)))] | None
    ) = None
    relative_errors: (
        Annotated[dict[Quantity, PositiveFloat], *bounded(len(get_args(Quantity)))] | None
    ) = None
    budget_s: Annotated[float, Field(gt=0, le=MAX_BUDGET_S)] | None = None
    starts: Annotated[int, Field(ge=0, le=MAX_STARTS)] | None = None
    seed: Annotated[int, Field(ge=0, le=2**32 - 1)] | None = None
    measured_points: (
        Annotated[dict[Quantity, Annotated[int, Field(ge=1)]], *bounded(len(get_args(Quantity)))]
        | None
    ) = None
    band_parameters_from: BandParametersFrom = "joint"

    @model_validator(mode="after")
    def _range_is_ordered(self) -> Self:
        if self.min_temperature_k >= self.max_temperature_k:
            raise ValueError("min_temperature_k must be below max_temperature_k")
        return self


class AcceptedAssumptions(BaseModel):
    """The assumptions a fit ran on, as its request accepted them, in core units.

    `bounds` holds those of every parameter the fit found, and `band_1_degeneracy` and
    `band_2_degeneracy`, N1 and N2, are left out for a mode without valley multiplicities.
    `band_offset_slope_ev_per_k` is left out for a model other than DPB.
    For `fit-engine-v1`, `error_model` is `relative` or `absolute`, and `errors` holds ε or the
    SI error of each fitted quantity, defaults included; `error_scales` repeats an absolute one.
    `budget_s`, `starts` and `seed` are those the fit ran with. They record what the result rests
    on. Neither they nor a converged fit show that the model describes the sample. Results of the
    retired `joint-least-squares-v1` carry its absolute `error_scales` only.
    """

    bounds: dict[str, BoundsResponse]
    band_1_degeneracy: float | None = None
    band_2_degeneracy: float | None = None
    band_offset_slope_ev_per_k: float | None = None
    error_scales: dict[Quantity, float] | None = None
    error_model: Literal["relative", "absolute"] | None = None
    errors: dict[Quantity, float] | None = None
    budget_s: float | None = None
    starts: int | None = None
    seed: int | None = None


class FitResponse(BaseModel):
    """The outcome of a fit, in core units.

    `converged` means numerical termination, not physical adequacy or identification.
    `stalled` is a usable endpoint that did not converge. `iteration_limit`
    is not a converged result. `not_determined` comes only from `fit-engine-v1`: the
    solver converged, but a parameter is not determined (a flat direction near the result, a
    relative error above 100 %, another minimum within Δχ² that puts it elsewhere, or the
    0 K level in a gap), with message "Parameters not uniquely determined".
    `budget_reached`, also only from `fit-engine-v1`, returns the best point reached when the
    time budget ran out. `failed` returns the start values, with fixed text in `message`.
    `iterations` is left out for a single-pass mode. A value that is not finite is null.

    `parameter_errors` is empty for `verified-sequential-v2`: it reports uncertainty as
    `not_assessed`, and does not manufacture zero errors for profiled or unidentified parameters.
    For `fit-engine-v1` it holds the local standard error of each assessed parameter of a
    converged fit, under the stated errors scaled up by the residuals where those are larger.
    `at_bounds` names fitted parameters that ended at a bound, which may be what set them.
    `known_issues` names known errors that apply, as in `GET /api/models`. `held` names the
    parameters the request held, which come back as sent, with no error and no at-bound mark; the
    errors of the others hold the held values exact. A held value outside its bounds fails as a
    start would. Holding m1, or the SPB Hall mass, skips the R_H stage.

    `parameter_status` says how the fit found each parameter in `parameters`, the first that
    applies of: `held`; `fixed`, not fitted in this mode or scattering; `not_assessed`, a failed
    fit or a stage it never reached; `at_bound`; `not_assessed`, a stage with no more points than
    parameters; `not_determined`, the data do not depend on
    it, or a converged fit's identifiability assessment found a rank-deficient direction or a
    relative standard error above 100 %; `not_assessed`, any other of a fit that did not converge;
    `did_not_move`, within 1e-9 relative of its start; `weakly_identified`, a relative standard
    error above 10 %, one above half the bound width, or |correlation| above 0.99; and
    `estimated`, which means only that no signal said otherwise. None says that a value is right.
    `diagnostics.identifiability` holds that assessment for a converged verified fit: the joint
    Jacobian's singular values, local Gauss–Newton standard errors under a noise level estimated
    from each quantity's residuals, and correlations, conditional on parameters at a bound or
    held. These are not confidence intervals.
    `uncertainty` is `not_assessed` for every fit until confidence intervals exist (#182).

    `accepted` holds the bounds and valley multiplicities the request accepted.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "parameters": {
                        "mass_ratio": 0.57,
                        "band_offset_k": 910.0,
                        "mu_300_k": 554.6,
                        "m1": 1.0,
                    },
                    "core_version": CORE_VERSION,
                    "status": "converged",
                    "parameter_errors": {},
                    "at_bounds": [],
                    "known_issues": [],
                    "held": [],
                    "algorithm": "fit-engine-v1",
                    "parameter_status": {
                        "mass_ratio": "estimated",
                        "band_offset_k": "estimated",
                        "mu_300_k": "estimated",
                        "m1": "fixed",
                    },
                    "uncertainty": "not_assessed",
                }
            ]
        }
    )

    parameters: dict[str, float | None]
    core_version: str = Field(
        default=CORE_VERSION, description="Core software version for provenance, not certification."
    )
    status: FitStatus
    iterations: int | None = None
    message: str | None = None
    parameter_errors: dict[str, float]
    at_bounds: list[str]
    known_issues: list[str]
    held: list[str]
    algorithm: FitAlgorithm = "verified-sequential-v2"
    diagnostics: FitDiagnostics | None = None
    parameter_status: dict[str, ParameterStatus]
    uncertainty: Literal["not_assessed"] = "not_assessed"
    accepted: AcceptedAssumptions | None = None
    # Values derived from the result, never fitted: `dos_mass_1_me`, the DOS mass of all N₁
    # equivalent valleys of Band 1, N₁^(2/3) m_b,1 in mₑ, for a result with a single-valley mass
    # `m1` or `b1.mass_me` (TDD §15.5). Left out of a result without one.
    derived: dict[str, float] = {}
    derived_mu_0_k: float | None = Field(
        default=None,
        description="The chemical potential at 0 K of a fit filled by `mu_300_k` or a fixed n − p, "
        "in K from the edge of band 1: E_F, or the middle of the gap where n = p. "
        "Left out of a failed fit and one with a slope of the band offset.",
    )


class FitStarted(BaseModel):
    """The fit has left the queue, and its process is starting."""

    type: Literal["started"] = "started"


class FitIteration(BaseModel):
    """Progress of an iterative fit, in core units. A single-pass mode sends none.

    `parameters` holds every parameter of the mode, in the form of a final result. One fitted after
    the loop, such as m1, keeps its start value here. A value that is not finite is null.
    """

    type: Literal["iteration"] = "iteration"
    iteration: int
    parameters: dict[str, float | None]
    # fit-engine-v1 only. Its events are the solver iterations that lower their stage's χ², and
    # others at most about 20 a second, of whichever start is being refined, so `iteration`
    # counts all of them and skips, and χ² rises where a start worse than an earlier one begins.
    # χ² compares only within a stage: "quick" is the screening pass on a subset of each
    # quantity's points, "all" refines on every point, and "final" refines the best again with the
    # errors taken from its own curves. A "result" event follows where the result differs from the
    # last iteration, as rescoring, relabelling or a budget cut can make it; `done` holds the
    # result in any case. `start` names the start an iteration refines, so a change of start is a
    # jump between minima, not a step.
    chi2: float | None = None
    stage: Literal["quick", "all", "final", "result"] | None = None
    elapsed_s: float | None = None
    start: str | None = None


class FitDone(BaseModel):
    """The last event of a fit that ended, whatever its `status`."""

    type: Literal["done"] = "done"
    result: FitResponse


class FitError(BaseModel):
    """The last event of a fit with no result: `fit_timeout`, `fit_process_died` or `fit_failed`."""

    type: Literal["error"] = "error"
    error: ErrorResponse


FitEvent = Annotated[FitStarted | FitIteration | FitDone | FitError, Field(discriminator="type")]


def _stream_example(*events: BaseModel) -> str:
    return "".join(f"data: {event.model_dump_json(exclude_none=True)}\n\n" for event in events)


def _failure_example(code: str, message: str) -> dict[str, Any]:
    error = ErrorResponse(code=code, message=message, details=[])
    return {"value": _stream_example(FitStarted(), FitError(error=error))}


_EXAMPLE_RESULT = FitResponse(
    parameters={"mass_ratio": 0.57, "band_offset_k": 910.0, "mu_300_k": 554.6, "m1": 1.0},
    status="converged",
    parameter_errors={},
    at_bounds=[],
    known_issues=[],
    held=[],
    algorithm="fit-engine-v1",
    parameter_status={
        "mass_ratio": "estimated",
        "band_offset_k": "estimated",
        "mu_300_k": "estimated",
        "m1": "fixed",
    },
)
# The mock serves these as they stand, all at once.
STREAM_EXAMPLES: dict[str, dict[str, Any]] = {
    "single_pass": {
        "value": _stream_example(FitStarted(), FitDone(result=_EXAMPLE_RESULT)),
    },
    "iterative": {
        "value": _stream_example(
            FitStarted(),
            FitIteration(
                iteration=1,
                parameters={
                    "mass_ratio": 0.8,
                    "band_offset_k": 950.0,
                    "mu_300_k": 462.7,
                    "m1": 1.0,
                },
            ),
            FitIteration(
                iteration=2,
                parameters={
                    "mass_ratio": 0.6,
                    "band_offset_k": 915.0,
                    "mu_300_k": 541.2,
                    "m1": 1.0,
                },
            ),
            FitDone(result=_EXAMPLE_RESULT.model_copy(update={"iterations": 2})),
        ),
    },
    "fit_timeout": _failure_example("fit_timeout", FIT_TIMEOUT_MESSAGE),
    "fit_process_died": _failure_example("fit_process_died", FIT_PROCESS_DIED_MESSAGE),
    "fit_failed": _failure_example("fit_failed", FIT_FAILED_MESSAGE),
}


class StartRequest(FitApiRequest):
    """The body of `POST /api/fit`, and `hall_check`: R_H in m³/C where the fit mode does not fit
    it, for the sign check only. Its points in the fit range count; it holds at most as many points
    as a measurement."""

    hall_check: MeasurementInput | None = None


class StartResponse(BaseModel):
    """Start values in core units, by the parameter names of the fit mode, every parameter of the
    start included. `source` says which candidate has the lowest χ² on the points in the fit range,
    with the engine's default errors: `given` the start sent, `carrier_type` that start with its
    bands set for the carrier type, `net` the neural net's best layout (explicit DPB: lowest χ² on
    S and R_H, ρ setting only the scale A or F), `prefit` a short fit on a few points of each
    quantity (the other models).
    `carrier_type` is the one used, None where neither S nor the request gives one, and
    `carrier_type_from_s` says whether S gave it. `chi2` and `chi2_given` are the χ² of the answer
    and of the start sent, None where it has no curve. `hall_sign_conflict` says that R_H (of the
    mode, or `hall_check`) has the other sign than the carrier type S gives, in its coolest lobe,
    where the bands are all of one type: they cannot fit that, and often the file holds |R_H| or
    another sign convention. Bands of both types can give S and R_H opposite signs, so it is
    never set for them, nor for a carrier type the user chose. The data stay as sent."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "values": {"band_mass": -1.01, "mu_300_k": -196.0},
                    "source": "prefit",
                    "carrier_type": "p",
                    "carrier_type_from_s": True,
                    "chi2": 3.2,
                    "chi2_given": 2900.0,
                    "hall_sign_conflict": False,
                }
            ]
        }
    )

    values: dict[str, float]
    source: Literal["net", "prefit", "carrier_type", "given"]
    carrier_type: CarrierType | None
    carrier_type_from_s: bool
    chi2: float | None
    chi2_given: float | None
    hall_sign_conflict: bool

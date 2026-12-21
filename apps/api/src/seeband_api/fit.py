"""`POST /api/fit`: fit a model to measurements, in a process of its own, as a stream of events.

A request that cannot run is refused with a plain error, before the stream starts. Closing the
connection is how a client stops a fit, so a fit needs no id, and the API keeps no state.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Any, Literal, Self, get_args

import numpy as np
from fastapi import Depends, Request
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from seeband_core import __version__ as CORE_VERSION
from seeband_core.dos_mass import derived_masses
from seeband_core.engine_search import DEFAULT_BUDGET_S, DEFAULT_SEED, DEFAULT_STARTS, error_model
from seeband_core.grain_boundary import has_grain_boundary
from seeband_core.interpolation import in_fit_range
from seeband_core.model_interface import (
    BandParametersFrom,
    Bounds,
    FitAlgorithm,
    FitDiagnostics,
    FitMode,
    FitRequest,
    FitResult,
    FitStatus,
    IterationUpdate,
    Measurement,
    ParameterSpec,
    ParameterStatus,
    Quantity,
)
from seeband_core.nested_band_fit import NESTED_MODES, NESTED_REFUSAL
from seeband_core.nested_three_band_fit import (
    NESTED_KANE_PARABOLIC_MODES,
    NESTED_KANE_PARABOLIC_REFUSAL,
    NESTED_THREE_BAND_MODES,
    NESTED_THREE_BAND_REFUSAL,
)
from seeband_core.two_step_fit import TWO_STEP_REFUSAL, two_step_mode

from seeband_api.fit_runner import (
    FIT_FAILED_MESSAGE,
    FIT_PROCESS_DIED_MESSAGE,
    FIT_TIMEOUT_MESSAGE,
    FitRunnerDep,
)
from seeband_api.fit_worker import run_fit
from seeband_api.models import BoundsResponse
from seeband_api.shared.errors import (
    INTERNAL_ERROR_CODE,
    ApiError,
    ErrorDetail,
    ErrorResponse,
    capped,
)
from seeband_api.shared.request_checks import (
    KANE_MODEL,
    KANE_PARABOLIC_MODEL,
    MAX_PARAMETERS,
    THREE_BAND_MODEL,
    BandInputs,
    FiniteFloat,
    MaxPointsDep,
    Measurements,
    ParameterValues,
    PositiveFloat,
    bounded,
    check_degeneracy,
    check_parameter_names,
    check_point_counts,
    check_scattering,
    find_mode,
    invalid,
    to_measurements,
)
from seeband_api.shared.request_limits import client_key
from seeband_api.shared.request_logging import log_unhandled_exception
from seeband_api.shared.routing import api_router, too_many_requests

router = api_router("fit")


# More names than any mode has parameters.
MAX_HELD = 20
# fit-engine-v1: the budget stays below the default 180 s fit timeout with room for the final
# assessment, and the starts stay a number one budget can refine.
MAX_BUDGET_S = 170.0
MAX_STARTS = 64
_THREE_BAND_ENERGIES = frozenset({"fermi_energy", "b2.edge_offset_k", "b3.edge_offset_k"})


class BoundsInput(BaseModel):
    lower: FiniteFloat
    upper: FiniteFloat

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.lower >= self.upper:
            raise ValueError("lower must be below upper")
        return self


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

    SPB and explicit DPB fit with `verified-sequential-v2`, the default, or `fit-engine-v1`; legacy
    DPB with the first only. Three bands, `model` `tpb` with `band_composition_v1`, fit with
    `fit-engine-v1` only. The engine solves one bounded least-squares problem over every quantity of
    the mode, each residual divided by the stated error of its point. The error is relative by
    default, `relative_errors` (S 0.05, rho 0.05, R_H 0.10 of the model's value, added in quadrature
    to an absolute floor: 1 µV/K for S, 2 % of the largest |R_H|, and 1 % of the largest magnitude
    times ε); a quantity left out takes its default. These errors are treated as independent on
    every point. With interpolated data, `measured_points` gives each quantity's measured point
    count in the range, and the fit counts the quantity as that many points;
    `verified-sequential-v2` takes it too, for its identifiability check and
    `diagnostics.stated_errors`. `error_scales` instead gives absolute errors in SI units, for every
    quantity of the mode. The engine refines the researcher's start and `starts` Latin-hypercube
    points (default 8, seed `seed`, default 1) within one time budget of `budget_s` seconds (default
    150), and reports `budget_reached` with the best point reached when it runs out. `accepted`
    records the error model, budget, starts and seed; `diagnostics.engine` holds χ², χ²/dof,
    residual runs per quantity, the start counts, other minima within the stated Δχ², and for each
    band offset that is not fully identified the range of values within that Δχ² from its χ²
    profile, which takes up to 20 s more of the budget. `band_parameters_from` `seebeck` fits an
    S + ρ or S + ρ + R_H on the engine in two steps, in desktop SeeBand's order: S alone sets the
    band parameters with every band scattering alike, and their statuses, errors and profiles come
    from that step; then all quantities set the rest with those held. The band parameters are E_F
    (SPB), m₂/m₁, the band offset and E_F (explicit DPB, with B = G = 1 and C = D in the S step),
    E_F, the band offsets and mass ratios (TPB, with bᵢ = 1 and equal rᵢ), E_F and the Kane gap
    (SKB), and E_F, the offset, the mass ratio and the Kane gap (Kane + parabolic, with b₂ = 1);
    ionized impurities keep the start's weights, and held weights keep their value. Band masses
    that only set n come from R_H. `nested` (experimental, explicit DPB S + ρ or S + ρ + R_H on the
    engine) fits band 1 alone with band 2 far away, then runs the two-step fit at each point of a
    grid of band 2 offsets and mass ratios, and keeps the point with the lowest χ² of S and R_H,
    or the one-band fit when band 2 does not pay for itself; TPB S + ρ (+ R_H) does the same for
    bands 2 and 3, one band at a time, and KPB S + ρ (+ R_H) for the band that is not the anchor
    (the band of the majority type), with E_K as requested (`nested_three_band_fit`). It streams
    one event per grid point, with no stage. `joint`, the default, fits every quantity at once,
    and is the only choice for other fits (S-only, legacy DPB, other algorithms). Other
    algorithms take none of these but `measured_points`."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "dpb",
                    "fit_mode": "dpb_s",
                    "start": {"m_eff": 1.01, "band_gap": 1000.0, "fermi_energy": -100.0},
                    "bounds": {
                        "m_eff": {"lower": -3.0, "upper": 3.0},
                        "band_gap": {"lower": 0.0, "upper": 4000.0},
                        "fermi_energy": {"lower": -3000.0, "upper": 3000.0},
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
    algorithm: FitAlgorithm = "verified-sequential-v2"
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
    For `fit-engine-v1`, `error_model` is `relative` or `absolute`, and `errors` holds ε or the
    SI error of each fitted quantity, defaults included; `error_scales` repeats an absolute one.
    `budget_s`, `starts` and `seed` are those the fit ran with. They record what the result rests
    on. Neither they nor a converged fit show that the model describes the sample. Results of the
    retired `joint-least-squares-v1` carry its absolute `error_scales` only.
    """

    bounds: dict[str, BoundsResponse]
    band_1_degeneracy: float | None = None
    band_2_degeneracy: float | None = None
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
    relative error above 100 %, another minimum within Δχ² that puts it elsewhere, or E_F in a
    gap), with message "Parameters not uniquely determined". `budget_reached`, also only from
    `fit-engine-v1`, returns the best point reached when the time budget ran out. `failed` returns
    the start values, with fixed text in `message`.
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
                    "parameters": {"m_eff": 0.57, "band_gap": 910.0, "fermi_energy": -35.0},
                    "core_version": CORE_VERSION,
                    "status": "converged",
                    "parameter_errors": {},
                    "at_bounds": [],
                    "known_issues": [],
                    "held": [],
                    "parameter_status": {
                        "m_eff": "estimated",
                        "band_gap": "estimated",
                        "fermi_energy": "estimated",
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
    parameters={"m_eff": 0.57, "band_gap": 910.0, "fermi_energy": -35.0},
    status="converged",
    parameter_errors={},
    at_bounds=[],
    known_issues=[],
    held=[],
    parameter_status={"m_eff": "estimated", "band_gap": "estimated", "fermi_energy": "estimated"},
)
# The mock serves these as they stand, all at once.
_STREAM_EXAMPLES: dict[str, dict[str, Any]] = {
    "single_pass": {
        "value": _stream_example(FitStarted(), FitDone(result=_EXAMPLE_RESULT)),
    },
    "iterative": {
        "value": _stream_example(
            FitStarted(),
            FitIteration(
                iteration=1,
                parameters={"m_eff": 0.8, "band_gap": 950.0, "fermi_energy": -60.0},
            ),
            FitIteration(
                iteration=2,
                parameters={"m_eff": 0.6, "band_gap": 915.0, "fermi_energy": -38.0},
            ),
            FitDone(result=_EXAMPLE_RESULT.model_copy(update={"iterations": 2})),
        ),
    },
    "fit_timeout": _failure_example("fit_timeout", FIT_TIMEOUT_MESSAGE),
    "fit_process_died": _failure_example("fit_process_died", FIT_PROCESS_DIED_MESSAGE),
    "fit_failed": _failure_example("fit_failed", FIT_FAILED_MESSAGE),
}


def refuse(details: list[ErrorDetail]) -> ApiError:
    return ApiError(HTTPStatus.UNPROCESSABLE_CONTENT, "invalid_fit", "Invalid fit", details)


def _check_bounds(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    # check_scattering has passed, so these are the parameters of the chosen scattering.
    specs = {spec.name: spec for spec in fit_mode.parameters_for(body.scattering)}
    details = [
        detail
        for name in body.bounds
        if (detail := _bound_detail(body, name, specs.get(name))) is not None
    ]
    # A fit runs only on bounds a researcher accepted, so the server supplies none of its own.
    for spec in fit_mode.parameters_for(body.scattering):
        if (
            spec.role == "fitted"
            and spec.fit_bounds is not None
            and spec.name not in body.held
            and spec.name not in body.bounds
        ):
            details.append(
                invalid(
                    "missing_bounds",
                    "Choose or accept fit bounds for this parameter",
                    ["bounds", spec.name],
                )
            )
    return details + _magnitude_details(body)


def _bound_detail(body: FitApiRequest, name: str, spec: ParameterSpec | None) -> ErrorDetail | None:
    if spec is None or spec.fit_bounds is None:
        return invalid("parameter_not_fitted", "This fit does not fit it", ["bounds", name])
    if (
        body.scattering in ("acPhDis", "acPhDisGB")
        and name in ("C", "D")
        and body.bounds[name].lower < 0
    ):
        return invalid(
            "negative_bound",
            "Use a nonnegative scattering ratio",
            ["bounds", name, "lower"],
        )
    if not spec.bounds_editable and (
        body.bounds[name].lower != spec.fit_bounds.lower
        or body.bounds[name].upper != spec.fit_bounds.upper
    ):
        return invalid("bounds_not_editable", "These bounds are fixed", ["bounds", name])
    return None


def _magnitude_details(body: FitApiRequest) -> list[ErrorDetail]:
    """Refuse a magnitude's bound below 0, and below or at 0 where the model has no result there."""
    details = []
    # An amplitude is never negative, in any model; SPB A and F take bounds since #261.
    magnitudes: tuple[str, ...] = ("A", "F")
    if body.explicit_settings() is not None:
        magnitudes = ("mass_ratio", "m1", "A", "F", "B", "G")
    elif body.model in (THREE_BAND_MODEL, KANE_PARABOLIC_MODEL):
        # Every three-band parameter but the energies is a magnitude. Masses and amplitudes must
        # be positive, as the model has no result at 0; weights and crossover ratios may be 0.
        magnitudes = tuple(name for name in body.bounds if name not in _THREE_BAND_ENERGIES)
        for name in magnitudes:
            if (name in ("A", "F", "kane_gap_ev") or "mass" in name) and body.bounds[
                name
            ].lower == 0:
                details.append(
                    invalid(
                        "nonpositive_bound",
                        "Use positive bounds for masses and amplitudes",
                        ["bounds", name, "lower"],
                    )
                )
    elif body.model == KANE_MODEL:
        # The model has no result at A = 0 or E_K = 0; the mass and E_F keep their branch.
        magnitudes = ("A", "kane_gap_ev")
        for name in magnitudes:
            if name in body.bounds and body.bounds[name].lower == 0:
                details.append(
                    invalid(
                        "nonpositive_bound",
                        "Use positive bounds for the amplitude and the Kane gap",
                        ["bounds", name, "lower"],
                    )
                )
    for name in magnitudes:
        if name in body.bounds and body.bounds[name].lower < 0:
            details.append(
                invalid(
                    "negative_bound",
                    "Use nonnegative bounds for magnitudes",
                    ["bounds", name, "lower"],
                )
            )
    return details


def _degeneracies(body: FitApiRequest, fit_mode: FitMode) -> tuple[float, float]:
    """N1 and N2 as the core takes them: 1 for a mode without valley multiplicities."""
    if fit_mode.degeneracy is None:
        return 1.0, 1.0
    assert body.band_1_degeneracy is not None and body.band_2_degeneracy is not None
    return body.band_1_degeneracy, body.band_2_degeneracy


def _check_degeneracy(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    if fit_mode.degeneracy is None:
        return check_degeneracy(
            1.0 if body.band_1_degeneracy is None else body.band_1_degeneracy,
            1.0 if body.band_2_degeneracy is None else body.band_2_degeneracy,
            fit_mode,
        )
    # As with bounds, a fit does not run on multiplicities that nobody chose.
    return [
        invalid("missing_degeneracy", "Choose or accept the valley multiplicity", [field])
        for field, value in (
            ("band_1_degeneracy", body.band_1_degeneracy),
            ("band_2_degeneracy", body.band_2_degeneracy),
        )
        if value is None
    ]


def _check_held(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    fitted = {
        spec.name
        for spec in fit_mode.parameters_for(body.scattering if fit_mode.scattering else None)
        if spec.role == "fitted"
    }
    details = [
        invalid("parameter_not_fitted", "This fit does not fit it", ["held", name])
        for name in body.held
        if name not in fitted
    ]
    if not details and fitted and fitted <= set(body.held):
        details.append(invalid("nothing_to_fit", "A fit needs a parameter not held", ["held"]))
    return details


def _check_measurements(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    details = [
        invalid("missing_measurement", "This mode needs it", ["measurements", quantity])
        for quantity in fit_mode.quantities
        if quantity not in body.measurements
    ]
    details += [
        invalid("quantity_not_in_mode", "This mode does not use it", ["measurements", quantity])
        for quantity in body.measurements
        if quantity not in fit_mode.quantities
    ]
    details += [
        invalid("quantity_not_in_mode", "This mode does not use it", [field, quantity])
        for field in ("error_scales", "relative_errors", "measured_points")
        for quantity in getattr(body, field) or {}
        if quantity not in fit_mode.quantities
    ]
    return details


def _finite(parameters: Mapping[str, float]) -> dict[str, float | None]:
    return {
        name: float(value) if np.isfinite(value) else None for name, value in parameters.items()
    }


def _accepted(request: FitRequest, multiplicities: bool) -> AcceptedAssumptions:
    return AcceptedAssumptions(
        bounds={
            name: BoundsResponse(lower=bounds.lower, upper=bounds.upper)
            for name, bounds in request.bounds.items()
            if name not in request.held
        },
        band_1_degeneracy=request.band_1_degeneracy if multiplicities else None,
        band_2_degeneracy=request.band_2_degeneracy if multiplicities else None,
        **_engine_assumptions(request),
    )


def _engine_assumptions(request: FitRequest) -> dict[str, Any]:
    if request.algorithm != "fit-engine-v1":
        return {}
    model = error_model(tuple(request.measurements), request.relative_errors, request.error_scales)
    return {
        "error_model": model.kind,
        "errors": dict(model.values),
        "error_scales": dict(model.values) if model.kind == "absolute" else None,
        "budget_s": DEFAULT_BUDGET_S if request.budget_s is None else request.budget_s,
        "starts": DEFAULT_STARTS if request.starts is None else request.starts,
        "seed": DEFAULT_SEED if request.seed is None else request.seed,
    }


def _to_response(
    result: FitResult,
    accepted: AcceptedAssumptions | None = None,
    band_1_valleys: float | None = None,
) -> FitResponse:
    return FitResponse(
        derived=derived_masses(_finite(result.parameters), band_1_valleys),
        accepted=accepted,
        parameters=_finite(result.parameters),
        status=result.status,
        iterations=result.iterations,
        message=result.message,
        parameter_errors=dict(result.parameter_errors),
        at_bounds=list(result.at_bounds),
        known_issues=list(result.known_issues),
        held=list(result.held),
        algorithm=result.algorithm,
        diagnostics=result.diagnostics,
        parameter_status=dict(result.parameter_status),
    )


def _algorithm_details(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    if body.algorithm == "joint-least-squares-v1":
        return [
            invalid(
                "unsupported_algorithm",
                "joint-least-squares-v1 is retired: three bands use fit-engine-v1",
                ["algorithm"],
            )
        ]
    if body.model == THREE_BAND_MODEL and body.algorithm != "fit-engine-v1":
        return [invalid("unsupported_algorithm", "Three bands use fit-engine-v1", ["algorithm"])]
    if body.model == KANE_PARABOLIC_MODEL and body.algorithm != "fit-engine-v1":
        return [
            invalid(
                "unsupported_algorithm",
                "Kane + parabolic bands use fit-engine-v1",
                ["algorithm"],
            )
        ]
    if body.model == KANE_MODEL and body.algorithm != "fit-engine-v1":
        return [
            invalid(
                "unsupported_algorithm", "The single Kane band uses fit-engine-v1", ["algorithm"]
            )
        ]
    if body.algorithm != "fit-engine-v1" and has_grain_boundary(body.scattering):
        # The staged algorithm's stages hold no grain-boundary parameter: it would leave them.
        return [
            invalid("unsupported_algorithm", "Grain boundaries use fit-engine-v1", ["algorithm"])
        ]
    if (
        body.algorithm == "fit-engine-v1"
        and body.model == "dpb"
        and body.explicit_settings() is None
    ):
        return [
            invalid(
                "unsupported_algorithm",
                "fit-engine-v1 fits DPB in the explicit parameterization only",
                ["algorithm"],
            )
        ]
    if body.algorithm != "fit-engine-v1":
        return [
            invalid(
                "error_scales_not_in_algorithm"
                if name == "error_scales"
                else "engine_option_not_in_algorithm",
                "Only fit-engine-v1 takes it",
                [name],
            )
            for name in (
                "error_scales",
                "relative_errors",
                "budget_s",
                "starts",
                "seed",
            )
            if getattr(body, name) is not None
        ]
    return _error_model_details(body, fit_mode)


def _error_model_details(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    if body.error_scales is not None and body.relative_errors is not None:
        return [
            invalid(
                "error_model_conflict",
                "Give relative or absolute errors, not both",
                ["error_scales"],
            )
        ]
    if body.error_scales is not None:
        return [
            invalid(
                "missing_error_scale",
                "Absolute errors need every quantity",
                ["error_scales", q],
            )
            for q in fit_mode.quantities
            if q not in body.error_scales
        ]
    return []


def _band_parameters_from_details(body: FitApiRequest, fit_mode: FitMode) -> list[ErrorDetail]:
    details = []
    if body.band_parameters_from == "seebeck" and not (
        body.algorithm == "fit-engine-v1"
        and (body.model != "dpb" or body.explicit_settings() is not None)
        and two_step_mode(fit_mode.id)
    ):
        details.append(
            invalid(
                "unsupported_band_parameters_from",
                TWO_STEP_REFUSAL,
                ["band_parameters_from"],
            )
        )
    nested_dpb = (
        body.model == "dpb" and body.explicit_settings() is not None and fit_mode.id in NESTED_MODES
    )
    nested_tpb = body.model == "tpb" and fit_mode.id in NESTED_THREE_BAND_MODES
    nested_kpb = body.model == "kpb" and fit_mode.id in NESTED_KANE_PARABOLIC_MODES
    if body.band_parameters_from == "nested" and not (
        body.algorithm == "fit-engine-v1" and (nested_dpb or nested_tpb or nested_kpb)
    ):
        details.append(
            invalid(
                "unsupported_band_parameters_from",
                {"tpb": NESTED_THREE_BAND_REFUSAL, "kpb": NESTED_KANE_PARABOLIC_REFUSAL}.get(
                    body.model, NESTED_REFUSAL
                ),
                ["band_parameters_from"],
            )
        )
    return details


def _measurements_in_range(body: FitApiRequest) -> dict[Quantity, Measurement]:
    measurements = {}
    for quantity, measurement in to_measurements(body.measurements).items():
        inside = in_fit_range(measurement, body.min_temperature_k, body.max_temperature_k)
        if inside.temperature_k.size == 0:
            raise refuse(
                [
                    invalid(
                        "no_points_in_range",
                        "The fit range holds none of these points",
                        ["measurements", quantity],
                    )
                ]
            )
        measurements[quantity] = inside
    return measurements


def to_core_request(body: FitApiRequest, max_points: int) -> tuple[str, FitRequest]:
    description, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_fit", "Invalid fit", body.explicit_settings()
    )
    scattering_details = check_scattering(body.scattering, fit_mode)
    details = [
        *scattering_details,
        *_check_degeneracy(body, fit_mode),
        *check_parameter_names(list(body.start), "start", fit_mode, body.scattering),
        *_check_measurements(body, fit_mode),
        *check_point_counts(body.measurements, max_points),
    ]
    details += _algorithm_details(body, fit_mode)
    details += _band_parameters_from_details(body, fit_mode)
    # The bounds depend on the scattering type, so this needs a valid one.
    if not scattering_details:
        details += _check_bounds(body, fit_mode)
        details += _check_held(body, fit_mode)
    if details:
        raise refuse(details)

    measurements = _measurements_in_range(body)

    band_1, band_2 = _degeneracies(body, fit_mode)
    return description.id, FitRequest(
        fit_mode=fit_mode.id,
        measurements=measurements,
        start=body.start,
        bounds={name: Bounds(b.lower, b.upper) for name, b in body.bounds.items()},
        scattering=body.scattering,
        explicit_bands=body.explicit_settings(),
        band_structure=body.band_structure(),
        band_1_degeneracy=band_1,
        band_2_degeneracy=band_2,
        extrapolated=body.extrapolated,
        held=frozenset(body.held),
        algorithm=body.algorithm,
        error_scales=body.error_scales,
        relative_errors=body.relative_errors,
        budget_s=body.budget_s,
        starts=body.starts,
        seed=body.seed,
        measured_points=body.measured_points,
        band_parameters_from=body.band_parameters_from,
    )


class _FitEventStream(EventSourceResponse):
    """Keeps errors as JSON in the contract, as they are, with the 200 still as a stream.

    FastAPI writes the 200 as `text/event-stream` itself, and lists every other response of a route
    under this media type.
    """

    media_type = "application/json"


@dataclass(eq=False)
class _AcceptedFit:
    task: asyncio.Task[FitResult]
    events: asyncio.Queue[FitEvent | None]
    accepted: AcceptedAssumptions
    # N₁ of the request, for the derived DOS mass: of three bands' first, or of explicit DPB.
    band_1_valleys: float | None = None


async def _accept_fit(
    body: FitApiRequest, request: Request, runner: FitRunnerDep, max_points: MaxPointsDep
) -> AsyncIterator[_AcceptedFit]:
    """Refuses a request or takes its place in the queue, before the response starts.

    The fit belongs to the request rather than to the stream, whose generator a disconnect can stop
    before its first step. So the fit always ends here, however the request ends. If this is itself
    cancelled, at a stop of the server, the task still ends its process.
    """
    model_id, core_request = to_core_request(body, max_points)
    _, fit_mode = find_mode(
        body.model, body.fit_mode, "invalid_fit", "Invalid fit", body.explicit_settings()
    )
    accepted = _accepted(core_request, fit_mode.degeneracy is not None)
    events: asyncio.Queue[FitEvent | None] = asyncio.Queue()

    def on_iteration(update: IterationUpdate) -> None:
        events.put_nowait(
            FitIteration(
                iteration=update.iteration,
                parameters=_finite(update.parameters),
                chi2=update.chi2,
                stage=update.stage,  # type: ignore[arg-type]
                elapsed_s=update.elapsed_s,
                start=update.start,
            )
        )

    task = runner.submit(
        run_fit,
        model_id,
        core_request,
        client=client_key(request.scope),
        on_started=lambda: events.put_nowait(FitStarted()),
        on_iteration=on_iteration,
    )
    task.add_done_callback(lambda _: events.put_nowait(None))
    try:
        band_structure = core_request.band_structure
        band_1_valleys = (
            float(band_structure.valleys[0])
            if band_structure is not None
            else core_request.band_1_degeneracy
            if fit_mode.degeneracy is not None
            else None
        )
        yield _AcceptedFit(task, events, accepted, band_1_valleys)
    finally:
        task.cancel()
        await asyncio.wait([task])


def _last_event(
    task: asyncio.Task[FitResult],
    accepted: AcceptedAssumptions | None = None,
    band_1_valleys: float | None = None,
) -> FitEvent:
    try:
        return FitDone(result=_to_response(task.result(), accepted, band_1_valleys))
    except ApiError as error:
        return FitError(error=capped(error.code, error.message, error.details or []))
    except Exception as error:
        # The response has started, so a client learns of this only from an event.
        log_unhandled_exception(error)
        return FitError(
            error=ErrorResponse(
                code=INTERNAL_ERROR_CODE, message="Internal server error", details=[]
            )
        )


@router.post(
    "/fit",
    response_class=_FitEventStream,
    response_model_exclude_none=True,
    responses={
        200: {
            "description": "Events of the fit. The last is `done` or `error`",
            "content": {"text/event-stream": {"examples": _STREAM_EXAMPLES}},
        },
        429: too_many_requests(("fit_queue_full", "client_fit_limit", "rate_limited")),
    },
)
async def post_fit(fit: Annotated[_AcceptedFit, Depends(_accept_fit)]) -> AsyncIterable[FitEvent]:
    while (event := await fit.events.get()) is not None:
        yield event
    yield _last_event(fit.task, fit.accepted, fit.band_1_valleys)

"""SPB and DPB on `fit-engine-v1` (fit redesign, phase 2).

The engine (`seeband_core.fit_engine`) fits every quantity of the mode at once under the stated
error model, from the researcher's start and a fixed-seed multistart, within one time budget;
`seeband_core.engine_fit` turns its outcome into a result as it does for TPB. This module gives the
engine the physics only, unchanged: each quantity comes from `verified_fit._evaluate_quantity`, the
same kernels and μ(T) solves as `verified-sequential-v2` and `POST /api/calc`, at each quantity's
measured temperatures in ascending order. No formula, bound or default changes.

What the verified fit does, the engine keeps:
- The bounds are those the request accepted, limited to the start's carrier branch as in
  `verified_fit.fitted_bounds`: a signed SPB band mass, and the legacy DPB m_eff, keep the sign of
  their start. The same start checks refuse the same requests, such as an SPB start mass whose
  carrier type contradicts the sign of R_H.
- Where the model has no result (no finite μ(T), a Fermi energy outside the bands, values that are
  not finite), a trial is outside the domain, which the engine skips or steps back from.

Two bands of the same type (explicit `vb_vb` or `cb_cb`) give the same curves when they swap:
band 1 takes band 2's edge, N^(2/3)·m and conductivity prefactor A·(N/N₁)·b·m₁/m, and the energies
shift with the new band 1. With equal valley counts the swap is a relabelling, and a solution is
mapped to the canonical order, band 1 the edge nearest the gap (the higher valence edge, the lower
conduction edge), so that a twin is one solution; it keeps its labels where its image lies outside
the bounds, where it is held by a bound, or where a held parameter rules the swap out. With
different valley counts the swap is an exact twin the data cannot tell apart, reported as an
alternative, and every parameter it moves is not determined: which band has the extra valleys is
open. A swap is used only where the curves agree to `_TWIN_RTOL` with every parameter the
fit holds unchanged.

The legacy DPB parameterization (m_eff, band_gap) stays on `verified-sequential-v2`: its two-band
relabelling is not derived here, so the engine refuses it rather than report a twin as determined.
"""

import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np

from seeband_core import math_module as mm
from seeband_core.band_composition import DISTANT_BAND_PUSH, distant_bands
from seeband_core.engine_fit import (
    ALGORITHM,
    CallbackFailed,
    EngineFit,
    check_engine_options,
    unit_coordinate,
)
from seeband_core.explicit_transport import fast_explicit_curves
from seeband_core.fit_engine import DEFAULT_BUDGET_S, OutsideDomain
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.known_issues import active_issue_ids, fermi_energy_in_gap
from seeband_core.model_interface import (
    Bounds,
    ExplicitBands,
    FitMode,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    Quantity,
)

if TYPE_CHECKING:
    from seeband_core.band_models import DpbModel
from seeband_core.verified_fit import (
    NonFiniteModelError,
    _CheckedRootProvider,
    _evaluate_quantity,
    fitted_bounds,
)

# Where the model has no result: no finite μ(T) (a zero mass, a Fermi energy outside the bands),
# carriers too few to represent, or values that are not finite. A base `ChemicalPotentialError`
# (a root that cannot be certified) is not among them.
_DOMAIN_ERRORS = (
    mm.NoFiniteChemicalPotentialError,
    mm.NoCarriersError,
    NonFiniteModelError,
    OverflowError,
    ZeroDivisionError,
    FloatingPointError,
)
_DOMAIN_MESSAGES = (
    "Conductivity amplitude must be positive",
    "Zero-temperature density overflow",
    "Explicit bands require finite positive masses",
    "Mixed scattering ratios must be finite and nonnegative",
)
# A relabelled solution must give the same curves to this relative tolerance.
_TWIN_RTOL = 1e-9
ENERGIES = ("fermi_energy", "band_gap", "band_offset_k")


def fit_on_engine(
    request: FitRequest, fit_mode: FitMode, on_iteration: IterationCallback | None = None
) -> FitResult:
    """Fit `request` with `fit-engine-v1`. `fit_mode` holds this scattering's parameters, as
    `fit_verified` takes it, and `_BandModel._check_fit` has passed."""
    dpb = fit_mode.id.startswith("dpb")
    if dpb and request.explicit_bands is None:
        raise ValueError("fit-engine-v1 fits DPB in the explicit parameterization only")
    check_engine_options(request, fit_mode.quantities)
    for name, limits in request.bounds.items():
        if name in ("C", "D") and request.scattering != "acPhDis":
            continue
        if not (np.isfinite(limits.lower) and np.isfinite(limits.upper)):
            raise ValueError(f"The bounds of {name} must be finite")
    # The verified fit's own checks of the start and its carrier-branch bounds, which it reports
    # as a failed fit with the same fixed text.
    try:
        branch = fitted_bounds(request, fit_mode)
    except ValueError as error:
        return _failed(request, error)
    fitted = sorted(branch)
    free = [name for name in _in_mode_order(fit_mode, fitted) if name not in request.held]
    bounds = {name: branch[name] for name in free}
    for name, limits in bounds.items():
        if not (np.isfinite(limits.lower) and np.isfinite(limits.upper)):
            raise ValueError(f"The bounds of {name} must be finite")
    data: dict[Quantity, tuple[np.ndarray, np.ndarray]] = {}
    for q in fit_mode.quantities:
        m = request.measurements[q]
        order = np.argsort(m.temperature_k, kind="stable")
        data[q] = (
            np.asarray(m.temperature_k, dtype=float)[order],
            np.asarray(m.values, dtype=float)[order],
        )
    fit = _BandEngineFit(
        request, fit_mode, request.scattering, dict(request.start), free, bounds, data
    )
    try:
        return fit.run(on_iteration)
    except CallbackFailed as failed:
        # The callback's own error is the caller's, never a failed fit.
        raise failed.error from None
    except ValueError as error:
        # Outside the model's domain trials are skipped; anything else, such as a μ(T) that cannot
        # be certified, ends the fit as the verified fit ends it.
        return _failed(request, error)


def _failed(request: FitRequest, error: ValueError) -> FitResult:
    """A failed fit with the verified fit's fixed text for `error`, and the start values."""
    from seeband_core.band_models import _failure_message, _log_failure

    _log_failure(error)
    return FitResult(
        dict(request.start),
        "failed",
        message=_failure_message(error),
        held=tuple(sorted(request.held)),
        algorithm=ALGORITHM,
    )


def _in_mode_order(fit_mode: FitMode, names: list[str]) -> list[str]:
    order = [spec.name for spec in fit_mode.parameters]
    return sorted(names, key=lambda n: order.index(n) if n in order else len(order))


# Band signs (VB −1, CB +1) of bands 1 and 2 in each explicit configuration.
_CONFIGURATION_SIGNS = {"vb_vb": (-1.0, -1.0), "vb_cb": (-1.0, 1.0), "cb_cb": (1.0, 1.0)}


class _BandEngineFit(EngineFit):
    """SPB or DPB as a `fit_engine.FitProblem`; `EngineFit` makes the result."""

    energies = ENERGIES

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
        super().__init__(request, fit_mode, scattering, start, free, bounds, data)
        self.explicit: ExplicitBands | None = request.explicit_bands
        self.ratio = request.band_2_degeneracy / request.band_1_degeneracy
        # Exact reuse of successful SPB and legacy μ(T) roots, keyed by every input, as in the
        # verified fit; explicit DPB reuses its roots through `reuse_explicit_potentials`.
        self._roots = _CheckedRootProvider()
        # Explicit DPB fits run on the fast model (`_predict_explicit`), accurate to about 1e-10,
        # so their refinements stop above that rounding; SPB keeps the exact model and 1e-12.
        self._last_mu: dict[tuple[str, bytes], np.ndarray] = {}
        self._fast_roots: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        if self.explicit is not None:
            self.fine_tolerance = 1e-9
        self._swappable = (
            self.explicit is not None
            and self.explicit.band_configuration in ("vb_vb", "cb_cb")
            and fit_mode.id.startswith("dpb")
        )

    def predict(
        self,
        values: Mapping[str, float],
        subset: Mapping[Quantity, np.ndarray] | None = None,
    ) -> dict[Quantity, np.ndarray]:
        if self.explicit is not None:
            return self._predict_explicit(values, subset)
        out: dict[Quantity, np.ndarray] = {}
        for q, (t, _) in self.data.items():
            temperatures = t if subset is None else t[subset[q]]
            try:
                with np.errstate(all="ignore"):
                    prediction = _evaluate_quantity(
                        q,
                        temperatures,
                        values,
                        self.mode.id,
                        self.scattering,
                        self.ratio,
                        root_provider=self._roots,
                        band_1_degeneracy=self.request.band_1_degeneracy,
                        band_2_degeneracy=self.request.band_2_degeneracy,
                        explicit_bands=self.explicit,
                    )
            except _DOMAIN_ERRORS as error:
                raise OutsideDomain from error
            except ValueError as error:
                # A plain ValueError is the model's domain only where an explicit band check says
                # so, as an amplitude of 0 at its lower bound or a density overflow. Anything else,
                # and a μ(T) the solver cannot certify inside the domain, fails the fit, as in the
                # verified fit, instead of becoming a silent hole in parameter space.
                if isinstance(error, mm.ChemicalPotentialError) or not str(error).startswith(
                    _DOMAIN_MESSAGES
                ):
                    raise
                raise OutsideDomain from error
            prediction = np.asarray(prediction, dtype=float)
            if prediction.shape != temperatures.shape or not np.isfinite(prediction).all():
                raise OutsideDomain
            out[q] = prediction
        return out

    def _predict_explicit(
        self,
        values: Mapping[str, float],
        subset: Mapping[Quantity, np.ndarray] | None,
    ) -> dict[Quantity, np.ndarray]:
        """Explicit DPB from the fit's fast model (`fast_explicit_curves`), each quantity at its own
        temperatures and of the same kind as `_evaluate_quantity` asks for: S alone for S, so that
        σ and ρ cannot fail a trial point at temperatures only S was measured at. μ(T) is
        warm-started from the last solve on that quantity's grid."""
        assert self.explicit is not None
        out: dict[Quantity, np.ndarray] = {}
        for q, (t, _) in self.data.items():
            temperatures = t if subset is None else t[subset[q]]
            key = (q, temperatures.tobytes())
            try:
                with np.errstate(all="ignore"):
                    curves, mu = fast_explicit_curves(
                        self.explicit,
                        self.mode.id,
                        values,
                        temperatures,
                        self.scattering,
                        self.request.band_1_degeneracy,
                        self.request.band_2_degeneracy,
                        guess_k=self._last_mu.get(key),
                        cache=self._fast_roots,
                        kind="seebeck" if q == "seebeck" else "measured",
                    )
            except _DOMAIN_ERRORS as error:
                raise OutsideDomain from error
            except ValueError as error:
                # As in `predict`: only an explicit band check's ValueError is the model's domain.
                if isinstance(error, mm.ChemicalPotentialError) or not str(error).startswith(
                    _DOMAIN_MESSAGES
                ):
                    raise
                raise OutsideDomain from error
            if key not in self._last_mu and len(self._last_mu) >= 16:
                self._last_mu.pop(next(iter(self._last_mu)))
            self._last_mu[key] = mu
            prediction = np.asarray(curves[CURVE_NAMES[q]], dtype=float)
            if prediction.shape != temperatures.shape or not np.isfinite(prediction).all():
                raise OutsideDomain
            out[q] = prediction
        return out

    def bound_partner_moves(
        self, values: Mapping[str, float], active: Sequence[str]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        # acPhDis: f = T/(T + 300 K·C). Where 300 K·C ≫ T_max, f ≈ T/(300 K·C), so σ₁ fixes
        # only A/C, and σ₂ = σ₁·B·(T+Θ₁)/(T+Θ₂) goes with A·B/D once D is there too. The scale
        # k^e of each parameter in the trade-off: (A, C) × k with B / k when B is free, or with D
        # × k when B is held and D is at its upper bound; for D alone, (B, D) × k. Held B with D
        # inside pins A through band 2. The engine moves inward along it and flags the partners
        # only if the curves do not see the move.
        if self.scattering != "acPhDis":
            return []

        def at_upper(name: str) -> bool:
            return name in active and unit_coordinate(self.bounds[name], float(values[name])) >= 0.5

        moves: list[tuple[tuple[str, ...], dict[str, float]]] = []
        if at_upper("C") and "A" in self.free:
            if "B" in self.free:
                moves.append((("A", "B"), {"C": 1.0, "A": 1.0, "B": -1.0}))
            elif at_upper("D"):
                moves.append((("A",), {"C": 1.0, "A": 1.0, "D": 1.0}))
            else:
                moves.append((("A",), {"C": 1.0, "A": 1.0}))
        if at_upper("D") and "B" in self.free:
            moves.append((("B",), {"D": 1.0, "B": 1.0}))
        return moves

    def canonical_labelling(self) -> bool:
        return self._swappable and self.request.band_1_degeneracy == self.request.band_2_degeneracy

    def canonical(self, values: Mapping[str, float]) -> Mapping[str, float]:
        """Equal valley counts: band 1 is the edge nearest the gap, so `band_offset_k` ≤ 0 for two
        valence bands and ≥ 0 for two conduction bands."""
        if not self.canonical_labelling():
            return values
        assert self.explicit is not None
        offset = float(values["band_offset_k"])
        inverted = offset > 0 if self.explicit.band_configuration == "vb_vb" else offset < 0
        if not inverted:
            return values
        mapped = self._swap(values)
        return values if mapped is None else mapped

    def exact_twins(self, values: Mapping[str, float]) -> list[dict[str, float]]:
        """Different valley counts: the swap, which may lie outside the bounds."""
        if not self._swappable or self.canonical_labelling():
            return []
        twin = self._swap(values)
        return [] if twin is None else [twin]

    def _swap(self, values: Mapping[str, float]) -> dict[str, float] | None:
        """Bands 1 and 2 exchanged, or None where the curves differ by more than `_TWIN_RTOL`."""
        n = (float(self.request.band_1_degeneracy), float(self.request.band_2_degeneracy))
        m1 = float(values["m1"])
        masses = (m1, m1 * float(values["mass_ratio"]))
        dos = [n[i] ** (2 / 3) * masses[i] for i in range(2)]
        dis = self.scattering == "dis"
        amplitude_name, weight_name = ("F", "G") if dis else ("A", "B")
        amplitude = float(values.get(amplitude_name, 1.0))
        weights = (1.0, float(values.get(weight_name, 1.0)))
        prefactor = [amplitude * n[i] / n[0] * weights[i] * m1 / masses[i] for i in range(2)]
        new_masses = (dos[1] / n[0] ** (2 / 3), dos[0] / n[1] ** (2 / 3))
        new_amplitude = prefactor[1]
        offset = float(values["band_offset_k"])
        mapped = dict(values)
        mapped["m1"] = new_masses[0]
        mapped["mass_ratio"] = new_masses[1] / new_masses[0]
        mapped["band_offset_k"] = -offset
        if "fermi_energy" in values:
            mapped["fermi_energy"] = float(values["fermi_energy"]) - offset
        if amplitude_name in values:
            mapped[amplitude_name] = new_amplitude
        if weight_name in values:
            mapped[weight_name] = (
                prefactor[0] * new_masses[1] / (new_amplitude * n[1] / n[0] * new_masses[0])
            )
        if "C" in values and "D" in values:
            mapped["C"], mapped["D"] = float(values["D"]), float(values["C"])
        for name in values:
            if name not in self.free:
                mapped[name] = values[name]
        try:
            before, after = self.predict(values), self.predict(mapped)
        except OutsideDomain:
            return None
        for q in before:
            scale = float(np.max(np.abs(before[q]))) or 1.0
            if not float(np.max(np.abs(after[q] - before[q]))) <= _TWIN_RTOL * scale:
                return None
        return mapped

    def fermi_energy_in_gap(self, values: Mapping[str, float]) -> bool:
        if not self.mode.id.startswith("dpb"):
            return False
        return fermi_energy_in_gap(values, self.explicit)

    def distant_offsets(self, values: Mapping[str, float]) -> dict[str, float]:
        # Explicit DPB with a Fermi energy only: with a fixed density there is no 0 K E_F to measure
        # the distance from, and SPB has no offset.
        if (
            self.explicit is None
            or "band_offset_k" not in self.free
            or "fermi_energy" not in values
        ):
            return {}
        signs = _CONFIGURATION_SIGNS[self.explicit.band_configuration]
        offset = float(values["band_offset_k"])
        far = distant_bands(signs, (0.0, offset), float(values["fermi_energy"]), self.energy_floor)
        if not far[1]:
            return {}
        # Band 2's edge is the offset: moving it by sign·Δ empties that band further.
        return {"band_offset_k": offset + signs[1] * DISTANT_BAND_PUSH * self.energy_floor}

    def distant_shifts(
        self, values: Mapping[str, float]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        # Band 1's edge is the zero of both E_F and the offset, so moving it further out keeps
        # E_F − offset and moves both by the same amount. Possible only with E_F (explicit DPB
        # with a Fermi energy) and the offset both free.
        if (
            self.explicit is None
            or "band_offset_k" not in self.free
            or "fermi_energy" not in self.free
        ):
            return []
        signs = _CONFIGURATION_SIGNS[self.explicit.band_configuration]
        offset = float(values["band_offset_k"])
        fermi = float(values["fermi_energy"])
        far = distant_bands(signs, (0.0, offset), fermi, self.energy_floor)
        if not far[0]:
            return []
        # Lowering s₁·E_F empties band 1: E_F and the offset both move by −s₁·Δ.
        shift = -signs[0] * DISTANT_BAND_PUSH * self.energy_floor
        return [
            (
                ("band_offset_k", "fermi_energy"),
                {"band_offset_k": offset + shift, "fermi_energy": fermi + shift},
            )
        ]

    def issues(self, values: Mapping[str, float]) -> tuple[str, ...]:
        return active_issue_ids(
            self.mode,
            self.scattering,
            values,
            self.ratio,
            extrapolated=self.request.extrapolated,
            explicit_bands=self.explicit,
        )


# The band parameters of an explicit DPB fit that S alone sets in a two-step fit (desktop SeeBand's
# order): the second step holds them and fits the scattering and normalisation to the rest.
BAND_PARAMETERS = ("mass_ratio", "band_offset_k", "fermi_energy")
TWO_STEP_MODES = ("dpb_s_rho", "dpb_s_rho_rh")
# The share of the budget the S step may use; the second step has the rest.
SEEBECK_STEP_SHARE = 0.4
# Worse statuses first: a two-step fit has the worse of its two steps' statuses.
_STATUS_ORDER = (
    "failed",
    "stopped",
    "budget_reached",
    "iteration_limit",
    "stalled",
    "not_determined",
    "converged",
)


def fit_in_two_steps(
    model: "DpbModel",
    request: FitRequest,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """An explicit DPB S + ρ (+ R_H) fit on the engine as desktop SeeBand does it: S alone sets
    `BAND_PARAMETERS`, then the mode's other quantities set the remaining parameters with those
    held. The result has the S step's values, statuses, errors and profiles for the band
    parameters and the second step's for the others; its status is the worse of the two. The
    S step's iterations reach `on_iteration` as the quick pass, each with the second step's start
    values for the parameters S does not fit, so that every curve can be drawn."""
    first, _ = model._mode_and_scattering("dpb_s", request.scattering, request.explicit_bands)
    specs = {spec.name for spec in first.parameters_for(request.scattering)}
    fitted = {
        spec.name for spec in first.parameters_for(request.scattering) if spec.role == "fitted"
    }
    second = model._request_mode(request.fit_mode, request.explicit_bands)
    rest = {
        spec.name
        for spec in second.parameters_for(request.scattering)
        if spec.role == "fitted" and spec.name not in BAND_PARAMETERS
    } - request.held
    if not (fitted & set(BAND_PARAMETERS)) - request.held or not rest:
        # With every band parameter held, or nothing else left to fit, one step is the fit.
        return model.fit(replace(request, band_parameters_from="joint"), on_iteration)
    budget = DEFAULT_BUDGET_S if request.budget_s is None else float(request.budget_s)
    step_1 = replace(
        request,
        fit_mode="dpb_s",
        measurements={"seebeck": request.measurements["seebeck"]},
        start={n: v for n, v in request.start.items() if n in specs},
        bounds={n: b for n, b in request.bounds.items() if n in fitted},
        held=frozenset(request.held & fitted),
        relative_errors=None
        if request.relative_errors is None
        else {q: e for q, e in request.relative_errors.items() if q == "seebeck"},
        error_scales=None
        if request.error_scales is None
        else {q: e for q, e in request.error_scales.items() if q == "seebeck"},
        measured_points=None
        if request.measured_points is None
        else {q: n for q, n in request.measured_points.items() if q == "seebeck"},
        budget_s=SEEBECK_STEP_SHARE * budget,
        band_parameters_from="joint",
    )
    began = time.monotonic()
    count = [0, 0]  # the S step's iterations, the last one reported in this step

    def relay_first(update: IterationUpdate) -> None:
        assert on_iteration is not None
        count[0] = max(count[0], update.iteration)
        on_iteration(
            replace(
                update,
                parameters=dict(request.start) | dict(update.parameters),
                stage="quick",
                start=f"S:{update.start}",
            )
        )

    result_1 = model.fit(step_1, None if on_iteration is None else relay_first)
    if result_1.status in ("failed", "stopped"):
        return replace(result_1, parameters=dict(request.start) | dict(result_1.parameters))
    hold = tuple(n for n in BAND_PARAMETERS if n in fitted and n not in request.held)
    left = max(budget - (time.monotonic() - began), 1.0)
    step_2 = replace(
        request,
        start=dict(request.start) | {n: float(result_1.parameters[n]) for n in hold},
        held=frozenset(request.held | set(hold)),
        bounds={n: b for n, b in request.bounds.items() if n not in hold},
        budget_s=left,
        band_parameters_from="joint",
    )

    def relay_second(update: IterationUpdate) -> None:
        assert on_iteration is not None
        on_iteration(replace(update, iteration=count[0] + update.iteration))

    result_2 = model.fit(step_2, None if on_iteration is None else relay_second)
    if result_2.status == "failed":
        return result_2
    status = min(
        (result_1.status, result_2.status),
        key=lambda s: _STATUS_ORDER.index(s) if s in _STATUS_ORDER else 0,
    )
    statuses = dict(result_2.parameter_status) | {
        n: result_1.parameter_status[n] for n in hold if n in result_1.parameter_status
    }
    errors = dict(result_2.parameter_errors) | {
        n: e for n, e in result_1.parameter_errors.items() if n in hold
    }
    at_bounds = tuple(
        dict.fromkeys((*(n for n in result_1.at_bounds if n in hold), *result_2.at_bounds))
    )
    diagnostics = result_2.diagnostics
    if diagnostics is not None:
        first_diagnostics = result_1.diagnostics
        engine = diagnostics.engine
        first_engine = None if first_diagnostics is None else first_diagnostics.engine
        unidentified = tuple(
            dict.fromkeys(
                (
                    *(
                        n
                        for n in (first_diagnostics.unidentified if first_diagnostics else ())
                        if n in hold
                    ),
                    *diagnostics.unidentified,
                )
            )
        )
        if engine is not None:
            engine = replace(
                engine,
                band_parameters_from="seebeck",
                seebeck_step=first_engine,
                profiles=dict(first_engine.profiles if first_engine is not None else {})
                | dict(engine.profiles),
            )
        diagnostics = replace(
            diagnostics,
            engine=engine,
            unidentified=unidentified,
            stage_consistent=diagnostics.stage_consistent
            and (first_diagnostics is None or first_diagnostics.stage_consistent),
        )
    message = result_2.message if result_2.status == status else result_1.message
    if status == "not_determined" and message is None:
        message = "Parameters not uniquely determined"
    return replace(
        result_2,
        status=status,
        message=message,
        parameter_errors=errors,
        parameter_status=statuses,
        at_bounds=at_bounds,
        held=tuple(sorted(request.held)),
        diagnostics=diagnostics,
    )


__all__ = ["BAND_PARAMETERS", "ENERGIES", "fit_in_two_steps", "fit_on_engine"]

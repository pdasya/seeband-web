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
    request: FitRequest,
    fit_mode: FitMode,
    on_iteration: IterationCallback | None = None,
    *,
    quantities: Sequence[Quantity] | None = None,
    profile_offsets: bool = True,
) -> FitResult:
    """Fit `request` with `fit-engine-v1`. `fit_mode` holds this scattering's parameters, as
    `fit_verified` takes it, and `_BandModel._check_fit` has passed. `quantities`, a subset of the
    mode's, fits only those, with the mode's model, as a two-step fit's S step does;
    `profile_offsets` False leaves out the band offsets' χ² profiles."""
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
    for q in fit_mode.quantities if quantities is None else quantities:
        m = request.measurements[q]
        order = np.argsort(m.temperature_k, kind="stable")
        data[q] = (
            np.asarray(m.temperature_k, dtype=float)[order],
            np.asarray(m.values, dtype=float)[order],
        )
    fit = _BandEngineFit(
        request, fit_mode, request.scattering, dict(request.start), free, bounds, data
    )
    fit.profile_offsets = profile_offsets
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

    def profile_bounds(self, name: str) -> Bounds:
        """Two bands of one type with equal valleys: the profile of the offset stays on the
        canonical side of 0, as the search does, since the other side is the same fit relabelled."""
        bound = self.bounds[name]
        if name != "band_offset_k" or not self.canonical_labelling():
            return bound
        assert self.explicit is not None
        if self.explicit.band_configuration == "vb_vb":
            return Bounds(bound.lower, min(bound.upper, 0.0))
        return Bounds(max(bound.lower, 0.0), bound.upper)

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


# The band parameters of an explicit DPB fit that S sets in a two-step fit (desktop SeeBand's
# order): S fits them with equal scattering in both bands, then the mode's quantities fit the others
# with these held. S cannot tell band 2's distance from its weight (m₂/m₁ and B trade off), so the
# S step fixes the weight as the S-only mode does; desktop SeeBand does much the same with B bound
# to 0.9–1.1. One pass: alternating the steps with B free drifts along that trade-off.
BAND_PARAMETERS = ("mass_ratio", "band_offset_k", "fermi_energy")
TWO_STEP_MODES = ("dpb_s_rho", "dpb_s_rho_rh")
# The band weights of the S step for every law but ionized impurities (`fit_in_two_steps`).
EQUAL_WEIGHTS = {"B": 1.0, "G": 1.0, "C": 1.0, "D": 1.0}
# The share of the budget the first S step may use.
SEEBECK_STEP_SHARE = 0.3
# Worse statuses first: a two-step fit has the worse of its last steps' statuses.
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
    """An explicit DPB S + ρ (+ R_H) fit on the engine in desktop SeeBand's order, in one pass.
    The S step fits `BAND_PARAMETERS` to S alone with the mode's own model and equal scattering in
    both bands (`EQUAL_WEIGHTS`, the S-only mode's assumption; ionized impurities keep the start's
    B), every other parameter held. The second step fits the other parameters to all of the mode's
    quantities, S included, with the band parameters held, from the request's start; where it
    moves B, C or D away from equal weights, the S curve it ends with differs from the S step's,
    which the S residuals show.

    The result has the S step's values, statuses, errors and profiles for the band parameters and
    the second step's for the others, which are conditional on the band parameters
    (`EngineReport.conditional_on`); its status is the worse of the two steps'. S steps reach
    `on_iteration` as the quick pass, labelled "S:" and carrying every parameter."""
    from seeband_core.band_models import _fitted_names
    from seeband_core.explicit_transport import reuse_explicit_potentials

    fit_mode, _ = model._mode_and_scattering(
        request.fit_mode, request.scattering, request.explicit_bands
    )
    fitted = set(_fitted_names(fit_mode, request.scattering))
    band = [n for n in BAND_PARAMETERS if n in fitted and n not in request.held]
    rest = [n for n in fitted if n not in BAND_PARAMETERS and n not in request.held]
    if not band:
        # Nothing for S to set: one fit of the other parameters is the fit.
        return model.fit(replace(request, band_parameters_from="joint"), on_iteration)
    budget = DEFAULT_BUDGET_S if request.budget_s is None else float(request.budget_s)
    began = time.monotonic()
    counted = [0, 0.0]  # iterations and seconds of the steps before this one

    def relay(label: str | None, offset: tuple[int, float]) -> IterationCallback | None:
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
                moved = replace(moved, stage="quick", start=f"{label}{update.start}")
            callback(moved)

        return forward

    def left() -> float:
        return max(budget - (time.monotonic() - began), 0.0)

    def s_step(values: Mapping[str, float], first: bool, final: bool) -> FitResult:
        held_here = frozenset(request.held | set(rest))
        step = replace(
            request,
            start=dict(values),
            held=held_here,
            bounds={n: b for n, b in request.bounds.items() if n in band},
            # The error maps stay whole: the engine checks them against the mode's quantities and
            # uses only those it is given data for.
            measured_points=_only_seebeck(request.measured_points),
            budget_s=max(SEEBECK_STEP_SHARE * budget if first else left(), 1e-3),
            starts=request.starts if first else 0,
            band_parameters_from="joint",
        )
        with reuse_explicit_potentials():
            return fit_on_engine(
                step,
                fit_mode,
                relay("S:", (int(counted[0]), time.monotonic() - began)),
                quantities=("seebeck",),
                profile_offsets=final,
            )

    def other_step(values: Mapping[str, float], first: bool) -> FitResult:
        step = replace(
            request,
            start=dict(values),
            held=frozenset(request.held | set(band)),
            bounds={n: b for n, b in request.bounds.items() if n not in band},
            budget_s=max(left(), 1e-3),
            starts=request.starts if first else 0,
            band_parameters_from="joint",
        )
        with reuse_explicit_potentials():
            return fit_on_engine(
                step, fit_mode, relay(None, (int(counted[0]), time.monotonic() - began))
            )

    values = dict(request.start)
    # Equal scattering in both bands for the S step, as the S-only mode assumes: B = G = 1 and,
    # for acPhDis, C = D (whose factors then cancel between the bands). Ionized impurities keep the
    # start's B, the S-only mode's manual weight.
    # Weights the user holds keep their value in both steps.
    weights = {} if request.scattering == "ionized" else EQUAL_WEIGHTS
    equal = {n: v for n, v in weights.items() if n in values and n not in request.held}
    s_result = s_step(values | equal, True, True)
    if s_result.status in ("failed", "stopped") or not rest:
        return _two_step_result(request, s_result, None, band)
    values |= {n: float(s_result.parameters[n]) for n in band}
    other = other_step(values, first=True)
    return _two_step_result(request, s_result, other, band)


def _only_seebeck[V](mapping: Mapping[Quantity, V] | None) -> dict[Quantity, V] | None:
    return None if mapping is None else {q: v for q, v in mapping.items() if q == "seebeck"}


def _two_step_result(
    request: FitRequest,
    s_result: FitResult,
    other: FitResult | None,
    band: Sequence[str],
) -> FitResult:
    """One result from a two-step fit's last S step and last other step (`fit_in_two_steps`)."""
    if other is None or other.status in ("failed", "stopped"):
        base = s_result if other is None else other
        failed = s_result.status in ("failed", "stopped") or other is not None
        if failed:
            return replace(
                base,
                parameters=dict(request.start)
                | (dict(base.parameters) if base.status != "failed" else {}),
                held=tuple(sorted(request.held)),
            )
        # Nothing but the band parameters to fit: the S step is the fit.
        return replace(s_result, held=tuple(sorted(request.held)))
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
            dof = max(engine.dof - len(band), 1)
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
                dof=dof,
                reduced_chi2=engine.chi2 / dof if engine.reduced_chi2 is not None else None,
                span_between_minima=spans,
                varies_between_minima=varies,
                band_parameters_from="seebeck",
                seebeck_step=first_engine,
                profiles=dict(first_engine.profiles if first_engine is not None else {}),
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
    messages = [m for m in (s_result.message, other.message) if m]
    if status == "not_determined" and not messages:
        messages.append("Parameters not uniquely determined")
    return replace(
        other,
        parameters=parameters,
        status=status,
        message=". ".join(dict.fromkeys(messages)) or None,
        parameter_errors=errors,
        parameter_status=parameter_status,
        at_bounds=at_bounds,
        held=tuple(sorted(request.held)),
        diagnostics=diagnostics,
    )


__all__ = ["BAND_PARAMETERS", "ENERGIES", "fit_in_two_steps", "fit_on_engine"]

"""SPB and DPB on `fit-engine-v1`, with the physics of `spb_dpb_evaluation` unchanged.

The bounds are limited to the start's carrier branch as in `verified_fit.fitted_bounds`. Two bands
of the same type give the same curves when they swap: band 1 takes band 2's edge, N^(2/3)·m and
conductivity prefactor A·(N/N₁)·b·m₁/m. With equal valley counts that is a relabelling, mapped to
the canonical order (band 1 the edge nearest the gap); with different counts it is an exact twin,
and every parameter it moves is not determined. The legacy DPB parameterization (m_eff, band_gap)
stays on `verified-sequential-v2`: its relabelling is not derived, so the engine refuses it.
"""

import time
from collections.abc import Mapping, Sequence
from dataclasses import replace

import numpy as np

from seeband_core import band_filling, grain_boundary, two_step_fit
from seeband_core import math_module as mm
from seeband_core.band_composition import (
    DISTANT_BAND_PUSH,
    DISTANT_BAND_REACH,
    distant_bands,
    lone_band_starts,
)
from seeband_core.band_models import DpbModel, fitted_parameter_names
from seeband_core.carrier_type import carrier_type_from_measurements
from seeband_core.engine_result import (
    ALGORITHM,
    CallbackFailed,
    EngineFit,
    check_engine_options,
    unit_coordinate,
)
from seeband_core.engine_search import OutsideDomain
from seeband_core.explicit_transport import (
    density_at_potential,
    density_settings,
    fast_explicit_curves,
    fermi_energy_at_density,
    potential_at_density,
    potentials_from_edges,
    reuse_explicit_potentials,
    zero_temperature_density,
)
from seeband_core.fit_failure import failure_message, log_failure
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.identifiability import WEAK_CORRELATION, with_standard_error
from seeband_core.known_issues import active_issue_ids, fermi_energy_in_gap
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    Bounds,
    ExplicitBands,
    FitMode,
    FitRequest,
    FitResult,
    Identifiability,
    IdentificationReason,
    IterationCallback,
    IterationUpdate,
    ParameterIdentifiability,
    Quantity,
)
from seeband_core.spb_dpb_evaluation import (
    CheckedRootProvider,
    NonFiniteModelError,
    evaluate_quantity,
)
from seeband_core.two_step_fit import WHOLE_FIT, StepOptions
from seeband_core.verified_fit import fitted_bounds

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
ENERGIES = ("fermi_energy", "mu_300_k", "band_gap", "band_offset_k")


def fit_on_engine(
    request: FitRequest,
    fit_mode: FitMode,
    on_iteration: IterationCallback | None = None,
    *,
    step: StepOptions | None = None,
) -> FitResult:
    """Fit `request` with `fit-engine-v1`; `step` makes it one step of a two-step fit."""

    step = WHOLE_FIT if step is None else step
    dpb = fit_mode.id.startswith("dpb")
    if dpb and request.explicit_bands is None:
        raise ValueError("fit-engine-v1 fits DPB in the explicit parameterization only")
    check_engine_options(request, fit_mode.quantities)
    for name, limits in request.bounds.items():
        if name in ("C", "D") and grain_boundary.base_scattering(request.scattering) != "acPhDis":
            continue
        if not (np.isfinite(limits.lower) and np.isfinite(limits.upper)):
            raise ValueError(f"The bounds of {name} must be finite")
    # The verified fit's own checks of the start and its carrier-branch bounds, which it reports
    # as a failed fit with the same fixed text.
    checked = _with_fermi_start_in_bounds(request, fit_mode, dpb)
    try:
        branch = fitted_bounds(checked, fit_mode)
    except ValueError as error:
        return _failed(request, error)
    fitted = sorted(branch)
    free = [name for name in _in_mode_order(fit_mode, fitted) if name not in request.held]
    bounds = {name: branch[name] for name in free}
    for name, limits in bounds.items():
        if not (np.isfinite(limits.lower) and np.isfinite(limits.upper)):
            raise ValueError(f"The bounds of {name} must be finite")
    data = _sorted_data(
        request, fit_mode.quantities if step.quantities is None else step.quantities
    )
    fit = _BandEngineFit(
        request, fit_mode, request.scattering, dict(request.start), free, bounds, data
    )
    step.apply(fit)
    try:
        fit.check_potential()
        return fit.run(on_iteration)
    except CallbackFailed as failed:
        # The callback's own error is the caller's, never a failed fit.
        raise failed.error from None
    except ValueError as error:
        # Outside the model's domain trials are skipped; anything else, such as a μ(T) that cannot
        # be certified, ends the fit as the verified fit ends it.
        return _failed(request, error)


def _with_fermi_start_in_bounds(request: FitRequest, fit_mode: FitMode, dpb: bool) -> FitRequest:
    spec = next((p for p in fit_mode.parameters if p.name == "fermi_energy"), None)
    fermi_limits = request.bounds.get("fermi_energy") or (spec.fit_bounds if spec else None)
    if (
        request.explicit_bands is not None
        and dpb
        and request.explicit_bands.uses_fermi_energy
        and fermi_limits is not None
        and "fermi_energy" in request.start
    ):
        # Its bounds bound μ(300 K), so E_F(0) may lie past them: a start from an earlier step,
        # or one held. The search places its own start within them (`_BandEngineFit`).
        energy = min(max(request.start["fermi_energy"], fermi_limits.lower), fermi_limits.upper)
        return replace(request, start=dict(request.start) | {"fermi_energy": energy})
    return request


def _sorted_data(
    request: FitRequest, quantities: tuple[Quantity, ...]
) -> dict[Quantity, tuple[np.ndarray, np.ndarray]]:
    data: dict[Quantity, tuple[np.ndarray, np.ndarray]] = {}
    for q in quantities:
        m = request.measurements[q]
        order = np.argsort(m.temperature_k, kind="stable")
        data[q] = (
            np.asarray(m.temperature_k, dtype=float)[order],
            np.asarray(m.values, dtype=float)[order],
        )
    return data


def _same_curves(
    before: Mapping[Quantity, np.ndarray], after: Mapping[Quantity, np.ndarray]
) -> bool:
    """Whether every curve of `after` is within `_TWIN_RTOL` of its largest value in `before`."""
    for q in before:
        scale = float(np.max(np.abs(before[q]))) or 1.0
        if not float(np.max(np.abs(after[q] - before[q]))) <= _TWIN_RTOL * scale:
            return False
    return True


def _failed(request: FitRequest, error: ValueError) -> FitResult:

    log_failure(error)
    return FitResult(
        dict(request.start),
        "failed",
        message=failure_message(error),
        held=tuple(sorted(request.held)),
        algorithm=ALGORITHM,
    )


def _in_mode_order(fit_mode: FitMode, names: list[str]) -> list[str]:
    order = [spec.name for spec in fit_mode.parameters]
    return sorted(names, key=lambda n: order.index(n) if n in order else len(order))


# Band signs (VB −1, CB +1) of bands 1 and 2 in each explicit configuration.
_CONFIGURATION_SIGNS = {"vb_vb": (-1.0, -1.0), "vb_cb": (-1.0, 1.0), "cb_cb": (1.0, 1.0)}


class _BandEngineFit(EngineFit):
    """One SPB or explicit DPB fit.

    Explicit DPB with a Fermi energy searches the chemical potential at 300 K in place of the T = 0
    Fermi energy (the parameter it reports): the same curves, but a lightly doped sample's E_F(0)
    lies within a fraction of a kelvin of a band edge, where no start of the search lands, while
    its μ(300 K) sits a few k_B·T inside the gap, where S places it. The E_F bounds bound μ(300 K):
    a bound on E_F(0) would be a wall inside the search box, which no solver can rest on. In the
    `mu_300_k` filling μ(300 K) is the parameter itself, reported on its physical side
    (`to_external`)."""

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
        *,
        internal: bool = False,
    ) -> None:
        super().__init__(request, fit_mode, scattering, start, free, bounds, data)
        self.explicit: ExplicitBands | None = request.explicit_bands
        self.ratio = request.band_2_degeneracy / request.band_1_degeneracy
        self.single_band = not fit_mode.id.startswith("dpb")
        self.model_id = "spb" if self.single_band else "dpb"
        # Alloy disorder, with or without grain boundaries: amplitude F and band-2 weight G.
        self._disorder = grain_boundary.base_scattering(scattering) == "dis"
        # Exact reuse of successful SPB and legacy μ(T) roots, keyed by every input, as in the
        # verified fit; explicit DPB reuses its roots through `reuse_explicit_potentials`.
        self._roots = CheckedRootProvider()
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
            # A held slope belongs to band 2: with the bands exchanged it would change sign.
            and self.explicit.band_offset_slope_ev_per_k == 0
        )
        # The parameter of the filling. In the search it holds μ(REFERENCE_TEMPERATURE_K) either
        # way; outside it, "fermi_energy" holds E_F(0) and "mu_300_k" the physical μ(300 K).
        self.reports_potential = self.explicit is not None and self.explicit.uses_chemical_potential
        self.level = "mu_300_k" if self.reports_potential else "fermi_energy"
        self.potential_coordinate = (
            self.explicit is not None
            and self.explicit.filling_parameter is not None
            and fit_mode.id.startswith("dpb")
            and self.level in start
            # A held value stays as given; a subset holds the μ its parent searches.
            and (self.level in free or internal)
        )
        # VB + CB with no carrier type given: the sign of S sets it, so that the
        # search does not wander to a minimum of the other carrier type across the gap.
        self.carrier_type = self.explicit.carrier_type if self.explicit is not None else None
        self.carrier_type_from_s = False
        if (
            self.potential_coordinate
            and self.carrier_type is None
            and self.explicit is not None
            and self.explicit.band_configuration == "vb_cb"
        ):
            self.carrier_type = carrier_type_from_measurements(request)
            self.carrier_type_from_s = self.carrier_type is not None
        if self.potential_coordinate and not internal:
            self.start = self.to_internal(self.start)
            limits = bounds.get(self.level)
            if limits is not None:
                # An E_F(0) within its bounds can have a μ(300 K) just past them.
                mu = min(max(self.start[self.level], limits.lower), limits.upper)
                self.start = dict(self.start) | {self.level: mu}

    def check_potential(self) -> None:
        """Refuse a μ(300 K) that contradicts the chosen carrier type: a held one at the start, a
        free one where no value the bounds allow gives that type."""
        if not self.reports_potential:
            return
        assert self.explicit is not None
        if self.level in self.request.held:
            density_settings(self.explicit, self.request.start, *self._degeneracies())
        elif not self.carrier_type_from_s and self._type_out_of_bounds():
            raise mm.NoFiniteChemicalPotentialError(
                REFERENCE_TEMPERATURE_K,
                "the bounds of the chemical potential at 300 K leave out the carrier type",
                code="chemical_potential_bounds_carrier_mismatch",
            )

    def _type_out_of_bounds(self) -> bool:
        """Whether no bands and μ(300 K) within the bounds have the carrier type (VB + CB).

        n − p rises with μ and m₂/m₁ and falls with the offset, and m₁ only scales it, so one corner
        of the box is the most n-type and the opposite one the most p-type."""
        if (
            not self.potential_coordinate
            or self.carrier_type is None
            or self.explicit is None
            or self.explicit.band_configuration != "vb_cb"
        ):
            return False
        n_type = self.carrier_type == "n"
        corner = dict(self.start)
        for name, rises in (("band_offset_k", False), ("mass_ratio", True), (self.level, True)):
            limits = self.bounds.get(name)
            if limits is not None:
                corner[name] = limits.upper if rises == n_type else limits.lower
        try:
            density = self._unfolded_excess(corner)
        except (ValueError, ArithmeticError):
            return False
        return density < 0 if n_type else density > 0

    def _degeneracies(self) -> tuple[float, float]:
        return float(self.request.band_1_degeneracy), float(self.request.band_2_degeneracy)

    def to_internal(self, values: Mapping[str, float]) -> dict[str, float]:
        """`values` with E_F(0) replaced by μ at the reference temperature, same curves."""
        out = dict(values)
        if not self.potential_coordinate or self.reports_potential or self.level not in values:
            return out
        assert self.explicit is not None
        cfg = self.explicit.band_configuration
        density = zero_temperature_density(
            cfg,
            values,
            float(values[self.level]),
            *self._degeneracies(),
            resolve_compensation=True,
        )
        out[self.level] = potential_at_density(
            cfg, values, density, REFERENCE_TEMPERATURE_K, *self._degeneracies()
        )
        return out

    def to_external(self, values: Mapping[str, float]) -> dict[str, float]:
        """`values` with μ at the reference temperature replaced by E_F(0), same curves. In the
        `mu_300_k` filling, by the physical μ, which gives the curves with no fold (`_excess`): a
        μ that needs no folding is returned as it is."""
        out = dict(values)
        if not self.potential_coordinate or self.level not in values:
            return out
        assert self.explicit is not None
        cfg = self.explicit.band_configuration
        density = self._excess(values)
        if self.reports_potential:
            if density == self._unfolded_excess(values):
                return out
            limits = self.bounds.get(self.level)
            # An excess held at a bound (`_excess`) is that bound, to the bit.
            for end in () if limits is None else (limits.lower, limits.upper):
                if density == self._unfolded_excess(values, end):
                    out[self.level] = end
                    return out
            out[self.level] = potential_at_density(
                cfg, values, density, REFERENCE_TEMPERATURE_K, *self._degeneracies()
            )
            return out
        out[self.level] = fermi_energy_at_density(cfg, values, density, *self._degeneracies())
        return out

    def profile_start(self, values: Mapping[str, float]) -> dict[str, float]:
        """`values` with a μ(300 K) on the folded side moved to its mirror on the side of the
        carrier type: the same curves, but there μ follows the band of the majority carriers, so
        that a profile of a band offset does not drag μ with the band of the other type."""
        out = dict(values)
        if (
            not self.potential_coordinate
            or self.explicit is None
            or self.explicit.band_configuration != "vb_cb"
            or self.carrier_type is None
            or self.level not in values
        ):
            return out
        try:
            raw = density_at_potential(
                "vb_cb",
                values,
                float(values[self.level]),
                REFERENCE_TEMPERATURE_K,
                *self._degeneracies(),
                resolve_compensation=True,
            )
            if raw * {"n": 1.0, "p": -1.0}[self.carrier_type] >= 0:
                return out
            return self.to_internal(self.to_external(values))
        except (ValueError, ArithmeticError):
            return out

    def _unfolded_excess(self, values: Mapping[str, float], mu: float | None = None) -> float:
        """n − p of the bands at 300 K at `mu`, by default the searched μ(300 K)."""
        assert self.explicit is not None
        return density_at_potential(
            self.explicit.band_configuration,
            values,
            float(values[self.level]) if mu is None else mu,
            REFERENCE_TEMPERATURE_K,
            *self._degeneracies(),
            resolve_compensation=True,
        )

    def _excess(self, values: Mapping[str, float]) -> float:
        """The net excess n − p that the searched μ(300 K) stands for. With VB + CB and a carrier
        type, a μ(300 K) on the other side of the intrinsic level stands for the excess of the
        same size and the right sign: the search space folds there, continuously, rather than
        ending at a wall inside its box that no solver can rest on. In the `mu_300_k` filling the
        bounds are those of the physical μ, so a folded excess stops at the ones they allow."""
        assert self.explicit is not None
        density = self._unfolded_excess(values)
        sign = {"n": 1.0, "p": -1.0}.get(self.carrier_type or "")
        if self.explicit.band_configuration != "vb_cb" or sign is None or sign * density >= 0:
            return density
        folded = sign * abs(density)
        limits = self.bounds.get(self.level)
        if self.reports_potential and limits is not None:
            lowest = self._unfolded_excess(values, limits.lower)
            highest = self._unfolded_excess(values, limits.upper)
            folded = min(max(folded, lowest), highest)
        return folded

    def reported(self, values: Mapping[str, float]) -> dict[str, float]:
        return self.to_external(values)

    def _doping_sign_open(
        self, values: Mapping[str, float], mu: float, sigma_mu: float
    ) -> IdentificationReason | None:
        """Why E_F(0) has no local error where the 300 K excess changes sign within 2σ of μ."""
        assert self.explicit is not None
        cfg = self.explicit.band_configuration
        try:
            ends = [
                density_at_potential(
                    cfg,
                    values,
                    m,
                    REFERENCE_TEMPERATURE_K,
                    *self._degeneracies(),
                    resolve_compensation=True,
                )
                for m in (mu - 2 * sigma_mu, mu + 2 * sigma_mu)
            ]
        except (ValueError, ArithmeticError):
            return "no_derivative"
        if ends[0] * ends[1] <= 0:
            # With the carrier type set by S, the other side is out of the search: what is
            # left open is how small the excess is, down to none.
            return (
                "doping_level_undetermined"
                if self.carrier_type is not None
                else "doping_sign_undetermined"
            )
        return None

    def _potential_identifiability(
        self,
        identifiability: Identifiability,
        values: Mapping[str, float],
        found: ParameterIdentifiability,
    ) -> Identifiability:
        """μ(300 K) is the parameter searched, with its own error, and runs smoothly through the
        intrinsic level. Where a carrier type folds the search within 2σ, μ is not determined, and
        its local error is kept as the size of what is open, not as an interval: the search ends
        at the fold."""
        assert self.explicit is not None and found.standard_error is not None
        if self.explicit.band_configuration != "vb_cb" or self.carrier_type is None:
            return identifiability
        reason = self._doping_sign_open(
            values, float(values[self.level]), float(found.standard_error)
        )
        if reason is None:
            return identifiability
        # An error the data do not bound says nothing of its size either.
        bounded = reason != "no_derivative" and found.identification != "not_determined"
        undetermined = ParameterIdentifiability(
            "not_determined",
            (reason,),
            found.standard_error if bounded else None,
            found.relative_error if bounded else None,
        )
        return replace(
            identifiability,
            by_parameter=dict(identifiability.by_parameter) | {self.level: undetermined},
        )

    def reported_identifiability(
        self, identifiability: Identifiability, values: Mapping[str, float]
    ) -> Identifiability:
        found = identifiability.by_parameter.get(self.level)
        if (
            not self.potential_coordinate
            or found is None
            or found.standard_error is None
            or self.level not in identifiability.assessed
        ):
            return identifiability
        if self.reports_potential:
            return self._potential_identifiability(identifiability, values, found)
        return self._fermi_energy_identifiability(identifiability, values, found)

    def _fermi_energy_identifiability(
        self,
        identifiability: Identifiability,
        values: Mapping[str, float],
        found: ParameterIdentifiability,
    ) -> Identifiability:
        """E_F(0) and its error, carried over from the μ(300 K) searched."""
        assert self.explicit is not None and found.standard_error is not None
        cfg = self.explicit.band_configuration
        mu, sigma_mu = float(values[self.level]), float(found.standard_error)
        by_parameter = dict(identifiability.by_parameter)

        def undetermined(reason: IdentificationReason) -> Identifiability:
            by_parameter[self.level] = ParameterIdentifiability("not_determined", (reason,))
            return replace(identifiability, by_parameter=by_parameter)

        # E_F(0) jumps across the gap where the 300 K excess changes sign (VB + CB, at the
        # intrinsic μ): within 2σ of it the data do not say n- or p-type, and no local error holds.
        if cfg == "vb_cb":
            reason = self._doping_sign_open(values, mu, sigma_mu)
            if reason is not None:
                return undetermined(reason)
        # E_F(0) depends on the band parameters as well as on μ: one the data leave open leaves it
        # open, whatever the error of μ.
        if any(
            n in self.free
            and by_parameter.get(n) is not None
            and by_parameter[n].identification == "not_determined"
            for n in ("m1", "mass_ratio", "band_offset_k")
        ):
            return undetermined("depends_on_undetermined")
        # Delta method: the variance of E_F(0) is gᵀΣg over every assessed parameter, g its
        # gradient by central differences over a hundredth of each standard error.
        names = [
            n
            for n in identifiability.assessed
            if n in by_parameter and by_parameter[n].standard_error is not None
        ]
        errors = np.array([float(by_parameter[n].standard_error or 0.0) for n in names])
        order = list(identifiability.assessed)
        if identifiability.correlations:
            index = [order.index(n) for n in names]
            correlation = np.asarray(identifiability.correlations, dtype=float)[
                np.ix_(index, index)
            ]
        else:
            correlation = np.eye(len(names))
        try:
            energy = self.to_external(values)[self.level]
            gradient = []
            for n, e in zip(names, errors, strict=True):
                step = max(1e-2 * e, 1e-9 * max(abs(float(values[n])), 1.0))
                up = self.to_external(dict(values) | {n: float(values[n]) + step})
                down = self.to_external(dict(values) | {n: float(values[n]) - step})
                gradient.append((up[self.level] - down[self.level]) / (2 * step))
        except (ValueError, ArithmeticError):
            return undetermined("no_derivative")
        g = np.asarray(gradient) * errors
        error = float(np.sqrt(max(g @ correlation @ g, 0.0)))
        # Correlations of E_F(0) with the others, which replace those of μ in the matrix.
        k = names.index(self.level)
        towards = (g @ correlation) / error if error > 0 else np.zeros(len(names))
        towards[k] = 1.0
        matrix = correlation.copy()
        matrix[k, :] = towards
        matrix[:, k] = towards
        others = np.delete(np.abs(towards), k)
        correlated = bool(others.size and float(np.max(others)) > WEAK_CORRELATION)
        # Its scale, as for any energy with an arbitrary origin: the distance to the nearest band
        # edge, at least T_max.
        offset = float(values["band_offset_k"])
        scale = max(min(abs(energy), abs(energy - offset)), self.energy_floor) or 1.0
        limits = self.bounds[self.level]
        by_parameter[self.level] = with_standard_error(
            error, scale, limits.upper - limits.lower, correlated=correlated
        )
        correlations = identifiability.correlations
        if correlations and len(names) == len(order):
            correlations = tuple(tuple(float(v) for v in row) for row in matrix)
        return replace(identifiability, by_parameter=by_parameter, correlations=correlations)

    def _density_settings(self, values: Mapping[str, float]) -> ExplicitBands:
        assert self.explicit is not None
        cfg = self.explicit.band_configuration
        density = self._excess(values)
        carrier = self.carrier_type
        if (
            (carrier == "n" and density < 0)
            or (carrier == "p" and density > 0)
            or (cfg != "vb_cb" and density == 0)
        ):
            raise mm.NoFiniteChemicalPotentialError(
                0.0,
                "chemical potential gives no carriers of the band type",
                code="fermi_energy_carrier_mismatch",
            )
        return self.explicit.with_density(density)

    def run(self, on_iteration: IterationCallback | None = None) -> FitResult:
        if not self.potential_coordinate:
            return super().run(on_iteration)
        began = time.monotonic()
        hints = self.hints
        try:
            self.hints = tuple(self.to_internal(h) for h in hints)
        except (ValueError, ArithmeticError):
            # A hint with no carrier excess of its own is no start for this search.
            self.hints = tuple(self.to_internal(h) for h in hints if self._convertible(h))
        if self.carrier_type_from_s and self.reports_potential and self._type_out_of_bounds():
            # The type S suggests never overrides the user's bounds.
            outside = self.carrier_type
            return self._noted(
                self._run_without_inferred_type(began, on_iteration),
                f"carrier type {outside} from the sign of S dropped: no chemical "
                "potential within its bounds gives it",
            )
        relay = None
        if on_iteration is not None:
            callback = on_iteration

            def relay(update: IterationUpdate) -> None:
                callback(replace(update, parameters=self.to_external(update.parameters)))

        try:
            result = super().run(relay)
        finally:
            self.hints = hints
        inferred = self.carrier_type if self.carrier_type_from_s else None
        if inferred is not None and self._at_fold(result.parameters):
            # The best fit with the type from S has no net excess: the data pull past the fold,
            # so the sign of S does not give the doping here (overlapping bands, or carriers
            # across the gap already dominating at the coolest point). Fit again without it.
            return self._noted(
                self._run_without_inferred_type(began, on_iteration),
                f"carrier type {inferred} from the sign of S dropped: its best fit had no net "
                "excess",
            )
        if inferred is not None and self.reports_potential and result.status == "failed":
            return self._noted(
                self._run_without_inferred_type(began, on_iteration),
                f"carrier type {inferred} from the sign of S dropped: the fit with it had no "
                "result",
            )
        result = self._external_result(result)
        if inferred is not None:
            return self._noted(result, f"carrier type {inferred} from the sign of S")
        return result

    def _run_without_inferred_type(
        self, began: float, on_iteration: IterationCallback | None
    ) -> FitResult:
        self.carrier_type, self.carrier_type_from_s = None, False
        # The refit has what is left of the budget, and at least a quarter of it, so that the
        # whole fit stays within 1.25 times the time asked for.
        budget = self.options.budget_s
        left = max(budget - (time.monotonic() - began), 0.25 * budget)
        self.options = replace(self.options, budget_s=left)
        return self.run(on_iteration)

    def folds(self) -> bool:
        return (
            self.reports_potential
            and self.potential_coordinate
            and self.level in self.free
            and self.carrier_type is not None
            and self.explicit is not None
            and self.explicit.band_configuration == "vb_cb"
        )

    def unfolded(self, values: Mapping[str, float]) -> Mapping[str, float]:
        try:
            return self.to_external(values)
        except (ValueError, ArithmeticError):
            return values

    def _at_fold(self, values: Mapping[str, float]) -> bool:
        """Whether μ(300 K) sits at the intrinsic level, where `_excess` folds."""
        assert self.explicit is not None
        try:
            intrinsic = potential_at_density(
                self.explicit.band_configuration,
                values,
                0.0,
                REFERENCE_TEMPERATURE_K,
                *self._degeneracies(),
            )
        except (ValueError, ArithmeticError):
            return False
        # Well within k_B·T at 300 K: a minimum the fold holds, not one beside it.
        return abs(float(values[self.level]) - intrinsic) < 1e-2 * REFERENCE_TEMPERATURE_K

    @staticmethod
    def _noted(result: FitResult, note: str) -> FitResult:
        if result.diagnostics is None:
            return result
        termination = f"{result.diagnostics.termination}; {note}"
        return replace(result, diagnostics=replace(result.diagnostics, termination=termination))

    def _convertible(self, values: Mapping[str, float]) -> bool:
        try:
            self.to_internal(values)
        except (ValueError, ArithmeticError):
            return False
        return True

    def _external_result(self, result: FitResult) -> FitResult:
        if self.reports_potential and result.status == "failed":
            # Its μ(300 K) is the caller's start, not one the search folded.
            return replace(result, parameters=dict(self.request.start))
        internal = dict(result.parameters)
        try:
            values = self.to_external(internal)
        except (ValueError, ArithmeticError) as error:
            # Never report the searched μ(300 K) as E_F(0).
            return _failed(self.request, ValueError(str(error)))
        # Errors and the span between minima are already in E_F(0) (`reported_identifiability`).
        diagnostics = result.diagnostics
        if diagnostics is not None and diagnostics.engine is not None:
            engine = diagnostics.engine
            # An alternative with no E_F(0) is left out rather than shown with its μ(300 K).
            alternatives = []
            for a in engine.alternatives:
                try:
                    alternatives.append(replace(a, parameters=self.to_external(a.parameters)))
                except (ValueError, ArithmeticError):
                    continue
            diagnostics = replace(
                diagnostics,
                engine=replace(engine, alternatives=tuple(alternatives)),
            )
        return replace(result, parameters=values, diagnostics=diagnostics)

    def predict(
        self,
        values: Mapping[str, float],
        subset: Mapping[Quantity, np.ndarray] | None = None,
    ) -> dict[Quantity, np.ndarray]:
        if self.explicit is not None:
            return self._predict_explicit(values, subset)
        values = band_filling.with_fermi_energy(self.model_id, values)
        out: dict[Quantity, np.ndarray] = {}
        for q, (t, _) in self.data.items():
            temperatures = t if subset is None else t[subset[q]]
            try:
                with np.errstate(all="ignore"):
                    prediction = evaluate_quantity(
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
        temperatures and of the same kind as `evaluate_quantity` asks for: S alone for S, so that
        σ and ρ cannot fail a trial point at temperatures only S was measured at. μ(T) is
        warm-started from the last solve on that quantity's grid."""
        assert self.explicit is not None
        out: dict[Quantity, np.ndarray] = {}
        for q, (t, _) in self.data.items():
            temperatures = t if subset is None else t[subset[q]]
            key = (q, temperatures.tobytes())
            try:
                with np.errstate(all="ignore"):
                    settings = (
                        self._density_settings(values)
                        if self.potential_coordinate
                        else self.explicit
                    )
                    curves, mu = fast_explicit_curves(
                        settings,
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
        # acPhDis: f = T/(T + 300 K·C). Where 300 K·C ≫ T_max, f ≈ T/(300 K·C), so σ₁ fixes only
        # A/C, and band 2 goes with A·B/D. The engine moves inward along that trade-off and flags
        # the partners only if the curves do not see the move.
        if self.scattering != "acPhDis":
            # acPhDisGB: the boundary term breaks the A/C trade-off, as its T law differs.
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
        if not (
            self._swappable and self.request.band_1_degeneracy == self.request.band_2_degeneracy
        ):
            return False
        # A held weight other than 1, or held unequal crossovers, tells the bands apart: the swap
        # is then another fit, not a relabelling, so neither side of 0 may be left out.
        held = {n: v for n, v in self.start.items() if n not in self.free}
        weight = held.get("G" if self._disorder else "B", 1.0)
        crossovers = (
            grain_boundary.base_scattering(self.scattering) == "acPhDis"
            and "C" in held
            and "D" in held
        )
        return weight == 1.0 and not (crossovers and held["C"] != held["D"])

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
        dis = self._disorder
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
        if self.level in values:
            mapped[self.level] = float(values[self.level]) - offset
        if amplitude_name in values:
            mapped[amplitude_name] = new_amplitude
        if weight_name in values:
            mapped[weight_name] = (
                prefactor[0] * new_masses[1] / (new_amplitude * n[1] / n[0] * new_masses[0])
            )
        if "C" in values and "D" in values:
            mapped["C"], mapped["D"] = float(values["D"]), float(values["C"])
        if grain_boundary.GB_RATIO in values:
            # G is band 1's μ₀/μ_GB; band 2's is G·B/M² (`grain_boundary`).
            mapped[grain_boundary.GB_RATIO] = (
                float(values[grain_boundary.GB_RATIO]) * weights[1] / (masses[1] / m1) ** 2
            )
        for name in values:
            if name not in self.free:
                mapped[name] = values[name]
        try:
            before, after = self.predict(values), self.predict(mapped)
        except OutsideDomain:
            return None
        return mapped if _same_curves(before, after) else None

    def fermi_energy_in_gap(self, values: Mapping[str, float]) -> bool:
        if not self.mode.id.startswith("dpb"):
            return False
        return fermi_energy_in_gap(self.to_external(values), self.explicit)

    def _temperatures(self) -> np.ndarray:
        return np.unique(np.concatenate([t for t, _ in self.data.values()]))

    def _distant(self, values: Mapping[str, float]) -> np.ndarray:
        """Which bands lie past `DISTANT_BAND_REACH`·T on their empty side: of E_F(0) at the
        highest temperature or, in the `mu_300_k` filling, of μ(T) at every temperature, as a
        slope moves the edges. A band whose distance cannot be calculated is not called far."""
        assert self.explicit is not None
        signs = _CONFIGURATION_SIGNS[self.explicit.band_configuration]
        if not self.reports_potential:
            fermi = float(self.to_external(values)[self.level])
            edges = (0.0, float(values["band_offset_k"]))
            return distant_bands(signs, edges, fermi, self.energy_floor)
        t = self._temperatures()
        try:
            settings = self._density_settings(values) if self.potential_coordinate else None
            offsets = potentials_from_edges(
                settings or self.explicit, values, t, *self._degeneracies()
            )
        except (ValueError, ArithmeticError):
            return np.zeros(2, dtype=bool)
        filling = np.asarray(signs) * offsets
        return np.asarray((filling < -DISTANT_BAND_REACH * t[:, None]).all(axis=0))

    def distant_offsets(self, values: Mapping[str, float]) -> dict[str, float]:
        # Explicit DPB with a Fermi energy or μ(300 K) only: with a fixed density there is no level
        # to measure the distance from, and SPB has no offset.
        if self.explicit is None or "band_offset_k" not in self.free or self.level not in values:
            return {}
        signs = _CONFIGURATION_SIGNS[self.explicit.band_configuration]
        offset = float(values["band_offset_k"])
        if not self._distant(values)[1]:
            return {}
        # Band 2's edge is the offset: moving it by sign·Δ empties that band further.
        return {"band_offset_k": offset + signs[1] * DISTANT_BAND_PUSH * self.energy_floor}

    def distant_shifts(
        self, values: Mapping[str, float]
    ) -> list[tuple[tuple[str, ...], dict[str, float]]]:
        # Band 1's edge is the zero of both E_F and the offset, so moving it further out keeps
        # E_F − offset and moves both by the same amount. Possible only with E_F (explicit DPB
        # with a Fermi energy) and the offset both free.
        if self.explicit is None or "band_offset_k" not in self.free or self.level not in self.free:
            return []
        signs = _CONFIGURATION_SIGNS[self.explicit.band_configuration]
        offset = float(values["band_offset_k"])
        fermi = float(values[self.level])
        if not self._distant(values)[0]:
            return []
        # Lowering s₁·E_F empties band 1: E_F and the offset both move by −s₁·Δ.
        shift = -signs[0] * DISTANT_BAND_PUSH * self.energy_floor
        return [
            (
                ("band_offset_k", self.level),
                {"band_offset_k": offset + shift, self.level: fermi + shift},
            )
        ]

    def subsets(self) -> list[EngineFit]:
        # Explicit DPB with a Fermi energy or μ(300 K): each band alone, so that the fit has a
        # start where it can do without the other band (`lone_band_starts`). Band 1, the energy
        # zero, goes out of reach by moving E_F and the offset together, with E_F, m₁ and band 1's
        # amplitude and crossover held, as then only m₂, A·B and E_F − offset reach the curves.
        # With two bands of one type, band 2 alone is band 1 alone relabelled.
        offset = "band_offset_k"
        if (
            self.explicit is None
            or not self.mode.id.startswith("dpb")
            or offset not in self.free
            or self.level not in self.start
        ):
            return []
        signs = _CONFIGURATION_SIGNS[self.explicit.band_configuration]
        limits = self.bounds[offset]
        fermi_limits = self.bounds.get(self.level) if self.level in self.free else None
        starts = lone_band_starts(
            signs,
            float(self.start[self.level]),
            float(self.start[offset]),
            None if fermi_limits is None else (fermi_limits.lower, fermi_limits.upper),
            (limits.lower, limits.upper),
            self.energy_floor,
        )
        if self.explicit.band_offset_slope_ev_per_k != 0:
            starts = self._out_of_reach_at_every_temperature(signs, starts)
        amplitude, weight = ("F", "G") if self._disorder else ("A", "B")
        holds = {1: {offset, "mass_ratio", weight, "D"}, 2: {self.level, "m1", amplitude, "C"}}
        # A lone band of the other carrier type cannot carry the sample's carriers.
        carrier_sign = {"n": 1.0, "p": -1.0}.get(self.carrier_type or "")
        moves = [
            (f"band {k} alone", {self.level: e[0], offset: e[1]}, holds[k])
            for k, e in starts.items()
            if (k == 1 or signs[0] != signs[1])
            and (carrier_sign is None or signs[k - 1] == carrier_sign)
        ]
        found: list[EngineFit] = []
        for label, moved, held in moves:
            free = [name for name in self.free if name not in held]
            if not free:
                continue
            subset = _BandEngineFit(
                self.request,
                self.mode,
                self.scattering,
                self.start | moved,
                free,
                {name: self.bounds[name] for name in free},
                self.data,
                internal=True,
            )
            subset.label = label
            if self.reports_potential:
                # A held μ(300 K) is not folded, in the subset either.
                subset.potential_coordinate = self.potential_coordinate
            subset.carrier_type = self.carrier_type
            subset.carrier_type_from_s = self.carrier_type_from_s
            found.append(subset)
        return found

    def _out_of_reach_at_every_temperature(
        self, signs: tuple[float, float], starts: Mapping[int, tuple[float, float]]
    ) -> dict[int, tuple[float, float]]:
        """`lone_band_starts` with the band left out moved further out by as much as the slope
        brings the bands together over the data; without those the bounds then leave out."""
        assert self.explicit is not None
        shift = self.explicit.band_offset_shift_k(self._temperatures())

        def allowed(name: str, value: float) -> bool:
            limits = self.bounds.get(name) if name in self.free else None
            return limits is None or limits.lower <= value <= limits.upper

        moved = dict(starts)
        if 1 in moved:
            level, edge = moved[1]
            closer = max(0.0, float(np.max(-signs[1] * shift)))
            moved[1] = (level, edge + signs[1] * closer)
        if 2 in moved:
            level, edge = moved[2]
            closer = max(0.0, float(np.max(signs[0] * shift)))
            moved[2] = (level - signs[0] * closer, edge - signs[0] * closer)
        return {
            k: (level, edge)
            for k, (level, edge) in moved.items()
            if allowed(self.level, level) and allowed("band_offset_k", edge)
        }

    def issues(self, values: Mapping[str, float]) -> tuple[str, ...]:
        return active_issue_ids(
            self.mode,
            self.scattering,
            band_filling.with_fermi_energy(self.model_id, self.to_external(values)),
            self.ratio,
            extrapolated=self.request.extrapolated,
            explicit_bands=self.explicit,
        )


def fit_dpb_in_two_steps(
    model: DpbModel,
    request: FitRequest,
    on_iteration: IterationCallback | None = None,
) -> FitResult:
    """An explicit DPB S + ρ (+ R_H) fit on the engine in desktop SeeBand's order
    (`two_step_fit.fit_in_two_steps`). S cannot tell band 2's distance from its weight (m₂/m₁ and B
    trade off), so the S step fixes the weights as the S-only mode does; desktop SeeBand does much
    the same with B bound to 0.9–1.1."""

    fit_mode, _ = model.mode_and_scattering(
        request.fit_mode, request.scattering, request.explicit_bands
    )

    def step_fit(
        step: FitRequest, callback: IterationCallback | None, options: StepOptions
    ) -> FitResult:
        with reuse_explicit_potentials():
            return fit_on_engine(step, fit_mode, callback, step=options)

    return two_step_fit.fit_in_two_steps(
        request,
        fit_mode.id,
        sorted(fitted_parameter_names(fit_mode, request.scattering)),
        step_fit,
        lambda: model.fit_one_type(replace(request, band_parameters_from="joint"), on_iteration),
        on_iteration,
    )


__all__ = ["ENERGIES", "fit_dpb_in_two_steps", "fit_on_engine"]

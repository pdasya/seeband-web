"""SPB and DPB behind the model interface, with the numbers of the ported calculations.

Everything here is in core units, so nothing here converts a scale. Results keep the order of the
calculations they come from.
"""

import dataclasses
import functools
import logging
import math
import traceback
from collections.abc import Callable, Iterable, Mapping
from numbers import Real
from pathlib import Path
from typing import Any

import numpy as np

from seeband_core import derived_curves, diagram_window, fit_module, grain_boundary
from seeband_core import math_module as _CORE_MATH
from seeband_core.derived_curves import DERIVED_KINDS
from seeband_core.fit_stability import FitStability, StabilityProgress, assess_stability
from seeband_core.known_issues import (
    active_issue_ids,
    band_diagram_issue_ids,
)
from seeband_core.math_module import ChemicalPotentialError, reuse_chemical_potential
from seeband_core.model_descriptions import (
    DPB_BANDS as _DPB_BANDS,
)
from seeband_core.model_descriptions import (
    DPB_SCATTERING as _DPB_SCATTERING,
)
from seeband_core.model_descriptions import (
    SPB_SCATTERING as _SPB_SCATTERING,
)
from seeband_core.model_descriptions import (
    explicit_dpb_description,
    load_desktop_descriptions,
)
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandDiagramResult,
    CurveKind,
    CurveRequest,
    CurveResult,
    ExplicitBands,
    FitMode,
    FitRequest,
    FitResult,
    IterationCallback,
    Measurement,
    ModelDescription,
    Quantity,
)
from seeband_core.parameter_status import parameter_statuses
from seeband_core.transport import SCATTERING_LAMBDA
from seeband_core.two_step_fit import TWO_STEP_REFUSAL

# Any, because calls here spread lists of mixed arguments that mypy cannot match to a signature.
_CORE: Any = fit_module.PB_fit()
logger = logging.getLogger(__name__)
_MEASURED_CURVES = ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c")
_CURVE_NAMES: dict[CurveKind, tuple[str, ...]] = {
    "seebeck": ("seebeck_v_per_k",),
    "seebeck_by_band": ("seebeck_band_1_v_per_k", "seebeck_band_2_v_per_k"),
    "chemical_potential": ("chemical_potential_k",),
    "electrical_conductivity": ("electrical_conductivity_s_per_m",),
    "electrical_conductivity_by_band": (
        "electrical_conductivity_band_1_s_per_m",
        "electrical_conductivity_band_2_s_per_m",
    ),
    "thermal_conductivity": ("thermal_conductivity_w_per_m_k",),
    "carrier_concentration_by_band": (
        "carrier_concentration_band_1_per_cm3",
        "carrier_concentration_band_2_per_cm3",
    ),
}
# L = κ_e/(σT), for two bands w₁L₁ + w₂L₂ without the bipolar part, and each band's own L.
LORENZ_CURVE = "lorenz_number_w_ohm_per_k2"
LORENZ_BAND_CURVES = (
    "lorenz_number_band_1_w_ohm_per_k2",
    "lorenz_number_band_2_w_ohm_per_k2",
)
# L_bip = Σwᵢ(Sᵢ − S)², for two bands w₁w₂(S₁ − S₂)² (Price 1956), which the bipolar heat
# current carries. L leaves it out.
LORENZ_BIPOLAR_CURVE = "lorenz_number_bipolar_w_ohm_per_k2"
# The limits of one band's L: (π²/3)(k/e)² when degenerate, (λ + 2)(k/e)² when nondegenerate.
LORENZ_LIMIT_CURVES = (
    "lorenz_number_degenerate_limit_w_ohm_per_k2",
    "lorenz_number_nondegenerate_limit_w_ohm_per_k2",
)

# κ_e = L₀σT with the Sommerfeld L₀, beside the model's κ_e = LσT.
THERMAL_SOMMERFELD_CURVE = "thermal_conductivity_sommerfeld_w_per_m_k"
# κ_bip = L_bip σT, which κ_e = LσT leaves out. κ_e + κ_bip is the open-circuit electronic
# thermal conductivity, the desktop's two-band κ_e (#312).
THERMAL_BIPOLAR_CURVE = "thermal_conductivity_bipolar_w_per_m_k"
# Computed by every model with more than one band; `calculate` reports κ_bip and keeps L_bip
# inside the core for checks (the project owner's choice, 2026-12-12).
BIPOLAR_CURVES = frozenset({LORENZ_BIPOLAR_CURVE, THERMAL_BIPOLAR_CURVE})
# Curves for comparison that `calculate` adds, and the desktop never had.
REFERENCE_CURVES = frozenset({*LORENZ_LIMIT_CURVES, THERMAL_SOMMERFELD_CURVE})


def lorenz_limit_curves(temperature_k: np.ndarray, scattering: str | None) -> dict[str, np.ndarray]:
    """Return one band's degenerate and nondegenerate L as constant curves in W Ω/K².

    With σ(E) ∝ E^(λ+1), the transport window of a nondegenerate band is a Gamma(λ + 2)
    distribution in E/(k_B T), whose variance is λ + 2. A degenerate band gives the Sommerfeld
    value π²/3 for any λ. Mixed acPhDis shares λ = 0 between its two mechanisms.
    """
    base = grain_boundary.base_scattering(scattering)
    lam = SCATTERING_LAMBDA["acPh" if base == "acPhDis" else base]
    unit = (_CORE_MATH.kB / _CORE_MATH.e) ** 2
    shape = np.shape(temperature_k)
    return {
        LORENZ_LIMIT_CURVES[0]: np.full(shape, np.pi**2 / 3 * unit),
        LORENZ_LIMIT_CURVES[1]: np.full(shape, (lam + 2.0) * unit),
    }


def parabolic_band(
    min_wavevector: float, max_wavevector: float, points: int, mass: float, energy: float
) -> tuple[np.ndarray, np.ndarray]:
    """Return wavevectors in nm^-1 and energies in K for a signed mass in m_e."""
    wavevector, band_energy = _CORE.get_parabolic_band(
        min_wavevector, max_wavevector, points, mass, energy
    )
    return wavevector, band_energy


_DIAGRAM_POINTS = 101


def _values(parameters: Mapping[str, float], names: Iterable[str]) -> list[float]:
    names = list(names)
    missing = [name for name in names if name not in parameters and name not in ("C", "D")]
    if missing:
        raise ValueError(f"Missing parameters: {missing}")
    return [parameters.get(name, 0.0) for name in names]


def _value(parameters: Mapping[str, float], name: str) -> float:
    return _values(parameters, [name])[0]


def _degeneracy_ratio(request: CurveRequest | FitRequest) -> float:
    for degeneracy in (request.band_1_degeneracy, request.band_2_degeneracy):
        if not 0 < degeneracy < math.inf:
            raise ValueError("Band degeneracies must be positive")
    return request.band_2_degeneracy / request.band_1_degeneracy


def _mode_degeneracy_ratio(request: CurveRequest | FitRequest, fit_mode: FitMode) -> float:
    """N₂/N₁ for a two-band mode, and 1 for one band."""
    return _degeneracy_ratio(request) if fit_mode.degeneracy is not None else 1.0


# The mechanisms whose band weights the Lorenz moments know.
_MOMENT_SCATTERING = frozenset({None, "acPh", "dis", "acPhDis"})


def _amplitude_name(scattering: str | None) -> str:
    """The conductivity amplitude of a mechanism: F for alloy disorder, A otherwise."""
    return "F" if grain_boundary.base_scattering(scattering) == "dis" else "A"


def _measurement_arrays(
    measurements: Mapping[Quantity, Measurement], quantities: Iterable[Quantity]
) -> list[Any]:
    """Each quantity's temperatures and values, in ascending order of temperature.

    The chemical potential is solved from one temperature to the next, starting each from the root
    of the one before, which can miss the root on a step down to a much lower temperature. Files
    come sorted (D22), and an API client's order now gives the same fit. Least squares does not
    depend on the order of the points, so sorted data fit as before.
    """
    arrays: list[Any] = []
    for quantity in quantities:
        if quantity not in measurements:
            raise ValueError(f"Missing measurement: {quantity}")
        measurement = measurements[quantity]
        temperatures, values = measurement.temperature_k, measurement.values
        if np.any(np.diff(temperatures) < 0):
            order = np.argsort(temperatures, kind="stable")
            temperatures, values = temperatures[order], values[order]
        arrays += [temperatures, values]
    return arrays


def _points(request: FitRequest) -> dict[Quantity, int]:
    """The points of each quantity the fit was given, for the stages that fit to it."""
    return {
        quantity: int(np.size(measurement.values))
        for quantity, measurement in request.measurements.items()
    }


def _reusing_chemical_potential[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    """Solves each μ(T) once for one curve or fit, and drops the roots when it ends."""

    @functools.wraps(method)
    def within_scope(*args: P.args, **kwargs: P.kwargs) -> R:
        with reuse_chemical_potential():
            return method(*args, **kwargs)

    return within_scope


def _with_parameter_status[**P](method: Callable[P, FitResult]) -> Callable[P, FitResult]:
    """Gives a result the status of each parameter, if its fit has not.

    The legacy fit does that itself, from its stage errors. A verified fit has its unidentified
    parameters and, when it converged, its identifiability assessment (P23), and a failed fit
    of either kind leaves every fitted parameter not assessed.
    """

    @functools.wraps(method)
    def with_status(*args: P.args, **kwargs: P.kwargs) -> FitResult:
        result = method(*args, **kwargs)
        model, request = args[0], kwargs.get("request", args[1] if len(args) > 1 else None)
        assert isinstance(model, _BandModel) and isinstance(request, FitRequest)
        if result.parameter_status:
            return result
        fit_mode = model._request_mode(request.fit_mode, request.explicit_bands)
        diagnostics = result.diagnostics
        found = diagnostics.identifiability if diagnostics is not None else None
        undetermined = set(diagnostics.unidentified if diagnostics is not None else ())
        undetermined.update(found.not_determined if found is not None else ())
        return dataclasses.replace(
            result,
            parameter_status=parameter_statuses(
                fit_mode,
                request.scattering,
                request.start,
                result.parameters,
                status=result.status,
                held=request.held,
                at_bounds=result.at_bounds,
                undetermined=undetermined,
                reached=None,
                points=_points(request),
                weak=found.weakly_identified if found is not None else (),
                # A far-band probe that could not be evaluated leaves band 2 not assessed.
                unassessed=tuple(
                    n
                    for n, p in (found.by_parameter.items() if found is not None else ())
                    if "band_probe_failed" in p.reasons
                ),
            ),
        )

    return with_status


_NO_ROOT_FAILURE = "The fit encountered band parameters with no finite chemical potential."
# Optimizer trials in a no-root domain are rejected, so one reaching here is a stage start,
# normally the supplied start values. Each text names the analytic domain it violates.
_NO_ROOT_FAILURES = {
    "chemical_potential_zero_mass": (
        "The fit started from a zero band mass, which has no finite chemical potential."
    ),
    "chemical_potential_spb_fermi_energy": (
        "The fit started from a Fermi energy outside the band selected by the mass sign, "
        "which has no finite chemical potential."
    ),
    "chemical_potential_dpb_fermi_energy": (
        "The fit started from a Fermi energy at or above the higher edge of two valence bands, "
        "which has no finite chemical potential."
    ),
}


def _failure_message(error: Exception) -> str:
    """Return fixed text for a failed fit, because solver messages are not written for users."""
    if isinstance(error, _CORE_MATH.NoFiniteChemicalPotentialError):
        return _NO_ROOT_FAILURES.get(error.code or "", _NO_ROOT_FAILURE)
    if isinstance(error, ChemicalPotentialError):
        return "The chemical-potential balance could not be verified during the fit."
    text = str(error)
    if isinstance(error, ValueError) and "finite lower gap bound" in text:
        return "A gap fit with the Fermi energy held needs a finite lower bound of the gap."
    if isinstance(error, ValueError) and "bounds" in text:
        return "The start values do not fit the bounds."
    if isinstance(error, ValueError) and "contradicts the sign of R_H" in text:
        return "The sign of the start band mass does not match the sign of R_H."
    if isinstance(error, ValueError) and "not finite" in text:
        return "The model gave values that are not finite during the fit."
    if isinstance(error, RuntimeError) and "Optimal parameters not found" in text:
        return "The fit reached its limit of function evaluations."
    return "The fit failed with an internal error."


def _log_failure(error: Exception) -> None:
    """Log where a fit failed, without the error's text, which could hold measured values."""
    frames = traceback.extract_tb(error.__traceback__)
    place = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "unknown"
    logger.warning("A fit failed with %s at %s", type(error).__name__, place)


def _fitted_names(fit_mode: FitMode, scattering: str | None) -> frozenset[str]:
    """The parameters a fit finds, for its scattering type."""
    return frozenset(
        spec.name for spec in fit_mode.parameters_for(scattering) if spec.role == "fitted"
    )


class _BandModel:
    """What SPB and DPB share: checks, bounds and naming of results."""

    def __init__(self, description: ModelDescription) -> None:
        self._description = description

    def describe(self) -> ModelDescription:
        return self._description

    def _request_mode(self, mode_id: str, explicit: ExplicitBands | None) -> FitMode:
        if explicit is not None:
            if self._description.id != "dpb":
                raise ValueError("Explicit band types require DPB")
            return explicit_dpb_description(explicit.uses_fermi_energy).fit_mode(mode_id)
        return self._description.fit_mode(mode_id)

    def _mode_and_scattering(
        self, fit_mode_id: str, scattering: str | None, explicit: ExplicitBands | None = None
    ) -> tuple[FitMode, str | None]:
        fit_mode = self._request_mode(fit_mode_id, explicit)
        if scattering is None and fit_mode.scattering and not fit_mode.id.endswith("_s"):
            raise ValueError(f"Fit mode {fit_mode_id} needs a scattering type")
        active = fit_mode.parameters_for(scattering)
        specs = {p.name: p for p in fit_mode.parameters}
        specs.update((p.name, p) for p in active)
        # The parameters now hold the overrides of this scattering, so drop them: applied again,
        # they would make `parameters` mean base or merged specs depending on the caller.
        merged = dataclasses.replace(
            fit_mode, parameters=tuple(specs.values()), parameter_overrides=()
        )
        return merged, scattering

    def stability(
        self,
        request: FitRequest,
        values: Mapping[str, float],
        *,
        time_budget_s: float,
        on_progress: Callable[[StabilityProgress], None] | None = None,
    ) -> FitStability:
        """Profiles and fit-range stability around `values`, which `request` returned (P23).

        See `seeband_core.fit_stability`. Refits run through `fit`, so they take its checks.
        """
        from seeband_core.verified_fit import (
            NonFiniteModelError,
            fitted_bounds,
            fitted_predictor,
        )

        fit_mode, _ = self._mode_and_scattering(
            request.fit_mode, request.scattering, request.explicit_bands
        )
        return assess_stability(
            self.fit,  # type: ignore[attr-defined]
            lambda refit: fitted_predictor(refit, fit_mode),
            lambda refit: fitted_bounds(refit, fit_mode),
            request,
            fit_mode,
            values,
            time_budget_s=time_budget_s,
            domain_errors=(ChemicalPotentialError, NonFiniteModelError),
            on_progress=on_progress,
        )

    def _check_fit(self, request: FitRequest, fit_mode: FitMode) -> None:
        if request.algorithm not in ("verified-sequential-v2", "fit-engine-v1"):
            raise ValueError("Unknown fitting algorithm")
        specs = {spec.name: spec for spec in fit_mode.parameters}
        unknown = [name for name in request.start if name not in specs and name not in ("C", "D")]
        if unknown:
            raise ValueError(f"Fit mode {fit_mode.id} has no parameters {unknown}")
        for name, value in request.start.items():
            if not isinstance(value, Real) or not math.isfinite(value):
                raise ValueError(f"Start value of {name} must be a finite number")
        for name, bounds in request.bounds.items():
            if (
                name in ("C", "D")
                and grain_boundary.base_scattering(request.scattering) != "acPhDis"
            ):
                continue  # Inert historical inputs for other mechanisms.
            if name not in specs or specs[name].fit_bounds is None:
                raise ValueError(f"Fit mode {fit_mode.id} does not fit a parameter {name}")
            if not bounds.lower < bounds.upper:
                raise ValueError(f"The lower bound of {name} must be below its upper bound")
            if name in ("C", "D") and (
                not math.isfinite(bounds.lower)
                or not math.isfinite(bounds.upper)
                or bounds.lower < 0
            ):
                raise ValueError(
                    f"Mixed scattering bounds for {name} must be finite and nonnegative"
                )
        if grain_boundary.base_scattering(request.scattering) == "acPhDis":
            for name in ("C", "D"):
                if name in specs and name not in request.start:
                    raise ValueError(f"Mixed scattering needs its crossover ratio {name}")
                if name in specs and request.start[name] < 0:
                    raise ValueError(f"Mixed scattering ratio {name} must be nonnegative")
        fitted = _fitted_names(fit_mode, request.scattering)
        if request.explicit_bands is not None:
            missing = fitted - request.held - request.bounds.keys()
            if missing:
                raise ValueError(f"Choose fit bounds for {sorted(missing)}")
            if any(request.start.get(n, 0.0) <= 0 for n in ("m1", "mass_ratio")):
                raise ValueError("The single-valley masses must be positive")
        not_fitted = sorted(name for name in request.held if name not in fitted)
        if not_fitted:
            raise ValueError(f"Fit mode {fit_mode.id} does not fit parameters {not_fitted}")
        if fitted and fitted <= frozenset(request.held):
            raise ValueError("A fit needs at least one parameter that is not held")
        for quantity in fit_mode.quantities:
            if quantity in request.measurements:
                request.measurements[quantity].check(quantity)
        _values(request.start, (spec.name for spec in fit_mode.parameters))
        _measurement_arrays(request.measurements, fit_mode.quantities)
        if fit_mode.degeneracy is not None:
            _degeneracy_ratio(request)

    @_reusing_chemical_potential
    def calculate(self, request: CurveRequest) -> CurveResult:
        """The model's curves with the reference curves of L and κ_e and, for two bands, the
        bipolar κ_bip = L_bip σT that κ_e leaves out (#312). L_bip itself stays in the core."""
        if request.kind in DERIVED_KINDS:
            return derived_curves.calculate(self, request)  # type: ignore[arg-type]
        result = self._calculate_with_bipolar(request)
        if LORENZ_BIPOLAR_CURVE not in result.curves:
            return result
        curves = {k: v for k, v in result.curves.items() if k != LORENZ_BIPOLAR_CURVE}
        return dataclasses.replace(result, curves=curves)

    def _calculate_with_bipolar(self, request: CurveRequest) -> CurveResult:
        """The curves of `calculate`, with the two-band L_bip that it leaves out.

        κ_e + κ_bip is the open-circuit electronic thermal conductivity, as in the desktop.
        """
        result = self._calculate(request)
        if request.kind == "lorenz_number":
            _, scattering = self._mode_and_scattering(
                request.fit_mode, request.scattering, request.explicit_bands
            )
            limits = lorenz_limit_curves(result.temperature_k, scattering)
            return dataclasses.replace(result, curves=dict(result.curves) | limits)
        if request.kind == "thermal_conductivity":
            sigma = np.asarray(
                self._calculate(
                    dataclasses.replace(request, kind="electrical_conductivity")
                ).curves["electrical_conductivity_s_per_m"]
            )
            sigma_t = sigma * result.temperature_k
            extra: dict[str, np.ndarray] = {}
            # For two bands, κ_bip = L_bip σT beside κ_e = LσT, as L leaves the bipolar part
            # out. L_bip does not depend on the amplitude, so a zero σ gives κ_bip = 0.
            _, scattering = self._mode_and_scattering(
                request.fit_mode, request.scattering, request.explicit_bands
            )
            unit = dict(request.parameters) | {_amplitude_name(scattering): 1.0}
            lorenz = self._calculate(
                dataclasses.replace(request, kind="lorenz_number", parameters=unit)
            ).curves
            if LORENZ_BIPOLAR_CURVE in lorenz:
                extra[THERMAL_BIPOLAR_CURVE] = np.asarray(lorenz[LORENZ_BIPOLAR_CURVE]) * sigma_t
            # κ_e as if L were the Sommerfeld L₀, from the same model σ, for comparison.
            extra[THERMAL_SOMMERFELD_CURVE] = (
                lorenz_limit_curves(result.temperature_k, None)[LORENZ_LIMIT_CURVES[0]] * sigma_t
            )
            return dataclasses.replace(result, curves=dict(result.curves) | extra)
        return result

    def _calculate(self, request: CurveRequest) -> CurveResult:
        fit_mode, scattering = self._mode_and_scattering(
            request.fit_mode, request.scattering, request.explicit_bands
        )
        if grain_boundary.base_scattering(scattering) == "acPhDis" and not fit_mode.id.endswith(
            "_s"
        ):
            declared = {spec.name for spec in fit_mode.parameters}
            for name in ("C", "D"):
                if name not in declared:
                    continue  # SPB has C only.
                if name not in request.parameters:
                    # Elsewhere a missing C or D reads as 0, which would be pure acoustic phonons.
                    raise ValueError(f"Mixed scattering needs its crossover ratio {name}")
                ratio = request.parameters[name]
                if not math.isfinite(ratio) or ratio < 0:
                    raise ValueError(
                        f"Mixed scattering ratio {name} must be finite and nonnegative"
                    )
        if request.kind not in fit_mode.curve_kinds:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve {request.kind}")
        if grain_boundary.has_grain_boundary(scattering) and request.explicit_bands is None:
            return self._with_grain_boundary(request, str(scattering))
        if request.explicit_bands is not None:
            from seeband_core.explicit_transport import explicit_curves

            temperatures = np.linspace(
                request.min_temperature_k, request.max_temperature_k, request.points
            )
            curves = explicit_curves(
                request.explicit_bands,
                fit_mode.id,
                request.parameters,
                temperatures,
                scattering,
                request.band_1_degeneracy,
                request.band_2_degeneracy,
                request.kind,
            )
            issues = active_issue_ids(
                fit_mode,
                scattering,
                request.parameters,
                _degeneracy_ratio(request),
                request.kind,
                extrapolated=request.extrapolated,
                explicit_bands=request.explicit_bands,
            )
            return CurveResult(temperatures, curves, issues)
        if request.kind == "lorenz_number":
            return self._lorenz_number(request, fit_mode, scattering)
        if request.kind == "thermal_conductivity" and scattering != "ionized":
            return self._thermal_conductivity(request, fit_mode, scattering)
        if scattering == "ionized" and request.kind != "carrier_concentration_by_band":
            from seeband_core.transport import ionized_transport

            temperature_k = np.linspace(
                request.min_temperature_k, request.max_temperature_k, request.points
            )
            ratio = _mode_degeneracy_ratio(request, fit_mode)
            predictions = ionized_transport(
                temperature_k,
                request.parameters,
                fit_mode.id,
                ratio,
                band_1_degeneracy=request.band_1_degeneracy,
            )
            keys: tuple[str, ...]
            if request.kind == "measured":
                keys = fit_mode.quantities
                names = _MEASURED_CURVES[: len(keys)]
            else:
                names = _CURVE_NAMES[request.kind]
                keys = tuple(
                    name.removesuffix("_s_per_m")
                    .removesuffix("_v_per_k")
                    .removesuffix("_w_per_m_k")
                    .removesuffix("_k")
                    for name in names
                )
            return CurveResult(
                temperature_k,
                {name: predictions[key] for name, key in zip(names, keys, strict=True)},
                active_issue_ids(
                    fit_mode,
                    scattering,
                    request.parameters,
                    ratio,
                    request.kind,
                    request.extrapolated,
                ),
            )
        function, arguments = self._curve_call(request, fit_mode, scattering)
        result = function(
            request.min_temperature_k, request.max_temperature_k, request.points, *arguments
        )
        temperature_k, *curves = result
        names = (
            _MEASURED_CURVES[: len(curves)]
            if request.kind == "measured"
            else _CURVE_NAMES[request.kind]
        )
        ratio = _mode_degeneracy_ratio(request, fit_mode)
        return CurveResult(
            temperature_k,
            dict(zip(names, curves, strict=True)),
            active_issue_ids(
                fit_mode, scattering, request.parameters, ratio, request.kind, request.extrapolated
            ),
        )

    def _with_grain_boundary(self, request: CurveRequest, scattering: str) -> CurveResult:
        """One band with grain boundaries: the bulk law's curves, with σ and κ_e times g/f and ρ
        divided by it (`grain_boundary`). S, R_H, L and μ do not change."""
        if self._description.id != "spb":
            raise ValueError("Grain boundaries need SPB or explicit DPB bands")
        base = grain_boundary.base_scattering(scattering)
        result = self._calculate(dataclasses.replace(request, scattering=base))
        ratio, barrier = grain_boundary.parameters_of(request.parameters)
        crossover = _value(request.parameters, "C") if base == "acPhDis" else 0.0
        # In log space: g/f can underflow at a few kelvin where ρ itself is still finite.
        log_factor = grain_boundary.spb_log_factor(
            result.temperature_k,
            crossover,
            ratio,
            barrier,
            grain_boundary.temperature_power(scattering),
        )
        curves = dict(result.curves)
        for name in ("electrical_conductivity_s_per_m", "thermal_conductivity_w_per_m_k"):
            if name in curves:
                curves[name] = grain_boundary.scale_positive(curves[name], log_factor)
        if "resistivity_ohm_m" in curves:
            curves["resistivity_ohm_m"] = grain_boundary.scale_positive(
                curves["resistivity_ohm_m"], -log_factor
            )
        return dataclasses.replace(result, curves=curves)

    def _thermal_conductivity(
        self, request: CurveRequest, fit_mode: FitMode, scattering: str | None
    ) -> CurveResult:
        """κ_e = LσT in W/(m K), with L from the same moments as the Lorenz curve.

        One source for L keeps κ_e/(σT) equal to the Lorenz curve by construction. L does not
        depend on the conductivity amplitude, so it is formed at unit amplitude; σ carries the
        amplitude, and a zero amplitude gives κ_e = 0. Ionized impurities form κ_e the same way
        in `transport.ionized_transport`.
        """
        unit = dict(request.parameters) | {_amplitude_name(scattering): 1.0}
        lorenz = self._lorenz_number(
            dataclasses.replace(request, kind="lorenz_number", parameters=unit),
            fit_mode,
            scattering,
        )
        sigma = self.calculate(dataclasses.replace(request, kind="electrical_conductivity"))
        temperature_k = lorenz.temperature_k
        thermal = (
            np.asarray(lorenz.curves[LORENZ_CURVE])
            * np.asarray(sigma.curves["electrical_conductivity_s_per_m"])
            * temperature_k
        )
        return CurveResult(
            temperature_k,
            {"thermal_conductivity_w_per_m_k": thermal},
            active_issue_ids(
                fit_mode,
                scattering,
                request.parameters,
                _mode_degeneracy_ratio(request, fit_mode),
                request.kind,
                request.extrapolated,
            ),
        )

    def _lorenz_number(
        self, request: CurveRequest, fit_mode: FitMode, scattering: str | None
    ) -> CurveResult:
        """Calculate absolute L in W Ω/K² from transport moments.

        DPB gives the conductivity-weighted band moments w₁L₁ + w₂L₂, and the bipolar part
        w₁w₂(S₁ − S₂)² as a separate curve that L leaves out. The shared conductivity
        amplitude cancels; an explicit zero keeps the historical undefined effective L,
        while each band's L remains defined.
        """
        temperature_k = np.linspace(
            request.min_temperature_k, request.max_temperature_k, request.points
        )
        parameters = request.parameters
        ratio = _mode_degeneracy_ratio(request, fit_mode)
        bands: dict[str, np.ndarray] = {}
        bipolar: np.ndarray | None = None
        if scattering == "ionized":
            from seeband_core.transport import ionized_transport

            # Only normalized moments are needed. Do not let the absolute
            # amplitude overflow or underflow the auxiliary transport outputs.
            predictions = ionized_transport(
                temperature_k, dict(parameters) | {"A": 1.0}, fit_mode.id, ratio
            )
            effective = predictions["lorenz_number"]
            if fit_mode.degeneracy is not None:
                bands = {
                    LORENZ_BAND_CURVES[0]: predictions["lorenz_band_1"],
                    LORENZ_BAND_CURVES[1]: predictions["lorenz_band_2"],
                }
                bipolar = predictions["lorenz_bipolar"]
        elif scattering not in _MOMENT_SCATTERING:
            # Each mechanism needs its own band weight before L may come from the moments.
            raise ValueError(f"No Lorenz moments for scattering {scattering!r}")
        elif fit_mode.degeneracy is not None:
            relative: float | np.ndarray = _value(parameters, "G" if scattering == "dis" else "B")
            if scattering == "acPhDis":
                # As in the κ_e and σ of mixed scattering: band 2's weight varies with T.
                relative = (
                    relative
                    * (300.0 * _value(parameters, "C") + temperature_k)
                    / (300.0 * _value(parameters, "D") + temperature_k)
                )
            effective, band1, band2, bipolar = _CORE_MATH.dpb_lorenz_moments(
                temperature_k,
                _value(parameters, "m_eff") / ratio,
                _value(parameters, "band_gap"),
                _value(parameters, "fermi_energy"),
                ratio,
                relative,
            )
            bands = dict(zip(LORENZ_BAND_CURVES, (band1, band2), strict=True))
        else:
            # One band: its L does not depend on the amplitude, nor on C in acPhDis, as both
            # mechanisms there share the energy exponent.
            effective = _CORE_MATH.spb_lorNum_vs_temp(
                temperature_k, _value(parameters, "fermi_energy"), _value(parameters, "band_mass")
            )
        amplitude = parameters.get(_amplitude_name(scattering), 1.0)
        if not np.isfinite(amplitude) or amplitude == 0.0:
            # σ and κ_e are zero, infinite or undefined, so their ratio is too; each band's L stays.
            effective = np.full_like(effective, np.nan)
            bipolar = None if bipolar is None else np.full_like(bipolar, np.nan)
        curves = (
            {LORENZ_CURVE: effective}
            | bands
            | ({} if bipolar is None else {LORENZ_BIPOLAR_CURVE: bipolar})
        )
        # L is κ_e/(σT), so it carries the known issues of both as well as its own.
        issues = tuple(
            dict.fromkeys(
                issue
                for kind in (request.kind, "thermal_conductivity", "electrical_conductivity")
                for issue in active_issue_ids(
                    fit_mode, scattering, parameters, ratio, kind, request.extrapolated
                )
            )
        )
        return CurveResult(temperature_k, curves, issues)

    def band_diagram(self, request: BandDiagramRequest) -> BandDiagramResult:
        """Return the local parabolic bands and constant Fermi energy."""
        if request.explicit_bands is not None:
            from seeband_core.explicit_transport import explicit_diagram

            self._request_mode(request.fit_mode, request.explicit_bands)
            return explicit_diagram(
                request.explicit_bands,
                request.parameters,
                request.band_1_degeneracy,
                request.band_2_degeneracy,
            )
        fit_mode = self.describe().fit_mode(request.fit_mode)
        bands = self._diagram_bands(request, fit_mode)
        fermi_energy = _value(request.parameters, "fermi_energy")
        levels = [*(energy for _, _, energy in bands), fermi_energy]
        extent = diagram_window.wavevector_extent_per_m(levels, [m for _, m, _ in bands]) / 1e9
        wavevector_nm_inv: np.ndarray | None = None
        curves: dict[str, np.ndarray] = {}
        # A mass very close to 0 can put the energies outside the range of a float.
        with np.errstate(over="ignore"):
            for name, mass, energy in bands:
                wavevector_nm_inv, curves[name] = parabolic_band(
                    -extent, extent, _DIAGRAM_POINTS, mass, energy
                )
        assert wavevector_nm_inv is not None
        curves["fermi_energy_k"] = np.full_like(wavevector_nm_inv, fermi_energy)
        # Without Hall data no mode sets a mass's size, so band 1's is taken as mₑ. With them, the
        # curvature follows the current mass, which the data set only once a fit has run.
        reference_mass_assumed = "hall" not in fit_mode.quantities
        return BandDiagramResult(
            wavevector_nm_inv,
            curves,
            band_diagram_issue_ids(fit_mode),
            reference_mass_assumed=reference_mass_assumed,
            energy_window_k=diagram_window.energy_window_k(levels),
        )

    def _diagram_bands(
        self, request: BandDiagramRequest, fit_mode: FitMode
    ) -> list[tuple[str, float, float]]:
        """Each curve name, signed single-valley mass in m_e, and edge energy in K."""
        raise NotImplementedError

    def _curve_call(
        self, request: CurveRequest, fit_mode: FitMode, scattering: str | None
    ) -> tuple[Callable[..., Any], list[Any]]:
        raise NotImplementedError


class SpbModel(_BandModel):
    def __init__(self) -> None:
        super().__init__(load_desktop_descriptions()["spb"])

    def _diagram_bands(
        self, request: BandDiagramRequest, fit_mode: FitMode
    ) -> list[tuple[str, float, float]]:
        """The band's signed mass. Without Hall data only its sign is set by the data, as S does
        not depend on its size and ρ's prefactor absorbs it, so the curvature takes |m| = mₑ."""
        mass = _value(request.parameters, "band_mass")
        if "hall" not in fit_mode.quantities:
            mass = float(np.sign(mass))
        return [("band_1_energy_k", mass, 0.0)]

    def _curve_call(
        self, request: CurveRequest, fit_mode: FitMode, scattering: str | None
    ) -> tuple[Callable[..., Any], list[Any]]:
        parameters = request.parameters
        band = [_value(parameters, "band_mass"), _value(parameters, "fermi_energy")]
        if request.kind == "chemical_potential":
            return _CORE.spb_chemPot_calc, band
        if request.kind == "measured" and fit_mode.id == "spb_s":
            return _CORE.spb_see_calc, band
        function = {
            "electrical_conductivity": _CORE.spb_elecCond_calc,
            "measured": (
                _CORE.spb_see_res_calc
                if fit_mode.id == "spb_s_rho"
                else _CORE.spb_see_res_hall_calc
            ),
        }[str(request.kind)]
        return function, [*band, _values(parameters, _SPB_SCATTERING), scattering]

    @_with_parameter_status
    @_reusing_chemical_potential
    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        fit_mode, scattering = self._mode_and_scattering(
            request.fit_mode, request.scattering, request.explicit_bands
        )
        self._check_fit(request, fit_mode)
        if request.band_parameters_from == "nested":
            from seeband_core.nested_band_fit import NESTED_REFUSAL

            raise ValueError(NESTED_REFUSAL)
        if request.band_parameters_from == "seebeck":
            from seeband_core import two_step_fit
            from seeband_core.band_engine_fit import fit_on_engine

            if request.algorithm != "fit-engine-v1" or not two_step_fit.two_step_mode(fit_mode.id):
                raise ValueError(TWO_STEP_REFUSAL)

            def step_fit(
                step: FitRequest,
                callback: IterationCallback | None,
                options: two_step_fit.StepOptions,
            ) -> FitResult:
                return fit_on_engine(step, fit_mode, callback, step=options)

            return two_step_fit.fit_in_two_steps(
                request,
                fit_mode.id,
                sorted(_fitted_names(fit_mode, request.scattering)),
                step_fit,
                lambda: fit_on_engine(
                    dataclasses.replace(request, band_parameters_from="joint"),
                    fit_mode,
                    on_iteration,
                ),
                on_iteration,
            )
        if request.algorithm == "fit-engine-v1":
            from seeband_core.band_engine_fit import fit_on_engine

            return fit_on_engine(request, fit_mode, on_iteration)
        from seeband_core.verified_fit import fit_verified

        return fit_verified(request, fit_mode, on_iteration)


class DpbModel(_BandModel):
    def __init__(self) -> None:
        super().__init__(load_desktop_descriptions()["dpb"])

    def _diagram_bands(
        self, request: BandDiagramRequest, fit_mode: FitMode
    ) -> list[tuple[str, float, float]]:
        """Convert the Hall density-of-states mass to a signed single-valley mass."""
        mass_1 = -1.0
        if "hall" in fit_mode.quantities:
            mass_1 = -abs(_value(request.parameters, "m1")) / request.band_1_degeneracy ** (2 / 3)
        mass_2 = _value(request.parameters, "m_eff") * abs(mass_1)
        return [
            ("band_1_energy_k", mass_1, 0.0),
            ("band_2_energy_k", mass_2, _value(request.parameters, "band_gap")),
        ]

    def _curve_call(
        self, request: CurveRequest, fit_mode: FitMode, scattering: str | None
    ) -> tuple[Callable[..., Any], list[Any]]:
        parameters = request.parameters
        degeneracy = _degeneracy_ratio(request)
        bands = _values(parameters, _DPB_BANDS)
        kind = request.kind
        if kind == "chemical_potential":
            return _CORE.dpb_chemPot_calc, [bands, degeneracy]
        if kind == "carrier_concentration_by_band":
            if fit_mode.id == "dpb_s_rho_rh":
                m1 = _value(parameters, "m1")
                return _CORE.dpb_ind_carCon_calc_m1, [
                    bands,
                    degeneracy,
                    m1,
                    request.band_1_degeneracy,
                ]
            return _CORE.dpb_ind_carCon_calc, [bands, degeneracy]
        if fit_mode.id == "dpb_s":
            function = _CORE.dpb_see_calc if kind == "measured" else _CORE.dpb_ind_see_seeOnly_calc
            return function, [bands, degeneracy]
        scattering_values = _values(parameters, _DPB_SCATTERING)
        if kind == "measured" and fit_mode.id == "dpb_s_rho_rh":
            m1 = _value(parameters, "m1")
            return _CORE.dpb_see_res_hall_calc, [
                bands,
                scattering_values,
                m1,
                degeneracy,
                scattering,
                request.band_1_degeneracy,
            ]
        function = {
            "measured": _CORE.dpb_see_res_calc,
            "seebeck": _CORE.dpb_see_with_scatter_calc,
            "seebeck_by_band": _CORE.dpb_ind_see_calc,
            "electrical_conductivity": _CORE.dpb_elecCond_calc,
            "electrical_conductivity_by_band": _CORE.dpb_ind_elecCond_calc,
        }[str(kind)]
        return function, [bands, scattering_values, degeneracy, scattering]

    @_with_parameter_status
    @_reusing_chemical_potential
    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        fit_mode, scattering = self._mode_and_scattering(
            request.fit_mode, request.scattering, request.explicit_bands
        )
        if request.explicit_bands is not None and scattering is not None and fit_mode.id == "dpb_s":
            held = {
                p.name: p.value_range.default
                for p in fit_mode.parameters_for(scattering)
                if p.name in ("B", "G", "C", "D")
            }
            request = dataclasses.replace(request, start=held | dict(request.start))
        self._check_fit(request, fit_mode)
        from seeband_core.verified_fit import fit_verified

        if request.band_parameters_from == "nested":
            from seeband_core.nested_band_fit import fit_nested

            return fit_nested(
                request,
                fit_mode.id,
                lambda step: self.fit(step),
                on_iteration,
            )
        if request.band_parameters_from == "seebeck":
            from seeband_core.band_engine_fit import fit_in_two_steps
            from seeband_core.two_step_fit import two_step_mode

            if (
                request.algorithm != "fit-engine-v1"
                or request.explicit_bands is None
                or not two_step_mode(fit_mode.id)
            ):
                raise ValueError(TWO_STEP_REFUSAL)
            return fit_in_two_steps(self, request, on_iteration)
        if request.algorithm == "fit-engine-v1":
            from seeband_core.band_engine_fit import fit_on_engine
            from seeband_core.explicit_transport import reuse_explicit_potentials

            with reuse_explicit_potentials():
                return fit_on_engine(request, fit_mode, on_iteration)
        if request.explicit_bands is not None:
            from seeband_core.explicit_transport import reuse_explicit_potentials

            with reuse_explicit_potentials():
                return fit_verified(request, fit_mode, on_iteration)
        return fit_verified(request, fit_mode, on_iteration)

"""Recover independent forward values after a numerical exception, without changing formulas."""

import contextlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

import numpy as np

from seeband_core import band_filling, derived_curves, grain_boundary, spb_dpb_evaluation
from seeband_core.band_composition import reuse_composition_potentials
from seeband_core.derived_curves import DERIVED_KINDS
from seeband_core.explicit_transport import reuse_explicit_potentials
from seeband_core.fit_quality import CURVE_NAMES, Rmse, curve_rmse
from seeband_core.math_module import (
    NoCarriersError,
    NoFiniteChemicalPotentialError,
    reuse_chemical_potential,
)
from seeband_core.model_interface import (
    CurveRequest,
    CurveResult,
    FitMode,
    Measurement,
    Model,
    Quantity,
)

if TYPE_CHECKING:
    from seeband_core.band_models import DpbModel, SpbModel

# The curve kinds of dpb_s_rho_rh whose values depend on m1.
_KINDS_WITH_M1 = frozenset({"measured", "carrier_concentration_by_band"})


@dataclass(frozen=True)
class CalculationIssue:
    scope: Literal["curve", "rmse"]
    quantity: str
    temperature_k: tuple[float, ...]
    code: str


def _attempt(
    model: Model, request: CurveRequest
) -> tuple[CurveResult | None, ArithmeticError | ValueError | None]:
    try:
        result = model.calculate(request)
    except NoFiniteChemicalPotentialError:
        # Structurally invalid band parameters retain their request-level semantics.
        raise
    except (ArithmeticError, ValueError) as error:
        return None, error
    _refuse_complex(result.curves.values())
    return result, None


def _refuse_complex(arrays: Iterable[np.ndarray]) -> None:
    # A negative m1 gives complex values, whose real part would look like a plausible result.
    if any(np.iscomplexobj(values) for values in arrays):
        raise ValueError("The curve has complex values")


def _each_temperature(
    model: Model,
    request: CurveRequest,
    first_error: ArithmeticError | ValueError,
    failed: dict[str, list[float]],
    no_carriers: set[float],
) -> CurveResult:
    """Retry a model with no per-quantity kernels, such as TPB, one temperature at a time.

    The same kernels run on singleton grids, so no value changes. A temperature where the
    calculation fails leaves a gap in every curve, noted in `failed`, and in `no_carriers` when
    the carrier density underflows there, as it does deep in a gap at a few kelvin.
    """
    temperatures = np.linspace(request.min_temperature_k, request.max_temperature_k, request.points)
    found: list[CurveResult | None] = []
    for temperature in temperatures:
        single = replace(
            request,
            min_temperature_k=float(temperature),
            max_temperature_k=float(temperature),
            points=1,
        )
        point, error = _attempt(model, single)
        if isinstance(error, NoCarriersError):
            no_carriers.add(float(temperature))
        found.append(point)
    first = next((point for point in found if point is not None), None)
    if first is None:
        # Keep the request-level failure of the whole curve if nothing was recovered.
        raise first_error
    # Every curve any temperature has, in the order they first appear.
    names = dict.fromkeys(name for point in found if point is not None for name in point.curves)
    values = {name: np.full(request.points, np.nan) for name in names}
    for index, (temperature, point) in enumerate(zip(temperatures, found, strict=True)):
        for name, array in values.items():
            if point is not None and name in point.curves:
                array[index] = point.curves[name][0]
            else:
                failed.setdefault(name, []).append(float(temperature))
    # A flag that holds at any temperature with a value holds for the curve, as some depend on the
    # temperature, such as TPB's near-coincident edges at the highest one.
    issues = dict.fromkeys(
        issue for point in found if point is not None for issue in point.known_issues
    )
    return CurveResult(temperatures, values, tuple(issues))


@contextlib.contextmanager
def reusing_potentials() -> Iterator[None]:
    """One μ(T) solve for each temperature array and band inputs within one calculation.

    The parts of a derived curve, κ or an RMSE ask for the same roots. Each scope keys them on
    everything its solve reads and gives the roots of a fresh solve to the last bit, and all are
    dropped as the calculation ends, so nothing passes between requests. A caller that runs several
    curves of the same inputs can open it around all of them, and each scope inside uses this one.
    """
    with reuse_chemical_potential(), reuse_explicit_potentials(), reuse_composition_potentials():
        yield


def partial_curve(
    model: Model, request: CurveRequest
) -> tuple[CurveResult, tuple[CalculationIssue, ...]]:
    """Use the original vector path when healthy; retry failed built-in curves at each T.

    No finite point is dropped from a successful vector result. Retries evaluate the same
    kernels on singleton grids; measured observables can additionally run independently.
    """
    with reusing_potentials():
        return _partial_curve(model, request)


def _partial_curve(
    model: Model, request: CurveRequest
) -> tuple[CurveResult, tuple[CalculationIssue, ...]]:
    from seeband_core.band_models import DpbModel, SpbModel

    mode = _checked_mode(model, request)
    request = replace(
        request, parameters=band_filling.with_fermi_energy(model.describe().id, request.parameters)
    )
    if request.kind in DERIVED_KINDS:
        # Built from the model's own curves, each recovered as far as it can be.
        found: list[CalculationIssue] = []

        def partial(part: CurveRequest) -> CurveResult:
            curve, issues = _partial_curve(model, part)
            found.extend(issues)
            return curve

        return derived_curves.calculate(model, request, partial), tuple(dict.fromkeys(found))
    curve, first_error = _attempt(model, request)
    failed: dict[str, list[float]] = {}
    # Temperatures where a kernel reported that the carrier density underflows.
    no_carriers: set[float] = set()
    if curve is None and not isinstance(model, SpbModel | DpbModel):
        assert first_error is not None
        curve = _each_temperature(model, request, first_error, failed, no_carriers)
    if curve is None:
        # Only SPB and DPB reach here: they have kernels for each quantity.
        assert isinstance(model, SpbModel | DpbModel)
        assert first_error is not None
        curve = _each_temperature_by_quantity(
            model, request, mode, first_error, failed, no_carriers
        )
    return curve, _curve_issues(curve, request, failed, no_carriers)


def _checked_mode(model: Model, request: CurveRequest) -> FitMode:
    """The request's fit mode; raises where the request is never a partial result: invalid
    controls, unavailable curves, missing parameters or a negative Hall band mass."""
    explicit = request.explicit_bands
    if explicit is not None:
        if model.describe().id != "dpb":
            raise ValueError("Explicit band types require DPB")
        from seeband_core.model_descriptions import explicit_mode_description

        mode = explicit_mode_description(explicit).fit_mode(request.fit_mode)
    else:
        description = band_filling.filling_description(model.describe(), request.parameters)
        mode = description.fit_mode(request.fit_mode)
    # Invalid controls, unavailable curves and missing parameters are never partial results.
    mode.parameters_for(request.scattering)
    if request.kind not in mode.curve_kinds:
        raise ValueError("Unavailable curve")
    # As the API requires them: the base parameters of the chosen scattering. C and D belong to
    # acPhDis, and a parameter an override adds, such as the S-only ionized B, has a default.
    required = [
        spec
        for spec in mode.parameters
        if not spec.scattering
        or (request.scattering is not None and request.scattering in spec.scattering)
    ]
    if any(spec.name not in request.parameters for spec in required):
        raise ValueError("Missing parameters")
    # A grain-boundary law's own G and E_b have no default.
    if grain_boundary.has_grain_boundary(request.scattering) and any(
        name not in request.parameters
        for name in (grain_boundary.GB_RATIO, grain_boundary.GB_BARRIER)
    ):
        raise ValueError("Missing parameters")
    # A negative m1 is refused only where it enters: R_H in the measured vector and the band
    # densities. A partial result would otherwise keep S and rho and hide the invalid mass.
    if request.kind in _KINDS_WITH_M1 and request.parameters.get("m1", 0.0) < 0:
        raise ValueError("The Hall band mass must be nonnegative")
    return mode


def _band_curve_names(model: Model, request: CurveRequest, mode: FitMode) -> tuple[str, ...]:
    """The curves an SPB or DPB request of this kind gives."""
    from seeband_core.band_models import (
        CURVE_KIND_NAMES,
        LORENZ_BAND_CURVES,
        LORENZ_CURVE,
        LORENZ_LIMIT_CURVES,
        THERMAL_BIPOLAR_CURVE,
        THERMAL_SOMMERFELD_CURVE,
        DpbModel,
    )

    return (
        tuple(CURVE_NAMES[q] for q in mode.quantities)
        if request.kind == "measured"
        else (LORENZ_CURVE, *LORENZ_BAND_CURVES, *LORENZ_LIMIT_CURVES)
        if request.kind == "lorenz_number" and isinstance(model, DpbModel)
        else (LORENZ_CURVE, *LORENZ_LIMIT_CURVES)
        if request.kind == "lorenz_number"
        else (
            *CURVE_KIND_NAMES[request.kind],
            THERMAL_BIPOLAR_CURVE,
            THERMAL_SOMMERFELD_CURVE,
        )
        if request.kind == "thermal_conductivity" and isinstance(model, DpbModel)
        else (*CURVE_KIND_NAMES[request.kind], THERMAL_SOMMERFELD_CURVE)
        if request.kind == "thermal_conductivity"
        else CURVE_KIND_NAMES[request.kind]
    )


def _each_temperature_by_quantity(
    model: "SpbModel | DpbModel",
    request: CurveRequest,
    mode: FitMode,
    first_error: ArithmeticError | ValueError,
    failed: dict[str, list[float]],
    no_carriers: set[float],
) -> CurveResult:
    """Retry SPB or DPB one temperature at a time, and a measured vector's quantities each on its
    own kernel where the vector fails; gaps are noted in `failed` and `no_carriers`."""
    from seeband_core.known_issues import active_issue_ids

    names = _band_curve_names(model, request, mode)
    temperatures = np.linspace(request.min_temperature_k, request.max_temperature_k, request.points)
    values = {name: np.full(request.points, np.nan) for name in names}
    ratio = request.band_2_degeneracy / request.band_1_degeneracy
    for index, temperature in enumerate(temperatures):
        single = replace(
            request,
            min_temperature_k=float(temperature),
            max_temperature_k=float(temperature),
            points=1,
        )
        point, error = _attempt(model, single)
        if isinstance(error, NoCarriersError):
            no_carriers.add(float(temperature))
        if point is None and request.kind == "measured":
            point = _measured_point(model, request, mode, single, temperature, ratio, no_carriers)
        for name in names:
            if point is not None and name in point.curves:
                values[name][index] = point.curves[name][0]
            else:
                failed.setdefault(name, []).append(float(temperature))
    if not any(np.any(np.isfinite(array)) for array in values.values()):
        # Keep the request-level failure of the whole curve if nothing was recovered.
        raise first_error
    return CurveResult(
        temperatures,
        values,
        active_issue_ids(
            mode,
            request.scattering,
            request.parameters,
            ratio,
            request.kind,
            request.extrapolated,
            request.explicit_bands,
        ),
    )


def _measured_point(
    model: "SpbModel | DpbModel",
    request: CurveRequest,
    mode: FitMode,
    single: CurveRequest,
    temperature: float,
    ratio: float,
    no_carriers: set[float],
) -> CurveResult:
    """The measured vector at one temperature where it failed whole: S and ρ without the Hall
    kernel, then each missing quantity on its own kernel."""
    explicit = request.explicit_bands
    point: CurveResult | None = None
    # The Hall kernel runs last. Its absence must not erase the original S/rho.
    if "hall" in mode.quantities:
        lower = replace(single, fit_mode=f"{model.describe().id}_s_rho")
        point, error = _attempt(model, lower)
        if isinstance(error, NoCarriersError):
            no_carriers.add(float(temperature))
    available = dict(point.curves) if point is not None else {}
    for quantity in mode.quantities:
        name = CURVE_NAMES[quantity]
        if name in available:
            continue
        try:
            if (
                quantity != "seebeck"
                and request.scattering != "ionized"
                and not grain_boundary.has_grain_boundary(request.scattering)
                and explicit is None
            ):
                isolated = (
                    replace(single, fit_mode=f"{model.describe().id}_s_rho")
                    if quantity == "resistivity"
                    else single
                )
                isolated_mode = model.describe().fit_mode(isolated.fit_mode)
                function, arguments = model.curve_call(isolated, isolated_mode, request.scattering)
                result = function(
                    float(temperature),
                    float(temperature),
                    1,
                    *arguments,
                    skip_seebeck=True,
                )
                available[name] = result[-1]
            else:
                available[name] = spb_dpb_evaluation.evaluate(
                    model.describe().id,
                    request.fit_mode,
                    request.parameters,
                    np.array([temperature]),
                    request.scattering,
                    ratio,
                    quantities=(quantity,),
                    check_finite=False,
                    band_1_degeneracy=request.band_1_degeneracy,
                    band_2_degeneracy=request.band_2_degeneracy,
                    explicit_bands=explicit,
                )[quantity]
            _refuse_complex([available[name]])
        except NoFiniteChemicalPotentialError:
            raise
        except NoCarriersError:
            no_carriers.add(float(temperature))
        except (ArithmeticError, ValueError):
            pass
    return CurveResult(np.array([temperature]), available)


def _curve_issues(
    curve: CurveResult,
    request: CurveRequest,
    failed: Mapping[str, list[float]],
    no_carriers: set[float],
) -> tuple[CalculationIssue, ...]:
    """Each curve's gaps: where a kernel threw, found no carriers, or gave a non-finite value."""
    # With a positive amplitude, infinite resistivity means no conducting carriers. A zero
    # amplitude is a model with no conduction at all, and stays a non-finite result.
    resistivity = curve.curves.get(CURVE_NAMES["resistivity"])
    dis = grain_boundary.base_scattering(request.scattering) == "dis"
    amplitude = request.parameters.get("F" if dis else "A", 1.0)
    if resistivity is not None and 0 < amplitude < np.inf:
        no_carriers.update(
            float(t)
            for t, value in zip(curve.temperature_k, resistivity, strict=True)
            if value == np.inf
        )
    issues = []
    for name, array in curve.curves.items():
        thrown = failed.get(name, [])
        carrierless = [t for t in thrown if t in no_carriers]
        if carrierless:
            issues.append(CalculationIssue("curve", name, tuple(carrierless), "no_carriers"))
        failed_here = [t for t in thrown if t not in no_carriers]
        if failed_here:
            issues.append(CalculationIssue("curve", name, tuple(failed_here), "calculation_failed"))
        thrown_set = set(thrown)
        nonfinite = [
            float(t)
            for t, value in zip(curve.temperature_k, array, strict=True)
            if not np.isfinite(value) and float(t) not in thrown_set
        ]
        empty = [t for t in nonfinite if t in no_carriers and name != CURVE_NAMES["seebeck"]]
        if empty:
            issues.append(CalculationIssue("curve", name, tuple(empty), "no_carriers"))
        nonfinite = [t for t in nonfinite if t not in empty]
        if nonfinite:
            issues.append(CalculationIssue("curve", name, tuple(nonfinite), "non_finite_result"))
    return tuple(issues)


def partial_rmse(
    model: Model,
    request: CurveRequest,
    measurements: Mapping[Quantity, Measurement],
    points: int,
) -> tuple[dict[Quantity, Rmse], tuple[CalculationIssue, ...]]:
    """Retain the shared-grid healthy path and isolate failed comparisons by observable."""
    if not measurements:
        return {}, ()
    # Invalid measurements refuse the request: they are not a model failure.
    for quantity, measurement in measurements.items():
        measurement.check(quantity)

    def compare(data: Mapping[Quantity, Measurement]) -> dict[Quantity, Rmse]:
        return curve_rmse(
            model,
            request.fit_mode,
            request.parameters,
            data,
            request.scattering,
            request.band_1_degeneracy,
            request.band_2_degeneracy,
            points,
            explicit_bands=request.explicit_bands,
            band_structure=request.band_structure,
        )

    with reusing_potentials():
        try:
            results = compare(measurements)
        except (ArithmeticError, ValueError):
            results = {}
        issues = []
        for quantity, measurement in measurements.items():
            issues.extend(_rmse_issues(compare, quantity, measurement, results))
    return results, tuple(issues)


def _rmse_issues(
    compare: Callable[[Mapping[Quantity, Measurement]], dict[Quantity, Rmse]],
    quantity: Quantity,
    measurement: Measurement,
    results: dict[Quantity, Rmse],
) -> list[CalculationIssue]:
    """Set the RMSE of one quantity in `results` and return why it has no value, if it has none."""
    unit = "%"
    zeros = measurement.values == 0
    if np.any(zeros):
        results[quantity] = Rmse(None, unit)
        return [
            CalculationIssue(
                "rmse",
                quantity,
                tuple(map(float, measurement.temperature_k[zeros])),
                "zero_measured_value",
            )
        ]
    code = "non_finite_result"
    if quantity not in results:
        try:
            results[quantity] = compare({quantity: measurement})[quantity]
        except (ArithmeticError, ValueError) as error:
            results[quantity] = Rmse(None, unit)
            code = getattr(error, "code", None) or "calculation_failed"
    result = results[quantity]
    if result.value is not None and np.isfinite(result.value):
        return []
    results[quantity] = Rmse(None, unit)
    failed = _failed_points(compare, quantity, measurement)
    if not failed:
        failed[code] = list(map(float, measurement.temperature_k))
    return [
        CalculationIssue("rmse", quantity, tuple(temperatures), issue_code)
        for issue_code, temperatures in failed.items()
    ]


def _failed_points(
    compare: Callable[[Mapping[Quantity, Measurement]], dict[Quantity, Rmse]],
    quantity: Quantity,
    measurement: Measurement,
) -> dict[str, list[float]]:
    # A scalar RMSE has no value if any comparison is missing. Probe only its diagnostic
    # locations; never compute an RMSE from a reduced subset of observations.
    failed: dict[str, list[float]] = {}
    for temperature, value in zip(measurement.temperature_k, measurement.values, strict=True):
        point = Measurement(np.array([temperature]), np.array([value]))
        try:
            check = compare({quantity: point})[quantity]
            point_code = "non_finite_result"
            bad = check.value is None or not np.isfinite(check.value)
        except (ArithmeticError, ValueError) as error:
            bad = True
            point_code = getattr(error, "code", None) or "calculation_failed"
        if bad:
            failed.setdefault(point_code, []).append(float(temperature))
    return failed

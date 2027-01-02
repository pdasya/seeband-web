"""What the band-composition models (TPB, Kane + parabolic) share: curves, checks and fit driver.

`CompositionModel` and `CompositionEngineFit` hold the methods that were the same in
`three_band_model` and `kane_parabolic_model`; each model gives its description, composition,
amplitude, curve issues and nested fit through the hooks below.
"""

import dataclasses
from collections import OrderedDict
from collections.abc import Mapping
from math import isfinite

import numpy as np

from seeband_core import band_filling, derived_curves, grain_boundary
from seeband_core import math_module as mm
from seeband_core.band_composition import (
    DISTANT_BAND_REACH,
    BandComposition,
    ChemicalPotentials,
    chemical_potentials,
    composition_curves,
    distant_bands,
    fermi_energy_in_gap,
    potential_key,
    reuse_composition_potentials,
)
from seeband_core.band_models import (
    LORENZ_BIPOLAR_CURVE,
    LORENZ_CURVE,
    THERMAL_BIPOLAR_CURVE,
    lorenz_limit_curves,
)
from seeband_core.derived_curves import DERIVED_KINDS
from seeband_core.engine_result import ALGORITHM as ENGINE_ALGORITHM
from seeband_core.engine_result import CallbackFailed, EngineFit, check_engine_options
from seeband_core.engine_search import OutsideDomain
from seeband_core.explicit_transport import BAND_2_EDGE_CURVE
from seeband_core.model_interface import (
    BandDiagramRequest,
    BandDiagramResult,
    BandStructure,
    Bounds,
    CurveKind,
    CurveRequest,
    CurveResult,
    FitMode,
    FitRequest,
    FitResult,
    IterationCallback,
    ModelDescription,
    ParameterSpec,
    Quantity,
)
from seeband_core.two_step_fit import WHOLE_FIT, StepOptions

QUANTITY_KEYS: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
# Recent μ(T) solves a fit keeps (`CompositionEngineFit.predict`).
POTENTIALS_KEPT = 8


def _level_curves(
    curves: Mapping[str, np.ndarray], composition: BandComposition, t: np.ndarray
) -> dict[str, np.ndarray]:
    level = {"chemical_potential_k": curves["chemical_potential_k"]}
    if composition.sloped:
        # Only with a slope: otherwise the edge is the parameter itself.
        level[BAND_2_EDGE_CURVE] = composition.edges_at(t)[:, 1]
    return level


def select_curves(
    kind: CurveKind,
    fit_mode: FitMode,
    curves: Mapping[str, np.ndarray],
    composition: BandComposition,
    t: np.ndarray,
    scattering: str,
) -> dict[str, np.ndarray]:
    ids = [band.id for band in composition.bands]
    if kind == "measured":
        return {QUANTITY_KEYS[q]: curves[QUANTITY_KEYS[q]] for q in fit_mode.quantities}
    if kind == "seebeck":
        return {"seebeck_v_per_k": curves["seebeck_v_per_k"]}
    if kind == "seebeck_by_band":
        weight = (
            "seebeck_weight" if f"{ids[0]}.seebeck_weight" in curves else "conductivity_fraction"
        )
        return {
            f"seebeck_band_{i + 1}_v_per_k": curves[f"{band}.{weight}"]
            * curves[f"{band}.seebeck_v_per_k"]
            for i, band in enumerate(ids)
        }
    if kind == "chemical_potential":
        return _level_curves(curves, composition, t)
    if kind == "carrier_concentration_by_band":
        return {
            f"carrier_concentration_band_{i + 1}_per_cm3": composition.signs[i]
            * curves[f"{band}.carrier_concentration_per_m3"]
            * 1e-6
            for i, band in enumerate(ids)
        }
    if kind == "electrical_conductivity":
        return {"electrical_conductivity_s_per_m": curves["electrical_conductivity_s_per_m"]}
    if kind == "electrical_conductivity_by_band":
        return {
            f"electrical_conductivity_band_{i + 1}_s_per_m": curves[
                f"{band}.electrical_conductivity_s_per_m"
            ]
            for i, band in enumerate(ids)
        }
    if kind == "thermal_conductivity":
        # κ_e = LσT; L leaves out the bipolar part Σwᵢ(Sᵢ − S)², reported as κ_bip = L_bip σT,
        # so κ_e + κ_bip is the open-circuit electronic thermal conductivity.
        sigma_t = curves["electrical_conductivity_s_per_m"] * t
        return {
            "thermal_conductivity_w_per_m_k": sigma_t * curves["lorenz_number_w_ohm_per_k2"],
            THERMAL_BIPOLAR_CURVE: sigma_t * curves[LORENZ_BIPOLAR_CURVE],
        }
    if kind == "lorenz_number":
        return (
            {LORENZ_CURVE: curves["lorenz_number_w_ohm_per_k2"]}
            | {
                f"lorenz_number_band_{i + 1}_w_ohm_per_k2": curves[
                    f"{band}.lorenz_number_w_ohm_per_k2"
                ]
                for i, band in enumerate(ids)
            }
            | lorenz_limit_curves(t, scattering)
        )
    raise ValueError(f"Unknown curve kind {kind}")


class CompositionEngineFit(EngineFit):
    """A composition model's fit on `fit-engine-v1`: its forward model on the measured grid."""

    # Each fit mode's key in `composition_curves`.
    mode_keys: Mapping[str, str] = {}

    def __init__(
        self,
        request: FitRequest,
        fit_mode: FitMode,
        scattering: str,
        start: dict[str, float],
        free: list[str],
        bounds: Mapping[str, Bounds],
        data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    ) -> None:
        super().__init__(request, fit_mode, scattering, start, free, bounds, data)
        self.scattering: str = scattering
        self.structure = request.band_structure
        # The parameter that sets the filling, measured from band 1's edge.
        self.level = "mu_300_k" if band_filling.uses_potential(start) else "fermi_energy"
        self.grid = np.unique(np.concatenate([t for t, _ in data.values()]))
        self.index = {q: np.searchsorted(self.grid, t) for q, (t, _) in data.items()}
        # Recent μ(T) solves by `potential_key` and grid: a finite-difference step in a weight, a
        # crossover or A leaves μ(T) unchanged, so it reuses the solve, to the bit.
        self._potentials: OrderedDict[tuple[object, ...], ChemicalPotentials] = OrderedDict()
        self._last_mu: dict[bytes, np.ndarray] = {}

    def composition(self, values: Mapping[str, float]) -> BandComposition:
        """The bands at `values`; raises ValueError where they are outside the model."""
        raise NotImplementedError

    def amplitude(self, values: Mapping[str, float]) -> float:
        """The conductivity amplitude `composition_curves` takes at `values`."""
        raise NotImplementedError

    def predict(
        self,
        values: Mapping[str, float],
        subset: Mapping[Quantity, np.ndarray] | None = None,
    ) -> dict[Quantity, np.ndarray]:
        if subset is None:
            grid, index = self.grid, self.index
        else:
            chosen = {q: self.data[q][0][subset[q]] for q in self.data}
            grid = np.unique(np.concatenate(list(chosen.values())))
            index = {q: np.searchsorted(grid, t) for q, t in chosen.items()}
        try:
            # The checks of the start and bounds have passed, so a ValueError here is the model's
            # domain at these values, such as a density overflow.
            composition = self.composition(values)
            key = (potential_key(composition), grid.tobytes())
            potentials = self._potentials.get(key)
            if potentials is None:
                previous = self._last_mu.get(grid.tobytes())
                potentials = chemical_potentials(composition, grid, fast=True, guess_k=previous)
                self._last_mu[grid.tobytes()] = potentials.mu_k
                self._potentials[key] = potentials
                if len(self._potentials) > POTENTIALS_KEPT:
                    self._potentials.popitem(last=False)
            else:
                self._potentials.move_to_end(key)
            curves = composition_curves(
                composition,
                grid,
                self.scattering,
                self.mode_keys[self.mode.id],
                self.amplitude(values),
                structural_s_only=False,
                potentials=potentials,
                fast=True,
            )
        except (mm.ChemicalPotentialError, ValueError) as error:
            raise OutsideDomain from error
        out: dict[Quantity, np.ndarray] = {}
        for q in self.data:
            prediction = np.asarray(curves[QUANTITY_KEYS[q]], dtype=float)[index[q]]
            if not np.isfinite(prediction).all():
                raise OutsideDomain
            out[q] = prediction
        return out

    def distant(self, composition: BandComposition) -> np.ndarray:
        """Which bands lie past `DISTANT_BAND_REACH`·T on their empty side: of E_F at the highest
        temperature, or of μ(T) at every temperature where μ(300 K) sets the filling. A band whose
        distance cannot be calculated is not called far."""
        signs = composition.signs
        if composition.mu_300_k is None:
            return distant_bands(signs, composition.edges_k, composition.level_k, self.energy_floor)
        try:
            offsets = chemical_potentials(composition, self.grid, fast=True).offsets_k
        except (mm.ChemicalPotentialError, ValueError):
            return np.zeros(len(signs), dtype=bool)
        far = signs * offsets < -DISTANT_BAND_REACH * self.grid[:, None]
        return np.asarray(far.all(axis=0))

    def fermi_energy_in_gap(self, values: Mapping[str, float]) -> bool:
        return fermi_energy_in_gap(self.composition(values))


def _free_names(
    request: FitRequest,
    fit_mode: FitMode,
    active: Mapping[str, ParameterSpec],
    start: Mapping[str, float],
) -> list[str]:
    """The fitted parameters the request does not hold, after checking its names and bounds."""
    missing = [name for name in active if name not in start]
    if missing:
        raise ValueError(f"Start values are missing for {missing}")
    # A scattering law can bring parameters the mode does not list, as grain boundaries do G, E_b.
    known = {spec.name for spec in fit_mode.parameters} | set(active)
    unknown = [name for name in start if name not in known]
    if unknown:
        raise ValueError(f"Fit mode {fit_mode.id} has no parameters {unknown}")
    fitted = [name for name, spec in active.items() if spec.role == "fitted"]
    not_fitted = sorted(set(request.held) - set(fitted))
    if not_fitted:
        raise ValueError(f"Fit mode {fit_mode.id} does not fit parameters {not_fitted}")
    free = [name for name in fitted if name not in request.held]
    if not free:
        raise ValueError("Every fitted parameter is held")
    lacking = sorted(name for name in free if name not in request.bounds)
    if lacking:
        raise ValueError(f"Choose fit bounds for {lacking}")
    for name in request.bounds:
        if name not in fitted:
            raise ValueError(f"Fit mode {fit_mode.id} does not fit a parameter {name}")
    return free


def _check_bounds(bounds: Mapping[str, Bounds], start: Mapping[str, float]) -> None:
    for name, limits in bounds.items():
        if not (isfinite(limits.lower) and isfinite(limits.upper)):
            raise ValueError(f"The bounds of {name} must be finite")
        if not limits.lower < limits.upper:
            raise ValueError(f"The lower bound of {name} must be below its upper bound")
        if not limits.lower <= start[name] <= limits.upper:
            raise ValueError(f"The start value of {name} must lie within its bounds")


class CompositionModel:
    """A band-composition model behind the model interface; subclasses give the hooks."""

    _description: ModelDescription
    # Each fit mode's key in `composition_curves`.
    mode_keys: Mapping[str, str] = {}
    engine_fit: type[CompositionEngineFit] = CompositionEngineFit

    def describe(self) -> ModelDescription:
        return self._description

    def composition(
        self, structure: BandStructure | None, parameters: Mapping[str, float]
    ) -> BandComposition:
        raise NotImplementedError

    def amplitude(self, scattering: str, parameters: Mapping[str, float]) -> float:
        raise NotImplementedError

    def scattering_refusal(self, mode_id: str, scattering: str | None) -> str:
        """The error for a scattering law the mode does not have."""
        return f"Fit mode {mode_id} has no scattering type {scattering}"

    def curve_issues(
        self, composition: BandComposition, t: np.ndarray, request: CurveRequest
    ) -> tuple[str, ...]:
        raise NotImplementedError

    def fit_nested(
        self, request: FitRequest, mode_id: str, on_iteration: IterationCallback | None
    ) -> FitResult:
        raise NotImplementedError

    def band_diagram(self, request: BandDiagramRequest) -> BandDiagramResult:
        raise NotImplementedError

    def check_algorithm(self, request: FitRequest) -> None:
        """Refuses an algorithm the model cannot fit with; any is passed on by default."""

    def _mode(
        self, mode_id: str, scattering: str | None, parameters: Mapping[str, float]
    ) -> tuple[FitMode, str]:
        """The mode with the filling `parameters` name, and its scattering."""
        description = band_filling.filling_description(self._description, parameters)
        fit_mode = description.fit_mode(mode_id)
        if scattering is None:
            scattering = fit_mode.default_scattering
        if scattering not in fit_mode.scattering:
            raise ValueError(self.scattering_refusal(mode_id, scattering))
        assert scattering is not None
        return fit_mode, scattering

    def calculate(self, request: CurveRequest) -> CurveResult:
        # A derived curve's parts share one μ(T), solved once.
        with reuse_composition_potentials():
            return self._calculate(request)

    def _calculate(self, request: CurveRequest) -> CurveResult:
        if request.kind in DERIVED_KINDS:
            return derived_curves.calculate(self, request)
        fit_mode, scattering = self._mode(request.fit_mode, request.scattering, request.parameters)
        if request.kind not in fit_mode.curve_kinds:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve {request.kind}")
        grain_boundary.require(request.parameters, scattering)
        composition = self.composition(request.band_structure, request.parameters)
        t = np.linspace(request.min_temperature_k, request.max_temperature_k, request.points)
        curves = composition_curves(
            composition,
            t,
            scattering,
            self.mode_keys[fit_mode.id],
            self.amplitude(scattering, request.parameters),
            structural_s_only=False,
        )
        return CurveResult(
            t,
            select_curves(request.kind, fit_mode, curves, composition, t, scattering),
            self.curve_issues(composition, t, request),
        )

    def measured_values(
        self,
        fit_mode_id: str,
        parameters: Mapping[str, float],
        temperatures_k: np.ndarray,
        scattering: str | None,
        band_structure: BandStructure | None,
        quantities: tuple[Quantity, ...],
    ) -> dict[Quantity, np.ndarray]:
        fit_mode, scattering = self._mode(fit_mode_id, scattering, parameters)
        unknown = [q for q in quantities if q not in fit_mode.quantities]
        if unknown:
            raise ValueError(f"Fit mode {fit_mode.id} has no curve for {unknown}")
        composition = self.composition(band_structure, parameters)
        grid = np.unique(np.asarray(temperatures_k, dtype=float))
        curves = composition_curves(
            composition,
            grid,
            scattering,
            self.mode_keys[fit_mode.id],
            self.amplitude(scattering, parameters),
            structural_s_only=False,
        )
        index = np.searchsorted(grid, temperatures_k)
        return {q: curves[QUANTITY_KEYS[q]][index] for q in quantities}

    def fit(self, request: FitRequest, on_iteration: IterationCallback | None = None) -> FitResult:
        if request.band_parameters_from == "nested":
            fit_mode, _ = self._mode(request.fit_mode, request.scattering, request.start)
            return self.fit_nested(request, fit_mode.id, on_iteration)
        if request.band_parameters_from == "seebeck":
            from seeband_core import two_step_fit

            fit_mode, scattering = self._mode(request.fit_mode, request.scattering, request.start)
            if request.algorithm != ENGINE_ALGORITHM or not two_step_fit.two_step_mode(fit_mode.id):
                raise ValueError(two_step_fit.TWO_STEP_REFUSAL)
            joint = dataclasses.replace(request, band_parameters_from="joint")
            return two_step_fit.fit_in_two_steps(
                request,
                fit_mode.id,
                [
                    spec.name
                    for spec in fit_mode.parameters_for(scattering)
                    if spec.role == "fitted"
                ],
                self._fit_once,
                lambda: self._fit_once(joint, on_iteration),
                on_iteration,
            )
        return self._fit_once(request, on_iteration)

    def _fit_once(
        self,
        request: FitRequest,
        on_iteration: IterationCallback | None = None,
        step: StepOptions = WHOLE_FIT,
    ) -> FitResult:
        self.check_algorithm(request)
        fit_mode, scattering = self._mode(request.fit_mode, request.scattering, request.start)
        active = {spec.name: spec for spec in fit_mode.parameters_for(scattering)}
        start = dict(request.start)
        free = _free_names(request, fit_mode, active, start)
        bounds = {name: request.bounds[name] for name in free}
        _check_bounds(bounds, start)
        for quantity in fit_mode.quantities:
            if quantity not in request.measurements:
                raise ValueError(f"Fit mode {fit_mode.id} needs {quantity} measurements")
        check_engine_options(request, fit_mode.quantities)
        data = {
            q: (
                np.asarray(request.measurements[q].temperature_k, dtype=float),
                np.asarray(request.measurements[q].values, dtype=float),
            )
            for q in (fit_mode.quantities if step.quantities is None else step.quantities)
        }
        # Check the structure before solving.
        self.composition(request.band_structure, start)
        try:
            fit = self.engine_fit(request, fit_mode, scattering, start, free, bounds, data)
            step.apply(fit)
            return fit.run(on_iteration)
        except CallbackFailed as failed:
            raise failed.error from None

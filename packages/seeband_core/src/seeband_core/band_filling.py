"""Bands filled by μ at 300 K instead of E_F at T = 0: `mu_300_k` in place of `fermi_energy`.

A request of SPB, SKB, KPB or TPB names one of the two. KPB and TPB solve their own charge balance
from either (`band_composition`); the formulas here are those of one band.

Both are energies in K from the band edge (of band 1) on the electron axis, so carriers enter a
valence band as μ falls. The model holds the carrier density
constant, and the band mass cancels from that condition, so with η = s·μ/(300 K), s the sign of the
mass and ε = 300 K/E_K (0 for a parabolic band)

    s·E_F(1 + s·E_F/E_K) = 300 K · V(η, ε)^(2/3),   V = ∫₀^∞ (−∂f/∂x)[x(1 + εx)]^(3/2) dx,

which is (3/2)F_{1/2}(η) for a parabolic band. The curves are then those of that E_F, unchanged.
Unlike E_F, μ has a finite density on both sides of the edge, so it needs no carrier branch.
"""

from collections.abc import Mapping
from dataclasses import replace
from functools import cache
from math import exp, isfinite, log, sqrt

import numpy as np
from scipy.optimize import brentq

from seeband_core import kane_band
from seeband_core.fermi_integrals import scaled_fermi_integral
from seeband_core.model_descriptions import with_exploration
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    Bounds,
    CurveRequest,
    FitMode,
    ModelDescription,
    ParameterSpec,
)
from seeband_core.model_scales import BOLTZMANN_EV_PER_K, core_range

FERMI_ENERGY = "fermi_energy"
POTENTIAL = "mu_300_k"
# The caution of KPB and TPB that every E_F in a gap gives the same curves; μ(300 K) has none.
FERMI_ENERGY_IN_GAP = "three_band_fermi_energy_in_gap"
ONE_BAND_MODELS = frozenset({"spb", "skb"})
# Explicit DPB names its filling in `ExplicitBands` instead.
FILLED_BY_NAME = ONE_BAND_MODELS | {"kpb", "tpb"}
# The default range of μ(300 K), ±2 eV from the edge: a numerical search range, editable.
POTENTIAL_LIMIT_K = 2 / BOLTZMANN_EV_PER_K


def _log_filling(eta: float, eps: float) -> float:
    """ln V(η, ε)."""
    if eps == 0:
        return log(1.5 * scaled_fermi_integral(0.5, eta)) + min(eta, 0.0)
    log_v, _ = kane_band.density_terms(np.array([eta]), np.array([eps]))
    return float(log_v[0])


def _reference_eps(kane_gap_ev: float | None) -> float:
    if kane_gap_ev is None:
        return 0.0
    if not (isfinite(kane_gap_ev) and kane_gap_ev > 0):
        raise kane_band.KaneDomainError("The Kane gap must be finite and positive")
    return REFERENCE_TEMPERATURE_K / (kane_gap_ev * kane_band.KANE_GAP_K_PER_EV)


def fermi_energy_at_potential(
    mu_300_k: float, band_mass: float, kane_gap_ev: float | None = None
) -> float:
    """E_F(0) in K of the band that has μ = `mu_300_k` at 300 K."""
    if not isfinite(mu_300_k):
        raise ValueError("The chemical potential at 300 K must be finite")
    eps = _reference_eps(kane_gap_ev)
    sign = float(np.sign(band_mass))
    reduced = exp(2 / 3 * _log_filling(sign * mu_300_k / REFERENCE_TEMPERATURE_K, eps))
    return sign * REFERENCE_TEMPERATURE_K * 2 * reduced / (1 + sqrt(1 + 4 * eps * reduced))


def potential_at_fermi_energy(
    fermi_energy_k: float, band_mass: float, kane_gap_ev: float | None = None
) -> float:
    """The inverse of `fermi_energy_at_potential`. A band with no carriers at T = 0 has none."""
    sign = float(np.sign(band_mass))
    depth = sign * fermi_energy_k / REFERENCE_TEMPERATURE_K
    if not (isfinite(depth) and depth > 0):
        raise ValueError("The Fermi energy must be inside the band")
    eps = _reference_eps(kane_gap_ev)
    target = 1.5 * log(depth * (1 + eps * depth))
    # V(η) > e^η/2 for η < 0 and every ε, and V(η) exceeds its T = 0 value at the same energy, so
    # the root lies between these ends.
    low, high = min(target, 0.0) - 50.0, depth + 1.0
    while _log_filling(low, eps) > target:
        low *= 2
    eta = brentq(lambda x: _log_filling(x, eps) - target, low, high, xtol=1e-14, rtol=1e-15)
    return sign * REFERENCE_TEMPERATURE_K * float(eta)


def uses_potential(parameters: Mapping[str, float]) -> bool:
    """Whether `parameters` fill the band by μ at 300 K; both fillings at once are an error."""
    if POTENTIAL not in parameters:
        return False
    if FERMI_ENERGY in parameters:
        raise ValueError("Give either the Fermi energy or the chemical potential at 300 K")
    return True


def with_fermi_energy(model_id: str, parameters: Mapping[str, float]) -> Mapping[str, float]:
    """`parameters` of the one-band model with μ(300 K) replaced by the E_F(0) of the same band, as
    the curves take it. Those of a model with more bands are given back as they are."""
    if model_id not in ONE_BAND_MODELS or not uses_potential(parameters):
        return parameters
    needed = ("band_mass", "kane_gap_ev") if model_id == "skb" else ("band_mass",)
    missing = [name for name in needed if name not in parameters]
    if missing:
        raise ValueError(f"Missing parameters: {missing}")
    values = {name: value for name, value in parameters.items() if name != POTENTIAL}
    values[FERMI_ENERGY] = fermi_energy_at_potential(
        float(parameters[POTENTIAL]),
        float(parameters["band_mass"]),
        float(parameters["kane_gap_ev"]) if model_id == "skb" else None,
    )
    return values


def request_with_fermi_energy(model_id: str, request: CurveRequest) -> CurveRequest:
    """`request` with the parameters of `with_fermi_energy`; itself where they do not change."""
    parameters = with_fermi_energy(model_id, request.parameters)
    if parameters is request.parameters:
        return request
    return replace(request, parameters=parameters)


def composition_filling(parameters: Mapping[str, float]) -> tuple[float | None, float | None]:
    """The 0 K Fermi energy and μ at 300 K that `parameters` give a composition, one of them
    None."""
    if uses_potential(parameters):
        return None, float(parameters[POTENTIAL])
    if FERMI_ENERGY not in parameters:
        raise ValueError(f"Missing parameter {FERMI_ENERGY}")
    return float(parameters[FERMI_ENERGY]), None


def _potential_spec(spec: ParameterSpec, mode: FitMode) -> ParameterSpec:
    defaults = {p.name: core_range(p).default for p in mode.parameters}
    default = defaults[FERMI_ENERGY]
    one_band = "band_mass" in defaults
    if one_band:
        default = potential_at_fermi_energy(
            default, defaults["band_mass"], defaults.get("kane_gap_ev")
        )
    return with_exploration(
        replace(
            spec,
            name=POTENTIAL,
            meaning="Chemical potential at 300 K relative to "
            + ("the band edge" if one_band else "band 1's edge"),
            value_range=replace(
                spec.value_range,
                minimum=-POTENTIAL_LIMIT_K,
                maximum=POTENTIAL_LIMIT_K,
                default=float(round(default)),
            ),
            fit_bounds=Bounds(-POTENTIAL_LIMIT_K, POTENTIAL_LIMIT_K),
        )
    )


def _potential_mode(mode: FitMode) -> FitMode:
    return replace(
        mode,
        parameters=tuple(
            _potential_spec(p, mode) if p.name == FERMI_ENERGY else p for p in mode.parameters
        ),
        stages=tuple(
            replace(
                stage,
                parameters=tuple(POTENTIAL if n == FERMI_ENERGY else n for n in stage.parameters),
            )
            for stage in mode.stages
        ),
        known_issues=tuple(
            issue
            for issue in mode.known_issues
            if issue.condition != "fermi_energy_outside_band" and issue.id != FERMI_ENERGY_IN_GAP
        ),
    )


@cache
def potential_description(description: ModelDescription) -> ModelDescription:
    """The model `description` with μ at 300 K as its filling. Its default is that of the same
    band, to 1 K, or with more bands, whose types it does not know, the number E_F has."""
    return replace(description, fit_modes=tuple(_potential_mode(m) for m in description.fit_modes))


def filling_description(
    description: ModelDescription, parameters: Mapping[str, float]
) -> ModelDescription:
    """The description whose filling is the one `parameters` name; that of DPB as it is."""
    if description.id in FILLED_BY_NAME and uses_potential(parameters):
        return potential_description(description)
    return description


__all__ = [
    "FERMI_ENERGY_IN_GAP",
    "FERMI_ENERGY",
    "ONE_BAND_MODELS",
    "POTENTIAL",
    "POTENTIAL_LIMIT_K",
    "composition_filling",
    "fermi_energy_at_potential",
    "filling_description",
    "potential_at_fermi_energy",
    "potential_description",
    "request_with_fermi_energy",
    "uses_potential",
    "with_fermi_energy",
]

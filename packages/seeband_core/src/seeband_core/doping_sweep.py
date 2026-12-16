"""Pisarenko and Jonker curves: S against the Hall density and against σ at one temperature, with
the bands, masses and scattering held at their values and only the doping changed.

The doping coordinate is each model's 0 K Fermi energy `fermi_energy`, or the net electron
density of explicit DPB bands with a fixed density. Every point is the model's own forward
calculation at that temperature, so nothing here is new physics. The single parabolic band
(SPB) beside it, drawn for comparison, takes the density-of-states mass and the transport
coefficient σ_E0 of the band that carries the sample's sign, with acoustic-phonon-like τ ∝ ε^(-1/2)
(r_H = 3F_{1/2}F_{-1/2}/(4F_0²)).
"""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from math import pi

import numpy as np

from seeband_core import constants
from seeband_core.fermi_integrals import fermi_integral
from seeband_core.model_interface import CurveRequest, CurveResult, Model

SEEBECK = "seebeck_v_per_k"
CONDUCTIVITY = "electrical_conductivity_s_per_m"
HALL_DENSITY = "hall_concentration_per_cm3"
DOPING = "fermi_energy_k"
DENSITY = "net_electron_density_per_m3"
SPB_SEEBECK = "spb_seebeck_v_per_k"
SPB_CONDUCTIVITY = "spb_electrical_conductivity_s_per_m"
SPB_HALL_DENSITY = "spb_hall_concentration_per_cm3"

DEFAULT_POINTS = 161
# How far the 0 K Fermi energy is swept past the band edges, in units of k_B·T: deep enough into a
# band for S to fall to a few µV/K, and deep enough into a gap for S to pass its bipolar maximum.
SWEEP_SPAN_KT = 40.0
# The reduced Fermi levels of the SPB comparison: from far nondegenerate to degenerate.
SPB_ETA = np.linspace(-6.0, 20.0, 131)
# The net densities of a fixed-density sweep, in m⁻³, on a log grid of the sample's sign.
DENSITY_SPAN_PER_M3 = (1e21, 1e28)

CurveFunction = Callable[[CurveRequest], CurveResult]


def _edges_k(request: CurveRequest) -> list[float]:
    """The band edges relative to band 1 that the mode's parameters name, in K."""
    p = request.parameters
    names = ("band_offset_k", "band_gap", "b2.edge_offset_k", "b3.edge_offset_k")
    return [0.0, *(float(p[name]) for name in names if name in p)]


def _doping_grid(request: CurveRequest, temperature_k: float, points: int) -> np.ndarray:
    edges = _edges_k(request)
    span = SWEEP_SPAN_KT * temperature_k
    return np.linspace(min(edges) - span, max(edges) + span, points)


def _density_grid(request: CurveRequest, points: int) -> np.ndarray:
    explicit = request.explicit_bands
    assert explicit is not None and explicit.net_electron_density_per_m3 is not None
    sign = 1.0 if explicit.net_electron_density_per_m3 >= 0 else -1.0
    low, high = DENSITY_SPAN_PER_M3
    return sign * np.logspace(np.log10(low), np.log10(high), points)


def _at(request: CurveRequest, temperature_k: float, value: float, density: bool) -> CurveRequest:
    single = dataclasses.replace(
        request,
        kind="measured",
        min_temperature_k=temperature_k,
        max_temperature_k=temperature_k,
        points=1,
    )
    if density:
        assert request.explicit_bands is not None
        bands = dataclasses.replace(request.explicit_bands, net_electron_density_per_m3=value)
        return dataclasses.replace(single, explicit_bands=bands)
    changed = dataclasses.replace(single, parameters={**request.parameters, "fermi_energy": value})
    explicit = request.explicit_bands
    if explicit is not None and explicit.carrier_type is not None:
        # The carrier type only checks that E_F gives an excess of its sign; the sweep crosses to
        # the other sign on purpose, so it leaves the check out. No value changes.
        changed = dataclasses.replace(
            changed, explicit_bands=dataclasses.replace(explicit, carrier_type=None)
        )
    return changed


def _measured_at(calc: CurveFunction, request: CurveRequest) -> Mapping[str, float]:
    try:
        curves = calc(request).curves
    except (ArithmeticError, ValueError):
        return {}
    return {name: float(np.asarray(values)[0]) for name, values in curves.items()}


def _hall_density(hall_m3_per_c: float) -> float:
    """1/(e|R_H|) in cm⁻³."""
    if not np.isfinite(hall_m3_per_c) or hall_m3_per_c == 0:
        return float("nan")
    return 1e-6 / (constants.ELEMENTARY_CHARGE_C * abs(hall_m3_per_c))


def doping_sweep(
    model: Model,
    request: CurveRequest,
    temperature_k: float,
    points: int = DEFAULT_POINTS,
    calc: CurveFunction | None = None,
) -> dict[str, np.ndarray]:
    """S, σ (modes with ρ) and n_H = 1/(e|R_H|) (modes with R_H) along the doping coordinate.

    n_H is NaN where R_H has the other sign than at the request's own doping, as a Pisarenko plot
    is for one carrier type; at the bipolar crossover R_H → 0 and n_H has no meaning there either.
    Points where the forward calculation has no result are NaN.
    """
    function = calc if calc is not None else model.calculate
    if not (np.isfinite(temperature_k) and temperature_k > 0):
        raise ValueError("The temperature must be finite and positive")
    explicit = request.explicit_bands
    density = explicit is not None and not explicit.uses_fermi_energy
    grid = (
        _density_grid(request, points) if density else _doping_grid(request, temperature_k, points)
    )
    own = _measured_at(function, _at_own(request, temperature_k))
    own_sign = np.sign(own.get("hall_m3_per_c", float("nan")))
    seebeck, sigma, hall = [], [], []
    for value in grid:
        values = _measured_at(function, _at(request, temperature_k, float(value), density))
        seebeck.append(values.get("seebeck_v_per_k", np.nan))
        rho = values.get("resistivity_ohm_m", np.nan)
        sigma.append(1.0 / rho if np.isfinite(rho) and rho > 0 else np.nan)
        r_h = values.get("hall_m3_per_c", np.nan)
        hall.append(_hall_density(r_h) if np.sign(r_h) == own_sign else np.nan)
    out = {
        (DENSITY if density else DOPING): grid,
        SEEBECK: np.array(seebeck),
    }
    if "resistivity_ohm_m" in own or not own:
        out[CONDUCTIVITY] = np.array(sigma)
    if "hall_m3_per_c" in own:
        out[HALL_DENSITY] = np.array(hall)
    return {name: values for name, values in out.items() if _wanted(name, request, model)}


def _at_own(request: CurveRequest, temperature_k: float) -> CurveRequest:
    return dataclasses.replace(
        request,
        kind="measured",
        min_temperature_k=temperature_k,
        max_temperature_k=temperature_k,
        points=1,
    )


def _wanted(name: str, request: CurveRequest, model: Model) -> bool:
    quantities = _quantities(model, request)
    if name == CONDUCTIVITY:
        return "resistivity" in quantities
    if name == HALL_DENSITY:
        return "hall" in quantities
    return True


def _quantities(model: Model, request: CurveRequest) -> tuple[str, ...]:
    explicit = request.explicit_bands
    if explicit is not None:
        from seeband_core.model_descriptions import explicit_dpb_description

        mode = explicit_dpb_description(explicit.uses_fermi_energy).fit_mode(request.fit_mode)
    else:
        mode = model.describe().fit_mode(request.fit_mode)
    return tuple(mode.quantities)


def spb_reference(
    dos_mass_me: float,
    transport_coefficient_s_per_m: float | None,
    carrier_sign: int,
    temperature_k: float,
    eta: Sequence[float] | np.ndarray = SPB_ETA,
) -> dict[str, np.ndarray]:
    """S, n_H and (with σ_E0) σ of one parabolic band with τ ∝ ε^(-1/2) at one temperature.

    S = ∓(k_B/e)(2F₁/F₀ − η), n = 4π(2m*k_BT/h²)^(3/2) F_{1/2}, n_H = n/r_H with
    r_H = (3/2)F_{1/2}F_{-1/2}/(2F₀²), σ = σ_E0 F₀. F_j are the unnormalized Fermi integrals.
    `carrier_sign` is +1 for holes and −1 for electrons, the sign of S.
    """
    eta = np.asarray(eta, dtype=float)

    def integral(order: float) -> np.ndarray:
        return np.array([fermi_integral(order, float(x)) for x in eta])

    f0, f1, fh, fmh = integral(0.0), integral(1.0), integral(0.5), integral(-0.5)
    kb_e = constants.BOLTZMANN_J_PER_K / constants.ELEMENTARY_CHARGE_C
    seebeck = carrier_sign * kb_e * (2 * f1 / f0 - eta)
    scale = (
        4
        * pi
        * (
            2
            * dos_mass_me
            * constants.ELECTRON_MASS_KG
            * constants.BOLTZMANN_J_PER_K
            * temperature_k
            / constants.PLANCK_J_S**2
        )
        ** 1.5
    )
    density = scale * fh
    hall_factor = 1.5 * fh * fmh / (2 * f0**2)
    out = {SPB_SEEBECK: seebeck, SPB_HALL_DENSITY: density / hall_factor * 1e-6}
    if transport_coefficient_s_per_m is not None:
        out[SPB_CONDUCTIVITY] = transport_coefficient_s_per_m * f0
    return out


def _bands(model: Model, request: CurveRequest) -> list[tuple[int, float]]:
    """Each band's electron sign (+1 conduction, −1 valence) and density-of-states mass in mₑ,
    N^(2/3)·m of one valley, as each model's forward calculation takes them."""
    p = request.parameters
    model_id = model.describe().id
    if model_id in ("spb", "skb"):
        mass = float(p["band_mass"])
        return [(1 if mass > 0 else -1, abs(mass))]
    if model_id == "dpb":
        from seeband_core.explicit_transport import _SIGNS

        explicit = request.explicit_bands
        if explicit is None:
            raise ValueError("The SPB comparison of DPB takes explicit band types")
        signs = _SIGNS[explicit.band_configuration]
        m1 = float(p["m1"])
        masses = (m1, m1 * float(p["mass_ratio"]))
        valleys = (request.band_1_degeneracy, request.band_2_degeneracy)
        return [(signs[i], masses[i] * valleys[i] ** (2 / 3)) for i in range(2)]
    from seeband_core.derived_curves import _composition

    composition = _composition(model_id, request)
    return [
        (int(sign), float(mass) * float(valleys) ** (2 / 3))
        for sign, mass, valleys in zip(
            composition.signs, composition.masses_me, composition.valleys, strict=True
        )
    ]


def spb_comparison(
    model: Model, request: CurveRequest, temperature_k: float, carrier_sign: int
) -> dict[str, np.ndarray]:
    """The SPB curve of the first band whose carriers have the sample's sign of S (`carrier_sign`,
    +1 for holes), with its own density-of-states mass and, in modes with ρ under acPh, dis or
    acPhDis, its own σ_E0 at this temperature. Empty if no band has that sign."""
    from seeband_core.derived_curves import MOBILITY_SCATTERING, transport_coefficients

    bands = _bands(model, request)
    chosen = next((i for i, (sign, _) in enumerate(bands) if -sign == carrier_sign), None)
    if chosen is None:
        return {}
    coefficient: float | None = None
    if "resistivity" in _quantities(model, request) and request.scattering in MOBILITY_SCATTERING:
        values = transport_coefficients(model, request, np.array([temperature_k]))[chosen]
        coefficient = None if values is None else float(values[0])
    return spb_reference(bands[chosen][1], coefficient, carrier_sign, temperature_k)

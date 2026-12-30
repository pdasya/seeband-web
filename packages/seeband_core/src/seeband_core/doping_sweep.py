"""Pisarenko and Jonker curves: S against the Hall density and against σ at one temperature, with
the bands, masses and scattering held at their values and only the doping changed.

The doping coordinate is each model's 0 K Fermi energy `fermi_energy`, or the net electron
density n − p of explicit DPB bands with a fixed density or with μ at 300 K, and of Kane + parabolic
bands with a slope of the band offset. For μ at 300 K the
points are placed by μ at the sweep's own temperature around the edges there, and each held at the
n − p it gives, so that a band offset slope moves the points with the bands. The 0 K density of a
band goes as the depth of E_F in it to the power 3/2, so E_F is placed at depths spaced evenly on a
log scale on both sides of every band edge: that is a log grid in density, from far nondegenerate to
degenerate, which a linear grid in E_F would cross in a step or two. Depths on the gap side of an
edge all give the same intrinsic state, which is kept once. Every point is the model's own forward
calculation at that temperature, so nothing here is new physics. The single parabolic band
(SPB) beside it, drawn for comparison, takes the density-of-states mass and the transport
coefficient σ_E0 of the band that carries the sample's sign, with acoustic-phonon-like τ ∝ ε^(-1/2)
(r_H = 3F_{1/2}F_{-1/2}/(4F_0²)).
"""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from math import pi

import numpy as np

from seeband_core import band_filling, constants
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
# The depths of the 0 K Fermi energy from each band edge, in units of k_B·T: from 10⁻³, where a
# parabolic band holds about 2·10⁻⁵ of its effective density of states (η ≈ −11, far
# nondegenerate), to 40, where S has fallen to a few µV/K (η ≈ 40).
SWEEP_DEPTH_KT = (1e-3, 40.0)
# The reduced Fermi levels of the SPB comparison: from far nondegenerate to degenerate.
SPB_ETA = np.linspace(-12.0, 40.0, 131)
# The net densities of a fixed-density sweep, in m⁻³, on a log grid of the sample's sign.
DENSITY_SPAN_PER_M3 = (1e21, 1e28)

CurveFunction = Callable[[CurveRequest], CurveResult]


def _edges_k(request: CurveRequest) -> list[float]:
    """The band edges relative to band 1 that the mode's parameters name, in K."""
    p = request.parameters
    names = ("band_offset_k", "band_gap", "b2.edge_offset_k", "b3.edge_offset_k")
    return [0.0, *(float(p[name]) for name in names if name in p)]


def _doping_grid(request: CurveRequest, temperature_k: float, points: int) -> np.ndarray:
    return _grid_around(_edges_k(request), temperature_k, points)


def _grid_around(edges_k: Sequence[float], temperature_k: float, points: int) -> np.ndarray:
    edges = sorted(set(edges_k))
    per_side = max(5, points // (2 * len(edges)))
    low, high = SWEEP_DEPTH_KT
    depths = temperature_k * np.logspace(np.log10(low), np.log10(high), per_side)
    grid = np.concatenate([np.concatenate([edge - depths, edge + depths]) for edge in edges])
    return np.unique(grid)


def _density_grid_from_potential(
    request: CurveRequest, temperature_k: float, points: int
) -> np.ndarray:
    """n − p at a grid of μ around the band edges at the sweep's temperature, ascending."""
    from seeband_core.explicit_transport import density_at_potential

    explicit = request.explicit_bands
    assert explicit is not None
    offset = float(request.parameters["band_offset_k"])
    here = dict(request.parameters)
    here["band_offset_k"] = offset + float(explicit.band_offset_shift_k(np.array(temperature_k)))
    densities = []
    for mu in _grid_around([0.0, here["band_offset_k"]], temperature_k, points):
        try:
            density = density_at_potential(
                explicit.band_configuration,
                here,
                float(mu),
                temperature_k,
                request.band_1_degeneracy,
                request.band_2_degeneracy,
                resolve_compensation=True,
            )
        except (ArithmeticError, ValueError):
            continue
        if density != 0 or explicit.band_configuration == "vb_cb":
            densities.append(density)
    if explicit.band_configuration == "vb_cb":
        densities.append(0.0)
    return np.unique(np.array(densities, dtype=float))


def _sloped_composition(request: CurveRequest) -> bool:
    structure = request.band_structure
    return structure is not None and structure.band_offset_slope_ev_per_k != 0


def _composition_density_grid(
    model: Model, request: CurveRequest, temperature_k: float, points: int
) -> np.ndarray:
    """`_density_grid_from_potential` of Kane + parabolic bands with an offset slope."""
    from seeband_core.band_composition import excess_at_potential
    from seeband_core.derived_curves import band_composition_of

    composition = band_composition_of(model.describe().id, request)
    edges = composition.edges_at(np.array([temperature_k]))[0]
    densities = [0.0] if composition.mixed else []
    for mu in _grid_around([float(edge) for edge in edges], temperature_k, points):
        try:
            density = excess_at_potential(composition, float(mu), temperature_k)
        except (ArithmeticError, ValueError):
            continue
        if density != 0:
            densities.append(density)
    return np.unique(np.array(densities, dtype=float))


def _density_grid(request: CurveRequest, points: int) -> np.ndarray:
    """The net density on a log grid, ascending: of both signs with a valence and a conduction
    band, of the only sign that two bands of one type allow otherwise."""
    explicit = request.explicit_bands
    assert explicit is not None and explicit.net_electron_density_per_m3 is not None
    low, high = DENSITY_SPAN_PER_M3
    if explicit.band_configuration == "vb_cb":
        side = np.logspace(np.log10(low), np.log10(high), max(5, points // 2))
        return np.concatenate([-side[::-1], side])
    sign = 1.0 if explicit.net_electron_density_per_m3 >= 0 else -1.0
    grid = sign * np.logspace(np.log10(low), np.log10(high), points)
    return np.sort(grid)


def _at(request: CurveRequest, temperature_k: float, value: float, density: bool) -> CurveRequest:
    single = dataclasses.replace(
        request,
        kind="measured",
        min_temperature_k=temperature_k,
        max_temperature_k=temperature_k,
        points=1,
    )
    if density and request.explicit_bands is None:
        assert request.band_structure is not None
        level = (band_filling.POTENTIAL, band_filling.FERMI_ENERGY)
        return dataclasses.replace(
            single,
            parameters={k: v for k, v in request.parameters.items() if k not in level},
            band_structure=request.band_structure.with_density(value),
        )
    if density:
        assert request.explicit_bands is not None
        bands = request.explicit_bands.with_density(value)
        return dataclasses.replace(single, explicit_bands=bands)
    # The sweep sets E_F in place of a μ at 300 K.
    parameters = {k: v for k, v in request.parameters.items() if k != band_filling.POTENTIAL}
    changed = dataclasses.replace(single, parameters={**parameters, "fermi_energy": value})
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

    n_H is NaN where R_H has the other sign than at the request's own doping, and past the least n_H
    towards intrinsic, where R_H → 0 at the bipolar crossover and n_H folds back over the real
    branch.
    """
    function = calc if calc is not None else model.calculate
    if not (np.isfinite(temperature_k) and temperature_k > 0):
        raise ValueError("The temperature must be finite and positive")
    explicit = request.explicit_bands
    structure = request.band_structure
    if structure is not None and structure.net_electron_density_per_m3 is not None:
        raise ValueError("A doping sweep sets n − p itself")
    sloped = _sloped_composition(request)
    density = sloped or (explicit is not None and not explicit.uses_fermi_energy)
    if sloped:
        grid = _composition_density_grid(model, request, temperature_k, points)
    elif explicit is not None and explicit.uses_chemical_potential:
        grid = _density_grid_from_potential(request, temperature_k, points)
    elif density:
        grid = _density_grid(request, points)
    else:
        grid = _doping_grid(request, temperature_k, points)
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
    keep = _distinct(np.array(seebeck), np.array(sigma))
    grid, seebeck_a, sigma_a = grid[keep], np.array(seebeck)[keep], np.array(sigma)[keep]
    hall_a = _unfolded(np.array(hall)[keep], heavy_first=bool(own_sign > 0))
    out = {
        (DENSITY if density else DOPING): grid,
        SEEBECK: seebeck_a,
    }
    if "resistivity_ohm_m" in own or not own:
        out[CONDUCTIVITY] = sigma_a
    if "hall_m3_per_c" in own:
        out[HALL_DENSITY] = hall_a
    return {name: values for name, values in out.items() if _wanted(name, request, model)}


def _distinct(seebeck: np.ndarray, sigma: np.ndarray) -> np.ndarray:
    """The points with a result that differ from the one before: E_F at depths inside a gap all
    give the intrinsic state, which is kept once."""
    keep = np.isfinite(seebeck)
    last = -1
    for index in np.flatnonzero(keep):
        if (
            last >= 0
            and np.isclose(seebeck[index], seebeck[last], rtol=1e-9, atol=0.0)
            and (
                not np.isfinite(sigma[index])
                or np.isclose(sigma[index], sigma[last], rtol=1e-9, atol=0.0)
            )
        ):
            keep[index] = False
        else:
            last = int(index)
    return keep


def _unfolded(hall_density: np.ndarray, heavy_first: bool) -> np.ndarray:
    """n_H from heavy doping towards intrinsic, cut where it first rises again (see `doping_sweep`).
    Holes are heavy at the start of the ascending coordinate, electrons at its end."""
    out = hall_density.copy()
    order = range(len(out)) if heavy_first else range(len(out) - 1, -1, -1)
    previous: float | None = None
    folded = False
    for index in order:
        value = out[index]
        if not np.isfinite(value):
            continue
        if folded or (previous is not None and value > previous):
            folded = True
            out[index] = np.nan
            continue
        previous = float(value)
    return out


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
        from seeband_core.model_descriptions import explicit_mode_description

        mode = explicit_mode_description(explicit).fit_mode(request.fit_mode)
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
        from seeband_core.explicit_transport import BAND_SIGNS

        explicit = request.explicit_bands
        if explicit is None:
            raise ValueError("The SPB comparison of DPB takes explicit band types")
        signs = BAND_SIGNS[explicit.band_configuration]
        m1 = float(p["m1"])
        masses = (m1, m1 * float(p["mass_ratio"]))
        valleys = (request.band_1_degeneracy, request.band_2_degeneracy)
        return [(signs[i], masses[i] * valleys[i] ** (2 / 3)) for i in range(2)]
    from seeband_core.derived_curves import band_composition_of

    composition = band_composition_of(model_id, request)
    return [
        (int(sign), float(mass) * float(valleys) ** (2 / 3))
        for sign, mass, valleys in zip(
            composition.signs, composition.masses_me, composition.valleys, strict=True
        )
    ]


def spb_comparison(
    model: Model, request: CurveRequest, temperature_k: float, carrier_sign: int
) -> tuple[int | None, dict[str, np.ndarray]]:
    """The SPB curve of the first band whose carriers have the sample's sign of S (`carrier_sign`,
    +1 for holes), with its own density-of-states mass and, in modes with ρ under acPh, dis or
    acPhDis, its own σ_E0 at this temperature, with that band's number from 1. Empty, with no
    number, if no band has that sign."""
    from seeband_core.derived_curves import MOBILITY_SCATTERING, transport_coefficients

    bands = _bands(model, request)
    chosen = next((i for i, (sign, _) in enumerate(bands) if -sign == carrier_sign), None)
    if chosen is None:
        return None, {}
    coefficient: float | None = None
    if "resistivity" in _quantities(model, request) and request.scattering in MOBILITY_SCATTERING:
        values = transport_coefficients(model, request, np.array([temperature_k]))[chosen]
        coefficient = None if values is None else float(values[0])
    return chosen + 1, spb_reference(bands[chosen][1], coefficient, carrier_sign, temperature_k)

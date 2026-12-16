"""Grain-boundary scattering as an add-on to acoustic phonons, alloy disorder or both (acPhGB,
disGB, acPhDisGB).

Seto's thermionic-emission model gives the mobility across a grain-boundary barrier of height
E_b, for grains of size L and carriers of mass m (J. Appl. Phys. 46, 5247 (1975)):

    μ_GB = L·e·(2π m k_B T)^(−1/2)·exp(−E_b / k_B T).

It is taken energy independent, so in each band it combines with the bulk law's mobility
prefactor μ₀ by Matthiessen's rule on mobilities, as the series grain/boundary picture does
(MBRT, Agrawal et al., Cell Rep. Phys. Sci. 5, 101781 (2024)). With acoustic phonons
(μ₀ ∝ T^(−3/2)) the factor on each band's conductivity is

    gᵢ(T) = 1 / (1 + 300 K·cᵢ/T + G·qᵢ·(300 K/T)·exp(E_b/T − E_b/300 K)),

with cᵢ the acPh + dis crossover of band i (0 in acPhGB), G = μ₀/μ_GB of band 1 at 300 K (μ₀ the
bulk mobility prefactor, not the drift mobility), and E_b in kelvin. With E_b = 0 the grain
term has the T dependence of alloy disorder, so acPhGB at E_b = 0 is acPhDis with cᵢ = G·qᵢ.
With alloy disorder alone (μ₀ ∝ T^(−1/2), as μ_GB) the power of 300 K/T is 0:
gᵢ(T) = 1 / (1 + G·qᵢ·exp(E_b/T − E_b/300 K)); at E_b = 0 it is a constant that the amplitude F
absorbs, so G is then undetermined.

One G and one E_b serve every band. Band i's ratio follows from the same grains and barrier:
μ₀ ∝ bᵢ/Mᵢ^(5/2) for a band with relative acoustic weight bᵢ and single-valley mass ratio
Mᵢ = |mᵢ|/|m₁|, and μ_GB ∝ Mᵢ^(−1/2), so qᵢ = bᵢ/Mᵢ² and q₁ = 1 (band-edge mass for a Kane
band). Bands bend together at a boundary: the bending that makes a barrier E_b for the majority
carriers makes a well for the minority ones. Bands of the majority type, that of the net
carriers (the doping; band 1's type if exactly compensated), all see E_b from their own edge;
bands of the other type get no boundary term (qᵢ = 0), as in MBRT. E_b does not depend on T or
doping. G stays band 1's ratio; where band 1 is a minority band, G·qᵢ applies to the others.

The factor is taken energy independent, with the acoustic energy law; the barrier's energy
filtering is left out. It then cancels in each band's S and Hall coefficient and acts on the
total only through the bands' conductivity shares. With one band it changes ρ alone.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from seeband_core.model_interface import Bounds, ParameterSpec, ValueRange
from seeband_core.model_scales import BOLTZMANN_EV_PER_K, ENERGY_DISPLAY_UNIT

# Each grain-boundary law and the bulk law it adds the boundary to.
GB_BASE: Mapping[str, str] = {"acPhGB": "acPh", "disGB": "dis", "acPhDisGB": "acPhDis"}
GB_SCATTERING = tuple(GB_BASE)
# The parameters of the boundary term, in core units: G is dimensionless, E_b is in K.
GB_RATIO = "gb_ratio"
GB_BARRIER = "gb_barrier_k"
GB_PARAMETERS = (GB_RATIO, GB_BARRIER)
REFERENCE_K = 300.0


def has_grain_boundary(scattering: str | None) -> bool:
    return scattering in GB_BASE


def base_scattering(scattering: str | None) -> str | None:
    """The bulk law under a grain-boundary law, and any other law as it is."""
    if scattering is None:
        return None
    return GB_BASE.get(scattering, scattering)


def temperature_power(scattering: str | None) -> float:
    """The power p of (300 K/T) in the boundary term relative to the bulk law's mobility
    prefactor: μ₀/μ_GB ∝ T^(−p)·exp(E_b/T). Acoustic μ₀ ∝ T^(−3/2) gives p = 1; alloy disorder,
    μ₀ ∝ T^(−1/2) like μ_GB, gives p = 0."""
    return 0.0 if base_scattering(scattering) == "dis" else 1.0


def check_parameters(ratio: float, barrier_k: float) -> None:
    if not (np.isfinite(ratio) and ratio >= 0):
        raise ValueError("The grain-boundary ratio G must be finite and nonnegative")
    if not (np.isfinite(barrier_k) and barrier_k >= 0):
        raise ValueError("The grain-boundary barrier E_b must be finite and nonnegative")


def majority_sign(signs: np.ndarray, net_electrons: float) -> int:
    """The carrier type the barrier faces: that of the net carriers (+1 electrons, −1 holes), the
    doping, which is the same at every T; band 1's type for an exactly compensated sample."""
    if net_electrons > 0:
        return 1
    if net_electrons < 0:
        return -1
    return int(np.asarray(signs)[0])


def band_scales(
    relative_weights: np.ndarray, mass_ratios: np.ndarray, signs: np.ndarray, majority: int
) -> np.ndarray:
    """qᵢ = bᵢ/Mᵢ², each band's μ₀/μ_GB relative to band 1's at the same T, for bands of the
    `majority` carrier type; 0 for the other type, which the bent bands give a well, not a
    barrier."""
    faces = np.asarray(signs) == majority
    scales: np.ndarray = np.where(
        faces,
        np.asarray(relative_weights, dtype=float) / np.asarray(mass_ratios, dtype=float) ** 2,
        0.0,
    )
    return scales


def log_factors(
    temperatures_k: np.ndarray,
    crossovers: np.ndarray,
    scales: np.ndarray,
    ratio: float,
    barrier_k: float,
    power: float = 1.0,
) -> np.ndarray:
    """log gᵢ(T), shape (temperatures, bands), summed in log space so that exp(E_b/T) never
    overflows at low T. `crossovers` are the acPh + dis cᵢ (zeros for acPhGB and disGB);
    `power` is `temperature_power` of the law."""
    check_parameters(ratio, barrier_k)
    t = np.asarray(temperatures_k, dtype=float)[:, None]
    c = np.asarray(crossovers, dtype=float)[None, :]
    q = np.asarray(scales, dtype=float)[None, :]
    if not (np.isfinite(c).all() and (c >= 0).all()):
        raise ValueError("Mixed scattering ratios must be finite and nonnegative")
    terms = [np.zeros(np.broadcast_shapes(t.shape, c.shape))]
    with np.errstate(divide="ignore"):
        terms.append(np.log(REFERENCE_K * c / t))
        terms.append(
            np.log(ratio * q)
            + power * np.log(REFERENCE_K / t)
            + barrier_k * (1.0 / t - 1.0 / REFERENCE_K)
        )
    stacked = np.stack(np.broadcast_arrays(*terms))
    log_g: np.ndarray = -np.logaddexp.reduce(stacked, axis=0)
    return log_g


def spb_factor(
    temperatures_k: np.ndarray,
    crossover: float,
    ratio: float,
    barrier_k: float,
    power: float = 1.0,
) -> np.ndarray:
    """g(T)/f(T): the grain-boundary factor relative to the bulk law alone, for one band, to
    multiply a conductivity that already holds the acPh + dis factor f = 1/(1 + 300 K·c/T)."""
    factor: np.ndarray = np.exp(spb_log_factor(temperatures_k, crossover, ratio, barrier_k, power))
    return factor


def spb_log_factor(
    temperatures_k: np.ndarray,
    crossover: float,
    ratio: float,
    barrier_k: float,
    power: float = 1.0,
) -> np.ndarray:
    """log(g/f) of `spb_factor`, finite where the factor itself would underflow at a few kelvin."""
    t = np.asarray(temperatures_k, dtype=float)
    with_gb = log_factors(t, np.array([crossover]), np.ones(1), ratio, barrier_k, power)[:, 0]
    bulk = log_factors(t, np.array([crossover]), np.ones(1), 0.0, 0.0)[:, 0]
    log_factor: np.ndarray = with_gb - bulk
    return log_factor


def scale_positive(values: np.ndarray, log_factor: np.ndarray) -> np.ndarray:
    """values·exp(log_factor) for positive values, composed in log space; ±inf past range."""
    v = np.asarray(values, dtype=float)
    with np.errstate(divide="ignore", over="ignore"):
        scaled: np.ndarray = np.where(
            v > 0, np.exp(np.log(np.where(v > 0, v, 1.0)) + log_factor), v * np.exp(log_factor)
        )
    return scaled


def require(parameters: Mapping[str, float], scattering: str | None) -> None:
    """Refuse a grain-boundary law without its G and E_b, which have no default."""
    if has_grain_boundary(scattering):
        missing = [name for name in (GB_RATIO, GB_BARRIER) if name not in parameters]
        if missing:
            raise ValueError(f"Missing parameters: {missing}")


def parameters_of(parameters: Mapping[str, float]) -> tuple[float, float]:
    """(G, E_b) from the parameters of a grain-boundary law, which must hold both."""
    missing = [name for name in (GB_RATIO, GB_BARRIER) if name not in parameters]
    if missing:
        raise ValueError(f"Missing parameters: {missing}")
    ratio = float(parameters[GB_RATIO])
    barrier = float(parameters[GB_BARRIER])
    check_parameters(ratio, barrier)
    return ratio, barrier


# A barrier up to 0.3 eV (3500 K) and G from 10⁻³ to 10³: numerical search presets, wide enough for
# the 0.02–0.2 eV barriers reported for polycrystalline thermoelectrics, not a sample's range.
# G is bounded away from 0 so that the fit searches it in log space; at 10⁻³ the boundary term is
# under 0.1 wherever (300 K/T)·exp(E_b/T − E_b/300 K) stays below 10², and a fit that needs no
# boundary ends at this bound (reported at_bound) rather than at 0.
RATIO_BOUNDS = (1e-3, 1e3)
BARRIER_BOUNDS_K = (0.0, 3500.0)


def parameter_specs(scattering: tuple[str, ...] = GB_SCATTERING) -> tuple[ParameterSpec, ...]:
    """The two boundary parameters of the modes with ρ, shown for the grain-boundary laws."""
    return (
        ParameterSpec(
            name=GB_RATIO,
            meaning="Grain-boundary ratio G = μ₀/μ_GB of band 1 at 300 K",
            unit="dimensionless",
            role="fitted",
            scattering=scattering,
            value_range=ValueRange(0, 1000, 0.01, 1),
            display_scale=1,
            fit_scale=1,
            calc_scale=1,
            fit_bounds=Bounds(*RATIO_BOUNDS),
            bounds_editable=True,
        ),
        ParameterSpec(
            name=GB_BARRIER,
            meaning="Grain-boundary barrier E_b",
            unit="K",
            role="fitted",
            scattering=scattering,
            value_range=ValueRange(0, 3500, 10, 500),
            display_scale=1,
            fit_scale=1,
            calc_scale=1,
            fit_bounds=Bounds(*BARRIER_BOUNDS_K),
            bounds_editable=True,
            display_unit=ENERGY_DISPLAY_UNIT,
            display_factor=BOLTZMANN_EV_PER_K,
        ),
    )


def parameter_overrides(
    laws: tuple[str, ...] = GB_SCATTERING,
) -> tuple[tuple[str, tuple[ParameterSpec, ...]], ...]:
    """The boundary parameters as a mode's overrides of each grain-boundary law, so that the
    parameters of every other law, and requests made for them, stay as they were."""
    return tuple((law, parameter_specs((law,))) for law in laws)

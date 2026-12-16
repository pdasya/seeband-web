"""Curves derived from a model's own curves: the power factor and the carrier mobilities.

They add no new physics: each is post-processing of curves the models already calculate (S, σ,
R_H, each band's σᵢ and nᵢ) and of the parameters that set each band's transport coefficient.

- Power factor S²σ, in W/(m·K²).
- Hall mobility μ_H = σ|R_H| of the whole sample, and each band's drift mobility
  μ_d,ᵢ = σᵢ/(e|nᵢ|). In the bipolar region μ_H is the operational Hall mobility, not the drift
  mobility of one group of carriers. With acPhDis, each band's μ_d,ᵢ splits exactly by
  Matthiessen's rule into a phonon part μ_d,ᵢ(T + Θᵢ)/T and a disorder part μ_d,ᵢ(T + Θᵢ)/Θᵢ,
  Θᵢ = 300 K·rᵢ, as both mechanisms give τ ∝ ε^(-1/2) (Fistul 1984, eqs 4.73-4.74).
- Weighted mobility μ_w,ᵢ = σ_E0,ᵢ / [8πe(2mₑk_BT)^(3/2)/(3h³)] of each parabolic band (Snyder et
  al., Adv. Mater. 32, 2001537 (2020), eqs 4-5), from its transport coefficient σ_E0,ᵢ (Kang &
  Snyder, Nat. Mater. 16, 252 (2017)): A·(Nᵢ/N₁)(bᵢ/Mᵢ)·fᵢ(T), with fᵢ = 1 for acPh and
  T/(T + Θᵢ) for acPhDis, and F·T·(Nᵢ/N₁)(Gᵢ/Mᵢ) for dis. Beside them, Snyder's single-band
  estimate (eq 1) from the model's own S and ρ, as the experimental one is from the data's.

Only acoustic phonons, alloy disorder and their mix: ionized impurities have another energy
exponent, so neither the decomposition nor σ_E0 applies, and grain boundaries add a factor that
is not a band's own. A Kane band has no parabolic σ_E0, so it gets no μ_w.
"""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from math import pi
from typing import TYPE_CHECKING

import numpy as np

from seeband_core import constants
from seeband_core.model_interface import CurveKind, CurveRequest, CurveResult, FitMode, Model

if TYPE_CHECKING:
    from seeband_core.band_composition import BandComposition

DERIVED_KINDS: frozenset[CurveKind] = frozenset(
    {"power_factor", "hall_mobility", "weighted_mobility"}
)
# The laws whose bands have one energy exponent, τ ∝ ε^(-1/2), so that σ_E0 and Matthiessen's
# split of μ hold exactly.
MOBILITY_SCATTERING = frozenset({"acPh", "dis", "acPhDis"})

POWER_FACTOR = "power_factor_w_per_m_k2"
HALL_MOBILITY = "hall_mobility_cm2_per_v_s"
SNYDER_MOBILITY = "weighted_mobility_snyder_cm2_per_v_s"
# cm²/(V·s) per m²/(V·s).
_CM2_PER_M2 = 1e4
# k_B/e in V/K, the unit of the reduced Seebeck coefficient in Snyder's eq 1.
_KB_OVER_E = constants.BOLTZMANN_J_PER_K / constants.ELEMENTARY_CHARGE_C


def drift_name(band: int) -> str:
    return f"drift_mobility_band_{band}_cm2_per_v_s"


def phonon_name(band: int) -> str:
    return f"phonon_mobility_band_{band}_cm2_per_v_s"


def disorder_name(band: int) -> str:
    return f"disorder_mobility_band_{band}_cm2_per_v_s"


def weighted_name(band: int) -> str:
    return f"weighted_mobility_band_{band}_cm2_per_v_s"


CurveFunction = Callable[[CurveRequest], CurveResult]


def weighted_mobility_scale(temperature_k: np.ndarray) -> np.ndarray:
    """8πe(2mₑk_BT)^(3/2)/(3h³), in S/m per m²/(V·s): σ_E0 over μ_w (Snyder 2020, eq 4)."""
    t = np.asarray(temperature_k, dtype=float)
    return (
        8
        * pi
        * constants.ELEMENTARY_CHARGE_C
        * (2 * constants.ELECTRON_MASS_KG * constants.BOLTZMANN_J_PER_K * t) ** 1.5
        / (3 * constants.PLANCK_J_S**3)
    )


def snyder_weighted_mobility(
    seebeck_v_per_k: Sequence[float] | np.ndarray,
    resistivity_ohm_m: Sequence[float] | np.ndarray,
    temperature_k: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Snyder et al. 2020, eq 1: μ_w in cm²/(V·s) from S and ρ alone, for one parabolic band with
    acoustic-phonon scattering. NaN where ρ is not positive or a value is not finite.

    μ_w = 331 cm²/(V·s) · (1 mΩ·cm / ρ) · (T/300 K)^(-3/2) ·
          [exp(|S|/(k_B/e) − 2) / (1 + exp(−5(|S|/(k_B/e) − 1)))
           + (3/π²)(|S|/(k_B/e)) / (1 + exp(5(|S|/(k_B/e) − 1)))]
    """
    s = np.abs(np.asarray(seebeck_v_per_k, dtype=float)) / _KB_OVER_E
    rho = np.asarray(resistivity_ohm_m, dtype=float)
    t = np.asarray(temperature_k, dtype=float)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        # 1 mΩ·cm = 1e-5 Ω·m.
        bracket = np.exp(s - 2) / (1 + np.exp(-5 * (s - 1))) + (3 / pi**2) * s / (
            1 + np.exp(5 * (s - 1))
        )
        value = 331.0 * (1e-5 / rho) * (t / 300.0) ** -1.5 * bracket
    return np.where((rho > 0) & np.isfinite(value), value, np.nan)


def _model_id(model: Model) -> str:
    return model.describe().id


def _check_scattering(scattering: str | None) -> str:
    if scattering not in MOBILITY_SCATTERING:
        raise ValueError("Mobilities take acoustic phonons, alloy disorder or their mix")
    return str(scattering)


def _crossover_ratios(model_id: str, request: CurveRequest, bands: int) -> list[float] | None:
    """Each band's rᵢ = Θᵢ/300 K under acPhDis, as each model names it; None for other laws."""
    if request.scattering != "acPhDis":
        return None
    p = request.parameters
    if model_id == "spb":
        return [float(p["C"])]
    if model_id == "dpb":
        return [float(p["C"]), float(p["D"])]
    return [float(p.get(f"b{i + 1}.crossover_ratio", 0.0)) for i in range(bands)]


def transport_coefficients(
    model: Model, request: CurveRequest, temperature_k: np.ndarray
) -> list[np.ndarray | None]:
    """σ_E0,ᵢ(T) in S/m of each band, None for a Kane band, from the parameters as each model's
    forward calculation weighs its channels: σᵢ = σ_E0,ᵢ·F₀(ηᵢ) for these laws."""
    scattering = _check_scattering(request.scattering)
    t = np.asarray(temperature_k, dtype=float)
    p = request.parameters
    model_id = _model_id(model)
    dis = scattering == "dis"
    amplitude = float(p["F"] if dis else p["A"])
    # Legacy alloy disorder is F·T; acoustic phonons A, constant in T.
    base = amplitude * t if dis else np.full_like(t, amplitude)
    if model_id == "spb":
        channels: list[float | None] = [1.0]
    elif model_id == "dpb":
        if request.explicit_bands is None:
            raise ValueError("Mobilities of DPB take explicit band types")
        relative = float(p["G" if dis else "B"])
        ratio = request.band_2_degeneracy / request.band_1_degeneracy
        channels = [1.0, ratio * relative / float(p["mass_ratio"])]
    elif model_id in ("tpb", "kpb"):
        composition = band_composition_of(model_id, request)
        n0 = composition.bands[0].valleys
        channels = [
            None if band.kane else band.valleys / n0 * band.relative_weight / band.mass_ratio
            for band in composition.bands
        ]
    else:
        raise ValueError(f"Model {model_id} has no weighted mobility")
    ratios = _crossover_ratios(model_id, request, len(channels))
    result: list[np.ndarray | None] = []
    for i, channel in enumerate(channels):
        if channel is None:
            result.append(None)
            continue
        factor = 1.0 if ratios is None else t / (t + 300.0 * ratios[i])
        result.append(base * channel * factor)
    return result


def band_composition_of(model_id: str, request: CurveRequest) -> "BandComposition":
    if model_id == "tpb":
        from seeband_core.three_band_model import composition_from
    else:
        from seeband_core.kane_parabolic_model import composition_from
    return composition_from(request.band_structure, request.parameters)


def _curves(calc: CurveFunction, request: CurveRequest, kind: CurveKind) -> CurveResult:
    return calc(dataclasses.replace(request, kind=kind))


def _band_count(curves: Mapping[str, np.ndarray], prefix: str) -> int:
    return sum(1 for name in curves if name.startswith(prefix))


def power_factor(calc: CurveFunction, request: CurveRequest) -> CurveResult:
    measured = _curves(calc, request, "measured")
    sigma = _curves(calc, request, "electrical_conductivity")
    s = np.asarray(measured.curves["seebeck_v_per_k"], dtype=float)
    pf = s**2 * np.asarray(sigma.curves["electrical_conductivity_s_per_m"], dtype=float)
    return CurveResult(
        measured.temperature_k,
        {POWER_FACTOR: pf},
        _issues(measured, sigma),
    )


def hall_mobility(model: Model, calc: CurveFunction, request: CurveRequest) -> CurveResult:
    """μ_H = σ|R_H| and each band's μ_d,ᵢ = σᵢ/(e|nᵢ|), with the acPhDis split."""
    _check_scattering(request.scattering)
    measured = _curves(calc, request, "measured")
    t = np.asarray(measured.temperature_k, dtype=float)
    rho = np.asarray(measured.curves["resistivity_ohm_m"], dtype=float)
    hall = np.asarray(measured.curves["hall_m3_per_c"], dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out: dict[str, np.ndarray] = {HALL_MOBILITY: np.abs(hall) / rho * _CM2_PER_M2}
    results = [measured]
    model_id = _model_id(model)
    drift: list[np.ndarray] = []
    if model_id == "spb":
        # One band: its drift mobility is σ/(e n), n from its mass and μ(T).
        with np.errstate(divide="ignore"):
            sigma = 1 / rho
        density = _single_band_density(calc, request, t)
        drift = [sigma / (constants.ELEMENTARY_CHARGE_C * density)]
    elif model_id == "skb":
        # A Kane band's density takes its own moments; its μ_H stands alone here.
        pass
    else:
        by_band = _curves(calc, request, "electrical_conductivity_by_band")
        carriers = _curves(calc, request, "carrier_concentration_by_band")
        results += [by_band, carriers]
        count = _band_count(by_band.curves, "electrical_conductivity_band_")
        for i in range(1, count + 1):
            sigma_i = np.asarray(by_band.curves[f"electrical_conductivity_band_{i}_s_per_m"])
            n_i = np.abs(np.asarray(carriers.curves[f"carrier_concentration_band_{i}_per_cm3"]))
            with np.errstate(divide="ignore", invalid="ignore"):
                drift.append(sigma_i / (constants.ELEMENTARY_CHARGE_C * n_i * 1e6))
    ratios = _crossover_ratios(model_id, request, len(drift))
    for i, mobility in enumerate(drift, start=1):
        value = mobility * _CM2_PER_M2
        out[drift_name(i)] = value
        if ratios is not None:
            theta = 300.0 * ratios[i - 1]
            with np.errstate(divide="ignore", invalid="ignore"):
                out[phonon_name(i)] = value * (t + theta) / t
                # Θᵢ = 0 has no disorder channel: no finite disorder mobility to draw.
                out[disorder_name(i)] = (
                    value * (t + theta) / theta if theta > 0 else np.full_like(t, np.nan)
                )
    return CurveResult(measured.temperature_k, out, _issues(*results))


def _single_band_density(calc: CurveFunction, request: CurveRequest, t: np.ndarray) -> np.ndarray:
    """n of SPB's band in m⁻³, from its band mass and μ(T) as the model solves it."""
    from seeband_core.math_module import spb_carCon

    mu = np.asarray(_curves(calc, request, "chemical_potential").curves["chemical_potential_k"])
    mass = float(request.parameters["band_mass"])
    # spb_carCon takes μ relative to the band edge and returns cm⁻³.
    return np.array(
        [spb_carCon(float(m), mass, float(x)) * 1e6 for m, x in zip(mu, t, strict=True)]
    )


def weighted_mobility(model: Model, calc: CurveFunction, request: CurveRequest) -> CurveResult:
    """μ_w,ᵢ of each parabolic band from its σ_E0,ᵢ, and Snyder's estimate from the model's S, ρ."""
    measured = _curves(calc, request, "measured")
    t = np.asarray(measured.temperature_k, dtype=float)
    scale = weighted_mobility_scale(t)
    out: dict[str, np.ndarray] = {}
    for i, coefficient in enumerate(transport_coefficients(model, request, t), start=1):
        if coefficient is not None:
            out[weighted_name(i)] = coefficient / scale * _CM2_PER_M2
    out[SNYDER_MOBILITY] = snyder_weighted_mobility(
        measured.curves["seebeck_v_per_k"], measured.curves["resistivity_ohm_m"], t
    )
    return CurveResult(measured.temperature_k, out, _issues(measured))


def _fit_mode(model: Model, request: CurveRequest) -> FitMode:
    explicit = request.explicit_bands
    if explicit is not None:
        from seeband_core.model_descriptions import explicit_dpb_description

        return explicit_dpb_description(explicit.uses_fermi_energy).fit_mode(request.fit_mode)
    return model.describe().fit_mode(request.fit_mode)


def _issues(*results: CurveResult) -> tuple[str, ...]:
    return tuple(dict.fromkeys(issue for result in results for issue in result.known_issues))


def calculate(
    model: Model, request: CurveRequest, calc: CurveFunction | None = None
) -> CurveResult:
    """A derived kind of curve from the model's own curves. `calc` calculates those, the model's
    own `calculate` by default; `partial_calculation` passes its partial one."""
    if request.kind not in _fit_mode(model, request).curve_kinds:
        raise ValueError(f"Fit mode {request.fit_mode} has no curve {request.kind}")
    function = calc if calc is not None else model.calculate
    if request.kind == "power_factor":
        return power_factor(function, request)
    if request.kind == "hall_mobility":
        return hall_mobility(model, function, request)
    if request.kind == "weighted_mobility":
        return weighted_mobility(model, function, request)
    raise ValueError(f"Unknown derived curve kind {request.kind}")


__all__ = [
    "DERIVED_KINDS",
    "HALL_MOBILITY",
    "MOBILITY_SCATTERING",
    "POWER_FACTOR",
    "SNYDER_MOBILITY",
    "calculate",
    "disorder_name",
    "drift_name",
    "phonon_name",
    "snyder_weighted_mobility",
    "transport_coefficients",
    "weighted_mobility_scale",
    "weighted_name",
]

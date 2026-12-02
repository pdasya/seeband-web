"""One to three explicit parabolic bands from a zero-temperature Fermi energy (P36, #282).

This is the forward model of the band-composition design (TDD v0.7, #272) for parabolic bands:
SPB, the explicit two-band core and three parabolic bands ("3 SPB") in one calculation. No model,
fit or API uses it yet.

Conventions, all in core units (energies E/k_B in K, masses in m_e, SI elsewhere):

- Band 1 is the reference: its edge is 0 K, its mass ratio M₁ = 1 and its weight b₁ = 1. Band i
  has a type (VB or CB), a signed edge offset Eᵢ − E₁, a positive single-valley mass mᵢ = m₁Mᵢ and
  a positive integer valley count Nᵢ excluding spin. sᵢ = +1 for CB and −1 for VB; qᵢ = −sᵢe.
- E_F, relative to edge 1, fixes the zero-temperature excess D = n − p at each trial point. One
  chemical potential μ(T) solves Σᵢ sᵢCᵢ(T, μ) = D at every temperature, and ηᵢ = sᵢ(μ − Eᵢ)/T.
- σᵢ = a(T)·(Nᵢ/N₁)(bᵢ/Mᵢ)·F_λ(ηᵢ), with a(T) = A (acPh), F·T (dis) or A(T/300 K)³ (ionized).
  The weight (Nᵢ/N₁)bᵢ/Mᵢ is the two-band P18 normalization extended to a third band: an
  empirical relative channel factor, not a measured conductivity ratio (TDD §4, §11).
- With acPh + dis, band i also carries T/(T + 300 K·rᵢ), rᵢ = τ_ac,ᵢ/τ_dis,ᵢ at 300 K (the old C
  and D), in the modes with ρ. S-only then follows the desktop structural sum
  gᵢ = (Nᵢ/N₁)F₀(ηᵢ)/Mᵢ and ignores bᵢ and rᵢ (TDD §14).
- With a single mechanism, S-only uses the researcher's bᵢ (default 1), which stay fixed.
- S = ΣwᵢSᵢ, R_H = Σwᵢ²R_H,ᵢ and L = ΣwᵢLᵢ with wᵢ = σᵢ/Σσⱼ. The bipolar part Σwᵢ(Sᵢ − S)² is
  reported separately, as in the two-band core.

Ionized impurities are refused for three bands until an independent three-channel check
validates the extension of the #247 weight (TDD §11). One and two bands use the approved law.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import exp, isfinite, lgamma, log, pi
from typing import Literal

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from seeband_core import math_module as mm
from seeband_core.fermi_integrals import scaled_fermi_integral
from seeband_core.transport import SCATTERING_LAWS, band_transport

BandType = Literal["vb", "cb"]
CompositionFitMode = Literal["s", "s_rho", "s_rho_hall"]
COMPOSITION_FIT_MODES: tuple[CompositionFitMode, ...] = ("s", "s_rho", "s_rho_hall")
COMPOSITION_SCATTERING = ("acPh", "dis", "acPhDis", "ionized")
MAX_BANDS = 3
# Largest normalized charge residual accepted at a root, as in the explicit two-band solver.
CHARGE_TOLERANCE = 1e-12
_LOG_TINY = log(np.finfo(float).tiny)
_SIGN = {"vb": -1, "cb": 1}


class UnsupportedCompositionError(ValueError):
    """The composition, mechanism and mode are outside what the core supports."""

    def __init__(self, reason: str, *, code: str) -> None:
        super().__init__(reason)
        self.code = code


@dataclass(frozen=True)
class ParabolicBand:
    """One isotropic parabolic band. Band 1's offset, mass ratio and weight must be 0, 1 and 1."""

    id: str
    type: BandType
    valleys: int = 1
    edge_offset_k: float = 0.0
    mass_ratio: float = 1.0
    relative_weight: float = 1.0
    # τ_ac/τ_dis at 300 K for acPh + dis; 0 is pure acoustic scattering.
    crossover_ratio: float = 0.0

    @property
    def sign(self) -> int:
        return _SIGN[self.type]


@dataclass(frozen=True)
class BandComposition:
    bands: tuple[ParabolicBand, ...]
    fermi_energy_k: float
    reference_mass_me: float

    def __post_init__(self) -> None:
        bands = self.bands
        if not 1 <= len(bands) <= MAX_BANDS:
            raise UnsupportedCompositionError(
                f"A composition has 1 to {MAX_BANDS} bands", code="band_count"
            )
        ids = [band.id for band in bands]
        if any(not band_id for band_id in ids) or len(set(ids)) != len(ids):
            raise ValueError("Band IDs must be unique and nonempty")
        for band in bands:
            if band.type not in _SIGN:
                raise ValueError(f"Band {band.id} has an unknown type {band.type!r}")
            valleys = band.valleys
            if isinstance(valleys, bool) or not isinstance(valleys, (int, np.integer)):
                raise ValueError(f"Band {band.id} needs an integer valley count")
            if valleys < 1:
                raise ValueError(f"Band {band.id} needs a positive valley count")
            if not isfinite(band.edge_offset_k):
                raise ValueError(f"Band {band.id} needs a finite edge offset")
            if not (isfinite(band.mass_ratio) and band.mass_ratio > 0):
                raise ValueError(f"Band {band.id} needs a finite positive mass ratio")
            if not (isfinite(band.relative_weight) and band.relative_weight >= 0):
                raise ValueError(f"Band {band.id} needs a finite nonnegative relative weight")
            if not (isfinite(band.crossover_ratio) and band.crossover_ratio >= 0):
                raise ValueError(f"Band {band.id} needs a finite nonnegative crossover ratio")
        first = bands[0]
        if first.edge_offset_k != 0 or first.mass_ratio != 1 or first.relative_weight != 1:
            raise ValueError("Band 1 is the reference: offset 0 K, mass ratio 1 and weight 1")
        if not isfinite(self.fermi_energy_k):
            raise ValueError("The Fermi energy must be finite")
        if not (isfinite(self.reference_mass_me) and self.reference_mass_me > 0):
            raise ValueError("The reference mass must be finite and positive")

    @property
    def signs(self) -> np.ndarray:
        return np.array([band.sign for band in self.bands], dtype=float)

    @property
    def edges_k(self) -> np.ndarray:
        return np.array([band.edge_offset_k for band in self.bands], dtype=float)

    @property
    def masses_me(self) -> np.ndarray:
        return self.reference_mass_me * np.array([band.mass_ratio for band in self.bands])

    @property
    def valleys(self) -> np.ndarray:
        return np.array([band.valleys for band in self.bands], dtype=float)

    @property
    def mixed(self) -> bool:
        return len({band.type for band in self.bands}) == 2


@dataclass(frozen=True)
class ChemicalPotentials:
    """μ(T) in K, each band's μ − Eᵢ in K and each band's carrier density Cᵢ ≥ 0 in m⁻³."""

    mu_k: np.ndarray
    offsets_k: np.ndarray
    populations_per_m3: np.ndarray
    excess_per_m3: float


def check_supported(composition: BandComposition, scattering: str, fit_mode: str) -> None:
    """Refuse what the core does not support: unknown names and three-band ionized impurities."""
    if fit_mode not in COMPOSITION_FIT_MODES:
        raise UnsupportedCompositionError(f"Unknown fit mode {fit_mode!r}", code="fit_mode")
    if scattering not in COMPOSITION_SCATTERING:
        raise UnsupportedCompositionError(
            f"Unknown scattering {scattering!r}", code="scattering_unknown"
        )
    if scattering == "ionized" and len(composition.bands) == MAX_BANDS:
        raise UnsupportedCompositionError(
            "Ionized impurities are not available for three bands: the extension of the "
            "two-band weight (#247) to a third channel has no independent check yet",
            code="three_band_ionized_unavailable",
        )


def _log_prefactors(composition: BandComposition) -> np.ndarray:
    # Spin-2 DOS: C_i = exp(prefactor_i) T^1.5 F_1/2(eta_i), energies in K, density in m^-3.
    masses = composition.masses_me
    return np.log(composition.valleys / (2 * pi**2)) + 1.5 * np.log(
        2 * masses * mm.me * mm.kB / mm.hbar**2
    )


def _log_fhalf(eta: float) -> float:
    if eta < -36:
        # The omitted Fermi-Dirac correction is below exp(-36)/2^1.5 < 1e-16, relative.
        return eta + lgamma(1.5)
    return min(eta, 0.0) + log(scaled_fermi_integral(0.5, eta))


def zero_temperature_excess(composition: BandComposition) -> float:
    """The signed excess D = n − p in m⁻³ of the filled states at E_F and T = 0."""
    signs, edges = composition.signs, composition.edges_k
    log_prefactors = _log_prefactors(composition)
    filling = np.maximum(signs * (composition.fermi_energy_k - edges), 0.0)
    populations = np.exp(log_prefactors) * (2 / 3) * filling**1.5
    result = float(np.dot(signs, populations))
    if not isfinite(result):
        raise ValueError("Zero-temperature density overflow")
    electrons, holes = populations[signs > 0].sum(), populations[signs < 0].sum()
    if composition.mixed and electrons > 0 and holes > 0:
        # At exact compensation the logarithmic DOS prefactors have already rounded before the
        # subtraction. Treat only a difference at their arithmetic resolution as zero.
        precision = np.spacing(max(1.0, float(np.abs(log_prefactors).max())))
        if abs(result) <= 4 * precision * populations.max():
            return 0.0
    return result


def chemical_potentials(
    composition: BandComposition, temperatures_k: Sequence[float] | np.ndarray
) -> ChemicalPotentials:
    """Solve the charge balance at each temperature for the excess fixed by E_F.

    The balance is strictly increasing in μ, so a finite root is unique. A single-polarity
    composition with no filled states has none; that is a model-domain error, not a numerical one.
    """
    t = np.asarray(temperatures_k, dtype=float)
    if t.ndim != 1 or not np.isfinite(t).all() or (t <= 0).any():
        raise mm.ChemicalPotentialError(
            None, "temperatures must be finite positive one-dimensional"
        )
    signs, edges = composition.signs, composition.edges_k
    excess = zero_temperature_excess(composition)
    if not composition.mixed and signs[0] * excess <= 0:
        raise mm.NoFiniteChemicalPotentialError(
            0.0,
            "Bands of one type need filled states at T = 0: put the Fermi energy inside a band",
            code="fermi_energy_unoccupied_bands",
        )
    prefactors = _log_prefactors(composition)
    target_log = log(abs(excess)) if excess else -np.inf
    intrinsic = excess == 0
    if intrinsic:
        # Centre a neutral composition between the innermost edges, so that mirrored bands land
        # on the exact midpoint and their S and R_H cancel exactly.
        center = float((edges[signs < 0].max() + edges[signs > 0].min()) / 2)
    else:
        center = composition.fermi_energy_k
    roots, offsets, populations = [], [], []
    for temperature in t:
        temperature = float(temperature)

        def log_populations(offset: np.ndarray, temperature: float = temperature) -> np.ndarray:
            eta = signs * offset / temperature
            return np.asarray(
                prefactors + 1.5 * log(temperature) + np.array([_log_fhalf(x) for x in eta])
            )

        def balance(offset: np.ndarray) -> float:
            logs = log_populations(offset)
            if intrinsic:
                # (n − p)/(n + p) = tanh(log(n/p)/2), defined even where n and p underflow.
                log_n = float(logsumexp(logs[signs > 0]))
                log_p = float(logsumexp(logs[signs < 0]))
                return float(np.tanh((log_n - log_p) / 2))
            scale = max(float(logsumexp(logs)), target_log)
            return float(
                np.dot(signs, np.exp(logs - scale)) - np.sign(excess) * exp(target_log - scale)
            )

        def solve_about(
            origin: float, width: float, guess: float = 0.0, temperature: float = temperature
        ) -> tuple[float, np.ndarray, float, bool]:
            """Solve for μ − origin, so that every μ − Eᵢ comes from one rounding."""

            def offsets_at(shift: float) -> np.ndarray:
                return (origin - edges) + shift

            def shifted(shift: float) -> float:
                return balance(offsets_at(shift))

            for _ in range(128):
                if shifted(guess - width) <= 0 <= shifted(guess + width):
                    break
                width *= 2
            else:
                raise mm.ChemicalPotentialError(temperature, "composition density bracket failed")
            shift = brentq(
                shifted,
                guess - width,
                guess + width,
                xtol=np.nextafter(0.0, 1.0),
                rtol=4 * np.finfo(float).eps,
                maxiter=256,
            )
            below, above = float(np.nextafter(shift, -np.inf)), float(np.nextafter(shift, np.inf))
            candidates = [shift, below, above]
            if intrinsic:
                candidates.append(center - origin)
            residual, _, best = min(
                (abs(shifted(value)), abs(origin + value - center), value) for value in candidates
            )
            unrepresentable = residual > CHARGE_TOLERANCE and bool(
                np.sign(shifted(below)) != np.sign(shifted(above))
            )
            return residual, offsets_at(best), origin + best, unrepresentable

        width = max(1.0, temperature, float(np.ptp(np.append(edges, center))))
        residual, offset, root, unrepresentable = solve_about(center, width)
        nearest = int(np.argmin(np.abs(root - edges)))
        if not intrinsic and abs(root - edges[nearest]) < abs(root - center):
            # A few kelvin from a distant edge, one float of absolute μ can move a population by
            # more than the tolerance; μ − Eⱼ resolves it there (P34, #264).
            try:
                near = solve_about(
                    float(edges[nearest]),
                    4 * float(np.spacing(max(abs(root), abs(float(edges[nearest]))))),
                    guess=root - float(edges[nearest]),
                )
            except (mm.ChemicalPotentialError, ValueError, RuntimeError):
                near = None
            if near is not None and near[0] <= residual:
                residual, offset, root, unrepresentable = near
        logs = log_populations(offset)
        underflow = not intrinsic and float(logsumexp(logs)) < _LOG_TINY
        if residual > CHARGE_TOLERANCE or not isfinite(root) or underflow:
            raise mm.ChemicalPotentialError(
                temperature,
                "no representable chemical potential meets the density tolerance"
                if unrepresentable and isfinite(residual)
                else "composition density precision cannot be certified",
                residual,
            )
        with np.errstate(over="ignore", under="ignore"):
            pop = np.exp(logs)
        if not np.isfinite(pop).all():
            raise mm.ChemicalPotentialError(temperature, "composition density overflow", residual)
        roots.append(root)
        offsets.append(offset)
        populations.append(pop)
    n = len(composition.bands)
    return ChemicalPotentials(
        np.asarray(roots),
        np.asarray(offsets).reshape(-1, n),
        np.asarray(populations).reshape(-1, n),
        excess,
    )


def _amplitude_factor(scattering: str, temperatures_k: np.ndarray) -> np.ndarray:
    law = SCATTERING_LAWS["acPh" if scattering == "acPhDis" else scattering]
    power = law.conductivity_temperature_power
    # Legacy alloy disorder is F·T, not normalized at 300 K.
    return temperatures_k**power if scattering == "dis" else (temperatures_k / 300.0) ** power


def composition_curves(
    composition: BandComposition,
    temperatures_k: Sequence[float] | np.ndarray,
    scattering: str,
    fit_mode: str,
    amplitude: float = 1.0,
    *,
    structural_s_only: bool = True,
) -> dict[str, np.ndarray]:
    """Every curve of the composition at once, from one μ(T) and one set of channel weights.

    `amplitude` is A in S/m (acPh, acPhDis, ionized) or F in S/(m·K) (dis). S-only ignores it.
    `structural_s_only` keeps desktop SeeBand's acPh + dis S-only sum, which leaves out bᵢ and the
    crossovers. False weighs S-only by the same conductivity fractions as the modes with ρ.
    Keys carry their units; per-band keys use the band IDs. ρ is returned in the modes with ρ and
    R_H in S + ρ + Hall.
    """
    check_supported(composition, scattering, fit_mode)
    only_s = fit_mode == "s"
    if not only_s and not (isfinite(amplitude) and amplitude > 0):
        raise ValueError("The conductivity amplitude must be finite and positive")
    t = np.asarray(temperatures_k, dtype=float)
    potentials = chemical_potentials(composition, t)
    bands = composition.bands
    signs, masses, valleys = composition.signs, composition.masses_me, composition.valleys
    law = SCATTERING_LAWS["acPh" if scattering == "acPhDis" else scattering]
    lam = law.energy_lambda
    ratios = np.array([band.mass_ratio for band in bands])
    weights = np.array([band.relative_weight for band in bands])
    structural = only_s and scattering == "acPhDis" and structural_s_only
    if structural:
        # Desktop structural S-only sum: the relative weights and crossovers do not enter.
        weights = np.ones_like(weights)
    channel = valleys / valleys[0] * weights / ratios
    log_weights = np.full((len(t), len(bands)), -np.inf)
    np.log(np.broadcast_to(channel, log_weights.shape), out=log_weights, where=channel > 0)
    if scattering == "acPhDis" and not structural:
        crossovers = np.array([band.crossover_ratio for band in bands])
        log_weights = log_weights + np.log(t[:, None] / (t[:, None] + 300.0 * crossovers))
    log_f, log_hall, s_bands, l_bands = [], [], [], []
    hall_prefactor = 3 * mm.hbar**3 * pi**2 / (mm.e * (2 * mm.kB * mm.me) ** 1.5)
    for i in range(len(bands)):
        eta = signs[i] * potentials.offsets_k[:, i] / t
        # The valley count enters the Hall mass once, through |m|^1.5 N.
        hall_mass = signs[i] * masses[i] * valleys[i] ** (2 / 3)
        f, seebeck, lorenz, hall_weighted = band_transport(
            t, eta, hall_mass, lam, weighted_hall=True
        )
        tail = eta < -36
        log_integral = np.full_like(t, -np.inf)
        np.log(f, out=log_integral, where=f > 0)
        log_integral[tail] = eta[tail] + lgamma(lam + 1)
        log_h = np.full_like(t, -np.inf)
        np.log(abs(hall_weighted), out=log_h, where=hall_weighted != 0)
        log_h[tail] = (
            log(hall_prefactor)
            - 1.5 * np.log(t[tail])
            - 1.5 * log(abs(hall_mass))
            + lgamma(2 * lam + 1.5)
            - 2 * log(lam + 1)
            + eta[tail]
        )
        log_f.append(log_integral)
        log_hall.append(log_h)
        s_bands.append(seebeck)
        l_bands.append(lorenz)
    log_channels = np.asarray(log_f).T + log_weights
    log_total = logsumexp(log_channels, axis=1)
    fraction = np.exp(log_channels - log_total[:, None])
    sb, lb = np.asarray(s_bands).T, np.asarray(l_bands).T
    if not (np.isfinite(fraction).all() and np.isfinite(sb).all() and np.isfinite(lb).all()):
        # Reached only far outside the physical domain, such as T near 1e-20 K, where η overflows.
        raise mm.ChemicalPotentialError(None, "composition transport moments are not finite")
    seebeck = np.sum(fraction * sb, axis=1)
    # acPh + dis S-only weighs S by the structural sum, which is not the conductivity fraction of
    # the modes with ρ: it leaves out bᵢ and the crossovers. Name it for what it is.
    weight_key = "seebeck_weight" if structural else "conductivity_fraction"
    output: dict[str, np.ndarray] = {
        "chemical_potential_k": potentials.mu_k,
        "seebeck_v_per_k": seebeck,
        "lorenz_number_w_ohm_per_k2": np.sum(fraction * lb, axis=1),
        "lorenz_number_bipolar_w_ohm_per_k2": np.sum(fraction * (sb - seebeck[:, None]) ** 2, 1),
    }
    for i, band in enumerate(bands):
        output[f"{band.id}.carrier_concentration_per_m3"] = potentials.populations_per_m3[:, i]
        output[f"{band.id}.seebeck_v_per_k"] = sb[:, i]
        output[f"{band.id}.lorenz_number_w_ohm_per_k2"] = lb[:, i]
        output[f"{band.id}.{weight_key}"] = fraction[:, i]
    if only_s:
        return output
    with np.errstate(over="ignore", under="ignore"):
        sigma = np.exp(log(amplitude) + np.log(_amplitude_factor(scattering, t)) + log_total)
        hall_terms = np.exp(np.asarray(log_hall).T + 2 * log_weights - 2 * log_total[:, None])
    if np.isfinite(log_total).all() and (sigma == 0).any():
        raise mm.NoCarriersError(None, "carrier density underflows; no representable transport")
    if (sigma <= 0).any() or not np.isfinite(sigma).all():
        raise mm.ChemicalPotentialError(None, "composition transport scale is not representable")
    with np.errstate(over="ignore"):
        rho = 1 / sigma
    if not np.isfinite(rho).all():
        raise mm.NoCarriersError(None, "carrier density underflows; resistivity overflows")
    output["electrical_conductivity_s_per_m"] = sigma
    output["resistivity_ohm_m"] = rho
    for i, band in enumerate(bands):
        output[f"{band.id}.electrical_conductivity_s_per_m"] = sigma * fraction[:, i]
    if fit_mode == "s_rho_hall":
        if not np.isfinite(hall_terms).all():
            raise mm.ChemicalPotentialError(None, "composition Hall scale is not representable")
        # Each band's wᵢ²R_H,ᵢ carries the sign of its carriers, −sᵢ.
        signed = hall_terms * -signs
        output["hall_m3_per_c"] = signed.sum(axis=1)
        for i, band in enumerate(bands):
            output[f"{band.id}.weighted_hall_m3_per_c"] = signed[:, i]
    return output


def fermi_energy_in_gap(composition: BandComposition) -> bool:
    """Whether a mixed composition's E_F fills no band at T = 0, edges included.

    Every such E_F gives the same zero excess D, so μ(T) and every curve are the same throughout
    the gap (as DPB's `fermi_energy_in_gap`): with the other parameters fixed, transport cannot
    tell these Fermi energies apart. A one-type composition always fills a band, or has no
    carriers and no result.
    """
    filling = composition.signs * (composition.fermi_energy_k - composition.edges_k)
    return bool(composition.mixed and np.all(filling <= 0.0))


def near_coincident_edges(
    composition: BandComposition, energy_scale_k: float
) -> tuple[tuple[str, str, float], ...]:
    """Every pair of bands, with |ΔE| in K, when all bands are of one type within `energy_scale_k`.

    When all bands are of one type and share one edge, with one mechanism (or equal crossover
    ratios), every band has the same η: S then cannot tell their masses and weights apart, and with
    Hall, a common mass rescale and the amplitude remove what (Mⱼ, bⱼ) changes (TDD §6.1). Near
    that case the directions are close to flat, so these pairs are a caution, not a finding. A
    coincident pair beside a band at another edge or of the other type is not flagged (decided
    2026-12-01): the pair still enters μ(T) through its summed DOS and weight. The result is empty
    unless every band is of one type and the edges span less than `energy_scale_k`. A caller passes
    the scale it resolves energies on, such as the highest measured temperature, which
    identifiability also uses as its energy floor.
    """
    if not (isfinite(energy_scale_k) and energy_scale_k > 0):
        raise ValueError("The energy scale must be finite and positive")
    bands = composition.bands
    edges = composition.edges_k
    if len(bands) < 2 or composition.mixed or float(np.ptp(edges)) >= energy_scale_k:
        return ()
    return tuple(
        (first.id, second.id, abs(second.edge_offset_k - first.edge_offset_k))
        for i, first in enumerate(bands)
        for second in bands[i + 1 :]
    )

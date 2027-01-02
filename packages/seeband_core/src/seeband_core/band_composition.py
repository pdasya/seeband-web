"""One to three explicit parabolic bands, or one Kane band among them, at a fixed n − p.

Core units: energies E/k_B in K, masses in m_e, SI elsewhere.

- Band 1 is the reference: edge 0 K, mass ratio M₁ = 1, weight b₁ = 1. Band i has a type (VB or
  CB), a signed edge offset Eᵢ − E₁, a positive single-valley mass mᵢ = m₁Mᵢ and a positive integer
  valley count Nᵢ excluding spin. sᵢ = +1 for CB and −1 for VB; qᵢ = −sᵢe.
- One level, relative to edge 1, fixes the excess D = n − p: E_F through the states filled at
  T = 0, or μ at 300 K through the populations it gives there. One chemical potential μ(T)
  solves Σᵢ sᵢCᵢ(T, μ) = D at every temperature, and ηᵢ = sᵢ(μ − Eᵢ)/T.
- Band 2's edge may move with temperature by a held slope, Eᵢ(T) = Eᵢ(300 K) + (α/k_B)(T − 300 K),
  for a filling by μ at 300 K or by D itself. D, the masses and E_K do not change with T. Every
  curve at T is then that of constant edges Eᵢ(T) at the same D.
- σᵢ = a(T)·(Nᵢ/N₁)(bᵢ/Mᵢ)·F_λ(ηᵢ), with a(T) = A (acPh), F·T (dis) or A(T/300 K)³ (ionized).
  The weight (Nᵢ/N₁)bᵢ/Mᵢ is an empirical relative channel factor, not a measured conductivity
  ratio (TDD §4, §11).
- With acPh + dis, band i also carries T/(T + 300 K·rᵢ), rᵢ = τ_ac,ᵢ/τ_dis,ᵢ at 300 K, in the
  modes with ρ. With `structural_s_only`, S-only follows the desktop structural sum
  gᵢ = (Nᵢ/N₁)F₀(ηᵢ)/Mᵢ and ignores bᵢ and rᵢ (TDD §14); `tpb` and `kpb` turn it off.
- With a single mechanism, S-only uses the researcher's bᵢ (default 1), which stay fixed.
- S = ΣwᵢSᵢ, R_H = Σwᵢ²R_H,ᵢ and L = ΣwᵢLᵢ with wᵢ = σᵢ/Σσⱼ. The bipolar part Σwᵢ(Sᵢ − S)² is
  reported separately.

A Kane band (`kane_gap_ev` > 0) has E(1 + E/E_K) = ħ²k²/2mᵢ and the acoustic rate of `kane_band`
(Lin and Liu 2022, K = Ξ_v/Ξ_c = 1), acoustic phonons only. Its density is
Cᵢ = Gᵢ(k_BT)^{3/2}·(2/3)V(ηᵢ, εᵢ), εᵢ = T/E_K, and its channel 3J₀(ηᵢ, εᵢ) replaces F₀(ηᵢ), which
it equals as E_K → ∞. Its weight is the same constant (Nᵢ/N₁)bᵢ/Mᵢ, b = (Ξ₁/Ξᵢ)², as in multiband
models with fixed masses and gap (Chasapis et al., PRB 91, 085207 (2015)). On p-PbSe no constant
weight reproduced the high-temperature Hall downturn (#284).

Ionized impurities use the #247 weight for every band, checked for three bands against an
independent three-channel Boltzmann calculation (TDD §11, `tests/test_three_band_ionized.py`).
"""

import contextlib
import contextvars
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from math import exp, gamma, isfinite, lgamma, log, pi, sqrt
from typing import Literal

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from seeband_core import fermi_integrals, fermi_tables, kane_band
from seeband_core import grain_boundary as gb
from seeband_core import math_module as mm
from seeband_core.charge_kernels import newton_balance
from seeband_core.fermi_integrals import scaled_fermi_integrals
from seeband_core.fermi_tables import fast_scaled_fermi_integrals
from seeband_core.lane_roots import brentq_lanes
from seeband_core.model_interface import REFERENCE_TEMPERATURE_K
from seeband_core.transport import SCATTERING_LAWS, band_transport, fast_band_transport

BandType = Literal["vb", "cb"]
CompositionFitMode = Literal["s", "s_rho", "s_rho_hall"]
COMPOSITION_FIT_MODES: tuple[CompositionFitMode, ...] = ("s", "s_rho", "s_rho_hall")
COMPOSITION_SCATTERING = ("acPh", "dis", "acPhDis", "ionized", *gb.GB_SCATTERING)
MAX_BANDS = 3
# Largest normalized charge residual accepted at a root, as in the explicit two-band solver.
CHARGE_TOLERANCE = 1e-12
_LOG_TINY = log(np.finfo(float).tiny)
_SIGN = {"vb": -1, "cb": 1}


class UnsupportedCompositionError(ValueError):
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
    # The Kane gap E_K in eV of a Kane band; 0 is a parabolic band.
    kane_gap_ev: float = 0.0
    # α/k_B, by which the edge moves from its value at 300 K, in K per K.
    edge_slope_k_per_k: float = 0.0

    @property
    def sign(self) -> int:
        return _SIGN[self.type]

    @property
    def kane(self) -> bool:
        return self.kane_gap_ev > 0

    @property
    def kane_gap_k(self) -> float:
        return self.kane_gap_ev * kane_band.KANE_GAP_K_PER_EV


def _check_band(band: ParabolicBand) -> None:
    if band.type not in _SIGN:
        raise ValueError(f"Band {band.id} has an unknown type {band.type!r}")
    valleys = band.valleys
    if isinstance(valleys, bool) or not isinstance(valleys, (int, np.integer)):
        raise ValueError(f"Band {band.id} needs an integer valley count")
    if valleys < 1:
        raise ValueError(f"Band {band.id} needs a positive valley count")
    if not isfinite(band.edge_offset_k):
        raise ValueError(f"Band {band.id} needs a finite edge offset")
    if not isfinite(band.edge_slope_k_per_k):
        raise ValueError(f"Band {band.id} needs a finite edge slope")
    if not (isfinite(band.mass_ratio) and band.mass_ratio > 0):
        raise ValueError(f"Band {band.id} needs a finite positive mass ratio")
    if not (isfinite(band.relative_weight) and band.relative_weight >= 0):
        raise ValueError(f"Band {band.id} needs a finite nonnegative relative weight")
    if not (isfinite(band.crossover_ratio) and band.crossover_ratio >= 0):
        raise ValueError(f"Band {band.id} needs a finite nonnegative crossover ratio")
    if not (isfinite(band.kane_gap_ev) and band.kane_gap_ev >= 0):
        raise ValueError(f"Band {band.id} needs a finite Kane gap, or 0 if parabolic")


@dataclass(frozen=True)
class BandComposition:
    bands: tuple[ParabolicBand, ...]
    # The 0 K Fermi energy; None where `mu_300_k` or `excess_per_m3` sets the filling.
    fermi_energy_k: float | None
    reference_mass_me: float
    # Grain boundaries (acPhGB, acPhDisGB): G = μ₀/μ_GB of band 1 at 300 K, and E_b in K. They set
    # only the transport sums, as the crossovers do, so μ(T) does not depend on them.
    gb_ratio: float = 0.0
    gb_barrier_k: float = 0.0
    # μ at 300 K, in place of the Fermi energy.
    mu_300_k: float | None = None
    # n − p in m⁻³, in place of either level.
    excess_per_m3: float | None = None

    def _check_filling(self) -> None:
        given = (self.fermi_energy_k, self.mu_300_k, self.excess_per_m3)
        if sum(value is not None for value in given) != 1:
            raise ValueError(
                "Give either the Fermi energy or the chemical potential at 300 K, or n − p instead"
            )
        if self.excess_per_m3 is not None:
            if not isfinite(self.excess_per_m3):
                raise ValueError("The carrier excess n − p must be finite")
        elif not isfinite(self.level_k):
            raise ValueError(
                "The Fermi energy must be finite"
                if self.mu_300_k is None
                else "The chemical potential at 300 K must be finite"
            )
        if self.sloped and self.fermi_energy_k is not None:
            # E_F is measured from the edges at 0 K, where a linear law does not hold.
            raise ValueError(
                "A band offset slope needs the chemical potential at 300 K or n − p, not E_F(0)"
            )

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
            _check_band(band)
        if sum(band.kane for band in bands) > 1:
            raise UnsupportedCompositionError(
                "A composition has at most one Kane band", code="kane_band_count"
            )
        first = bands[0]
        if first.edge_offset_k != 0 or first.mass_ratio != 1 or first.relative_weight != 1:
            raise ValueError("Band 1 is the reference: offset 0 K, mass ratio 1 and weight 1")
        if first.edge_slope_k_per_k != 0:
            raise ValueError("Band 1 is the reference: its edge does not move")
        self._check_filling()
        if not (isfinite(self.reference_mass_me) and self.reference_mass_me > 0):
            raise ValueError("The reference mass must be finite and positive")
        gb.check_parameters(self.gb_ratio, self.gb_barrier_k)

    @property
    def level_k(self) -> float:
        """The level that sets the filling: the 0 K Fermi energy or μ at 300 K."""
        level = self.fermi_energy_k if self.mu_300_k is None else self.mu_300_k
        assert level is not None
        return level

    @property
    def signs(self) -> np.ndarray:
        return np.array([band.sign for band in self.bands], dtype=float)

    @property
    def edges_k(self) -> np.ndarray:
        """The band edges, at 300 K where one moves with temperature (`edges_at`)."""
        return np.array([band.edge_offset_k for band in self.bands], dtype=float)

    @property
    def sloped(self) -> bool:
        return any(band.edge_slope_k_per_k != 0 for band in self.bands)

    def edges_at(self, temperatures_k: np.ndarray) -> np.ndarray:
        """The band edges in K, one row per temperature."""
        slopes = np.array([band.edge_slope_k_per_k for band in self.bands])
        shift = np.asarray(temperatures_k, dtype=float) - REFERENCE_TEMPERATURE_K
        return np.asarray(self.edges_k + shift[:, None] * slopes)

    @property
    def masses_me(self) -> np.ndarray:
        return self.reference_mass_me * np.array([band.mass_ratio for band in self.bands])

    @property
    def valleys(self) -> np.ndarray:
        return np.array([band.valleys for band in self.bands], dtype=float)

    @property
    def mixed(self) -> bool:
        return len({band.type for band in self.bands}) == 2

    @property
    def kane_gaps_k(self) -> np.ndarray:
        """Each band's Kane gap in K, 0 for a parabolic band."""
        return np.array([band.kane_gap_k for band in self.bands], dtype=float)


@dataclass(frozen=True)
class ChemicalPotentials:
    """μ(T) in K, each band's μ − Eᵢ in K and each band's carrier density Cᵢ ≥ 0 in m⁻³."""

    mu_k: np.ndarray
    offsets_k: np.ndarray
    populations_per_m3: np.ndarray
    excess_per_m3: float


def potential_key(composition: BandComposition) -> tuple[object, ...]:
    """What μ(T) depends on: each band's type, valleys, edge with its slope and mass, the filling
    and m₁.

    The relative weights and crossovers set only the transport sums, so compositions with the same
    key have the same `chemical_potentials` to the bit, at the same temperatures.
    """
    return (
        tuple(
            (b.type, b.valleys, b.edge_offset_k, b.mass_ratio, b.kane_gap_ev, b.edge_slope_k_per_k)
            for b in composition.bands
        ),
        composition.fermi_energy_k,
        composition.mu_300_k,
        composition.excess_per_m3,
        composition.reference_mass_me,
    )


def check_supported(composition: BandComposition, scattering: str, fit_mode: str) -> None:
    if fit_mode not in COMPOSITION_FIT_MODES:
        raise UnsupportedCompositionError(f"Unknown fit mode {fit_mode!r}", code="fit_mode")
    if scattering not in COMPOSITION_SCATTERING:
        raise UnsupportedCompositionError(
            f"Unknown scattering {scattering!r}", code="scattering_unknown"
        )
    if gb.base_scattering(scattering) != "acPh" and any(band.kane for band in composition.bands):
        raise UnsupportedCompositionError(
            "A Kane band has acoustic-phonon scattering only, with or without grain boundaries",
            code="kane_scattering",
        )


def _log_prefactors(composition: BandComposition) -> np.ndarray:
    # Spin-2 DOS: C_i = exp(prefactor_i) T^1.5 F_1/2(eta_i), energies in K, density in m^-3.
    masses = composition.masses_me
    return np.log(composition.valleys / (2 * pi**2)) + 1.5 * np.log(
        2 * masses * mm.me * mm.kB / mm.hbar**2
    )


def zero_temperature_excess(composition: BandComposition) -> float:
    """The signed excess D = n − p in m⁻³ of the filled states at E_F and T = 0."""
    if composition.fermi_energy_k is None:
        raise ValueError("The composition has no Fermi energy")
    return _filled_excess(composition, composition.fermi_energy_k)


def _filled_excess(composition: BandComposition, level_k: float) -> float:
    """n − p in m⁻³ of the states filled up to `level_k` at T = 0."""
    signs, edges = composition.signs, composition.edges_k
    log_prefactors = _log_prefactors(composition)
    filling = np.maximum(signs * (level_k - edges), 0.0)
    gaps = composition.kane_gaps_k
    # A Kane band holds (2/3)G·[E(1 + E/E_K)]^{3/2} below E, a parabolic one (2/3)G·E^{3/2}.
    kane_filling = filling * (
        1.0 + np.divide(filling, gaps, out=np.zeros_like(gaps), where=gaps > 0)
    )
    populations = np.exp(log_prefactors) * (2 / 3) * kane_filling**1.5
    result = float(np.dot(signs, populations))
    if not isfinite(result):
        raise ValueError("Zero-temperature density overflow")
    return _resolved_excess(composition, result, populations, log_prefactors)


def _resolved_excess(
    composition: BandComposition, excess: float, populations: np.ndarray, logs: np.ndarray
) -> float:
    """`excess`, or 0 where it is only the rounding of its `populations`, taken from `logs`."""
    signs = composition.signs
    electrons, holes = populations[signs > 0].sum(), populations[signs < 0].sum()
    if composition.mixed and electrons > 0 and holes > 0:
        # At exact compensation the logarithms have already rounded before the subtraction. Treat
        # only a difference at their arithmetic resolution as zero.
        precision = np.spacing(max(1.0, float(np.abs(logs).max())))
        if abs(excess) <= 4 * precision * populations.max():
            return 0.0
    return excess


def net_excess(composition: BandComposition) -> float:
    """The signed excess D = n − p in m⁻³ that the filling gives, the same at every temperature."""
    if composition.excess_per_m3 is not None:
        return composition.excess_per_m3
    if composition.mu_300_k is None:
        return zero_temperature_excess(composition)
    return excess_at_potential(composition, composition.mu_300_k, REFERENCE_TEMPERATURE_K)


def excess_at_potential(composition: BandComposition, mu_k: float, temperature_k: float) -> float:
    """n − p in m⁻³ that the bands hold with the chemical potential `mu_k`, in K from edge 1, at
    `temperature_k`, whatever their own filling."""
    t = np.array([temperature_k])
    solver = ChargeBalance(composition, t, _log_prefactors(composition), 0.0, -np.inf, False, mu_k)
    offsets = mu_k - composition.edges_at(t)[0]
    logs = solver.log_populations(offsets[None, :], np.array([0]))[0]
    with np.errstate(over="ignore"):
        populations = np.exp(logs)
    result = float(np.dot(composition.signs, populations))
    if not isfinite(result):
        raise ValueError(f"Density overflow at {temperature_k:g} K")
    return _resolved_excess(composition, result, populations, logs)


def compensated_potential(composition: BandComposition) -> float:
    """The μ at 300 K, in K from edge 1, that gives bands of both types n = p."""
    if not composition.mixed:
        raise ValueError("Bands of one type are never compensated")

    def charge(level_k: float) -> float:
        excess = excess_at_potential(composition, level_k, REFERENCE_TEMPERATURE_K)
        # Populations span many decades; the small power keeps their difference well scaled.
        return float(np.sign(excess) * abs(excess) ** 0.1)

    # Beyond every edge one type outnumbers the other, but for a much heavier band of it.
    low, high = float(composition.edges_k.min()), float(composition.edges_k.max())
    width = REFERENCE_TEMPERATURE_K
    for _ in range(128):
        if charge(low - width) <= 0 <= charge(high + width):
            break
        width *= 2
    else:
        raise mm.ChemicalPotentialError(REFERENCE_TEMPERATURE_K, "compensation bracket failed")
    return float(brentq(charge, low - width, high + width, xtol=1e-6, rtol=1e-12))


def _filling_of_one_band(composition: BandComposition, band: int, density: float) -> float:
    """How far, in K, the states of one band are filled at T = 0 by `density` in m⁻³ alone."""
    log_full = float(_log_prefactors(composition)[band]) + log(2 / 3)
    reduced = exp((log(density) - log_full) * 2 / 3)
    gap = float(composition.kane_gaps_k[band])
    # E(1 + E/E_K) = reduced; a parabolic band is E = reduced.
    return 2 * reduced / (1 + sqrt(1 + 4 * reduced / gap)) if gap > 0 else reduced


def zero_kelvin_potential(composition: BandComposition) -> float:
    """μ at T → 0, in K from edge 1, of the composition's n − p: its 0 K Fermi energy. Where a
    whole gap gives n = p, its middle, which μ tends to. Edges that move with temperature are not
    known at 0 K."""
    if composition.sloped:
        raise ValueError("Bands with an offset slope have no known edges at 0 K")
    signs, edges = composition.signs, composition.edges_k
    excess = net_excess(composition)
    if excess == 0 and composition.mixed:
        top, bottom = float(edges[signs < 0].max()), float(edges[signs > 0].min())
        if bottom >= top:
            return (top + bottom) / 2
    elif excess == 0 or not (signs * excess > 0).any():
        raise ValueError("These bands hold no such carriers at 0 K")
    if excess != 0:
        # The band of this carrier type nearest the gap fills first, and often alone; its level is
        # then exact, however few the carriers.
        side = 1.0 if excess > 0 else -1.0
        own = np.flatnonzero(signs == side)
        first = int(own[np.argmin(side * edges[own])])
        level = float(edges[first]) + side * _filling_of_one_band(composition, first, abs(excess))
        others = np.arange(len(edges)) != first
        if (signs[others] * (level - edges[others]) <= 0).all():
            return level

    def balance(level_k: float) -> float:
        # The 2/3 power makes it nearly linear in the level.
        difference = _filled_excess(composition, level_k) - excess
        return float(np.sign(difference) * abs(difference) ** (2 / 3))

    width = 1.0
    low, high = float(edges.min()), float(edges.max())
    for _ in range(128):
        if balance(low - width) <= 0 <= balance(high + width):
            break
        width *= 2
    else:
        raise mm.ChemicalPotentialError(0.0, "zero-temperature composition bracket failed")
    return float(brentq(balance, low - width, high + width, xtol=1e-11, rtol=1e-15, maxiter=1000))


def chemical_potentials(
    composition: BandComposition,
    temperatures_k: Sequence[float] | np.ndarray,
    *,
    fast: bool = False,
    guess_k: np.ndarray | None = None,
) -> ChemicalPotentials:
    """Solve the charge balance at each temperature for the excess fixed by the filling.

    The balance is strictly increasing in μ, so a finite root is unique. A single-polarity
    composition with no filled states has none; that is a model-domain error, not a numerical one.
    """
    t = np.asarray(temperatures_k, dtype=float)
    if t.ndim != 1 or not np.isfinite(t).all() or (t <= 0).any():
        raise mm.ChemicalPotentialError(
            None, "temperatures must be finite positive one-dimensional"
        )
    signs, edges = composition.signs, composition.edges_k
    excess = net_excess(composition)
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
        center = 0.0 if composition.excess_per_m3 is not None else composition.level_k
    if composition.sloped and t.size:
        return _sloped_potentials(
            composition, t, prefactors, excess, target_log, center, fast=fast, guess_k=guess_k
        )
    solver = ChargeBalance(composition, t, prefactors, excess, target_log, intrinsic, center)
    if fast:
        solved = solver.solve_newton(guess_k)
        if solved is not None:
            return solved
    return solver.solve()


def _sloped_potentials(
    composition: BandComposition,
    t: np.ndarray,
    prefactors: np.ndarray,
    excess: float,
    target_log: float,
    level_k: float,
    *,
    fast: bool,
    guess_k: np.ndarray | None,
) -> ChemicalPotentials:
    """`chemical_potentials` of edges that move with temperature: the exact solve takes one set of
    edges, so it solves each temperature alone."""
    signs, rows = composition.signs, composition.edges_at(t)
    intrinsic = excess == 0
    centers = (
        (rows[:, signs < 0].max(axis=1) + rows[:, signs > 0].min(axis=1)) / 2
        if intrinsic
        else np.full(len(t), level_k)
    )
    if fast:
        solver = ChargeBalance(
            composition, t, prefactors, excess, target_log, intrinsic, centers, rows
        )
        solved = solver.solve_newton(guess_k)
        if solved is not None:
            return solved
    parts = [
        ChargeBalance(
            composition,
            t[i : i + 1],
            prefactors,
            excess,
            target_log,
            intrinsic,
            float(centers[i]),
            rows[i],
        ).solve()
        for i in range(len(t))
    ]
    return ChemicalPotentials(
        np.concatenate([part.mu_k for part in parts]),
        np.concatenate([part.offsets_k for part in parts]),
        np.concatenate([part.populations_per_m3 for part in parts]),
        excess,
    )


# μ(T) solved within the current `reuse_composition_potentials` scope, or None outside one.
_REUSED_POTENTIALS: contextvars.ContextVar[dict[tuple[object, ...], ChemicalPotentials] | None] = (
    contextvars.ContextVar("reused_composition_potentials", default=None)
)
_REUSED_POTENTIALS_LIMIT = 32


@contextlib.contextmanager
def reuse_composition_potentials() -> Iterator[None]:
    """Solve μ(T) once for each temperature array and `potential_key` within this scope.

    The parts of one curve, such as σ and S of a power factor, need the same μ(T). The scope drops
    the roots as it ends, so nothing outlives one calculation. A nested scope uses the outer one's.
    """
    if _REUSED_POTENTIALS.get() is not None:
        yield
        return
    token = _REUSED_POTENTIALS.set({})
    try:
        yield
    finally:
        _REUSED_POTENTIALS.reset(token)


def _exact(value: object) -> tuple[str, bytes]:
    # Type and bits, not the float: -0.0 and 0.0, or a float32 and its float64, stay apart.
    return type(value).__qualname__, np.float64(value).tobytes()  # type: ignore[arg-type]


def _exact_potential_key(composition: BandComposition, t: np.ndarray) -> tuple[object, ...]:
    """`potential_key` with each number as its type and bits, and the temperatures' bytes."""
    bands = tuple(
        (
            b.type,
            _exact(b.valleys),
            _exact(b.edge_offset_k),
            _exact(b.mass_ratio),
            _exact(b.kane_gap_ev),
            _exact(b.edge_slope_k_per_k),
        )
        for b in composition.bands
    )
    level = composition.excess_per_m3
    return (
        bands,
        composition.mu_300_k is None,
        level is None,
        _exact(composition.level_k if level is None else level),
        _exact(composition.reference_mass_me),
        t.shape,
        t.tobytes(),
    )


def _scoped_chemical_potentials(composition: BandComposition, t: np.ndarray) -> ChemicalPotentials:
    """`chemical_potentials(composition, t)`, solved once per key within a reuse scope.

    The solve is deterministic in these inputs, so a kept result is the fresh one to the bit. Only
    a solve that succeeds is kept, so one that fails raises again each time, as before.
    """
    kept = _REUSED_POTENTIALS.get()
    if kept is None:
        return chemical_potentials(composition, t)
    key = _exact_potential_key(composition, t)
    found = kept.get(key)
    if found is None:
        found = chemical_potentials(composition, t)
        if len(kept) >= _REUSED_POTENTIALS_LIMIT:
            del kept[next(iter(kept))]
        kept[key] = found
    # Copies, so that a caller changing its array cannot change another's.
    return ChemicalPotentials(
        found.mu_k.copy(),
        found.offsets_k.copy(),
        found.populations_per_m3.copy(),
        found.excess_per_m3,
    )


def _min_zero(values: np.ndarray) -> np.ndarray:
    """min(value, 0.0) for each value, as Python's `min` takes it, NaN and -0.0 included."""
    return np.where(0.0 < values, 0.0, values)


def log_fhalf_array(eta: np.ndarray) -> np.ndarray:
    """log F_1/2(η) at each η: min(η, 0) + log of the scaled integral, or η + lgamma(1.5).

    Below −36 the omitted Fermi-Dirac correction is under exp(−36)/2^1.5 < 1e-16, relative.
    """
    flat = eta.ravel()
    result = flat + lgamma(1.5)
    rest = ~(flat < -36)
    if rest.any():
        values = flat[rest]
        integrals = scaled_fermi_integrals(0.5, values)
        # math.log, not numpy's, whose log can differ in the last bit from the scalar solve's.
        result[rest] = _min_zero(values) + np.array([log(value) for value in integrals])
    return result.reshape(eta.shape)


def logsumexp_rows(a: np.ndarray) -> np.ndarray:
    """`scipy.special.logsumexp(a, axis=1)` to the last bit, without its per-call overhead.

    The same operations as SciPy's real, unweighted path: the largest term is taken out of the
    sum, and a non-finite result falls back to log Σ exp. Most of the solve's time went into the
    generic wrapper on rows of two or three terms.
    """
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        direct = np.log(np.sum(np.exp(a), axis=1, keepdims=True))
        largest = np.max(a, axis=1, keepdims=True)
        at_largest = a == largest
        count = np.sum(at_largest.astype(float), axis=1, keepdims=True, dtype=float)
        rest = np.sum(np.exp(np.where(at_largest, -np.inf, a) - largest), axis=1, keepdims=True)
        rest = np.where(rest == 0, rest, rest / count)
        sign = np.sign(rest + 1) * np.sign(count)
        rest = np.where(rest < -1, -rest - 2, rest)
        out = np.log1p(rest) + np.log(np.abs(count)) + largest
        out[sign < 0] = np.nan
    return np.asarray(np.where(np.isfinite(out), out, direct)[:, 0], dtype=float)


def less_than(first: tuple[np.ndarray, ...], second: tuple[np.ndarray, ...]) -> np.ndarray:
    result = np.zeros(first[0].shape, dtype=bool)
    equal = np.ones(first[0].shape, dtype=bool)
    for a, b in zip(first, second, strict=True):
        result |= equal & (a < b)
        equal &= a == b
    return result


@dataclass
class _Solved:
    lanes: np.ndarray
    residual: np.ndarray
    offsets: np.ndarray
    root: np.ndarray
    unrepresentable: np.ndarray


def _fermi_rules(order: float) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    """The edge and negative-η rules of `fermi_integrals` for one order, each a pair of arrays."""
    return fermi_integrals._edge_rule(order), fermi_integrals._negative_rule(order)


# Newton steps `solve_newton` takes past the charge tolerance (see there).
_POLISH_STEPS = 2


class ChargeBalance:
    """The charge balance at many temperatures, solved for μ at each at once.

    Each temperature keeps its own brackets and Brent iterations, as a solve of that temperature
    alone does, and gets the same root to the last bit. Only the loop over the temperatures runs
    in numpy. The error of the first failing temperature, in the caller's order, is raised.
    """

    def __init__(
        self,
        composition: BandComposition,
        temperatures: np.ndarray,
        prefactors: np.ndarray,
        excess: float,
        target_log: float,
        intrinsic: bool,
        center: float | np.ndarray,
        edges_k: np.ndarray | None = None,
    ) -> None:
        self.composition = composition
        self.temperatures = temperatures
        self.signs = composition.signs
        self.edges = composition.edges_k if edges_k is None else edges_k
        self.prefactors = prefactors
        self.log_temperature = 1.5 * np.array([log(float(value)) for value in temperatures])
        self.excess = excess
        self.target_log = target_log
        self.intrinsic = intrinsic
        self.center = center
        self.failures: dict[int, Exception] = {}
        self.gaps = composition.kane_gaps_k
        self.kane = [int(i) for i in np.flatnonzero(self.gaps > 0)]

    def log_populations(self, offsets: np.ndarray, lanes: np.ndarray) -> np.ndarray:
        eta = self.signs * offsets / self.temperatures[lanes, None]
        logs = (self.prefactors + self.log_temperature[lanes, None]) + log_fhalf_array(eta)
        for i in self.kane:
            # (2/3)V(η, ε) in place of F_1/2(η).
            log_v, _ = kane_band.density_terms(eta[:, i], self.temperatures[lanes] / self.gaps[i])
            logs[:, i] = self.prefactors[i] + self.log_temperature[lanes] + log(2 / 3) + log_v
        return np.asarray(logs, dtype=float)

    def balance(self, offsets: np.ndarray, lanes: np.ndarray) -> np.ndarray:
        logs = self.log_populations(offsets, lanes)
        signs = self.signs
        if self.intrinsic:
            # (n − p)/(n + p) = tanh(log(n/p)/2), defined even where n and p underflow.
            log_n = logsumexp_rows(logs[:, signs > 0])
            log_p = logsumexp_rows(logs[:, signs < 0])
            return np.asarray(np.tanh((log_n - log_p) / 2), dtype=float)
        total = logsumexp_rows(logs)
        scale = np.where(self.target_log > total, self.target_log, total)
        target = np.array([exp(self.target_log - value) for value in scale])
        return np.asarray(
            np.vecdot(np.exp(logs - scale[:, None]), signs) - np.sign(self.excess) * target,
            dtype=float,
        )

    def solve_about(
        self, lanes: np.ndarray, origin: np.ndarray, width: np.ndarray, guess: np.ndarray
    ) -> tuple[_Solved, dict[int, Exception]]:
        """Solve for μ − origin at each temperature, so that every μ − Eᵢ comes from one rounding.

        Returns the solved temperatures and the error of each that failed, as `solve_about`
        of one temperature raises it.
        """
        edges = self.edges
        errors: dict[int, Exception] = {}

        def offsets_at(shift: np.ndarray, index: np.ndarray) -> np.ndarray:
            return np.asarray((origin[index, None] - edges) + shift[:, None], dtype=float)

        def shifted(shift: np.ndarray, index: np.ndarray) -> np.ndarray:
            return self.balance(offsets_at(shift, index), lanes[index])

        count = len(lanes)
        width = np.array(width, dtype=float)
        lower, upper = np.full(count, np.nan), np.full(count, np.nan)
        lower_value, upper_value = np.full(count, np.nan), np.full(count, np.nan)
        pending = np.arange(count)
        for _ in range(128):
            left = shifted(guess[pending] - width[pending], pending)
            # The upper end is evaluated only where the lower one is at most 0, as `a <= 0 <= b`.
            below = pending[left <= 0]
            right = shifted(guess[below] + width[below], below)
            found = below[0 <= right]
            lower[found], upper[found] = guess[found] - width[found], guess[found] + width[found]
            lower_value[found] = left[left <= 0][0 <= right]
            upper_value[found] = right[0 <= right]
            pending = np.setdiff1d(pending, found, assume_unique=True)
            if pending.size == 0:
                break
            width[pending] *= 2
        for index in pending:
            errors[int(index)] = mm.ChemicalPotentialError(
                float(self.temperatures[lanes[index]]), "composition density bracket failed"
            )

        bracketed = np.setdiff1d(np.arange(count), pending, assume_unique=True)
        roots = brentq_lanes(
            shifted,
            lower[bracketed],
            upper[bracketed],
            lower_value[bracketed],
            upper_value[bracketed],
            lanes=bracketed,
            xtol=np.nextafter(0.0, 1.0),
            rtol=4 * np.finfo(float).eps,
            maxiter=256,
        )
        for position, index in enumerate(bracketed):
            error = roots.error(position)
            if error is not None:
                errors[int(index)] = error
        solved = np.array([index not in errors for index in bracketed], dtype=bool)
        index = bracketed[solved]
        shift = roots.root[solved]
        below, above = np.nextafter(shift, -np.inf), np.nextafter(shift, np.inf)
        candidates = [shift, below, above]
        if self.intrinsic:
            candidates.append(self.center - origin[index])
        values = [shifted(candidate, index) for candidate in candidates]
        keys = [
            (np.abs(value), np.abs(origin[index] + candidate - self.center), candidate)
            for value, candidate in zip(values, candidates, strict=True)
        ]
        best_key = keys[0]
        for key in keys[1:]:
            better = less_than(key, best_key)
            best_key = tuple(
                np.where(better, new, old) for new, old in zip(key, best_key, strict=True)
            )
        residual, _, best = best_key
        unrepresentable = (residual > CHARGE_TOLERANCE) & (np.sign(values[1]) != np.sign(values[2]))
        return (
            _Solved(
                index, residual, offsets_at(best, index), origin[index] + best, unrepresentable
            ),
            errors,
        )

    def solve_newton(self, guess_k: np.ndarray | None) -> ChemicalPotentials | None:
        """μ(T) by safeguarded Newton steps to the same charge tolerance, or None.

        The balance is strictly increasing in μ, with d log nᵢ/dμ = sᵢ F₋½(ηᵢ) / (2 T F½(ηᵢ)).
        Each temperature keeps a bracket from the signs met and bisects when a step leaves it.
        None (any temperature unconverged, or a result `solve` would reject) means: use `solve`.
        Here the edges may hold one row, and the center one value, per temperature (a band offset
        slope); `solve` takes one set of edges for all of them.
        """
        t = self.temperatures
        count = len(t)
        if count == 0:
            return None
        lanes = np.arange(count)
        if guess_k is not None and guess_k.shape == t.shape and np.isfinite(guess_k).all():
            mu = np.array(guess_k, dtype=float)
        else:
            mu = np.full(count, self.center, dtype=float)
        # No floating-point warnings, as compiled code gives none: both loops behave alike when a
        # caller turns warnings into errors, and an overflow on the way to a root is expected.
        with np.errstate(all="ignore"):
            if not self._can_compile():
                return self._numpy_loop(mu, lanes)
            return self._checked_roots(mu, lanes) if self._compiled_loop(mu) else None

    def _can_compile(self) -> bool:
        # The intrinsic balance takes numpy's tanh, and Kane bands have a density of their own.
        # The compiled loop checks no bounds, so the shapes are checked here; numpy would
        # broadcast where they differ.
        count, bands = len(self.temperatures), np.shape(self.signs)
        return (
            not self.intrinsic
            and not self.kane
            and len(bands) == 1
            and bands[0] > 0
            and np.shape(self.prefactors) == bands
            and np.shape(self.log_temperature) == (count,)
            and np.shape(self.edges) in (bands, (count, bands[0]))
        )

    def _compiled_loop(self, mu: np.ndarray) -> bool:
        """The loop of `_numpy_loop` in compiled code (`charge_kernels`): True where that loop
        reaches its checks, with the roots in `mu`, and False where it returns None."""
        # Writable copies: numba types a read-only array, such as a broadcast, apart from a
        # writable one.
        t = np.array(self.temperatures, dtype=float, order="C")
        edges = np.array(
            np.broadcast_to(self.edges, (len(t), len(self.signs))), dtype=float, order="C"
        )
        half_edge, half_negative = _fermi_rules(0.5)
        minus_edge, minus_negative = _fermi_rules(-0.5)
        return bool(
            newton_balance(
                t,
                edges,
                np.array(self.signs, dtype=float, order="C"),
                np.array(self.prefactors, dtype=float, order="C"),
                np.array(self.log_temperature, dtype=float, order="C"),
                float(self.target_log),
                float(np.sign(self.excess)),
                mu,
                fermi_tables._table(0.5),
                fermi_tables._table(-0.5),
                fermi_tables._LOW,
                fermi_tables._HIGH,
                fermi_tables._DEGREE,
                gamma(1.5),
                half_edge[0],
                half_edge[1],
                half_negative[0],
                half_negative[1],
                gamma(0.5),
                minus_edge[0],
                minus_edge[1],
                minus_negative[0],
                minus_negative[1],
                fermi_integrals._UNIT_X,
                fermi_integrals._UNIT_W,
                fermi_integrals._WINDOW_X,
                fermi_integrals._WINDOW_W,
                lgamma(1.5),
                CHARGE_TOLERANCE,
                _POLISH_STEPS,
            )
        )

    def _numpy_loop(self, mu: np.ndarray, lanes: np.ndarray) -> ChemicalPotentials | None:  # noqa: C901, PLR0912 - one Newton loop; splitting it would reorder floating-point steps
        t, edges, signs = self.temperatures, self.edges, self.signs
        count = len(t)
        lower, upper = np.full(count, -np.inf), np.full(count, np.inf)
        done = np.zeros(count, dtype=bool)
        polish = np.zeros(count, dtype=int)
        positive, negative = signs > 0, signs < 0
        logs = np.zeros((count, len(signs)))
        for _ in range(80):
            offsets = mu[:, None] - edges
            eta = signs * offsets / t[:, None]
            flat = eta.ravel()
            half = fast_scaled_fermi_integrals(0.5, flat)
            ratio = (fast_scaled_fermi_integrals(-0.5, flat) / half).reshape(eta.shape)
            log_half = np.where(
                flat < -36, flat + lgamma(1.5), np.minimum(flat, 0.0) + np.log(half)
            ).reshape(eta.shape)
            logs = (self.prefactors + self.log_temperature[:, None]) + log_half
            slope = 0.5 * ratio / t[:, None]
            for i in self.kane:
                log_v, dlog_v = kane_band.density_terms(eta[:, i], t / self.gaps[i])
                logs[:, i] = self.prefactors[i] + self.log_temperature + log(2 / 3) + log_v
                slope[:, i] = dlog_v / t
            if self.intrinsic:
                log_n = logsumexp_rows(logs[:, positive])
                log_p = logsumexp_rows(logs[:, negative])
                h = log_n - log_p
                value = np.tanh(h / 2)
                wn = np.exp(logs[:, positive] - log_n[:, None])
                wp = np.exp(logs[:, negative] - log_p[:, None])
                dh = np.sum(wn * slope[:, positive], axis=1) + np.sum(
                    wp * slope[:, negative], axis=1
                )
                step = -h / dh
            else:
                total = logsumexp_rows(logs)
                scale = np.where(self.target_log > total, self.target_log, total)
                weights = np.exp(logs - scale[:, None])
                target = np.exp(self.target_log - scale)
                value = weights @ signs - np.sign(self.excess) * target
                step = -value / np.sum(weights * slope, axis=1)
            if not (np.isfinite(value).all() and np.isfinite(step).all()):
                return None
            # Two Newton steps past the tolerance take each root to rounding, so that it no longer
            # depends on the guess: a fit's finite differences then see the model, not its history.
            converged = np.abs(value) <= CHARGE_TOLERANCE / 4
            done = converged & (polish >= _POLISH_STEPS)
            if done.all():
                break
            polish = np.where(converged, polish + 1, polish)
            lower = np.where(value < 0, np.maximum(lower, mu), lower)
            upper = np.where(value > 0, np.minimum(upper, mu), upper)
            step = np.clip(step, -20 * t, 20 * t)
            new = mu + step
            outside = ~((new > lower) & (new < upper))
            both = np.isfinite(lower) & np.isfinite(upper)
            with np.errstate(invalid="ignore"):
                middle = 0.5 * (lower + upper)
            new = np.where(outside & both & ~converged, middle, new)
            # A converged lane only polishes inside its bracket; a step onto an end keeps it put.
            new = np.where(converged & outside, mu, new)
            stuck = both & (upper - lower <= 4 * np.spacing(np.abs(mu) + t))
            if (stuck & ~converged).any():
                return None
            mu = np.where(done | (stuck & converged), mu, new)
        if not done.all():
            return None
        return self._checked_roots(mu, lanes)

    def _checked_roots(self, mu: np.ndarray, lanes: np.ndarray) -> ChemicalPotentials | None:
        """The roots in `mu`, or None where the exact populations miss the charge tolerance."""
        offsets = mu[:, None] - self.edges
        logs = self.log_populations(offsets, lanes)
        with np.errstate(over="ignore", under="ignore"):
            populations = np.exp(logs)
        if not self.intrinsic and (logsumexp_rows(logs) < _LOG_TINY).any():
            return None
        if not np.isfinite(populations).all():
            return None
        # The steps used tabulated F_1/2; check the balance with the exact populations, so a
        # table error can never pass a root outside the tolerance `solve` guarantees.
        if self.intrinsic:
            # n and p may both underflow in a wide gap: compare them in logs, as `solve` does,
            # since (n − p)/(n + p) is then 0/0.
            residual = np.abs(self.balance(offsets, lanes))
        else:
            total = populations @ self.signs
            residual = np.abs(total - self.excess) / np.maximum(
                populations.sum(axis=1), abs(self.excess)
            )
        if not (residual <= CHARGE_TOLERANCE).all():
            return None
        return ChemicalPotentials(mu, offsets, populations, self.excess)

    def solve(self) -> ChemicalPotentials:
        t, edges, center = self.temperatures, self.edges, self.center
        count, bands = len(t), len(self.edges)
        if count == 0:
            return ChemicalPotentials(
                np.zeros(0), np.zeros((0, bands)), np.zeros((0, bands)), self.excess
            )
        lanes = np.arange(count)
        span = float(np.ptp(np.append(edges, center)))
        width = np.maximum(np.maximum(1.0, t), span)
        first, errors = self.solve_about(lanes, np.full(count, center), width, np.zeros(count))
        self.failures.update(errors)
        residual, root = first.residual, first.root
        offsets, unrepresentable = first.offsets, first.unrepresentable
        solved = first.lanes

        edge = edges[np.argmin(np.abs(root[:, None] - edges), axis=1)]
        if not self.intrinsic:
            closer = np.flatnonzero(np.abs(root - edge) < np.abs(root - center))
            if closer.size:
                # A few kelvin from a distant edge, one float of absolute μ can move a population
                # by more than the tolerance; μ − Eⱼ resolves it there.
                near, _ = self.solve_about(
                    solved[closer],
                    edge[closer],
                    4 * np.spacing(np.maximum(np.abs(root[closer]), np.abs(edge[closer]))),
                    root[closer] - edge[closer],
                )
                for k, local in enumerate(near.lanes):
                    target = closer[local]
                    if near.residual[k] <= residual[target]:
                        residual[target] = near.residual[k]
                        offsets[target] = near.offsets[k]
                        root[target] = near.root[k]
                        unrepresentable[target] = near.unrepresentable[k]

        logs = self.log_populations(offsets, solved)
        with np.errstate(over="ignore", under="ignore"):
            populations = np.exp(logs)
        underflow = (
            np.zeros(len(solved), dtype=bool)
            if self.intrinsic
            else logsumexp_rows(logs) < _LOG_TINY
        )
        for k, lane in enumerate(solved):
            temperature = float(t[lane])
            value = float(residual[k])
            if value > CHARGE_TOLERANCE or not isfinite(root[k]) or underflow[k]:
                self.failures[int(lane)] = mm.ChemicalPotentialError(
                    temperature,
                    "no representable chemical potential meets the density tolerance"
                    if unrepresentable[k] and isfinite(value)
                    else "composition density precision cannot be certified",
                    value,
                )
            elif not np.isfinite(populations[k]).all():
                self.failures[int(lane)] = mm.ChemicalPotentialError(
                    temperature, "composition density overflow", value
                )
        if self.failures:
            raise self.failures[min(self.failures)]
        order = np.argsort(solved)
        return ChemicalPotentials(
            np.asarray(root[order], dtype=float),
            offsets[order].reshape(-1, bands),
            populations[order].reshape(-1, bands),
            self.excess,
        )


def _bulk_law(scattering: str) -> str:
    base = gb.base_scattering(scattering)
    return "acPh" if base == "acPhDis" else str(base)


def _amplitude_factor(scattering: str, temperatures_k: np.ndarray) -> np.ndarray:
    law = SCATTERING_LAWS[_bulk_law(scattering)]
    power = law.conductivity_temperature_power
    # Legacy alloy disorder is F·T, not normalized at 300 K.
    dis = gb.base_scattering(scattering) == "dis"
    return temperatures_k**power if dis else (temperatures_k / 300.0) ** power


def _channel_log_weights(
    composition: BandComposition,
    t: np.ndarray,
    scattering: str,
    only_s: bool,
    structural_s_only: bool,
) -> tuple[np.ndarray, bool]:
    """Return the log channel weight of each band at each temperature, and whether S-only takes
    the structural sum."""
    bands = composition.bands
    signs, valleys = composition.signs, composition.valleys
    mixed = gb.base_scattering(scattering) == "acPhDis"
    ratios = np.array([band.mass_ratio for band in bands])
    weights = np.array([band.relative_weight for band in bands])
    structural = only_s and mixed and structural_s_only
    if structural:
        # Desktop structural S-only sum: the relative weights and crossovers do not enter.
        weights = np.ones_like(weights)
    channel = valleys / valleys[0] * weights / ratios
    log_weights = np.full((len(t), len(bands)), -np.inf)
    np.log(np.broadcast_to(channel, log_weights.shape), out=log_weights, where=channel > 0)
    crossovers = np.array([band.crossover_ratio if mixed else 0.0 for band in bands])
    if gb.has_grain_boundary(scattering) and not only_s:
        # Grain boundaries add a band-wise Matthiessen term to the crossovers (`grain_boundary`).
        # S-only leaves them out, as it leaves out the crossovers' effect on ρ.
        majority = gb.majority_sign(signs, net_excess(composition))
        scales = gb.band_scales(weights, ratios, signs, majority)
        log_weights = log_weights + gb.log_factors(
            t,
            crossovers,
            scales,
            composition.gb_ratio,
            composition.gb_barrier_k,
            gb.temperature_power(scattering),
        )
    elif mixed and not structural:
        log_weights = log_weights + np.log(t[:, None] / (t[:, None] + 300.0 * crossovers))
    return log_weights, structural


def _kane_band_moments(
    t: np.ndarray,
    eta: np.ndarray,
    sign: float,
    hall_mass: float,
    kane_gap_k: float,
    hall_prefactor: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return log F, log of the weighted Hall term, S and L of a Kane band."""
    # The Kane channel 3J₀ in place of F₀ (equal as E_K → ∞), with |R_H,ᵢ|·(3J₀)² =
    # 9U·3π²ħ³/(e(2m_D k_BT)^{3/2}): the band's own density cancels (`kane_band`).
    moments = kane_band.moments(eta, t / kane_gap_k)
    log_f = log(3.0) + moments.log_j0
    log_u = np.log(moments.hall_factor) + 2 * moments.log_j0 - moments.log_v
    log_hall = log(9.0 * hall_prefactor) - 1.5 * np.log(t) - 1.5 * log(abs(hall_mass)) + log_u
    return (
        log_f,
        log_hall,
        -sign * (mm.kB / mm.e) * moments.mean,
        (mm.kB / mm.e) ** 2 * moments.variance,
    )


def _parabolic_band_moments(
    t: np.ndarray,
    eta: np.ndarray,
    hall_mass: float,
    lam: float,
    hall_prefactor: float,
    fast: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return log F, log of the weighted Hall term, S and L of a parabolic band."""
    if fast:
        f, seebeck, lorenz, hall_weighted = fast_band_transport(t, eta, hall_mass, lam)
    else:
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
    return log_integral, log_h, seebeck, lorenz


def _add_conductivity_curves(
    output: dict[str, np.ndarray],
    composition: BandComposition,
    t: np.ndarray,
    scattering: str,
    fit_mode: str,
    amplitude: float,
    log_hall: list[np.ndarray],
    log_weights: np.ndarray,
    log_total: np.ndarray,
    fraction: np.ndarray,
) -> None:
    """Add σ, ρ and, for `s_rho_hall`, R_H with each band's part to `output`."""
    bands, signs = composition.bands, composition.signs
    with np.errstate(over="ignore", under="ignore"):
        sigma = np.exp(log(amplitude) + np.log(_amplitude_factor(scattering, t)) + log_total)
        hall_terms = np.exp(np.asarray(log_hall).T + 2 * log_weights - 2 * log_total[:, None])
    # With grain boundaries the barrier can suppress σ beyond representation, carriers or not.
    cause = (
        "conductivity underflows (carriers or grain-boundary barrier)"
        if gb.has_grain_boundary(scattering)
        else "carrier density underflows"
    )
    if np.isfinite(log_total).all() and (sigma == 0).any():
        raise mm.NoCarriersError(None, f"{cause}; no representable transport")
    if (sigma <= 0).any() or not np.isfinite(sigma).all():
        raise mm.ChemicalPotentialError(None, "composition transport scale is not representable")
    with np.errstate(over="ignore"):
        rho = 1 / sigma
    if not np.isfinite(rho).all():
        raise mm.NoCarriersError(None, f"{cause}; resistivity overflows")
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


def composition_curves(
    composition: BandComposition,
    temperatures_k: Sequence[float] | np.ndarray,
    scattering: str,
    fit_mode: str,
    amplitude: float = 1.0,
    *,
    structural_s_only: bool = True,
    potentials: ChemicalPotentials | None = None,
    fast: bool = False,
) -> dict[str, np.ndarray]:
    """Every curve of the composition at once, from one μ(T) and one set of channel weights.

    `amplitude` is A in S/m, or F in S/(m·K) for dis and disGB. `structural_s_only` keeps the
    desktop acPh + dis S-only sum without bᵢ and the crossovers. `potentials` must come from a
    composition with the same `potential_key` at the same temperatures.
    """
    check_supported(composition, scattering, fit_mode)
    only_s = fit_mode == "s"
    if not only_s and not (isfinite(amplitude) and amplitude > 0):
        raise ValueError("The conductivity amplitude must be finite and positive")
    t = np.asarray(temperatures_k, dtype=float)
    if potentials is None:
        potentials = _scoped_chemical_potentials(composition, t)
    bands = composition.bands
    signs, masses, valleys = composition.signs, composition.masses_me, composition.valleys
    lam = SCATTERING_LAWS[_bulk_law(scattering)].energy_lambda
    log_weights, structural = _channel_log_weights(
        composition, t, scattering, only_s, structural_s_only
    )
    log_f, log_hall, s_bands, l_bands = [], [], [], []
    hall_prefactor = 3 * mm.hbar**3 * pi**2 / (mm.e * (2 * mm.kB * mm.me) ** 1.5)
    for i in range(len(bands)):
        eta = signs[i] * potentials.offsets_k[:, i] / t
        # The valley count enters the Hall mass once, through |m|^1.5 N.
        hall_mass = signs[i] * masses[i] * valleys[i] ** (2 / 3)
        if bands[i].kane:
            moments = _kane_band_moments(
                t, eta, signs[i], hall_mass, bands[i].kane_gap_k, hall_prefactor
            )
        else:
            moments = _parabolic_band_moments(t, eta, hall_mass, lam, hall_prefactor, fast)
        log_f.append(moments[0])
        log_hall.append(moments[1])
        s_bands.append(moments[2])
        l_bands.append(moments[3])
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
    _add_conductivity_curves(
        output,
        composition,
        t,
        scattering,
        fit_mode,
        amplitude,
        log_hall,
        log_weights,
        log_total,
        fraction,
    )
    return output


def fermi_energy_in_gap(composition: BandComposition) -> bool:
    """Whether a mixed composition's E_F fills no band at T = 0, edges included.

    Every such E_F gives the same zero excess, so μ(T) and every curve are the same throughout the
    gap: transport cannot tell these Fermi energies apart. μ at 300 K has no such range.
    """
    if composition.fermi_energy_k is None:
        return False
    filling = composition.signs * (composition.fermi_energy_k - composition.edges_k)
    return bool(composition.mixed and np.all(filling <= 0.0))


# How far, in units of the highest temperature, a band's edge may lie on its empty side of the 0 K
# Fermi energy before it is a candidate for having no effect. Distance from the 0 K E_F alone does
# not settle it: in a lightly filled or intrinsic case μ(T) moves several k_B·T into the gap, and a
# heavy or strongly weighted band's tail still shows. A fit confirms each candidate by moving the
# band `DISTANT_BAND_PUSH`·T_max further out and comparing χ² (`engine_result`).
DISTANT_BAND_REACH = 15.0
DISTANT_BAND_PUSH = 100.0
# How far onto its empty side a subset fit (`EngineFit.subsets`) moves a band, in units of T_max.
SUBSET_REACH = 30.0


def subset_edge(
    level_k: float, sign: float, lower_k: float, upper_k: float, temperature_k: float
) -> float | None:
    """Where a subset fit puts a band's edge to take the band out: `SUBSET_REACH`·T on its empty
    side of the level that sets the filling (above it for a CB, sign +1, below it for a VB, sign
    −1), within the edge's bounds. None if the bounds keep it within `DISTANT_BAND_REACH`·T, where
    the band could still show."""
    far = min(max(level_k + sign * SUBSET_REACH * temperature_k, lower_k), upper_k)
    if sign * (far - level_k) < DISTANT_BAND_REACH * temperature_k:
        return None
    return far


def lone_band_starts(
    signs: tuple[float, float],
    level_k: float,
    edge_offset_k: float,
    level_bounds_k: tuple[float, float] | None,
    offset_bounds_k: tuple[float, float],
    temperature_k: float,
    level_is_potential: bool = False,
) -> dict[int, tuple[float, float]]:
    """The level and band 2's edge offset that start a subset fit of each band of two alone, by
    band number; a band is missing where the bounds cannot take the other band
    `DISTANT_BAND_REACH`·T out of reach. The band kept takes the larger filling of the two, so that
    a start whose carriers sit in the other band does not become an intrinsic one with the level in
    the gap. With `level_is_potential` the level is μ at 300 K, not the 0 K Fermi energy, and gives
    a band carriers from either side of its edge."""
    s1, s2 = signs
    filling = max(s1 * level_k, s2 * (level_k - edge_offset_k))
    found: dict[int, tuple[float, float]] = {}

    def clamp(value: float, bounds: tuple[float, float]) -> float:
        return min(max(value, bounds[0]), bounds[1])

    level = level_k
    if level_bounds_k is not None and (level_is_potential or filling > 0):
        level = clamp(s1 * filling, level_bounds_k)
    edge = subset_edge(level, s2, *offset_bounds_k, temperature_k)
    # A band 1 kept with no carriers at 0 K and E_F held could never fill: no subset then. Where
    # the level (band 1 alone) or the offset (band 2 alone) is free, the subset fit can fill it.
    if edge is not None and (level_is_potential or level_bounds_k is not None or s1 * level > 0):
        found[1] = (level, edge)
    if level_bounds_k is not None:
        level = clamp(-s1 * SUBSET_REACH * temperature_k, level_bounds_k)
        if -s1 * level >= DISTANT_BAND_REACH * temperature_k:
            filled = level_is_potential or filling > 0
            kept = level - s2 * filling if filled else edge_offset_k + level - level_k
            found[2] = (level, clamp(kept, offset_bounds_k))
    return found


def out_of_reach_at_every_temperature(
    signs: tuple[float, float],
    starts: Mapping[int, tuple[float, float]],
    shift_k: np.ndarray,
    level_bounds_k: tuple[float, float] | None,
    offset_bounds_k: tuple[float, float],
    temperature_k: float,
) -> dict[int, tuple[float, float]]:
    """`lone_band_starts` for a band offset that moves by `shift_k` over the data up to
    `temperature_k`: the band left out goes further out by as much as that brings the bands
    together, or as far as the bounds allow. A band that could then still come within
    `DISTANT_BAND_REACH`·T is missing."""

    def room(value: float, side: float, bounds: tuple[float, float]) -> float:
        return max(0.0, bounds[1] - value if side > 0 else value - bounds[0])

    s1, s2 = signs
    reach = DISTANT_BAND_REACH * temperature_k
    found: dict[int, tuple[float, float]] = {}
    if 1 in starts:
        level, edge = starts[1]
        closer = max(0.0, float(np.max(-s2 * shift_k)))
        out = min(closer, room(edge, s2, offset_bounds_k))
        if s2 * (edge - level) + out - closer >= reach:
            found[1] = (level, edge + s2 * out)
    if 2 in starts and level_bounds_k is not None:
        # Band 1 is the zero of both energies: it goes out as both move the other way.
        level, edge = starts[2]
        closer = max(0.0, float(np.max(s1 * shift_k)))
        out = min(closer, room(level, -s1, level_bounds_k), room(edge, -s1, offset_bounds_k))
        if -s1 * level + out - closer >= reach:
            found[2] = (level - s1 * out, edge - s1 * out)
    return found


def distant_bands(
    signs: Sequence[float] | np.ndarray,
    edges_k: Sequence[float] | np.ndarray,
    fermi_energy_k: float,
    temperature_k: float,
    reach: float = DISTANT_BAND_REACH,
) -> np.ndarray:
    """Which bands lie more than `reach`·T above (CB) or below (VB) the 0 K Fermi energy.

    These are candidates only: whether the data see such a band depends on μ(T) and the band's
    weight, which a fit checks on its curves. A band that E_F fills, however deeply, is never one.
    """
    if not (isfinite(temperature_k) and temperature_k > 0):
        raise ValueError("The temperature must be finite and positive")
    filling = np.asarray(signs, dtype=float) * (
        float(fermi_energy_k) - np.asarray(edges_k, dtype=float)
    )
    return np.asarray(filling < -reach * temperature_k)


def near_coincident_edges(
    composition: BandComposition, energy_scale_k: float
) -> tuple[tuple[str, str, float], ...]:
    """Every pair of bands, with |ΔE| in K, when all bands are of one type within `energy_scale_k`.

    At one shared edge and one mechanism every band has the same η: S cannot tell their masses and
    weights apart, and with Hall a common mass rescale and the amplitude remove what (Mⱼ, bⱼ)
    changes (TDD §6.1). Near that case the directions are nearly flat, so these pairs are a caution,
    not a finding.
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

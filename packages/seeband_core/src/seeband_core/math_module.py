import contextlib
import contextvars
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial
from importlib import resources
from math import exp
from typing import Any

import numpy as np
from scipy.special import expit

from seeband_core import constants
from seeband_core.fermi_integrals import (
    fermi_integral,
    scaled_fermi_integral,
    scaled_fermi_integrals,
)
from seeband_core.lane_roots import brentq_lanes
from seeband_core.model_scales import BOLTZMANN_EV_PER_K

"""
#################################################
Constants
#################################################
"""

# CODATA 2022, from seeband_core.constants (P20, #177).
kB = constants.BOLTZMANN_J_PER_K
e = constants.ELEMENTARY_CHARGE_C
h = constants.PLANCK_J_S
hbar = h / (2 * np.pi)
me = constants.ELECTRON_MASS_KG
# Historical kernels below retain lambda=0; generic exponents live in transport.py.


def _load_fermi_table() -> np.ndarray:
    table: list[list[float]] = []
    with (resources.files("seeband_core") / "data" / "fermi_int_-10_20.txt").open("r") as file:
        for line in file.readlines():
            columns = line.split("\t")
            table.append([float(columns[0]), float(columns[1])])
    return np.array(table)


fermi1_10 = _load_fermi_table()


"""
#################################################
Fermi integral
#################################################
"""


def fdint_robust(s: float, eta: float, T: float) -> float:
    return fermi_integral(s, eta / T)


fdint_vec: Callable[..., Any] = np.vectorize(fdint_robust)


def fdint(s: Any, eta: Any, T: Any) -> Any:
    """`fdint_vec`, with scalars passed straight to `fdint_robust`.

    `np.vectorize` costs more than the integral for one value, and most calls here are for one.
    The value is the same to the last bit; it comes back as a numpy float, so that a division by
    0 or an overflow after it still gives inf with a warning, as from `fdint_vec`, rather than
    raising.
    """
    if np.ndim(s) == 0 and np.ndim(eta) == 0 and np.ndim(T) == 0:
        return np.float64(fdint_robust(s, eta, T))
    return fdint_vec(s, eta, T)


# Calculates Fermi integrals for a single band
def spb_fermiInt_vs_temp(
    s: float,
    T: np.ndarray,
    mass_sign: float,
    fermi_energy: float,
    *,
    potentials: np.ndarray | None = None,
) -> np.ndarray:
    if potentials is None:
        potentials = spb_chemPot_vs_temp(T, mass_sign, fermi_energy)
    fermiInt = np.zeros(shape=len(T))

    for i, (temp, mu) in enumerate(zip(T, potentials, strict=True)):
        fermiInt[i] = fdint(s, mass_sign * mu, temp)

    return fermiInt


# Calculates Fermi integrals for two bands
def dpb_fermiInt_vs_temp(
    s: float,
    T: np.ndarray,
    mass: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    *,
    potentials: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if potentials is None:
        potentials = dpb_chemPot_vs_temp(T, gap, mass, fermi_energy, degen)
    fermiInt_1 = np.zeros(shape=len(T))
    fermiInt_2 = np.zeros(shape=len(T))

    offsets = band_2_offset(potentials, gap)
    for i, (temp, mu, offset) in enumerate(zip(T, potentials, offsets, strict=True)):
        fermiInt_1[i] = fdint(s, -mu, temp)
        fermiInt_2[i] = fdint(s, np.sign(mass) * offset, temp)

    return fermiInt_1, fermiInt_2


"""
#################################################
Basic thermoelectric functions
#################################################
"""


# General formula for calculating the Onsager coefficient of a single band
def onsi_general(eta: float, meff: float, K: float, beta: float, T: float) -> float:
    result: float = (
        -np.sign(meff)
        * (kB / e)
        * K
        * T ** (beta + 1)
        / abs(meff)
        * (
            2 * fdint(1, np.sign(meff) * eta, T)
            - np.sign(meff) * fdint(0, np.sign(meff) * eta, T) * eta / T
        )
    )
    return result


# General formula for calculating the electrical conductivity of a single band
def sigma_general(eta: float, meff: float, K: float, beta: float, T: float) -> float:
    # Temperature factor defined as beta + 1, since 1 is obtained from partial integration instead
    # of 3/2
    result: float = K * T ** (beta + 1) / abs(meff) * fdint(0, np.sign(meff) * eta, T)
    return result


"""
#################################################
Useful functions
#################################################
"""


# Calculates the charge carrier concentration of a single band
def spb_carCon(eta: float, meff: float, T: float) -> float:
    if T == 0:
        # If Fermi energy is inside the band ...
        if eta * np.sign(meff) > 0:
            at_zero_kelvin: float = (
                (4 * np.pi * (2 * np.abs(meff) * me * kB * np.abs(eta) / h**2) ** 1.5)
                * (2 / 3)
                * 1e-6
            )
            return at_zero_kelvin

        # If Fermi energy is outside the band ...
        else:
            return 0
    else:
        scale = 4 * np.pi * (2 * np.abs(meff) * me * kB * T / h**2) ** 1.5
        x = float(np.sign(meff) * eta / T)
        if x < -700.0:
            # Restore occupation after applying the physical density prefactor.
            half_scale = np.exp(x / 2)
            return float((scale * 1e-6 * scaled_fermi_integral(0.5, x) * half_scale) * half_scale)
        carrier_concentration: float = scale * fdint(0.5, np.sign(meff) * eta, T) * 1e-6
        return carrier_concentration


class ChemicalPotentialError(ValueError):
    """A density-conserving finite chemical potential could not be certified."""

    def __init__(
        self, temperature: float | None, reason: str, residual: float | None = None
    ) -> None:
        self.temperature = temperature
        self.reason = reason
        self.residual = residual
        self.normalized_residual = residual
        super().__init__(f"Chemical potential at {temperature} K: {reason} (residual={residual})")


class NoFiniteChemicalPotentialError(ChemicalPotentialError):
    """The parameters lie outside the analytically admissible finite-root model domain."""

    def __init__(
        self,
        temperature: float | None,
        reason: str,
        residual: float | None = None,
        *,
        code: str | None = None,
    ) -> None:
        super().__init__(temperature, reason, residual)
        self.code = code


class NoCarriersError(ChemicalPotentialError):
    """The carrier density at this temperature underflows binary64, so resistivity and Hall have
    no representable value. The chemical potential and Seebeck coefficient can still be defined."""

    code = "no_carriers"


@dataclass(frozen=True)
class ChemicalPotentialResult:
    """Checked roots in kelvin, absolute normalized residuals and per-point status.

    For two bands, `band_2_offset_k` is μ − E_g in kelvin as the density balance was certified.
    Near a distant band edge it carries digits that the rounded absolute μ cannot (P34, #264).
    """

    chemical_potential: np.ndarray
    normalized_residual: np.ndarray
    status: np.ndarray
    band_2_offset_k: np.ndarray | None = None


class EdgeReferencedPotential(np.ndarray):
    """Absolute two-band μ in kelvin that also carries μ − E_g, unrounded by the absolute value.

    The absolute μ is band 1's own coordinate, as its edge is at zero. Band 2's coordinate is
    μ − E_g. When μ lies a few kelvin from a distant E_g, one float of μ moves μ − E_g by more than
    the density tolerance allows, so the solver certifies μ − E_g itself and this array keeps it.
    Only `band_2_offset` reads it, and only for the gap it was solved with. Any array derived from
    this one, by arithmetic, indexing or a copy, is a plain absolute μ again, so a stale offset
    can never be read; `copy_potentials` is the copy that keeps it. Do not write into its elements
    in place: that would change μ without its offset.
    """

    band_2_offset_k: np.ndarray | None
    gap_k: float | None

    def __new__(
        cls, absolute_k: np.ndarray, band_2_offset_k: np.ndarray, gap_k: float
    ) -> "EdgeReferencedPotential":
        array = np.asarray(absolute_k, dtype=float).view(cls)
        array.band_2_offset_k = np.array(band_2_offset_k, dtype=float)
        array.gap_k = float(gap_k)
        return array

    def __array_finalize__(self, obj: object) -> None:
        self.band_2_offset_k = None
        self.gap_k = None

    def __array_ufunc__(self, ufunc: Any, method: str, *inputs: Any, **kwargs: Any) -> Any:
        def plain(value: Any) -> Any:
            return value.view(np.ndarray) if isinstance(value, EdgeReferencedPotential) else value

        if "out" in kwargs:
            kwargs["out"] = tuple(plain(value) for value in kwargs["out"])
        return getattr(ufunc, method)(*(plain(value) for value in inputs), **kwargs)

    def __reduce__(self) -> Any:
        # Pickled copies, for example to a fit worker, are plain absolute μ.
        return np.asarray(self).__reduce__()


def copy_potentials(potentials: np.ndarray) -> np.ndarray:
    """A copy of solved roots that keeps a certified band-2 offset, which `.copy()` drops."""
    offset = getattr(potentials, "band_2_offset_k", None)
    gap = getattr(potentials, "gap_k", None)
    if offset is None or gap is None:
        return np.array(potentials, dtype=float)
    return EdgeReferencedPotential(np.array(potentials, dtype=float), offset, gap)


def band_2_offset(potentials: np.ndarray, gap: float) -> np.ndarray:
    """μ − E_g in kelvin, from the certified offset when `potentials` carries one for this gap."""
    offset = getattr(potentials, "band_2_offset_k", None)
    if (
        offset is not None
        and np.float64(getattr(potentials, "gap_k", np.nan)).tobytes() == np.float64(gap).tobytes()
        and offset.shape == np.shape(potentials)
    ):
        return np.array(offset, dtype=float)
    return np.asarray(potentials, dtype=float) - gap


# Roots solved within the current `reuse_chemical_potential` scope, or None outside one.
# Only the roots and residuals are kept: a solve that is kept succeeded, so each status is
# "converged", and a string status per point would take more room than both.
_REUSED_ROOTS: contextvars.ContextVar[
    dict[tuple[bytes, ...], tuple[np.ndarray, np.ndarray]] | None
] = contextvars.ContextVar("reused_chemical_potential", default=None)
# Band-2 offsets of the kept two-band roots, under the same keys.
_REUSED_OFFSETS: contextvars.ContextVar[dict[tuple[bytes, ...], np.ndarray] | None] = (
    contextvars.ContextVar("reused_band_2_offsets", default=None)
)
# Within a fit each set of parameters differs, so only the last few are worth keeping.
_REUSED_ROOTS_LIMIT = 32


@contextlib.contextmanager
def reuse_chemical_potential() -> Iterator[None]:
    """Solve μ(T) once for each temperature array and parameters within this scope.

    A curve of S, ρ and R_H needs the same μ(T) for each, and a solve is most of its time. The
    roots are those of a fresh solve, to the last bit, and the scope drops them as it ends, so
    nothing outlives one call. A nested scope uses the outer one's roots.
    """
    if _REUSED_ROOTS.get() is not None:
        yield
        return
    token = _REUSED_ROOTS.set({})
    offsets = _REUSED_OFFSETS.set({})
    try:
        yield
    finally:
        _REUSED_OFFSETS.reset(offsets)
        _REUSED_ROOTS.reset(token)


@contextlib.contextmanager
def independent_chemical_potential() -> Iterator[None]:
    """Temporarily bypass root reuse for an independent terminal fit audit."""
    token = _REUSED_ROOTS.set(None)
    offsets = _REUSED_OFFSETS.set(None)
    try:
        yield
    finally:
        _REUSED_OFFSETS.reset(offsets)
        _REUSED_ROOTS.reset(token)


def _key_bytes(value: object) -> bytes | None:
    """The value's kind and bytes, as the solve gets it, or None if it cannot be a key.

    Bytes, not floats, so that -0.0 and 0.0 stay apart, as the solve can tell them apart. A float
    and an np.float64, its subclass, share a key: they are the same double and give the same bits
    in each operation, and the solve divides only by numpy temperatures or a checked scale, so the
    zero division where a float raises and an np.float64 warns cannot occur. Any other numpy type
    keeps its own, because the solve computes with the value as given, and an np.float32 gives
    other numbers than the float64 of the same value. Anything but a number is solved each time.
    """
    if value is None:
        return b"none:"
    if isinstance(value, float):
        return b"float:" + np.float64(value).tobytes()
    if isinstance(value, np.number):
        return value.dtype.str.encode() + b":" + value.tobytes()
    if isinstance(value, int):
        return type(value).__qualname__.encode() + b":" + str(value).encode()
    return None


def _converged(
    roots: np.ndarray,
    residuals: np.ndarray,
    shape: tuple[int, ...],
    band_2_offset_k: np.ndarray | None = None,
) -> ChemicalPotentialResult:
    return ChemicalPotentialResult(roots, residuals, np.full(shape, "converged"), band_2_offset_k)


def _chemical_potential_diagnostics(
    temp_array: np.ndarray,
    mass: float,
    fermi_energy: float,
    gap: float | None = None,
    degen: float = 1.0,
) -> ChemicalPotentialResult:
    """The solved roots, once for each temperature array and parameters within a reuse scope.

    Only a solve that succeeds is kept, so one that fails raises again each time, as before.
    """
    reused = _REUSED_ROOTS.get()
    if reused is None:
        return _solve_chemical_potential(temp_array, mass, fermi_energy, gap, degen)
    parameters: list[bytes] = []
    for value in (mass, fermi_energy, gap, degen):
        part = _key_bytes(value)
        if part is None:
            return _solve_chemical_potential(temp_array, mass, fermi_energy, gap, degen)
        parameters.append(part)
    # The solve converts the temperatures the same way first, so these bytes are what it gets.
    temperatures = np.asarray(temp_array, dtype=float)
    key = (str(temperatures.shape).encode(), temperatures.tobytes(), *parameters)
    offsets = _REUSED_OFFSETS.get()
    found = reused.get(key)
    if found is None:
        solved = _solve_chemical_potential(temp_array, mass, fermi_energy, gap, degen)
        if len(reused) >= _REUSED_ROOTS_LIMIT:
            oldest = next(iter(reused))
            del reused[oldest]
            if offsets is not None:
                offsets.pop(oldest, None)
        found = (solved.chemical_potential, solved.normalized_residual)
        reused[key] = found
        if offsets is not None and solved.band_2_offset_k is not None:
            offsets[key] = solved.band_2_offset_k
    roots, residuals = found
    offset = None if offsets is None else offsets.get(key)
    # Copies, so that a caller changing its array cannot change another's.
    return _converged(
        roots.copy(),
        residuals.copy(),
        temperatures.shape,
        None if offset is None else offset.copy(),
    )


def _solve_chemical_potential(
    temp_array: np.ndarray,
    mass: float,
    fermi_energy: float,
    gap: float | None = None,
    degen: float = 1.0,
) -> ChemicalPotentialResult:
    """Solve signed density balance in mu/T, then certify the unchanged density equation.

    Each unique temperature uses an independent bracket, so caller ordering and other
    temperatures cannot select a different root. Invalid points raise immediately.
    """
    temperatures = np.asarray(temp_array, dtype=float)
    if temperatures.ndim != 1:
        raise ChemicalPotentialError(None, "temperatures must be a one-dimensional array")
    invalid = ~np.isfinite(temperatures) | (temperatures <= 0)
    if invalid.any():
        raise ChemicalPotentialError(
            float(temperatures[invalid][0]), "temperature must be finite and positive"
        )
    if not np.isfinite(mass) or not np.isfinite(fermi_energy):
        raise ChemicalPotentialError(
            None, "mass must be finite and nonzero; Fermi energy must be finite"
        )
    if gap is not None and (not np.isfinite(gap) or not np.isfinite(degen) or degen <= 0):
        raise ChemicalPotentialError(
            None, "gap must be finite and degeneracy must be finite and positive"
        )
    if mass == 0:
        raise NoFiniteChemicalPotentialError(
            None,
            "zero band mass is outside the supported model domain",
            code="chemical_potential_zero_mass",
        )
    if (gap is None and fermi_energy * np.sign(mass) <= 0) or (
        gap is not None and mass < 0 and fermi_energy >= max(0.0, gap)
    ):
        raise NoFiniteChemicalPotentialError(
            None,
            "no finite root for zero carrier density",
            code=(
                "chemical_potential_spb_fermi_energy"
                if gap is None
                else "chemical_potential_dpb_fermi_energy"
            ),
        )

    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        effective_mass = mass if gap is None else mass * np.float64(degen) ** (5 / 3)
        target = (
            spb_carCon(fermi_energy, mass, 0)
            if gap is None
            else (
                -spb_carCon(fermi_energy, -1, 0)
                + np.sign(mass) * spb_carCon(fermi_energy - gap, effective_mass, 0)
            )
        )
    if not np.isfinite(effective_mass) or effective_mass == 0 or not np.isfinite(target):
        raise ChemicalPotentialError(None, "nonfinite density parameters")

    unique, inverse = np.unique(temperatures, return_inverse=True)
    intrinsic_gap = gap if mass > 0 and target == 0 else None
    if intrinsic_gap is not None:
        center = intrinsic_gap / 2
    elif gap is not None and abs(fermi_energy - gap) < abs(fermi_energy):
        # Solve in band 2's own coordinate μ − E_g when E_F is nearer its edge. A few kelvin from
        # a distant edge one float of μ can move the density by more than the tolerance, while
        # μ − E_g there resolves the root (P34, #264). E_F − E_g, and so the target, are the same.
        center = gap
    else:
        center = 0.0
    if intrinsic_gap is not None and effective_mass == 1.0 and center - intrinsic_gap == -center:
        # The two density contributions are identical at the representable midpoint.
        # Using it directly also preserves exact cancellation of symmetric Hall channels.
        return _converged(
            np.full_like(temperatures, center), np.zeros_like(temperatures), temperatures.shape
        )
    balance = _DensityBalance(
        unique, mass, fermi_energy, gap, effective_mass, target, center, intrinsic_gap
    )
    roots, residuals, offsets = balance.solve()
    return _converged(
        roots[inverse],
        residuals[inverse],
        temperatures.shape,
        None if gap is None else offsets[inverse],
    )


def _band_density(
    potential: np.ndarray, mass_sign: float, prefactor: np.ndarray, temperature: np.ndarray
) -> np.ndarray:
    """`spb_carCon` at each temperature, to the last bit, with its prefactor already computed."""
    reduced = np.asarray(mass_sign * potential / temperature, dtype=float)
    density = np.empty_like(reduced)
    dilute = reduced < -700.0
    if dilute.any():
        # Restore occupation after applying the physical density prefactor.
        x = reduced[dilute]
        half = np.exp(x / 2)
        density[dilute] = (prefactor[dilute] * 1e-6 * scaled_fermi_integrals(0.5, x) * half) * half
    rest = ~dilute
    x = reduced[rest]
    integral = scaled_fermi_integrals(0.5, x)
    occupied = np.array([1.0 if value >= 0.0 else exp(value) for value in x])
    integral = np.where(x >= 0.0, integral, occupied * integral)
    density[rest] = prefactor[rest] * integral * 1e-6
    return density


class _DensityBalance:
    """The signed density balance at many temperatures, solved for μ at each at once.

    Each temperature keeps its own bracket and its own Brent iteration, as a solve of that
    temperature alone would, and gets the same root to the last bit. Only the loop over the
    temperatures runs in numpy. A temperature that fails keeps its first error, and the lowest
    such temperature's error is raised, as a solve in increasing temperature would raise it.
    """

    def __init__(
        self,
        temperatures: np.ndarray,
        mass: float,
        fermi_energy: float,
        gap: float | None,
        effective_mass: float,
        target: float,
        center: float,
        intrinsic_gap: float | None,
    ) -> None:
        self.temperatures = temperatures
        self.mass = mass
        self.fermi_energy = fermi_energy
        self.gap = gap
        self.effective_mass = effective_mass
        self.target = target
        self.center = center
        self.intrinsic_gap = intrinsic_gap
        self.first_mass = mass if gap is None else -1
        self.first_prefactor = self._prefactor(self.first_mass)
        self.second_prefactor = None if gap is None else self._prefactor(effective_mass)
        self.failures: dict[int, ChemicalPotentialError] = {}

    def _prefactor(self, mass: float) -> np.ndarray:
        # Each power on its own scalar, as `spb_carCon` takes it: numpy's array power can differ
        # from the scalar one in the last bit.
        base = 2 * np.abs(mass) * me * kB * self.temperatures / h**2
        return 4 * np.pi * np.array([np.float64(value) ** 1.5 for value in base])

    def _fail(self, lanes: np.ndarray, error: Callable[[float], ChemicalPotentialError]) -> None:
        for lane in lanes:
            self.failures.setdefault(int(lane), error(float(self.temperatures[lane])))

    def edge_offsets(self, eta: np.ndarray, lanes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """μ and μ − E_g, each formed from the solver's own coordinate in one rounding."""
        shift = eta * self.temperatures[lanes]
        return self.center + shift, (self.center - (0.0 if self.gap is None else self.gap)) + shift

    def intrinsic(self, mu: np.ndarray, offset: np.ndarray, temperature: np.ndarray) -> np.ndarray:
        assert self.intrinsic_gap is not None
        x1, x2 = -mu / temperature, (mu - self.intrinsic_gap) / temperature
        # In the doubly dilute regime the two large reduced potentials
        # differ by just twice the displacement from the center.
        log_scale_ratio = np.where((x1 <= 0) & (x2 <= 0), 2 * offset, _min_zero(x2) - _min_zero(x1))
        log_density_ratio = (
            1.5 * np.log(self.effective_mass)
            + log_scale_ratio
            + np.log(scaled_fermi_integrals(0.5, x2) / scaled_fermi_integrals(0.5, x1))
        )
        # (n-p)/(n+p) = tanh(log(n/p)/2), including when n and p round to zero.
        return np.asarray(np.tanh(log_density_ratio / 2), dtype=float)

    def __call__(self, eta: np.ndarray, lanes: np.ndarray) -> np.ndarray:
        """The normalized balance at η = (μ − center)/T; NaN where a temperature failed."""
        temperature = self.temperatures[lanes]
        values = np.full(len(lanes), np.nan)
        with np.errstate(over="ignore", under="ignore", invalid="ignore", divide="ignore"):
            mu, offset = self.edge_offsets(eta, lanes)
            density_lanes = np.ones(len(lanes), dtype=bool)
            if self.intrinsic_gap is not None:
                finite = np.isfinite(mu)
                values[finite] = self.intrinsic(mu[finite], eta[finite], temperature[finite])
                density_lanes = ~finite
            if not density_lanes.any():
                return values
            mu, offset, temperature = (
                mu[density_lanes],
                offset[density_lanes],
                temperature[density_lanes],
            )
            numbers = lanes[density_lanes]
            first = _band_density(
                mu, np.sign(self.first_mass), self.first_prefactor[numbers], temperature
            )
            if self.second_prefactor is None:
                second = np.zeros_like(first)
                density = first
            else:
                second = _band_density(
                    offset,
                    np.sign(self.effective_mass),
                    self.second_prefactor[numbers],
                    temperature,
                )
                density = -first + np.sign(self.mass) * second
            total = np.abs(first) + np.abs(second)
            scale = np.where(abs(self.target) > total, abs(self.target), total)
            balance = (density - self.target) / scale
        unscaled = ~np.isfinite(scale) | (scale <= 0) | ~np.isfinite(mu)
        subnormal = ~unscaled & (scale < np.finfo(float).tiny)
        self._fail(
            numbers[unscaled],
            lambda t: ChemicalPotentialError(t, "density scale is not finite and positive"),
        )
        self._fail(
            numbers[subnormal],
            lambda t: ChemicalPotentialError(
                t, "subnormal density scale cannot certify relative precision"
            ),
        )
        values[density_lanes] = np.where(unscaled | subnormal, np.nan, balance)
        return values

    def _kept(self, lanes: np.ndarray) -> np.ndarray:
        """Which of these temperatures have not failed."""
        return np.array([int(lane) not in self.failures for lane in lanes], dtype=bool)

    def _open(self, lanes: np.ndarray) -> np.ndarray:
        return np.asarray(lanes[self._kept(lanes)])

    def solve(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        size = len(self.temperatures)
        temperatures = self.temperatures
        width = np.maximum(1.0, np.abs(self.fermi_energy / temperatures))
        if self.gap is not None:
            width = np.maximum(width, np.abs(self.gap / temperatures))
        lower, upper = np.full(size, np.nan), np.full(size, np.nan)
        lower_value, upper_value = np.full(size, np.nan), np.full(size, np.nan)
        pending = np.arange(size)
        for _ in range(128):
            left = self(-width[pending], pending)
            kept = self._kept(pending)
            pending, left = pending[kept], left[kept]
            right = self(width[pending], pending)
            kept = self._kept(pending)
            pending, left, right = pending[kept], left[kept], right[kept]
            bracketed = (left == 0) | (right == 0) | (np.sign(left) != np.sign(right))
            found = pending[bracketed]
            lower[found], upper[found] = -width[found], width[found]
            lower_value[found], upper_value[found] = left[bracketed], right[bracketed]
            pending = pending[~bracketed]
            width[pending] *= 2
            if pending.size == 0:
                break
        self._fail(
            pending, lambda t: ChemicalPotentialError(t, "could not bracket density balance")
        )

        solvable = self._open(np.arange(size))
        found = brentq_lanes(
            self,
            lower[solvable],
            upper[solvable],
            lower_value[solvable],
            upper_value[solvable],
            lanes=solvable,
            xtol=np.nextafter(0.0, 1.0),
            rtol=4 * np.finfo(float).eps,
            maxiter=256,
        )
        for lane, failure in zip(solvable, found.failure, strict=True):
            if failure:
                # As from brentq: NaN raises a ValueError, running out of steps a RuntimeError.
                kind = RuntimeError if failure == "maxiter" else ValueError
                self._fail(np.array([lane]), partial(_caused_by, kind(_BRENT_FAILURES[failure])))
        eta = np.full(size, np.nan)
        eta[solvable] = found.root
        solved = self._open(solvable)
        roots, residuals, offsets = self._certify(eta[solved], solved)

        if self.failures:
            raise self.failures[min(self.failures)]
        result_roots = np.empty(size)
        result_residuals = np.empty(size)
        result_offsets = np.empty(size)
        result_roots[solved], result_residuals[solved], result_offsets[solved] = (
            roots,
            residuals,
            offsets,
        )
        return result_roots, result_residuals, result_offsets

    def _certify(
        self, eta: np.ndarray, lanes: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Check each root against the unchanged density equation, as a fresh solve does."""
        mu, offset = self.edge_offsets(eta, lanes)
        temperature = self.temperatures[lanes]
        if self.intrinsic_gap is None:
            residual = np.abs(self(eta, lanes))
            unrepresentable = np.zeros(len(lanes), dtype=bool)
            loose = ~(residual <= 1e-12) & self._kept(lanes)
            if loose.any():
                # A root between two adjacent floats: no binary64 μ can meet the tolerance, a
                # limit of the representation, not a failed solve.
                below = self(np.nextafter(eta[loose], -np.inf), lanes[loose])
                above = self(np.nextafter(eta[loose], np.inf), lanes[loose])
                unrepresentable[loose] = np.sign(below) != np.sign(above)
        else:
            candidates = (mu, np.nextafter(mu, -np.inf), np.nextafter(mu, np.inf))
            signed = [
                self.intrinsic(candidate, (candidate - self.center) / temperature, temperature)
                for candidate in candidates
            ]
            residual, mu = np.abs(signed[0]), candidates[0]
            for value, candidate in zip(signed[1:], candidates[1:], strict=True):
                # The smallest residual, and of equal ones the lowest μ, as `min` of the tuples.
                magnitude = np.abs(value)
                better = (magnitude < residual) | ((magnitude == residual) & (candidate < mu))
                residual = np.where(better, magnitude, residual)
                mu = np.where(better, candidate, mu)
            unrepresentable = np.sign(signed[1]) != np.sign(signed[2])
            offset = mu - self.intrinsic_gap
        loose = ~np.isfinite(residual) | (residual > 1e-12)
        for index in np.flatnonzero(loose):
            lane = int(lanes[index])
            lane_residual = float(residual[index])
            self.failures.setdefault(
                lane,
                ChemicalPotentialError(
                    float(self.temperatures[lane]),
                    "no representable chemical potential meets the density tolerance"
                    if unrepresentable[index] and np.isfinite(lane_residual)
                    else "density residual exceeds tolerance",
                    lane_residual,
                ),
            )
        return mu, residual, offset


_BRENT_FAILURES = {
    "nan": "the density balance is NaN; solver cannot continue",
    "sign": "the density balance has one sign at both ends of the bracket",
    "maxiter": "the density solve did not converge in 256 iterations",
}


def _caused_by(cause: Exception, temperature: float) -> ChemicalPotentialError:
    error = ChemicalPotentialError(temperature, "bracketed density solve failed")
    error.__cause__ = cause
    return error


def _min_zero(values: np.ndarray) -> np.ndarray:
    """min(value, 0.0) for each value, as Python's `min` takes it, NaN and -0.0 included."""
    return np.where(0.0 < values, 0.0, values)


def spb_chemPot_diagnostics(
    temp_array: np.ndarray, band_mass: float, fermi_energy: float
) -> ChemicalPotentialResult:
    """Return SPB roots and their density checks, or raise ChemicalPotentialError."""
    return _chemical_potential_diagnostics(temp_array, band_mass, fermi_energy)


def dpb_chemPot_diagnostics(
    temp_array: np.ndarray, gap: float, meff: float, fermi_energy: float, degen: float
) -> ChemicalPotentialResult:
    """Return DPB roots and their density checks, or raise ChemicalPotentialError."""
    return _chemical_potential_diagnostics(temp_array, meff, fermi_energy, gap, degen)


# Calculates the temperature-dependent chemical potential of a single band
def spb_chemPot_vs_temp(
    temp_array: np.ndarray, band_mass: float, fermi_energy: float
) -> np.ndarray:
    return spb_chemPot_diagnostics(temp_array, band_mass, fermi_energy).chemical_potential


# Calculates the temperature-dependent chemical potential of two bands
def dpb_chemPot_vs_temp(
    temp_array: np.ndarray, gap: float, meff: float, fermi_energy: float, degen: float
) -> np.ndarray:
    result = dpb_chemPot_diagnostics(temp_array, gap, meff, fermi_energy, degen)
    if result.band_2_offset_k is None:
        return result.chemical_potential
    return EdgeReferencedPotential(result.chemical_potential, result.band_2_offset_k, gap)


def _scaled_integrals(order: float, reduced: np.ndarray) -> np.ndarray:
    return scaled_fermi_integrals(order, np.asarray(reduced, dtype=float))


def _band_seebeck(reduced: np.ndarray, mass_sign: float) -> np.ndarray:
    mean = np.empty_like(reduced)
    # For eta >= 40 the exponentially small parts of F0 and F1 are below the
    # precision of the ratio. Cancel the leading eta analytically.
    degenerate = reduced >= 40.0
    mean[degenerate] = (np.pi**2 / 3) / reduced[degenerate]
    x = reduced[~degenerate]
    mean[~degenerate] = 2 * _scaled_integrals(1, x) / _scaled_integrals(0, x) - x
    return -mass_sign * (kB / e) * mean


def _band_lorenz(reduced: np.ndarray) -> np.ndarray:
    variance = np.empty_like(reduced)
    degenerate = reduced >= 40.0
    variance[degenerate] = np.pi**2 / 3 - (np.pi**2 / 3 / reduced[degenerate]) ** 2
    x = reduced[~degenerate]
    f0 = _scaled_integrals(0, x)
    variance[~degenerate] = (
        3 * _scaled_integrals(2, x) / f0 - (2 * _scaled_integrals(1, x) / f0) ** 2
    )
    return (kB / e) ** 2 * variance


def _dpb_reduced_potentials(
    temperatures: np.ndarray,
    mass: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    potentials: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if potentials is None:
        potentials = dpb_chemPot_vs_temp(temperatures, gap, mass, fermi_energy, degen)
    return (
        -np.asarray(potentials, dtype=float) / temperatures,
        np.sign(mass) * band_2_offset(potentials, gap) / temperatures,
    )


def _dpb_conductivity_weights(
    reduced1: np.ndarray, reduced2: np.ndarray, conductivity_factor: float | np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    with np.errstate(divide="ignore"):
        # Use log sigma2/sigma1 before either raw conductivity underflows.
        # A zero relative amplitude describes an absent second channel. The amplitude is one
        # number at every temperature, as for acPh and dis; a mixed mechanism whose relative
        # amplitude varies with T, such as acPhDis, must pass it per temperature.
        log_ratio = (
            np.minimum(reduced2, 0.0)
            - np.minimum(reduced1, 0.0)
            + np.log(_scaled_integrals(0, reduced2) / _scaled_integrals(0, reduced1))
            + np.log(np.abs(conductivity_factor))
        )
    weight1, weight2 = expit(-log_ratio), expit(log_ratio)
    negative = np.broadcast_to(np.asarray(conductivity_factor) < 0, log_ratio.shape)
    if negative.any():
        # The low-level curve API accepts signed amplitudes. Use the signed
        # denominator, with expm1 resolving near cancellation.
        x = log_ratio[negative]
        norm = -np.expm1(-np.abs(x))
        difference = np.where(x > 0, -norm, norm)
        with np.errstate(divide="ignore", invalid="ignore"):
            weight1[negative] = np.exp(-np.maximum(x, 0)) / difference
            weight2[negative] = -np.exp(np.minimum(x, 0)) / difference
    return weight1, weight2


def _dpb_seebeck_contributions(
    reduced1: np.ndarray, reduced2: np.ndarray, mass: float, conductivity_factor: float | np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    weight1, weight2 = _dpb_conductivity_weights(reduced1, reduced2, conductivity_factor)
    return (
        weight1 * _band_seebeck(reduced1, -1),
        weight2 * _band_seebeck(reduced2, float(np.sign(mass))),
    )


def dpb_lorenz_moments(
    temperatures: np.ndarray,
    mass: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    relative_amplitude: float | np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return L = w₁L₁ + w₂L₂, each band's own L, and the bipolar part w₁w₂(S₁ − S₂)².

    L leaves the bipolar part out, as κ_e = LσT and κ_bip = L_bip σT are reported apart.
    """
    # Equal temperature factors cancel in the acoustic and disorder weights. Mixed scattering
    # supplies its relative amplitude for each temperature.
    x1, x2 = _dpb_reduced_potentials(temperatures, mass, gap, fermi_energy, degen)
    weight1, weight2 = _dpb_conductivity_weights(x1, x2, relative_amplitude / abs(mass))
    difference = _band_seebeck(x1, -1) - _band_seebeck(x2, float(np.sign(mass)))
    band1, band2 = _band_lorenz(x1), _band_lorenz(x2)
    bipolar = weight1 * weight2 * difference**2
    effective = weight1 * band1 + weight2 * band2
    return effective, band1, band2, bipolar


def spb_lorNum_vs_temp(temp_array: np.ndarray, fermi_energy: float, band_mass: float) -> np.ndarray:
    potentials = spb_chemPot_vs_temp(temp_array, band_mass, fermi_energy)
    return _band_lorenz(np.sign(band_mass) * potentials / temp_array)


def dpb_lorNum_vs_temp(
    temp_array: np.ndarray, meff: float, gap: float, fermi_energy: float, degen: float
) -> tuple[np.ndarray, np.ndarray]:
    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen)
    return _band_lorenz(x1), _band_lorenz(x2)


"""
#################################################
Functions used for calculating the thermoelectric properties
#################################################
"""

"""
SPB
"""


# Calculates the Seebeck coefficient of a single band
def spb_see_vs_temp(
    temp_array: np.ndarray,
    fermi_energy: float,
    band_mass: float,
    scal_fac: float = 1.0,
    *,
    potentials: np.ndarray | None = None,
) -> np.ndarray:
    """Calculates the Seebeck coefficient of a single bands at various temperatures for the
    only-Seebeck mode

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    fermi_energy : float
        Fitting parameter, representing the position of the Fermi energy with respect to the maximum
        of the band
    band_mass : float
        Mass of the band
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of Seebeck coefficient values
    """

    if potentials is None:
        potentials = spb_chemPot_vs_temp(temp_array, band_mass, fermi_energy)
    sign = float(np.sign(band_mass))
    return scal_fac * _band_seebeck(sign * potentials / temp_array, sign)


# Calculates the electrical resistivity of a single band for acoustic-phonon scattering
def spb_rho_vs_temp_acPh(
    temp_array: np.ndarray, sig: np.ndarray, para_A: float, scal_fac: float = 1.0
) -> np.ndarray:
    """Calculates the resistivity of a single band at various tempeatures for a given
    acoustic-phonon scattering parameter.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig : numpy.ndarray
        'Pristine' conductivity of the band, calculated with mass = mass_sign, K = 1 and beta = 0 at
        the temperatures given by temp_array
    para_A : float
        Fitting parameter, representing the prefactor of acoustic-phonon scattering
    scal_fac : float
        Scaling factor, by which the function is multiplied

    Returns
    -------
    out : numpy.ndarray
        Numpy array of resistivity values
    """

    return scal_fac / (para_A * sig)


# Calculates the electrical conductivity of a single band for acoustic-phonon scattering
def spb_elecCond_vs_temp_acPh(
    temp_array: np.ndarray, sig: np.ndarray, para_A: float, scal_fac: float = 1.0
) -> np.ndarray:
    """Calculates the electrical conductivity of a single band at various temperatures for a given
    acoustic-phonon scattering parameter.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig : numpy.ndarray
        'Pristine' conductivity of the band, calculated with mass = mass_sign, K = 1 and beta = 0 at
        the temperatures given by temp_array
    para_A : float
        Fitting parameter, representing the prefactor of acoustic-phonon scattering
    scal_fac : float
        Scaling factor, by which the function is multiplied

    Returns
    -------
    out : numpy.ndarray
        Numpy array of electrical conductivity values
    """

    return scal_fac * para_A * sig


# Calculates the electrical resistivity of a single band for alloy-disorder scattering
def spb_rho_vs_temp_dis(
    temp_array: np.ndarray, sig: np.ndarray, para_A: float, scal_fac: float = 1.0
) -> np.ndarray:
    """Calculates the resistivity of a single band at various temperatures for a given
    alloy-disorder scattering parameter.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig : numpy.ndarray
        'Pristine' conductivity of the band, calculated with mass = mass_sign, K = 1 and beta = 0 at
        the temperatures given by temp_array
    para_A : float
        Fitting parameter, representing the prefactor of alloy-disorder scattering
    scal_fac : float
        Scaling factor, by which the function is multiplied

    Returns
    -------
    out : numpy.ndarray
        Numpy array of resistivity values
    """

    result: np.ndarray = scal_fac / (para_A * temp_array * sig)
    return result


# Calculates the electrical conductivity of a single band for alloy-disorder scattering
def spb_elecCond_vs_temp_dis(
    temp_array: np.ndarray, sig: np.ndarray, para_A: float, scal_fac: float = 1.0
) -> np.ndarray:
    """Calculates the electrical conductivity of a single band at various temperatures for a given
    alloy-disorder scattering parameter.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig : numpy.ndarray
        'Pristine' conductivity of the band, calculated with mass = mass_sign, K = 1 and beta = 0 at
        the temperatures given by temp_array
    para_A : float
        Fitting parameter, representing the prefactor of alloy-disorder scattering
    scal_fac : float
        Scaling factor, by which the function is multiplied

    Returns
    -------
    out : numpy.ndarray
        Numpy array of electrical conductivity values
    """

    result: np.ndarray = scal_fac * para_A * temp_array * sig
    return result


# Calculates the electrical resistivity of a single band for acoustic-phonon and alloy-disorder
# scattering
def spb_rho_vs_temp_acPh_dis(
    T: np.ndarray, sig: np.ndarray, para_A: float, para_B: float, scal_fac: float = 1.0
) -> np.ndarray:
    """Calculates the resistivity of a single band at various temperatures for a given set of
    acoustic-phonon and alloy-disorder scattering parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Numpy array containing all temperatures
    sig : numpy.ndarray
        'Pristine' conductivity of the band, calculated with mass = mass_sign, K = 1 and beta = 0 at
        the temperatures given by T
    para_A : float
        First fitting parameter, representing the prefactor of acoustic-phonon scattering
    para_B : float
        Second fitting parameter, representing the ratio of the prefactors of acoustic-phonon
        scattering to alloy-disorder scattering
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of resistivity values
    """

    result: np.ndarray = scal_fac / (para_A * T / (para_B + T) * sig)
    return result


# Calculates the electrical conductivity of a single band for acoustic-phonon and alloy-disorder
# scattering
def spb_elecCond_vs_temp_acPh_dis(
    temp_array: np.ndarray, sig: np.ndarray, para_A: float, para_B: float, scal_fac: float = 1.0
) -> np.ndarray:
    """Calculates the electrical conductivity of a single band at various temperatures for a given
    set of acoustic-phonon and alloy-disorder scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig : numpy.ndarray
        'Pristine' conductivity of the band, calculated with mass = mass_sign, K = 1 and beta = 0 at
        the temperatures given by temp_array
    para_A : float
        First fitting parameter, representing the prefactor of acoustic-phonon scattering
    para_B : float
        Second fitting parameter, representing the ratio of the prefactors of acoustic-phonon
        scattering to alloy-disorder scattering
    scal_fac : float
        Scaling factor, by which the function is multiplied

    Returns
    -------
    out : numpy.ndarray
        Numpy array of electrical conductivity values
    """

    result: np.ndarray = scal_fac * para_A * temp_array / (para_B + temp_array) * sig
    return result


# A chemical potential whose carrier density is further than this, relatively, from the density at
# T = 0 is no root, and is left out rather than used.
MAX_DENSITY_MISMATCH = 1e-6


def _conserves_density(
    chemical_potential: np.ndarray, T: np.ndarray, mass_sign: float, fermi_energy: float
) -> np.ndarray:
    """Whether each chemical potential keeps the carrier density at T = 0, or there is none."""
    target = spb_carCon(fermi_energy, mass_sign, 0)
    if not np.isfinite(target) or target <= 0:
        # With no carriers at T = 0 there is no density to keep, as with E_F on the other side.
        return np.ones(T.shape, dtype=bool)
    usable = np.zeros(T.shape, dtype=bool)
    for index, (mu, temp) in enumerate(zip(chemical_potential, T, strict=True)):
        if np.isfinite(mu):
            density = spb_carCon(mu, mass_sign, temp)
            usable[index] = abs(density - target) <= MAX_DENSITY_MISMATCH * target
    return usable


# Calculates the Hall coefficient of a single band
def spb_hall_vs_temp(
    T: np.ndarray,
    fermi_energy: float,
    mass_sign: float,
    para_E: float | list[float],
    scal_fac: float = 1.0,
    *,
    potentials: np.ndarray | None = None,
) -> np.ndarray:
    """Calculates the Hall coefficient of a single band at various temperatures

    Parameters
    ----------
    T : numpy.ndarray
        Numpy array containing all temperatures
    fermi_energy : float
        Position of the Fermi energy with respect to the maximum of the band
    mass_sign : float
        Sign of the band mass; -1 vor valence band, +1 for conduction band
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of Hall coefficient values
    """

    factor = 3 * hbar**3 * np.pi**2 / (e * (2 * kB * me) ** (3 / 2)) * 0.5
    temperatures = np.asarray(T, dtype=float)
    if potentials is None:
        potentials = spb_chemPot_vs_temp(temperatures, mass_sign, fermi_energy)
    chemical_potential = potentials
    usable = _conserves_density(chemical_potential, temperatures, mass_sign, fermi_energy)
    result = np.full_like(temperatures, np.nan)
    if usable.any():
        at = temperatures[usable]
        x = mass_sign * chemical_potential[usable] / at
        f0 = _scaled_integrals(0, x)
        prefactor = factor * at**-1.5 * scal_fac / np.asarray(para_E, dtype=float)
        # One inverse Boltzmann factor survives. Apply it after moving the
        # prefactor into log space so an intermediate exp(-eta) cannot overflow.
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            log_magnitude = (
                np.log(np.abs(prefactor))
                + np.log(_scaled_integrals(-0.5, x))
                - 2 * np.log(f0)
                - np.minimum(x, 0.0)
            )
            result[usable] = np.copysign(np.exp(log_magnitude), prefactor)
    return result


"""
DPB
"""


# Calculates the Seebeck coefficient of two bands for the Seebeck-only mode
def dpb_see_vs_temp(
    T: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    scal_fac: float = 1.0,
    *,
    potentials: np.ndarray | None = None,
) -> np.ndarray:
    """Calculates the Seebeck coefficient of two bands at various temperatures for the Seebeck-only
    mode

    Parameters
    ----------
    T : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the inverse degeneracies
    gap : numpy.ndarray
        Band gap, i.e. the distance between the minima/maxima of the parabolas
    fermi_energy : float
        Position of the Fermi energy with respect to the maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of Seebeck coefficient values
    """

    x1, x2 = _dpb_reduced_potentials(T, meff, gap, fermi_energy, degen, potentials)
    see1, see2 = _dpb_seebeck_contributions(x1, x2, meff, 1 / abs(meff))
    result: np.ndarray = scal_fac * (see1 + see2)
    return result


# Calculates the Seebeck coefficient of two bands if scattering times of acoustic-phonon and
# alloy-disorder scattering are considered
def dpb_see_vs_temp_double_scatter(
    temp_array: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    para_B: float,
    para_C: float,
    para_D: float,
    scal_fac: float = 1.0,
    *,
    potentials: np.ndarray | None = None,
) -> np.ndarray:
    """Calculates the Seebeck coefficient of two bands at various temperatures for a given set of
    band-structure and scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        First fitting parameter, representing the ratio of the band mass of band 2 to band 1,
        weighted by the degeneracy
    gap : numpy.ndarray
        Second fitting parameter, representing the band gap, i.e. the distance between the
        minima/maxima of the parabolas
    ef : float
        Third fitting parameter, representing the position of the Fermi energy with respect to the
        maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_B : float
        Parameter fitted in 'rho_vs_temp_acPh_dis', representing the ratio of the prefactors of
        acoustic-phonon scattering of band 2 to band 1
    para_C : float
        Parameter fitted in 'rho_vs_temp_acPh_dis', representing the ratio of the prefactors of
        acoustic-phonon scattering to alloy-disorder scattering of band 1
    para_D : float
        Parameter fitted in 'rho_vs_temp_acPh_dis', representing the ratio of the prefactors of
        acoustic-phonon scattering to alloy-disorder scattering of band 2
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of Seebeck coefficient values

    See also
    -------
    rho_vs_temp_acPh_dis : Returns an array of resistivity values
    """

    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen, potentials)
    see1, see2 = _dpb_seebeck_contributions(
        x1, x2, meff, para_B * (para_C + temp_array) / (para_D + temp_array) / abs(meff)
    )
    result: np.ndarray = scal_fac * (see1 + see2)
    return result


# Calculates the Seebeck coefficient of two bands if scattering times of either acoustic-phonon or
# alloy-disorder scattering are considered
def dpb_see_vs_temp_single_scatter(
    temp_array: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    para_B: float,
    scal_fac: float = 1.0,
    *,
    potentials: np.ndarray | None = None,
) -> np.ndarray:
    """Calculates the Seebeck coefficient of two bands at various temperatures for a given set of
    band-structure scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        First fitting parameter, representing the ratio of the band mass of band 2 to band 1,
        weighted by the degeneracy
    gap : numpy.ndarray
        Second fitting parameter, representing the band gap, i.e. the distance between the
        minima/maxima of the parabolas
    fermi_energy : float
        Third fitting parameter, representing the position of the Fermi energy with respect to the
        maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_B : float
        Parameter fitted in 'dpb_rho_vs_temp_acPh' or 'dpb_rho_vs_temp_dis', representing the ratio
        of the prefactors of either acoustic-phonon or alloy-disorder scattering of band 2 to band 1
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of Seebeck coefficient values
    """

    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen, potentials)
    see1, see2 = _dpb_seebeck_contributions(x1, x2, meff, para_B / abs(meff))
    result: np.ndarray = scal_fac * (see1 + see2)
    return result


# Calculates the electrical resistivity of two bands for acoustic-phonon scattering
def dpb_rho_vs_temp_acPh(
    T: np.ndarray,
    f0_1: np.ndarray,
    f0_2: np.ndarray,
    para_A: float,
    para_B: float,
    meff: float,
    scal_fac: float = 1.0,
) -> np.ndarray:
    """Calculates the resistivity of two bands at various temperatures for a given set of scattering
    parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Numpy array containing all temperatures
    sig1 : numpy.ndarray
        'Pristine' conductivity of band 1, calculated with mass = -1, K = 1 and beta = 0 at the
        temperatures given by T
    sig2 : numpy.ndarray
        'Pristine' conductivity of band 2, calculated with mass = numpy.sign(meff), K = 1 and beta =
        0 at the temperatures given by T
    para_A : float
        First fitting parameter, representing the prefactor of acoustic-phonon scattering of band 1
    para_B : float
        Second fitting parameter, representing the ratio of the prefactors of acoustic-phonon
        scattering of band 2 to band 1
    meff : float
        Parameter, representing the ratio of the band mass of band 2 to band 1, weighted by the
        degeneracy
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of resistivity values
    """

    return scal_fac / (para_A * (f0_1 + 1 / abs(meff) * para_B * f0_2))


# Calculates the electrical resistivity of two bands for alloy-disorder scattering
def dpb_rho_vs_temp_dis(
    T: np.ndarray,
    f0_1: np.ndarray,
    f0_2: np.ndarray,
    para_A: float,
    para_B: float,
    meff: float,
    scal_fac: float = 1.0,
) -> np.ndarray:
    """Calculates the resistivity of two bands at various temperatures for a given set of
    alloy-disorder scattering parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Numpy array containing all temperatures
    sig1 : numpy.ndarray
        'Pristine' conductivity of band 1, calculated with mass = -1, K = 1 and beta = 0 at the
        temperatures given by T
    sig2 : numpy.ndarray
        'Pristine' conductivity of band 2, calculated with mass = numpy.sign(meff), K = 1 and beta =
        0 at the temperatures given by T
    para_A : float
        First fitting parameter, representing the prefactor of alloy-disorder scattering of band 1
    para_B : float
        Second fitting parameter, representing the ratio of the prefactors of alloy-disorder
        scattering of band 2 to band 1
    meff : float
        Parameter, representing the ratio of the band mass of band 2 to band 1, weighted by the
        degeneracy
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of resistivity values
    """

    return scal_fac / (para_A * T * (f0_1 + 1 / abs(meff) * para_B * f0_2))


# Calculates the electrical resistivity of two bands for acoustic-phonon and alloy-disorder
# scattering
def dpb_rho_vs_temp_acPh_dis(
    T: np.ndarray,
    f0_1: np.ndarray,
    f0_2: np.ndarray,
    para_A: float,
    para_B: float,
    para_C: float,
    para_D: float,
    meff: float,
    scal_fac: float = 1.0,
) -> np.ndarray:
    """Calculates the resistivity of two bands at various temperatures for a given set of scattering
    parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Numpy array containing all temperatures
    sig1 : numpy.ndarray
        'Pristine' conductivity of band 1, calculated with mass = -1, K = 1 and beta = 0 at the
        temperatures given by T
    sig2 : numpy.ndarray
        'Pristine' conductivity of band 2, calculated with mass = numpy.sign(meff), K = 1 and beta =
        0 at the temperatures given by T
    para_A : float
        First fitting parameter, representing the prefactor of acoustic-phonon scattering of band 1
    para_B : float
        Second fitting parameter, representing the ratio of the prefactors of acoustic-phonon
        scattering of band 2 to band 1
    para_C : float
        Third fitting parameter, representing the ratio of the prefactors of acoustic-phonon
        scattering to alloy-disorder scattering of band 1
    para_D : float
        Fourth fitting parameter, representing the ratio of the prefactors of acoustic-phonon
        scattering to alloy-disorder scattering of band 2
    meff : float
        Parameter, representing the ratio of the band mass of band 2 to band 1, weighted by the
        degeneracy
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray
        Numpy array of resistivity values
    """

    return scal_fac / (
        para_A * T * (f0_1 / (para_C + T) + 1 / abs(meff) * para_B * f0_2 / (para_D + T))
    )


# Calculates the Hall coefficient of two bands for acoustic-phonon scattering
def dpb_hall_vs_temp_acPh(
    T: np.ndarray,
    rho: np.ndarray,
    f_m05_1: np.ndarray,
    f_m05_2: np.ndarray,
    meff: float,
    degen: float,
    para_A: float,
    para_B: float,
    para_E: float | list[float],
    scal_fac: float = 1.0,
    *,
    band_1_degeneracy: float = 1.0,
) -> np.ndarray:
    """
    Calculates the Hall coefficient of two bands at various temperatures for a given set of
    band-structure, scattering and mass parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Temperature
    rho : numpy.ndarray
        Total resistivity at the temperatures given by T
    f_m05_1 : numpy.ndarray
        Fermi integral of -0.5th order of band 1 at the temperatures given by T
    f_m05_2 : numpy.ndarray
        Fermi integral of -0.5th order of band 2 at the temperatures given by T
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_A : float
        Scattering-related parameter, proportional to the prefactor of acoustic-phonon scattering of
        band 1
    para_B : float
        Scattering-related parameter, proportional to the ratio of the prefactors of acoustic-phonon
        scattering of band 2 to band 1
    para_E : float
        Fitting parameter, proportional to the mass of band 1
    scal_fac : float
        Scaling factor, by which the function is multiplied for improved fitting convergence
    band_1_degeneracy : float
        Absolute valley multiplicity of band 1. The relative valley weight is in degen.
    Returns
    -------
    out : numpy.ndarray
        Numpy array of Hall coefficient values
    """

    factor = 3 * hbar**3 * np.pi**2 / (e * (2 * kB * me) ** (3 / 2)) * 0.5
    result: np.ndarray = (
        factor
        * T ** (-1.5)
        * scal_fac
        * rho
        * para_A**2
        / para_E
        / band_1_degeneracy
        * (
            f_m05_1
            - np.sign(meff)
            / degen ** (5 / 2)
            / (np.abs(meff)) ** (3 / 2)
            * (para_B / meff) ** 2
            * f_m05_2
        )
        * rho
    )
    return result


# Calculates the Hall coefficient of two bands for alloy-disorder scattering
def dpb_hall_vs_temp_dis(
    T: np.ndarray,
    rho: np.ndarray,
    f_m05_1: np.ndarray,
    f_m05_2: np.ndarray,
    meff: float,
    degen: float,
    para_A: float,
    para_B: float,
    para_E: float | list[float],
    scal_fac: float = 1.0,
    *,
    band_1_degeneracy: float = 1.0,
) -> np.ndarray:
    """
    Calculates the Hall coefficient of two bands at various temperatures for a given set of
    band-structure, scattering and mass parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Temperature
    rho : numpy.ndarray
        Total resistivity at the temperatures given by T
    f_m05_1 : numpy.ndarray
        Fermi integral of -0.5th order of band 1 at the temperatures given by T
    f_m05_2 : numpy.ndarray
        Fermi integral of -0.5th order of band 2 at the temperatures given by T
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_A : float
        Scattering-related parameter, proportional to the prefactor of acoustic-phonon scattering of
        band 1
    para_B : float
        Scattering-related parameter, proportional to the ratio of the prefactors of acoustic-phonon
        scattering of band 2 to band 1
    para_E : float
        Free parameter, proportional to the mass of band 1
    scal_fac : float
        Scaling factor, by which the function is multiplied for improved fitting convergence
    band_1_degeneracy : float
        Absolute valley multiplicity of band 1. The relative valley weight is in degen.
    Returns
    -------
    out : numpy.ndarray
        Numpy array of Hall coefficient values
    """

    factor = 3 * hbar**3 * np.pi**2 / (e * (2 * kB * me) ** (3 / 2)) * 0.5
    result: np.ndarray = (
        factor
        * T ** (0.5)
        * scal_fac
        * rho
        * para_A**2
        / para_E
        / band_1_degeneracy
        * (
            f_m05_1
            - np.sign(meff)
            / degen ** (5 / 2)
            / (np.abs(meff)) ** (3 / 2)
            * (para_B / meff) ** 2
            * f_m05_2
        )
        * rho
    )
    return result


# Calculates the Hall coefficient of two bands for acoustic-phonon and alloy-disorder scattering
def dpb_hall_vs_temp_acPh_dis(
    T: np.ndarray,
    rho: np.ndarray,
    f_m05_1: np.ndarray,
    f_m05_2: np.ndarray,
    meff: float,
    degen: float,
    para_A: float,
    para_B: float,
    para_C: float,
    para_D: float,
    para_E: float | list[float],
    scal_fac: float = 1.0,
    *,
    band_1_degeneracy: float = 1.0,
) -> np.ndarray:
    """
    Calculates the Hall coefficient of two bands at various temperatures for a given set of
    band-structure, scattering and mass parameters.

    Parameters
    ----------
    T : numpy.ndarray
        Temperature
    rho : numpy.ndarray
        Total resistivity at the temperatures given by T
    f_m05_1 : numpy.ndarray
        Fermi integral of -0.5th order of band 1 at the temperatures given by T
    f_m05_2 : numpy.ndarray
        Fermi integral of -0.5th order of band 2 at the temperatures given by T
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_A : float
        Scattering-related parameter, proportional to the prefactor of acoustic-phonon scattering of
        band 1
    para_B : float
        Scattering-related parameter, proportional to the ratio of the prefactors of acoustic-phonon
        scattering of band 2 to band 1
    para_C : float
        Scattering-related parameter, proportional to the ratio of the prefactors of acoustic-phonon
        scattering to alloy-disorder scattering of band 1
    para_D : float
        Scattering-related parameter, proportional to the ratio of the prefactors of acoustic-phonon
        scattering to alloy-disorder scattering of band 2
    para_E : float
        Fitting parameter, proportional to the mass of band 1
    scal_fac : float
        Scaling factor, by which the function is multiplied for improved fitting convergence
    band_1_degeneracy : float
        Absolute valley multiplicity of band 1. The relative valley weight is in degen.
    Returns
    -------
    out : numpy.ndarray
        Numpy array of Hall coefficient values
    """

    factor = 3 * hbar**3 * np.pi**2 / (e * (2 * kB * me) ** (3 / 2)) * 0.5
    result: np.ndarray = (
        factor
        * T ** (0.5)
        * scal_fac
        * rho
        * para_A**2
        / para_E
        / band_1_degeneracy
        * (
            (1 / (para_C + T)) ** 2 * f_m05_1
            - np.sign(meff)
            / degen ** (5 / 2)
            / (np.abs(meff)) ** (3 / 2)
            * (para_B / meff / (para_D + T)) ** 2
            * f_m05_2
        )
        * rho
    )
    return result


"""
Individual contributions
"""


# Calculates the individual Seebeck coefficients of two bands
def dpb_ind_see_vs_temp(
    temp_array: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual Seebeck coefficients of two bands at various temperatures for the
    Seebeck-only mode

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the inverse degeneracies
    gap : numpy.ndarray
        Band gap, i.e. the distance between the minima/maxima of the parabolas
    fermi_energy : float
        Position of the Fermi energy with respect to the maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    scal_fac : float
        Scaling factor, by which both functions are multiplied

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy array of individual Seebeck coefficients
    """

    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen)
    return scal_fac * _band_seebeck(x1, -1), scal_fac * _band_seebeck(x2, float(np.sign(meff)))


# Calculates the individual contributions to the Seebeck coefficient of two bands for the
# Seebeck-only mode
def dpb_indCont_see_vs_temp(
    temp_array: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual contributions to the Seebeck coefficient of two bands at various
    temperatures for the Seebeck-only mode

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the inverse degeneracies
    gap : numpy.ndarray
        Band gap, i.e. the distance between the minima/maxima of the parabolas
    fermi_energy : float
        Position of the Fermi energy with respect to the maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    scal_fac : float
        Scaling factor, by which both functions are multiplied

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy array of individual Seebeck coefficient contributions
    """

    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen)
    see1, see2 = _dpb_seebeck_contributions(x1, x2, meff, 1 / abs(meff))
    return scal_fac * see1, scal_fac * see2


# Calculates the individual contributions to the Seebeck coefficient of two bands if scattering
# times of acoustic-phonon and alloy-disorder scattering are considered
def dpb_indCont_see_vs_temp_double_scatter(
    temp_array: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    para_B: float,
    para_C: float,
    para_D: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual contributions to the Seebeck coefficient of two bands at various
    temperatures for a given set of band-structure and scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    gap : numpy.ndarray
        Band gap, i.e. the distance between the minima/maxima of the parabolas
    fermi_energy : float
        Position of the Fermi energy with respect to the maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_B : float
        Ratio of the prefactors of acoustic-phonon scattering of band 2 to band 1
    para_C : float
        Ratio of the prefactors of acoustic-phonon scattering to alloy-disorder scattering of band 1
    para_D : float
        Ratio of the prefactors of acoustic-phonon scattering to alloy-disorder scattering of band 2
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy array of individual Seebeck coefficient contributions
    """

    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen)
    see1, see2 = _dpb_seebeck_contributions(
        x1, x2, meff, para_B * (para_C + temp_array) / (para_D + temp_array) / abs(meff)
    )
    return scal_fac * see1, scal_fac * see2


# Calculates the individual contributions to the Seebeck coefficient of two bands if scattering
# times of either acoustic-phonon or alloy-disorder scattering are considered
def dpb_indCont_see_vs_temp_single_scatter(
    temp_array: np.ndarray,
    meff: float,
    gap: float,
    fermi_energy: float,
    degen: float,
    para_B: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual contributions to the Seebeck coefficient of two bands at various
    temperatures for a given set of band-structure scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    gap : numpy.ndarray
        Band gap, i.e. the distance between the minima/maxima of the parabolas
    fermi_energy : float
        Position of the Fermi energy with respect to the maximum of band 1
    degen : float
        Ratio of the degeneracy of band 2 to band 1
    para_B : float
        Parameter fitted in 'dpb_rho_vs_temp_acPh' or 'dpb_rho_vs_temp_dis', representing the ratio
        of the prefactors of either acoustic-phonon or alloy-disorder scattering of band 2 to band 1
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy array of individual Seebeck coefficient contributions
    """

    x1, x2 = _dpb_reduced_potentials(temp_array, meff, gap, fermi_energy, degen)
    see1, see2 = _dpb_seebeck_contributions(x1, x2, meff, para_B / abs(meff))
    return scal_fac * see1, scal_fac * see2


# Calculates the individual electrical conductivities of two bands for acoustic-phonon scattering
def dpb_ind_elecCond_vs_temp_acPh(
    temp_array: np.ndarray,
    f0_1: np.ndarray,
    f0_2: np.ndarray,
    para_A: float,
    para_B: float,
    meff: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual electrical conductivities of two bands at various temperatures for
    a given set of scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig1 : numpy.ndarray
        'Pristine' conductivity of band 1, calculated with mass = -1, K = 1 and beta = 0 at the
        temperatures given by temp_array
    sig2 : numpy.ndarray
        'Pristine' conductivity of band 2, calculated with mass = numpy.sign(meff), K = 1 and beta =
        0 at the temperatures given by temp_array
    para_A : float
        Prefactor of acoustic-phonon scattering of band 1
    para_B : float
        Ratio of the prefactors of acoustic-phonon scattering of band 2 to band 1
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy arrays of individual electrical conductivities
    """

    sig1 = scal_fac * para_A * f0_1
    sig2 = scal_fac * para_A * 1 / abs(meff) * para_B * f0_2

    return sig1, sig2


# Calculates the individual electrical conductivities of two bands for alloy-disorder scattering
def dpb_ind_elecCond_vs_temp_dis(
    temp_array: np.ndarray,
    f0_1: np.ndarray,
    f0_2: np.ndarray,
    para_A: float,
    para_B: float,
    meff: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual electrical conductivities of two bands at various temperatures for
    a given set of alloy-disorder scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig1 : numpy.ndarray
        'Pristine' conductivity of band 1, calculated with mass = -1, K = 1 and beta = 0 at the
        temperatures given by temp_array
    sig2 : numpy.ndarray
        'Pristine' conductivity of band 2, calculated with mass = numpy.sign(meff), K = 1 and beta =
        0 at the temperatures given by temp_array
    para_A : float
        Prefactor of alloy-disorder scattering of band 1
    para_B : float
        Ratio of the prefactors of alloy-disorder scattering of band 2 to band 1
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy arrays of individual electrical conductivities
    """

    sig1 = scal_fac * para_A * temp_array * f0_1
    sig2 = scal_fac * para_A * temp_array * 1 / abs(meff) * para_B * f0_2

    return sig1, sig2


# Calculates the individual electrical conductivities of two bands for acoustic-phonon and
# alloy-disorder scattering
def dpb_ind_elecCond_vs_temp_acPh_dis(
    temp_array: np.ndarray,
    f0_1: np.ndarray,
    f0_2: np.ndarray,
    para_A: float,
    para_B: float,
    para_C: float,
    para_D: float,
    meff: float,
    scal_fac: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculates the individual electrical conductivities of two bands at various temperatures for
    a given set of scattering parameters.

    Parameters
    ----------
    temp_array : numpy.ndarray
        Numpy array containing all temperatures
    sig1 : numpy.ndarray
        'Pristine' conductivity of band 1, calculated with mass = -1, K = 1 and beta = 0 at the
        temperatures given by temp_array
    sig2 : numpy.ndarray
        'Pristine' conductivity of band 2, calculated with mass = numpy.sign(meff), K = 1 and beta =
        0 at the temperatures given by temp_array
    para_A : float
        Prefactor of acoustic-phonon scattering of band 1
    para_B : float
        Ratio of the prefactors of acoustic-phonon scattering of band 2 to band 1
    para_C : float
        Ratio of the prefactors of acoustic-phonon scattering to alloy-disorder scattering of band 1
    para_D : float
        Ratio of the prefactors of acoustic-phonon scattering to alloy-disorder scattering of band 2
    meff : float
        Ratio of the band mass of band 2 to band 1, weighted by the degeneracy
    scal_fac : float
        Scaling factor, by which the function is multiplied for improvied fitting convergence

    Returns
    -------
    out : numpy.ndarray, numpy.ndarray
        Tuple of numpy arrays of individual electrical conductivities
    """

    sig1 = scal_fac * para_A * temp_array * f0_1 / (para_C + temp_array)
    sig2 = scal_fac * para_A * temp_array * 1 / abs(meff) * para_B * f0_2 / (para_D + temp_array)

    return sig1, sig2


# Calculates the individual temperature-dependent charge carrier concentrations of two bands
def dpb_ind_carCon_vs_temp(
    temp_array: np.ndarray, fermi_energy: float, meff: float, gap: float, degen: float
) -> tuple[np.ndarray, np.ndarray]:

    chemPot_array = dpb_chemPot_vs_temp(temp_array, gap, meff, fermi_energy, degen)
    offsets = band_2_offset(chemPot_array, gap)
    charCon1 = np.zeros(shape=len(temp_array))
    charCon2 = np.zeros(shape=len(temp_array))

    for i, temp in enumerate(temp_array):
        charCon1[i] = spb_carCon(chemPot_array[i], -1, temp) * (-1)
        charCon2[i] = spb_carCon(offsets[i], meff * degen ** (5 / 3), temp) * np.sign(meff)
    return charCon1, charCon2


"""
#################################################
Temporary helper functions
#################################################
"""


def parabolic_band(k: float, mass: float, energy: float) -> float:
    """Return E/k_B in K for k in nm^-1, signed mass in m_e, and edge energy in K."""
    if mass == 0.0 or not np.isfinite(mass):
        return float("nan")
    curvature = (hbar * 1e9) ** 2 / (2 * me * BOLTZMANN_EV_PER_K * e)
    return energy + curvature * k**2 / mass

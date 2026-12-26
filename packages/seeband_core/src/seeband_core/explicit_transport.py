"""Explicit parabolic bands at fixed signed carrier excess D=n-p in m^-3.

Curvature signs, positive single-valley masses and carrier charges are separate.
The constants are those of `constants.py` (CODATA 2022).
"""

import contextvars
import warnings
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from math import exp, isfinite, lgamma, log, pi
from typing import Literal

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from seeband_core import diagram_window
from seeband_core import grain_boundary as gb
from seeband_core import math_module as mm
from seeband_core.band_composition import less_than, log_fhalf_array, logsumexp_rows
from seeband_core.fermi_integrals import scaled_fermi_integral
from seeband_core.lane_roots import brentq_lanes
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    BandDiagramResult,
    CurveKind,
    ExplicitBands,
)
from seeband_core.transport import SCATTERING_LAWS, band_transport, fast_band_transport

# Band 2's edge from band 1's in K at each temperature, beside μ, for a band offset with a slope.
BAND_2_EDGE_CURVE = "band_2_edge_k"
_SIGNS = {"vb_vb": (-1, -1), "vb_cb": (-1, 1), "cb_cb": (1, 1)}
# Each band's electron sign by configuration, +1 conduction and −1 valence, for other modules.
BAND_SIGNS = _SIGNS
_LOG_TINY = log(np.finfo(float).tiny)
_ROOT_CACHE: contextvars.ContextVar[
    dict[tuple[object, ...], tuple[np.ndarray, np.ndarray, np.ndarray]] | None
] = contextvars.ContextVar("explicit_density_root_cache", default=None)

# "seebeck_hall": S and R_H from the bands' conductivity shares, for the strict structure step
# only; not a curve the app offers.
TransportKind = CurveKind | Literal["seebeck_hall"]


@contextmanager
def reuse_explicit_potentials() -> Iterator[None]:
    """Bounded root reuse within a caller-owned fit/evaluation scope only."""
    if _ROOT_CACHE.get() is not None:
        yield
        return
    token = _ROOT_CACHE.set({})
    try:
        yield
    finally:
        _ROOT_CACHE.reset(token)


@contextmanager
def independent_explicit_potentials() -> Iterator[None]:
    """Bypass scoped root reuse for terminal audits and independent evaluations."""
    token = _ROOT_CACHE.set(None)
    try:
        yield
    finally:
        _ROOT_CACHE.reset(token)


def _bands(
    configuration: str, p: Mapping[str, float], n1: float, n2: float
) -> tuple[tuple[int, int], np.ndarray, np.ndarray, np.ndarray]:
    if configuration not in _SIGNS:
        raise ValueError("Unknown explicit band configuration")
    mass = np.array([p["m1"], p["m1"] * p["mass_ratio"]], dtype=float)
    valleys = np.array([n1, n2], dtype=float)
    edges = np.array([0.0, p["band_offset_k"]], dtype=float)
    if (
        not np.isfinite(mass).all()
        or (mass <= 0).any()
        or not np.isfinite(valleys).all()
        or (valleys <= 0).any()
        or not np.isfinite(edges).all()
    ):
        raise ValueError("Explicit bands require finite positive masses/valleys and finite offset")
    if not np.equal(valleys, np.floor(valleys)).all():
        raise ValueError("Explicit valley counts must be positive integers")
    return _SIGNS[configuration], mass, valleys, edges


def _edges_at(settings: ExplicitBands, edges: np.ndarray, temperatures: np.ndarray) -> np.ndarray:
    """The two edges in K, or with a band offset slope one row of them per temperature."""
    if settings.band_offset_slope_ev_per_k == 0 or len(temperatures) == 0:
        return edges
    rows = np.tile(edges, (len(temperatures), 1))
    rows[:, 1] += settings.band_offset_shift_k(temperatures)
    return rows


def _log_prefactors(masses: np.ndarray, valleys: np.ndarray) -> np.ndarray:
    # Spin-2 DOS C_i sqrt(epsilon): energies in kelvin, density in m^-3.
    return np.log(valleys / (2 * pi**2)) + 1.5 * np.log(2 * masses * mm.me * mm.kB / mm.hbar**2)


def _log_fhalf(eta: float) -> float:
    if eta < -36:
        # Relative omitted FD correction < exp(-36)/2^1.5 < 1e-16.
        return eta + lgamma(1.5)
    # The fixed-node rule shared with transport.py, scaled by exp(-min(eta, 0)) so that it stays
    # representable. It agrees with adaptive quadrature to 3e-14 in the log for -36 <= eta <= 2000.
    return min(eta, 0.0) + log(scaled_fermi_integral(0.5, eta))


def _solve_potentials_one(  # noqa: C901, PLR0915 - the reference root solve; splitting it would reorder floating-point steps
    settings: ExplicitBands,
    masses: np.ndarray,
    valleys: np.ndarray,
    edges: np.ndarray,
    temperatures: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Roots μ in kelvin, each band's certified μ − edge in kelvin, and populations in m^-3.

    One temperature after another: the reference for `_solve_potentials`, which solves them all
    at once to the same bits, and its fallback. `edges` holds the two edges, or one row per
    temperature.
    """
    if edges.ndim == 2:
        solved = [
            _solve_potentials_one(settings, masses, valleys, row, np.array([temperature]))
            for row, temperature in zip(edges, temperatures, strict=True)
        ]
        mu, offsets_k, densities = (np.concatenate(parts) for parts in zip(*solved, strict=True))
        return mu, offsets_k, densities
    signs = np.asarray(_SIGNS[settings.band_configuration])
    doping = settings.net_electron_density_per_m3
    assert doping is not None
    if not isfinite(doping) or (np.all(signs == signs[0]) and signs[0] * doping <= 0):
        raise mm.NoFiniteChemicalPotentialError(
            None,
            "density sign is incompatible with bands",
            code="chemical_potential_explicit_density",
        )
    prefactors = _log_prefactors(masses, valleys)
    target_log = log(abs(doping)) if doping else -np.inf
    # A neutral VB+CB pair solves log(n/p) = 0 around the gap midpoint, so the root is continuous
    # through mirrored bands and lands on the exact midpoint when they are identical.
    intrinsic = settings.band_configuration == "vb_cb" and doping == 0
    midpoint = float(edges[1] / 2) if intrinsic else 0.0
    roots, offsets, populations = [], [], []
    for temperature in temperatures:

        def log_populations(
            offset: np.ndarray, temperature: float = float(temperature)
        ) -> np.ndarray:
            eta = signs * offset / temperature
            return np.asarray(
                prefactors + 1.5 * log(temperature) + np.array([_log_fhalf(x) for x in eta])
            )

        def balance(offset: np.ndarray) -> float:
            logs = log_populations(offset)
            if intrinsic:
                # (n-p)/(n+p) = tanh(log(n/p)/2), defined even where n and p round to zero.
                return float(np.tanh((logs[1] - logs[0]) / 2))
            # Relative SI density residual without ever subtracting underflowed zeros.
            scale = max(float(logsumexp(logs)), target_log)
            return float(
                np.dot(signs, np.exp(logs - scale)) - np.sign(doping) * exp(target_log - scale)
            )

        def solve_about(
            center: float, width: float, guess: float = 0.0, temperature: float = float(temperature)
        ) -> tuple[float, np.ndarray, float, bool]:
            """Best μ − edge_i for both bands, solved as a shift from `center`.

            Each offset is formed from the shift in one rounding, so the certified balance is the
            balance of exactly these offsets. Returns them with the absolute root, its residual and
            whether the root falls between two adjacent shifts.
            """

            def offsets_at(shift: float) -> np.ndarray:
                return (center - edges) + shift

            def shifted(shift: float) -> float:
                return balance(offsets_at(shift))

            for _ in range(128):
                if shifted(guess - width) <= 0 <= shifted(guess + width):
                    break
                width *= 2
            else:
                raise mm.ChemicalPotentialError(temperature, "explicit density bracket failed")
            # Solve to the resolution of binary64, as the legacy solver does. A fixed absolute
            # tolerance in kelvin is too coarse when the Fermi level is only a few kelvin into a
            # band.
            shift = brentq(
                shifted,
                guess - width,
                guess + width,
                xtol=np.nextafter(0.0, 1.0),
                rtol=4 * np.finfo(float).eps,
                maxiter=256,
            )
            # The root can lie between two adjacent floats: take the best representable one.
            below, above = float(np.nextafter(shift, -np.inf)), float(np.nextafter(shift, np.inf))
            candidates = [shift, below, above]
            if intrinsic:
                # The midpoint joins the candidates: for mirrored bands it balances exactly, and
                # then the two reduced energies are equal, so S and R_H cancel exactly along the
                # symmetric family.
                candidates.append(midpoint - center)
            residual, _, best = min(
                (abs(shifted(value)), abs(center + value - midpoint), value) for value in candidates
            )
            unrepresentable = residual > 1e-12 and bool(
                np.sign(shifted(below)) != np.sign(shifted(above))
            )
            return residual, offsets_at(best), center + best, unrepresentable

        width = max(1.0, temperature, abs(float(edges[1])))
        residual, offset, root, unrepresentable = solve_about(midpoint, width)
        if not intrinsic and abs(root - float(edges[1])) < abs(root):
            # Near band 2's edge, solve in its own coordinate μ − E₂. A few kelvin from a distant
            # edge one float of absolute μ can move the density by more than the tolerance,
            # while μ − E₂ there resolves the root (#264).
            # The first root brackets the second within a few floats of it. If this coordinate
            # cannot bracket it, the first root and its own certificate stand.
            try:
                near = solve_about(
                    float(edges[1]),
                    4 * float(np.spacing(max(abs(root), abs(float(edges[1]))))),
                    guess=root - float(edges[1]),
                )
            except (mm.ChemicalPotentialError, ValueError, RuntimeError):
                near = None
            if near is not None and near[0] <= residual:
                residual, offset, root, unrepresentable = near
        logs = log_populations(offset)
        # The neutral balance is certified in log space, so it holds even where n and p
        # underflow; a doped balance needs a representable density to compare with.
        underflow = not intrinsic and float(logsumexp(logs)) < _LOG_TINY
        if residual > 1e-12 or not isfinite(root) or underflow:
            raise mm.ChemicalPotentialError(
                float(temperature),
                "no representable chemical potential meets the density tolerance"
                if unrepresentable and isfinite(residual)
                else "explicit density precision cannot be certified",
                residual,
            )
        with np.errstate(over="ignore", under="ignore"):
            pop = np.exp(logs)
        if not np.isfinite(pop).all():
            raise mm.ChemicalPotentialError(
                float(temperature), "explicit density overflow", residual
            )
        roots.append(root)
        offsets.append(offset)
        populations.append(pop)
    return (
        np.asarray(roots),
        np.asarray(offsets).reshape(-1, 2),
        np.asarray(populations).reshape(-1, 2),
    )


def _solve_potentials(
    settings: ExplicitBands,
    masses: np.ndarray,
    valleys: np.ndarray,
    edges: np.ndarray,
    temperatures: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Roots μ in kelvin, each band's certified μ − edge in kelvin, and populations in m^-3.

    Every temperature is solved at once, each with its own brackets and Brent steps, as
    `_solve_potentials_one` solves it alone, and gets the same roots, offsets, populations and
    errors to the last bit. Where anything else would stop the lanes, the one-at-a-time solve runs
    instead, so that it raises exactly what it raises.
    """
    t = np.asarray(temperatures, dtype=float)
    # A caller that raises on floating-point errors, or turns their warnings into errors, gets
    # them where the one-at-a-time solve meets them: the lanes evaluate both branches of their
    # selections, and silence what they meet.
    trapping = any(mode in ("raise", "call") for mode in np.geterr().values()) or any(
        action == "error" and issubclass(RuntimeWarning, category)
        for action, _, category, _, _ in warnings.filters
    )
    if t.ndim != 1 or t.size == 0 or trapping or not np.array_equal(t, temperatures):
        return _solve_potentials_one(settings, masses, valleys, edges, temperatures)
    signs = np.asarray(_SIGNS[settings.band_configuration])
    doping = settings.net_electron_density_per_m3
    assert doping is not None
    if not isfinite(doping) or (np.all(signs == signs[0]) and signs[0] * doping <= 0):
        raise mm.NoFiniteChemicalPotentialError(
            None,
            "density sign is incompatible with bands",
            code="chemical_potential_explicit_density",
        )
    try:
        with np.errstate(all="ignore"):
            solved = _LaneBalance(settings, masses, valleys, edges, t, signs, doping).solve()
    except (_Fallback, ArithmeticError, ValueError, RuntimeError):
        solved = None
    if solved is None:
        return _solve_potentials_one(settings, masses, valleys, edges, temperatures)
    return solved


class _Fallback(Exception):
    """A lane met an error the one-temperature solve raises: let that solve raise it."""


class _LaneBalance:
    def __init__(
        self,
        settings: ExplicitBands,
        masses: np.ndarray,
        valleys: np.ndarray,
        edges: np.ndarray,
        temperatures: np.ndarray,
        signs: np.ndarray,
        doping: float,
    ) -> None:
        # One row of edges per temperature.
        self.edges = np.broadcast_to(edges, (len(temperatures), 2))
        self.t = temperatures
        self.signs = signs
        self.doping = doping
        self.prefactors = _log_prefactors(masses, valleys)
        self.log_temperature = 1.5 * np.array([log(float(value)) for value in temperatures])
        self.target_log = log(abs(doping)) if doping else -np.inf
        self.intrinsic = settings.band_configuration == "vb_cb" and doping == 0
        self.midpoint = self.edges[:, 1] / 2 if self.intrinsic else np.zeros(len(temperatures))

    def log_populations(self, offsets: np.ndarray, lanes: np.ndarray) -> np.ndarray:
        eta = self.signs * offsets / self.t[lanes, None]
        return np.asarray(
            (self.prefactors + self.log_temperature[lanes, None]) + log_fhalf_array(eta),
            dtype=float,
        )

    def balance(self, offsets: np.ndarray, lanes: np.ndarray) -> np.ndarray:
        logs = self.log_populations(offsets, lanes)
        if self.intrinsic:
            return np.asarray(np.tanh((logs[:, 1] - logs[:, 0]) / 2), dtype=float)
        total = logsumexp_rows(logs)
        # Python's max(total, target): the first unless the second is greater.
        scale = np.where(self.target_log > total, self.target_log, total)
        target = np.array([exp(self.target_log - value) for value in scale])
        return np.asarray(
            np.vecdot(np.exp(logs - scale[:, None]), self.signs) - np.sign(self.doping) * target,
            dtype=float,
        )

    def solve_about(
        self, lanes: np.ndarray, origin: np.ndarray, width: np.ndarray, guess: np.ndarray
    ) -> tuple[np.ndarray, ...]:
        """`solve_about` at each lane. Returns the solved lanes' positions, residuals, offsets,
        roots and unrepresentable flags; a lane that fails raises `_Fallback`."""
        edges, midpoint = self.edges[lanes], self.midpoint[lanes]

        def offsets_at(shift: np.ndarray, index: np.ndarray) -> np.ndarray:
            return np.asarray((origin[index, None] - edges[index]) + shift[:, None], dtype=float)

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
        if pending.size:
            raise _Fallback
        index = np.arange(count)
        roots = brentq_lanes(
            shifted,
            lower,
            upper,
            lower_value,
            upper_value,
            lanes=index,
            xtol=np.nextafter(0.0, 1.0),
            rtol=4 * np.finfo(float).eps,
            maxiter=256,
        )
        if (roots.failure != "").any():
            raise _Fallback
        shift = roots.root
        below, above = np.nextafter(shift, -np.inf), np.nextafter(shift, np.inf)
        candidates = [shift, below, above]
        if self.intrinsic:
            candidates.append(midpoint - origin)
        values = [shifted(candidate, index) for candidate in candidates]
        keys = [
            (np.abs(value), np.abs(origin + candidate - midpoint), candidate)
            for value, candidate in zip(values, candidates, strict=True)
        ]
        best_key = keys[0]
        for key in keys[1:]:
            better = less_than(key, best_key)
            best_key = tuple(
                np.where(better, new, old) for new, old in zip(key, best_key, strict=True)
            )
        residual, _, best = best_key
        unrepresentable = (residual > 1e-12) & (np.sign(values[1]) != np.sign(values[2]))
        return residual, offsets_at(best, index), origin + best, unrepresentable

    def solve(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        t, edge = self.t, self.edges[:, 1]
        count = len(t)
        lanes = np.arange(count)
        width = np.maximum(np.maximum(1.0, t), np.abs(edge))
        residual, offsets, root, unrepresentable = self.solve_about(
            lanes, self.midpoint, width, np.zeros(count)
        )
        if not self.intrinsic:
            closer = np.flatnonzero(np.abs(root - edge) < np.abs(root))
            if closer.size:
                # Near band 2's edge, solve in μ − E₂, as `_solve_potentials_one`
                # does; a lane that cannot bracket or solve there keeps its first root.
                for position, near in self._near(closer, root, edge):
                    if near[0] <= residual[position]:
                        residual[position] = near[0]
                        offsets[position] = near[1]
                        root[position] = near[2]
                        unrepresentable[position] = near[3]
        logs = self.log_populations(offsets, lanes)
        underflow = (
            np.zeros(count, dtype=bool) if self.intrinsic else logsumexp_rows(logs) < _LOG_TINY
        )
        populations = np.exp(logs)
        bad = (residual > 1e-12) | ~np.isfinite(root) | underflow
        bad |= ~np.isfinite(populations).all(axis=1)
        if bad.any():
            raise _Fallback
        return np.asarray(root, dtype=float), offsets.reshape(-1, 2), populations.reshape(-1, 2)

    def _near(
        self, closer: np.ndarray, root: np.ndarray, edge: np.ndarray
    ) -> list[tuple[int, tuple[float, np.ndarray, float, bool]]]:
        width = np.full(len(self.t), np.nan)
        guess = np.full(len(self.t), np.nan)
        width[closer] = 4 * np.spacing(np.maximum(np.abs(root[closer]), np.abs(edge[closer])))
        guess[closer] = root[closer] - edge[closer]
        try:
            sub = _LaneSubset(self, closer)
            residual, offsets, near_root, unrepresentable = sub.solve_about(
                np.arange(len(closer)), edge[closer], width[closer], guess[closer]
            )
        except _Fallback:
            results = []
            for position in closer:
                try:
                    one = _LaneSubset(self, np.array([position])).solve_about(
                        np.zeros(1, dtype=int),
                        edge[[position]],
                        width[[position]],
                        guess[[position]],
                    )
                except _Fallback:
                    continue
                results.append(
                    (
                        int(position),
                        (float(one[0][0]), one[1][0], float(one[2][0]), bool(one[3][0])),
                    )
                )
            return results
        return [
            (
                int(position),
                (float(residual[k]), offsets[k], float(near_root[k]), bool(unrepresentable[k])),
            )
            for k, position in enumerate(closer)
        ]


class _LaneSubset(_LaneBalance):
    def __init__(self, parent: _LaneBalance, lanes: np.ndarray) -> None:
        self.__dict__.update(parent.__dict__)
        self.t = parent.t[lanes]
        self.edges, self.midpoint = parent.edges[lanes], parent.midpoint[lanes]
        self.log_temperature = parent.log_temperature[lanes]


def _potentials(
    settings: ExplicitBands,
    masses: np.ndarray,
    valleys: np.ndarray,
    edges: np.ndarray,
    temperatures: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    cache = _ROOT_CACHE.get() if temperatures.size <= 10000 else None
    key = (
        settings.band_configuration,
        settings.net_electron_density_per_m3,
        *masses,
        *valleys,
        *edges,
        settings.band_offset_slope_ev_per_k,
        temperatures.tobytes(),
    )
    if cache is not None and key in cache:
        mu, offsets, populations = cache[key]
        return mu.copy(), offsets.copy(), populations.copy()
    mu, offsets, populations = _solve_potentials(
        settings, masses, valleys, _edges_at(settings, edges, temperatures), temperatures
    )
    if cache is not None:
        if len(cache) >= 32:
            cache.pop(next(iter(cache)))
        cache[key] = mu.copy(), offsets.copy(), populations.copy()
    return mu, offsets, populations


def zero_temperature_density(
    configuration: str,
    parameters: Mapping[str, float],
    ef_k: float,
    n1: float,
    n2: float,
    *,
    resolve_compensation: bool = False,
) -> float:
    """Signed zero-temperature excess in m^-3 with the constants of the finite-T solver."""
    signs, masses, valleys, edges = _bands(configuration, parameters, n1, n2)
    if not isfinite(ef_k):
        raise ValueError("Zero-temperature Fermi energy must be finite")
    log_prefactors = _log_prefactors(masses, valleys)
    populations = (
        np.exp(log_prefactors)
        * (2 / 3)
        * np.maximum(np.asarray(signs) * (ef_k - edges), 0.0) ** 1.5
    )
    result = float(np.dot(signs, populations))
    if not isfinite(result):
        raise ValueError("Zero-temperature density overflow")
    if resolve_compensation and configuration == "vb_cb" and populations.min() > 0:
        # At exact pocket compensation the two logarithmic DOS prefactors have
        # already rounded before subtraction. Only treat a difference at their
        # arithmetic resolution as zero; there is no absolute density floor.
        precision = np.spacing(max(1.0, float(np.abs(log_prefactors).max())))
        if abs(result) <= 4 * precision * populations.max():
            return 0.0
    return result


def density_at_potential(
    configuration: str,
    parameters: Mapping[str, float],
    mu_k: float,
    temperature_k: float,
    n1: float,
    n2: float,
    *,
    resolve_compensation: bool = False,
) -> float:
    """Signed n - p in m^-3 of both bands at chemical potential `mu_k` (K, from band 1's edge).

    `parameters` holds the band offset at `temperature_k` itself: no slope is applied here.

    With `resolve_compensation` (VB + CB), an n - p within `_compensation_resolution` is exactly 0.
    The float intrinsic root leaves n and p a few roundings apart (up to ~3e-15 of the larger
    population); read as doping, that residue moved E_F(0) from midgap onto a band edge and flipped
    S at low T. The bound is about 4-10x the observed residue.
    """
    signs, masses, valleys, edges = _bands(configuration, parameters, n1, n2)
    if not (isfinite(mu_k) and isfinite(temperature_k) and temperature_k > 0):
        raise ValueError("Chemical potential and temperature must be finite")
    logs = _log_prefactors(masses, valleys) + 1.5 * log(temperature_k)
    logs = logs + np.array(
        [
            _log_fhalf(float(s * (mu_k - e) / temperature_k))
            for s, e in zip(signs, edges, strict=True)
        ]
    )
    with np.errstate(over="ignore"):
        populations = np.exp(logs)
    result = float(np.dot(signs, populations))
    if not isfinite(result):
        raise mm.NoCarriersError(None, "carrier density at the reference temperature overflows")
    if resolve_compensation and configuration == "vb_cb":
        if abs(result) <= _compensation_resolution(logs, mu_k, edges, temperature_k):
            return 0.0
    return result


def _compensation_resolution(
    logs: np.ndarray, mu_k: float, edges: np.ndarray, temperature_k: float
) -> float:
    """The largest |n - p| in m^-3 that the float intrinsic root of these log populations can
    leave: four roundings of the larger log, plus four floats of μ - E_i over T (each moves
    ln n_i by at most that, since d ln F_1/2 / dη <= 1), relative to the larger population.
    There is no absolute density floor."""
    log_rounding = float(np.spacing(max(1.0, float(np.abs(logs).max()))))
    mu_rounding = float(np.spacing(max(abs(mu_k), *np.abs(edges).tolist()))) / temperature_k
    with np.errstate(over="ignore"):
        return 4 * (log_rounding + mu_rounding) * float(np.exp(logs).max())


def potential_at_density(
    configuration: str,
    parameters: Mapping[str, float],
    density: float,
    temperature_k: float,
    n1: float,
    n2: float,
) -> float:
    """The chemical potential in K at `temperature_k` of the fixed excess `density`.

    `parameters` holds the band offset at `temperature_k` itself: no slope is applied here."""
    _, masses, valleys, edges = _bands(configuration, parameters, n1, n2)
    settings = ExplicitBands(configuration, float(density))  # type: ignore[arg-type]
    with independent_explicit_potentials():
        mu, _, _ = _potentials(settings, masses, valleys, edges, np.array([float(temperature_k)]))
    return float(mu[0])


def fermi_energy_at_density(
    configuration: str, parameters: Mapping[str, float], density: float, n1: float, n2: float
) -> float:
    """The T = 0 Fermi energy in K whose excess is `density`: the inverse of
    `zero_temperature_density`. Where a whole gap gives the excess 0 (VB + CB), its midpoint."""
    _, _, _, edges = _bands(configuration, parameters, n1, n2)
    if configuration == "vb_cb" and density == 0 and edges[1] >= 0:
        return float(edges[1] / 2)
    width = max(1.0, abs(float(edges[1])))

    def balance(value: float) -> float:
        return zero_temperature_density(configuration, parameters, value, n1, n2) - density

    for _ in range(128):
        if balance(-width) <= 0 <= balance(width):
            break
        width *= 2
    else:
        raise mm.ChemicalPotentialError(0.0, "zero-temperature explicit density bracket failed")
    found = float(brentq(balance, -width, width, xtol=1e-11, rtol=4 * np.finfo(float).eps))
    if density == 0:
        return found
    # A tiny excess lies within the root's tolerance of a band edge, and the root can land on the
    # empty side of it. The band holding the excess alone gives it in closed form, n₀ ∝ |E_F|^{3/2}.
    signs = _SIGNS[configuration]
    carriers = [i for i in (0, 1) if signs[i] * density > 0]
    if not carriers:
        return found
    # The band of the excess's type that fills first: the lowest CB, the highest VB.
    first = min(carriers, key=lambda i: signs[i] * float(edges[i]))
    s, edge = float(signs[first]), float(edges[first])
    other = 1 - first
    unit = zero_temperature_density(configuration, parameters, edge + s, n1, n2)
    if unit * density > 0:
        candidate = edge + s * float((density / unit) ** (2.0 / 3.0))
        alone = signs[other] * (candidate - float(edges[other])) <= 0
        if alone and (s * (found - edge) <= 0 or abs(balance(candidate)) < abs(balance(found))):
            return candidate
    return found


def density_settings(
    settings: ExplicitBands, parameters: Mapping[str, float], n1: float, n2: float
) -> ExplicitBands:
    """Resolve each trial of the filling to its fixed n-p target; carrier type selects its sign.

    EF is the signed T=0 chemical potential relative to band 1, including overlaps.
    At compensation D=0 either carrier selection gives the same intrinsic state.
    """
    if settings.uses_chemical_potential:
        return _density_from_reference_potential(settings, parameters, n1, n2)
    if not settings.uses_fermi_energy:
        return settings
    density = zero_temperature_density(
        settings.band_configuration,
        parameters,
        parameters["fermi_energy"],
        n1,
        n2,
        resolve_compensation=True,
    )
    if (settings.carrier_type == "n" and density < 0) or (
        settings.carrier_type == "p" and density > 0
    ):
        raise mm.NoFiniteChemicalPotentialError(
            0.0,
            "Fermi energy gives a carrier excess opposite to carrier_type; "
            "change Fermi energy or select the matching carrier type",
            code="fermi_energy_carrier_mismatch",
        )
    if settings.band_configuration != "vb_cb" and density == 0:
        raise mm.NoFiniteChemicalPotentialError(
            0.0,
            "Same-type bands require occupied carriers; set Fermi energy below the higher "
            "valence-band edge for VB+VB or above the lower conduction-band edge for CB+CB",
            code="fermi_energy_unoccupied_bands",
        )
    return settings.with_density(density)


def _density_from_reference_potential(
    settings: ExplicitBands, parameters: Mapping[str, float], n1: float, n2: float
) -> ExplicitBands:
    """`density_settings` of μ at 300 K. The edges there are the parameters' own, whatever the
    slope, so n − p does not depend on it."""
    density = density_at_potential(
        settings.band_configuration,
        parameters,
        parameters["mu_300_k"],
        REFERENCE_TEMPERATURE_K,
        n1,
        n2,
        resolve_compensation=True,
    )
    if (settings.carrier_type == "n" and density < 0) or (
        settings.carrier_type == "p" and density > 0
    ):
        raise mm.NoFiniteChemicalPotentialError(
            REFERENCE_TEMPERATURE_K,
            "The chemical potential at 300 K gives a carrier excess opposite to carrier_type; "
            "change it or select the matching carrier type",
            code="chemical_potential_carrier_mismatch",
        )
    if settings.band_configuration != "vb_cb" and density == 0:
        raise mm.NoCarriersError(
            None, "the chemical potential at 300 K leaves two bands of one type without carriers"
        )
    return settings.with_density(density)


def potentials_from_edges(
    settings: ExplicitBands,
    parameters: Mapping[str, float],
    temperatures: np.ndarray,
    n1: float,
    n2: float,
) -> np.ndarray:
    """μ − Eᵢ in K at each temperature (rows) of both bands (columns)."""
    settings = density_settings(settings, parameters, n1, n2)
    _, masses, valleys, edges = _bands(settings.band_configuration, parameters, n1, n2)
    _, offsets, _ = _potentials(settings, masses, valleys, edges, temperatures)
    return offsets


def explicit_curves(
    settings: ExplicitBands,
    fit_mode: str,
    parameters: Mapping[str, float],
    temperatures: np.ndarray,
    scattering: str | None,
    n1: float,
    n2: float,
    kind: TransportKind = "measured",
) -> dict[str, np.ndarray]:
    return _explicit_curves(settings, fit_mode, parameters, temperatures, scattering, n1, n2, kind)[
        0
    ]


def fast_explicit_curves(
    settings: ExplicitBands,
    fit_mode: str,
    parameters: Mapping[str, float],
    temperatures: np.ndarray,
    scattering: str | None,
    n1: float,
    n2: float,
    guess_k: np.ndarray | None = None,
    cache: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None,
    kind: TransportKind = "measured",
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """`explicit_curves` of `kind` for fits only, and μ(T) in K to warm-start the next call.

    Newton μ(T) and tabulated Fermi integrals agree with `explicit_curves` to about 1e-10; reported
    curves keep `explicit_curves`. `cache` keys roots by every input of μ(T), so a step that leaves
    them unchanged gets the same μ to the bit and the fit sees an exactly flat direction.
    """
    return _explicit_curves(
        settings,
        fit_mode,
        parameters,
        temperatures,
        scattering,
        n1,
        n2,
        kind,
        fast=True,
        guess_k=guess_k,
        cache=cache,
    )


def _fast_potentials(
    settings: ExplicitBands,
    masses: np.ndarray,
    valleys: np.ndarray,
    edges: np.ndarray,
    temperatures: np.ndarray,
    guess_k: np.ndarray | None,
    cache: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    key = (
        settings.band_configuration,
        settings.net_electron_density_per_m3,
        *masses,
        *valleys,
        *edges,
        settings.band_offset_slope_ev_per_k,
        temperatures.tobytes(),
    )
    if cache is not None and key in cache:
        return cache[key]
    solved = _fast_potentials_uncached(settings, masses, valleys, edges, temperatures, guess_k)
    if cache is not None:
        if len(cache) >= 32:
            cache.pop(next(iter(cache)))
        cache[key] = solved
    return solved


def _fast_potentials_uncached(
    settings: ExplicitBands,
    masses: np.ndarray,
    valleys: np.ndarray,
    edges: np.ndarray,
    temperatures: np.ndarray,
    guess_k: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    from seeband_core.band_composition import ChargeBalance

    signs = np.asarray(_SIGNS[settings.band_configuration])
    doping = settings.net_electron_density_per_m3
    assert doping is not None
    if (
        temperatures.size == 0
        or not isfinite(doping)
        or (np.all(signs == signs[0]) and signs[0] * doping <= 0)
    ):
        return _potentials(settings, masses, valleys, edges, temperatures)
    intrinsic = settings.band_configuration == "vb_cb" and doping == 0
    rows = _edges_at(settings, edges, temperatures)
    balance = ChargeBalance(
        _SignsAndEdges(signs, rows),  # type: ignore[arg-type]
        temperatures,
        _log_prefactors(masses, valleys),
        doping,
        log(abs(doping)) if doping else -np.inf,
        intrinsic,
        rows[..., 1] / 2 if intrinsic else 0.0,
    )
    with np.errstate(all="ignore"):
        solved = balance.solve_newton(guess_k)
    if solved is None:
        return _potentials(settings, masses, valleys, edges, temperatures)
    return solved.mu_k, solved.offsets_k, solved.populations_per_m3


class _SignsAndEdges:
    """What `band_composition.ChargeBalance` reads: band signs and edges, and no Kane gap."""

    def __init__(self, signs: np.ndarray, edges: np.ndarray) -> None:
        self.signs, self.edges_k = signs, edges
        self.kane_gaps_k = np.zeros(len(signs))


def _explicit_curves(
    settings: ExplicitBands,
    fit_mode: str,
    parameters: Mapping[str, float],
    temperatures: np.ndarray,
    scattering: str | None,
    n1: float,
    n2: float,
    kind: TransportKind,
    *,
    fast: bool = False,
    guess_k: np.ndarray | None = None,
    cache: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None,
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    settings = density_settings(settings, parameters, n1, n2)
    t = np.asarray(temperatures, dtype=float)
    if t.ndim != 1 or not np.isfinite(t).all() or (t <= 0).any():
        raise mm.ChemicalPotentialError(
            None, "temperatures must be finite positive one-dimensional"
        )
    signs, masses, valleys, edges = _bands(settings.band_configuration, parameters, n1, n2)
    if fast:
        mu, offsets, populations = _fast_potentials(
            settings, masses, valleys, edges, t, guess_k, cache
        )
    else:
        mu, offsets, populations = _potentials(settings, masses, valleys, edges, t)
    curves = _curves_from_potentials(
        settings,
        fit_mode,
        parameters,
        t,
        scattering,
        n1,
        n2,
        kind,
        signs,
        masses,
        offsets,
        populations,
        mu,
        fast=fast,
    )
    return curves, mu


def _underflow_cause(grain: bool) -> str:
    """Why σ left the floating-point range: carriers, or a grain-boundary barrier as well."""
    return (
        "conductivity underflows (carriers or grain-boundary barrier)"
        if grain
        else "carrier density underflows"
    )


def _band_moments(
    t: np.ndarray, eta: np.ndarray, hall_mass: float, energy_lambda: float, *, fast: bool
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return log F, S, L and the log of F²|R_H| of one band."""
    if fast:
        f, seebeck, lorenz, hall_weighted = fast_band_transport(t, eta, hall_mass, energy_lambda)
    else:
        f, seebeck, lorenz, hall_weighted = band_transport(
            t, eta, hall_mass, energy_lambda, weighted_hall=True
        )
    tail = eta < -36
    log_integral = np.full_like(t, -np.inf)
    np.log(f, out=log_integral, where=f > 0)
    log_integral[tail] = eta[tail] + lgamma(energy_lambda + 1)
    # band_transport already keeps S/L stable in empty channels. Evaluate the
    # F_lambda^2*|RH| tail analytically before its Boltzmann factor underflows.
    log_h = np.full_like(t, -np.inf)
    np.log(abs(hall_weighted), out=log_h, where=hall_weighted != 0)
    prefactor = 3 * mm.hbar**3 * pi**2 / (mm.e * (2 * mm.kB * mm.me) ** 1.5)
    log_h[tail] = (
        log(prefactor)
        - 1.5 * np.log(t[tail])
        - 1.5 * log(abs(hall_mass))
        + lgamma(2 * energy_lambda + 1.5)
        - 2 * log(energy_lambda + 1)
        + eta[tail]
    )
    return log_integral, seebeck, lorenz, log_h


def _scattering_log_weights(
    settings: ExplicitBands,
    parameters: Mapping[str, float],
    t: np.ndarray,
    scattering: str | None,
    signs: tuple[int, int],
    weights: np.ndarray,
    *,
    only_s: bool,
) -> np.ndarray:
    """Return the log channel weights with the crossovers and grain boundaries of `scattering`."""
    mixed = gb.base_scattering(scattering) == "acPhDis"
    dis = gb.base_scattering(scattering) == "dis"
    log_weights = np.full(2, -np.inf)
    np.log(weights, out=log_weights, where=weights > 0)
    if gb.has_grain_boundary(scattering) and not only_s:
        # Grain boundaries join the band-wise Matthiessen sum with one G and E_b; band 2's ratio
        # is G·B/M² (`grain_boundary`). S-only leaves them out: they act on ρ.
        relative = parameters.get("G" if dis else "B", 1.0)
        mass_ratio = parameters["mass_ratio"]
        ratios = np.array([parameters.get("C", 0.0), parameters.get("D", 0.0)]) * mixed
        ratio, barrier = gb.parameters_of(parameters)
        doping = settings.net_electron_density_per_m3
        majority = gb.majority_sign(np.asarray(signs), 0.0 if doping is None else doping)
        scales = gb.band_scales(
            np.array([1.0, relative]), np.array([1.0, mass_ratio]), np.asarray(signs), majority
        )
        log_weights = log_weights + gb.log_factors(
            t, ratios, scales, ratio, barrier, gb.temperature_power(scattering)
        )
    elif mixed:
        # Bandwise Matthiessen law. C/D are dimensionless acoustic/disorder
        # ratios at 300 K; the two mechanisms share the same energy exponent.
        ratios = np.array([parameters.get("C", 0.0), parameters.get("D", 0.0)])
        if not np.isfinite(ratios).all() or (ratios < 0).any():
            raise ValueError("Mixed scattering ratios must be finite and nonnegative")
        log_weights = log_weights + np.log(t[:, None] / (t[:, None] + 300.0 * ratios))
    return log_weights


def _structure_curves(
    signs: tuple[int, int],
    log_hall: list[np.ndarray],
    log_weights: np.ndarray,
    log_total: np.ndarray,
    seebeck_parts: np.ndarray,
) -> dict[str, np.ndarray]:
    """S and R_H from the bands' conductivity shares alone, before σ and ρ are formed.

    In weak field R_H = Σ fᵢ² Rᵢ with fᵢ = σᵢ/Σσⱼ, so a factor common to every band, the amplitude
    A included, cancels: the structure step judges the bands by S and R_H without A or ρ, which
    may lie outside the floating-point range where S and R_H do not."""
    with np.errstate(over="ignore", under="ignore"):
        hall_terms = np.exp(np.asarray(log_hall).T + 2 * log_weights - 2 * log_total[:, None])
    if not np.isfinite(hall_terms).all():
        raise mm.ChemicalPotentialError(None, "explicit Hall coefficient is not representable")
    return {
        "seebeck_v_per_k": np.sum(seebeck_parts, axis=1),
        "hall_m3_per_c": hall_terms @ -np.asarray(signs),
    }


def _conductivity_curves(
    fit_mode: str,
    t: np.ndarray,
    kind: TransportKind,
    signs: tuple[int, int],
    sigma_log: tuple[float, np.ndarray, np.ndarray],
    log_hall: list[np.ndarray],
    log_weights: np.ndarray,
    channel_fraction: np.ndarray,
    seebeck_parts: np.ndarray,
    total_l: np.ndarray,
    *,
    grain: bool,
) -> dict[str, np.ndarray]:
    """The curves that need σ. `sigma_log` is the amplitude, its temperature factor and the log
    of the channel sum."""
    amplitude, factor, log_total = sigma_log
    needs_hall = kind == "measured" and fit_mode == "dpb_s_rho_rh"
    with np.errstate(over="ignore", under="ignore"):
        sigma = np.exp(log(amplitude) + np.log(factor) + log_total)
        hall_terms = (
            np.exp(np.asarray(log_hall).T + 2 * log_weights - 2 * log_total[:, None])
            if needs_hall
            else np.zeros((len(t), 2))
        )
    if np.isfinite(log_total).all() and (
        (sigma == 0).any() or (np.isfinite(sigma).all() and not np.isfinite(hall_terms).all())
    ):
        # Finite log-conductivities whose exponentials underflow: too few carriers to represent,
        # or, with grain boundaries, a barrier that suppresses σ beyond representation.
        raise mm.NoCarriersError(None, f"{_underflow_cause(grain)}; no representable transport")
    if (sigma <= 0).any() or not np.isfinite(sigma).all() or not np.isfinite(hall_terms).all():
        raise mm.ChemicalPotentialError(None, "explicit transport scale is not representable")
    if kind == "measured":
        with np.errstate(over="ignore"):
            rho = 1 / sigma
        if not np.isfinite(rho).all():
            raise mm.NoCarriersError(None, f"{_underflow_cause(grain)}; resistivity overflows")
        output = {"seebeck_v_per_k": np.sum(seebeck_parts, axis=1), "resistivity_ohm_m": rho}
        if needs_hall:
            output["hall_m3_per_c"] = hall_terms @ -np.asarray(signs)
        return output
    if kind == "electrical_conductivity":
        return {"electrical_conductivity_s_per_m": sigma}
    if kind == "electrical_conductivity_by_band":
        return {
            f"electrical_conductivity_band_{i + 1}_s_per_m": sigma * channel_fraction[:, i]
            for i in range(2)
        }
    if kind == "thermal_conductivity":
        with np.errstate(over="ignore"):
            kappa = sigma * (t * total_l)
        if not np.isfinite(kappa).all():
            raise mm.ChemicalPotentialError(
                None, "explicit thermal conductivity is not representable"
            )
        return {"thermal_conductivity_w_per_m_k": kappa}
    raise ValueError(f"Unknown explicit DPB curve: {kind}")


def _curves_from_potentials(
    settings: ExplicitBands,
    fit_mode: str,
    parameters: Mapping[str, float],
    t: np.ndarray,
    scattering: str | None,
    n1: float,
    n2: float,
    kind: TransportKind,
    signs: tuple[int, int],
    masses: np.ndarray,
    offsets: np.ndarray,
    populations: np.ndarray,
    mu: np.ndarray,
    *,
    fast: bool,
) -> dict[str, np.ndarray]:
    valleys = np.array([n1, n2], dtype=float)
    if kind == "chemical_potential":
        curves = {"chemical_potential_k": mu}
        if settings.band_offset_slope_ev_per_k != 0:
            # Only with a slope: otherwise the edge is the parameter itself.
            curves[BAND_2_EDGE_CURVE] = parameters["band_offset_k"] + settings.band_offset_shift_k(
                t
            )
        return curves
    if kind == "carrier_concentration_by_band":
        return {
            f"carrier_concentration_band_{i + 1}_per_cm3": signs[i] * populations[:, i] * 1e-6
            for i in range(2)
        }
    if scattering not in SCATTERING_LAWS and scattering not in ("acPhDis", *gb.GB_SCATTERING):
        raise ValueError(
            "Explicit bands support acPh, dis, acPhDis, ionized and their grain-boundary laws"
        )
    base = gb.base_scattering(scattering)
    mixed = base == "acPhDis"
    dis = base == "dis"
    law = SCATTERING_LAWS["acPh" if mixed else base]
    only_s = fit_mode == "dpb_s"
    amplitude = 1.0 if only_s else parameters.get("F" if dis else "A", 1.0)
    # S-only holds the weight at the researcher's value, default 1, as tpb_s and kpb_s do.
    relative = parameters.get("G" if dis else "B", 1.0)
    if not isfinite(amplitude) or amplitude <= 0 or not isfinite(relative) or relative < 0:
        raise ValueError("Conductivity amplitude must be positive and relative weight nonnegative")
    mass_ratio = parameters["mass_ratio"]
    weights = np.array([1.0, n2 / n1 * relative / mass_ratio])
    # The temperature law of sigma comes from the scattering law, as in transport.py: A for
    # acoustic, A*(T/300)^3 for ionized. Legacy dis is F*T, not normalized at 300 K.
    power = law.conductivity_temperature_power
    factor = t**power if dis else (t / 300.0) ** power
    log_f, s_bands, l_bands, log_hall = [], [], [], []
    for i in range(2):
        eta = signs[i] * offsets[:, i] / t
        # Remove valley multiplicity from charge sign, include it exactly once in Hall mass.
        hall_mass = signs[i] * masses[i] * valleys[i] ** (2 / 3)
        log_integral, seebeck, lorenz, log_h = _band_moments(
            t, eta, hall_mass, law.energy_lambda, fast=fast
        )
        log_f.append(log_integral)
        log_hall.append(log_h)
        s_bands.append(seebeck)
        l_bands.append(lorenz)
    logs = np.asarray(log_f).T
    log_weights = _scattering_log_weights(
        settings, parameters, t, scattering, signs, weights, only_s=only_s
    )
    log_channels = logs + log_weights
    log_total = logsumexp(log_channels, axis=1)
    channel_fraction = np.exp(log_channels - log_total[:, None])
    sb, lb = np.asarray(s_bands).T, np.asarray(l_bands).T
    seebeck_parts = channel_fraction * sb
    bipolar_l = np.prod(channel_fraction, axis=1) * (sb[:, 0] - sb[:, 1]) ** 2
    # L and κ_e leave out the bipolar part, which `calculate` reports as κ_bip = L_bip σT.
    total_l = np.sum(channel_fraction * lb, axis=1)
    if kind == "seebeck" or (kind == "measured" and only_s):
        return {"seebeck_v_per_k": np.sum(seebeck_parts, axis=1)}
    if kind == "seebeck_by_band":
        return {f"seebeck_band_{i + 1}_v_per_k": seebeck_parts[:, i] for i in range(2)}
    if kind == "seebeck_hall":
        return _structure_curves(signs, log_hall, log_weights, log_total, seebeck_parts)
    if kind == "lorenz_number":
        return {
            "lorenz_number_w_ohm_per_k2": total_l,
            **{f"lorenz_number_band_{i + 1}_w_ohm_per_k2": lb[:, i] for i in range(2)},
            "lorenz_number_bipolar_w_ohm_per_k2": bipolar_l,
        }
    return _conductivity_curves(
        fit_mode,
        t,
        kind,
        signs,
        (amplitude, factor, log_total),
        log_hall,
        log_weights,
        channel_fraction,
        seebeck_parts,
        total_l,
        grain=gb.has_grain_boundary(scattering),
    )


def explicit_diagram(
    settings: ExplicitBands, parameters: Mapping[str, float], n1: float, n2: float
) -> BandDiagramResult:
    """Physical k in inverse angstroms, single-valley masses and T=0 root/interval.

    Bands filled by μ at 300 K, or with a band offset slope, are drawn at 300 K instead: the edges
    and μ there (`mu_300_k`), also at compensation."""
    supplied_ef = parameters["fermi_energy"] if settings.uses_fermi_energy else None
    signs, masses, _, edges = _bands(settings.band_configuration, parameters, n1, n2)
    doping = settings.net_electron_density_per_m3
    at_reference = settings.uses_chemical_potential or settings.band_offset_slope_ev_per_k != 0
    if at_reference:
        density = density_settings(settings, parameters, n1, n2).net_electron_density_per_m3
        assert density is not None
        # A given μ is drawn as given.
        ef = (
            parameters["mu_300_k"]
            if settings.uses_chemical_potential
            else potential_at_density(
                settings.band_configuration, parameters, density, REFERENCE_TEMPERATURE_K, n1, n2
            )
        )
    elif supplied_ef is not None:
        if not isfinite(supplied_ef):
            raise ValueError("Zero-temperature Fermi energy must be finite")
        ef = supplied_ef
    elif settings.band_configuration == "vb_cb" and doping == 0 and edges[1] >= 0:
        if edges[1] > 0:
            ef = None
        else:
            ef = 0.0
    else:
        assert doping is not None
        ef = fermi_energy_at_density(settings.band_configuration, parameters, doping, n1, n2)
    levels = [float(edges[0]), float(edges[1]), ef if ef is not None else float(edges[0])]
    extent = diagram_window.wavevector_extent_per_m(levels, masses) / 1e10
    k = extent * np.linspace(-1.0, 1.0, 101)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        curves = {
            f"band_{i + 1}_energy_k": edges[i]
            + signs[i] * mm.hbar**2 * (k * 1e10) ** 2 / (2 * masses[i] * mm.me * mm.kB)
            for i in range(2)
        }
    if not np.isfinite(k).all() or any(not np.isfinite(v).all() for v in curves.values()):
        raise ValueError("Band diagram geometry is outside the finite numerical range")
    if ef is None:
        curves["fermi_energy_lower_k"] = np.full_like(k, 0.0)
        curves["fermi_energy_upper_k"] = np.full_like(k, edges[1])
    if ef is not None:
        curves["mu_300_k" if at_reference else "fermi_energy_k"] = np.full_like(k, ef)
    return BandDiagramResult(
        k * 10.0, curves, energy_window_k=diagram_window.energy_window_k(levels)
    )

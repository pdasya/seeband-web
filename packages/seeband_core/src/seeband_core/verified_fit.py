"""P19 sequential absolute least squares, sharing the unchanged P13 physical kernels.

The public coordinates (including R=m_eff) are retained throughout. Residuals
are scaled by the historical stage factors, never by sample-dependent weights.
Free inverse amplitudes are eliminated by bounded linear least squares.
"""

import dataclasses
from collections import OrderedDict
from collections.abc import Callable, Mapping
from functools import lru_cache
from typing import TypedDict

import numpy as np
from scipy.optimize import least_squares, minimize_scalar

from seeband_core import grain_boundary
from seeband_core import math_module as mm
from seeband_core.fit_module import _dpb_branch_bounds, branch_bounds
from seeband_core.identifiability import assess, scaled_rise
from seeband_core.known_issues import active_issue_ids, fermi_energy_in_gap
from seeband_core.model_interface import (
    QUANTITY_UNITS,
    Bounds,
    ExplicitBands,
    FitDiagnostics,
    FitMode,
    FitRequest,
    FitResult,
    FitStatus,
    FitStopped,
    Identifiability,
    Identification,
    IdentificationReason,
    IterationCallback,
    IterationUpdate,
    ParameterIdentifiability,
    Quantity,
    ResidualDiagnostics,
    StatedErrorChi2,
)

# sqrt(eps) is the natural relative floor for a least-squares objective audit.
# Fourth-order derivatives use eps**(1/5), independently checked at half-step.
_AUDIT_RTOL = float(np.sqrt(np.finfo(float).eps))
# The stationarity certificate must resolve a smaller derivative error than its
# acceptance threshold. Half-step refinement checks that condition explicitly.
_STATIONARITY_TOL = float(np.finfo(float).eps ** 0.25)
_DERIVATIVE_RTOL = _STATIONARITY_TOL / 4
_MAX_EVALUATIONS = 12000
# Physical floors on a one-branch SPB fit (D33, D35): the smallest single-band mass a
# parabolic band takes, in mₑ, and a 0 K Fermi energy of 0.1 K, about 10¹⁴ cm⁻³ at 1 mₑ. Each keeps
# the branch interval positive, so the fit engine searches it on a log coordinate.
SPB_MASS_FLOOR_ME = 0.01
SPB_FERMI_ENERGY_FLOOR_K = 0.1
_SCALE: dict[Quantity, float] = {"seebeck": 1e6, "resistivity": 1e8, "hall": 1e10}


class NonFiniteModelError(ValueError):
    """A trial gave non-finite predictions, as near a vanishing band mass. A fit rejects that
    trial like a point outside the density domain; a single evaluation still raises."""


class DerivativeValidationError(ValueError):
    """No admissible step gave independently agreeing derivative estimates."""


class _BudgetReached(Exception):
    pass


class _UnattainedAmplitude(ValueError):
    """The finite user interval has no finite least-squares minimizer."""


class _RootArguments(TypedDict, total=False):
    potentials: np.ndarray


class _CheckedRootProvider:
    """Fit-local exact reuse of successful P8 roots, never of failures.

    At most 32 arrays of 10000 points; keys and roots together use about 5 MB.
    Scalar types, signed zero, temperature dtype and iteration order stay distinct.
    """

    def __init__(self) -> None:
        self._roots: OrderedDict[tuple[object, ...], np.ndarray] = OrderedDict()

    def __call__(
        self,
        model: str,
        t: np.ndarray,
        mass: float,
        ef: float,
        gap: float | None = None,
        degen: float = 1.0,
    ) -> np.ndarray:
        def solve() -> np.ndarray:
            if model == "spb":
                return mm.spb_chemPot_vs_temp(t, mass, ef)
            assert gap is not None
            return mm.dpb_chemPot_vs_temp(t, gap, mass, ef, degen)

        if t.size > 10000:
            return solve()
        scalars = tuple(
            (type(value), np.asarray(value).dtype.str, np.asarray(value).tobytes())
            for value in (mass, ef, gap, degen)
            if value is not None
        )
        key = (model, t.shape, t.dtype.str, t.tobytes(), scalars)
        if key not in self._roots:
            # Copies keep a two-band root's certified μ − E_g, which `.copy()` drops (P34, #264).
            roots = mm.copy_potentials(solve())
            roots.setflags(write=False)
            self._roots[key] = roots
            if len(self._roots) > 32:
                self._roots.popitem(last=False)
        self._roots.move_to_end(key)
        return mm.copy_potentials(self._roots[key])


def _evaluate_quantity(
    q: Quantity,
    t: np.ndarray,
    p: Mapping[str, float],
    fit_mode: str,
    scattering: str | None,
    degen: float,
    check_finite: bool = True,
    root_provider: _CheckedRootProvider | None = None,
    *,
    band_1_degeneracy: float = 1.0,
    potentials: np.ndarray | None = None,
    band_2_degeneracy: float = 1.0,
    explicit_bands: ExplicitBands | None = None,
) -> np.ndarray:
    if explicit_bands is not None:
        from seeband_core.explicit_transport import explicit_curves
        from seeband_core.fit_quality import CURVE_NAMES

        # The S stage asks for S only, so that sigma and rho cannot fail its trial points.
        # The others need the measured vector, the only one that holds R_H.
        curves = explicit_curves(
            explicit_bands,
            fit_mode,
            p,
            t,
            scattering,
            band_1_degeneracy,
            band_2_degeneracy,
            kind="seebeck" if q == "seebeck" else "measured",
        )
        return curves[CURVE_NAMES[q]]
    if scattering == "ionized":
        from seeband_core.transport import ionized_transport

        if potentials is None and root_provider is not None:
            if fit_mode.startswith("dpb"):
                potentials = root_provider(
                    "dpb", t, p["m_eff"] / degen, p["fermi_energy"], p["band_gap"], degen
                )
            else:
                potentials = root_provider("spb", t, p["band_mass"], p["fermi_energy"])
        out = ionized_transport(
            t, p, fit_mode, degen, potentials=potentials, band_1_degeneracy=band_1_degeneracy
        )[q]
        if check_finite and not np.all(np.isfinite(out)):
            raise NonFiniteModelError("The model gave values that are not finite")
        return out
    dpb = fit_mode.startswith("dpb")
    if grain_boundary.has_grain_boundary(scattering):
        if dpb:
            raise ValueError("Grain boundaries need SPB or explicit DPB bands")
        # One band: the boundary factor g/f changes ρ alone (`grain_boundary`).
        base = grain_boundary.base_scattering(scattering)
        out = _evaluate_quantity(
            q,
            t,
            p,
            fit_mode,
            base,
            degen,
            check_finite,
            root_provider,
            band_1_degeneracy=band_1_degeneracy,
            potentials=potentials,
            band_2_degeneracy=band_2_degeneracy,
        )
        if q == "resistivity":
            ratio, barrier = grain_boundary.parameters_of(p)
            crossover = p.get("C", 0.0) if base == "acPhDis" else 0.0
            log_factor = grain_boundary.spb_log_factor(
                np.asarray(t, dtype=float),
                crossover,
                ratio,
                barrier,
                grain_boundary.temperature_power(scattering),
            )
            out = grain_boundary.scale_positive(out, -log_factor)
            if check_finite and not np.all(np.isfinite(out)):
                raise NonFiniteModelError("The model gave values that are not finite")
        return out
    ef = p["fermi_energy"]
    sc = scattering
    a = p.get("F" if sc == "dis" else "A", 1.0)
    b = p.get("G" if sc == "dis" else "B", 1.0)
    c, d = 300.0 * p.get("C", 0.0), 300.0 * p.get("D", 0.0)
    roots: _RootArguments
    with np.errstate(all="ignore"):
        if dpb:
            r, gap = p["m_eff"] / degen, p["band_gap"]
            if potentials is None and root_provider is not None:
                potentials = root_provider("dpb", t, r, ef, gap, degen)
            roots = {} if potentials is None else {"potentials": potentials}
            if q == "seebeck":
                if fit_mode == "dpb_s":
                    out = mm.dpb_see_vs_temp(t, r, gap, ef, degen, **roots)
                elif sc == "acPhDis":
                    out = mm.dpb_see_vs_temp_double_scatter(t, r, gap, ef, degen, b, c, d, **roots)
                else:
                    out = mm.dpb_see_vs_temp_single_scatter(t, r, gap, ef, degen, b, **roots)
            else:
                f1, f2 = mm.dpb_fermiInt_vs_temp(0, t, r, gap, ef, degen, **roots)
                suffix = {"acPh": "acPh", "dis": "dis", "acPhDis": "acPh_dis"}[str(sc)]
                rho_args = [t, f1, f2, a, b] + ([c, d] if sc == "acPhDis" else []) + [r]
                rho = getattr(mm, "dpb_rho_vs_temp_" + suffix)(*rho_args)
                if q == "resistivity":
                    out = rho
                else:
                    fm1, fm2 = mm.dpb_fermiInt_vs_temp(-0.5, t, r, gap, ef, degen, **roots)
                    args = [t, rho, fm1, fm2, r, degen, a, b]
                    args += ([c, d] if sc == "acPhDis" else []) + [p["m1"] ** 1.5]
                    out = getattr(mm, "dpb_hall_vs_temp_" + suffix)(
                        *args, band_1_degeneracy=band_1_degeneracy
                    )
        else:
            mass = p["band_mass"]
            root_mass = mass if q == "seebeck" else np.sign(mass)
            root_t = np.asarray(t, dtype=float) if q == "hall" else t
            roots = (
                {}
                if root_provider is None
                else {"potentials": root_provider("spb", root_t, root_mass, ef)}
            )
            if q == "seebeck":
                out = mm.spb_see_vs_temp(t, ef, mass, **roots)
            elif q == "hall":
                out = mm.spb_hall_vs_temp(
                    t, ef, np.sign(mass), -np.sign(mass) * abs(mass) ** 1.5, **roots
                )
            else:
                f = mm.spb_fermiInt_vs_temp(0, t, np.sign(mass), ef, **roots)
                if sc == "acPhDis":
                    out = mm.spb_rho_vs_temp_acPh_dis(t, f, a, c)
                else:
                    out = getattr(mm, "spb_rho_vs_temp_" + str(sc))(t, f, a)
    out = np.asarray(out, dtype=float)
    if check_finite and not np.all(np.isfinite(out)):
        raise NonFiniteModelError("The model gave values that are not finite")
    return out


class _Coordinates:
    """Numerical coordinates with exact public bounds and fixed mass branches.

    Strictly nonzero masses use log(abs(public mass)); zero-permitted scattering
    shapes remain linear. This adds no mass floor or alternate physical kernel.
    """

    def __init__(
        self, names: list[str], values: Mapping[str, float], bound: Callable[[str], Bounds]
    ) -> None:
        self.names = names
        self.scale = np.array([max(abs(values[n]), 1.0) for n in names])
        self.logarithmic = np.array(
            [n in ("m_eff", "band_mass", "mass_ratio", "m1") for n in names]
        )
        self.sign = np.array([np.sign(values[n]) for n in names])
        self.public_lower = np.array([bound(n).lower for n in names])
        self.public_upper = np.array([bound(n).upper for n in names])
        self.point = self.encode(np.array([values[n] for n in names]))
        with np.errstate(divide="ignore"):
            first, last = self.encode(self.public_lower), self.encode(self.public_upper)
        self.lower, self.upper = np.minimum(first, last), np.maximum(first, last)

    def encode(self, values: np.ndarray) -> np.ndarray:
        result = values / self.scale
        result[self.logarithmic] = np.log(np.abs(values[self.logarithmic]))
        return np.asarray(result)

    def decode(self, z: np.ndarray) -> dict[str, float]:
        values = z * self.scale
        values[self.logarithmic] = self.sign[self.logarithmic] * np.exp(z[self.logarithmic])
        # Restore exact public endpoint values despite exp(log(bound)) rounding.
        values = np.clip(values, self.public_lower, self.public_upper)
        return dict(zip(self.names, values, strict=True))

    def multiply(self, z: np.ndarray, factor: float) -> np.ndarray:
        seed = z * factor
        seed[self.logarithmic] = z[self.logarithmic] + np.log(factor)
        return np.clip(seed, self.lower, self.upper)


def _derivative_step(coordinate: float) -> float:
    return float(np.finfo(float).eps ** 0.2 * max(1.0, abs(coordinate)))


# The held-Fermi gap search: an even mesh over the bounded gap interval, geometric ones that
# approach the upper bound and, from both sides, the carrier onset at E_g = E_F, where the
# objective is steep, and a polish of the brackets around the lowest mesh minima only. At most
# about 89 + 6 × 16 evaluations.
_GAP_MESH_EVEN = 17
_GAP_MESH_GEOMETRIC = 24
_GAP_POLISHED_MINIMA = 3
_GAP_POLISH_ITERATIONS = 16


def _held_fermi_gap_candidate(
    residual: Callable[[np.ndarray], np.ndarray],
    edge: np.ndarray,
    lower: float,
    initial_cost: float,
    onset: float,
) -> tuple[np.ndarray, float]:
    """The lowest true Seebeck cost found over [lower, edge] for the gap, and its point.

    `onset` is the held E_F in the gap's coordinate, where band 2 starts to hold carriers.

    A finite search: it compares the true objective on the mesh, then polishes the brackets of
    the lowest discrete minima. It can miss a basin narrower than the mesh near no minimum, and
    certifies no global optimum. The edge itself wins ties.
    """
    upper = float(edge[0])
    if not np.isfinite(lower):
        raise ValueError("The held-Fermi gap search needs a finite lower gap bound")
    extent = upper - lower
    approach = extent * 0.5 ** np.arange(1, _GAP_MESH_GEOMETRIC + 1)
    points = np.concatenate(
        (
            np.linspace(lower, upper, _GAP_MESH_EVEN),
            upper - approach,
            onset - approach,
            onset + approach,
        )
    )
    points = np.unique(points[(points >= lower) & (points <= upper)])
    best, best_cost = edge, initial_cost

    def compare(gap_coordinate: float) -> float:
        nonlocal best, best_cost
        point = np.array([gap_coordinate])
        error = residual(point)
        cost = float(np.dot(error, error))
        if cost < best_cost:
            best, best_cost = point, cost
        return cost

    costs = np.array([compare(float(point)) for point in points[:-1]] + [initial_cost])
    if best_cost == 0.0:
        return best, best_cost
    # Discrete local minima of the mesh, lowest first; each brackets with its neighbours.
    minima = [
        k
        for k in range(len(points))
        if (k == 0 or costs[k] <= costs[k - 1])
        and (k == len(points) - 1 or costs[k] <= costs[k + 1])
    ]
    for k in sorted(minima, key=lambda k: costs[k])[:_GAP_POLISHED_MINIMA]:
        for left, right in ((k - 1, k), (k, k + 1)):
            if 0 <= left and right < len(points):
                minimize_scalar(
                    compare,
                    bounds=(float(points[left]), float(points[right])),
                    method="bounded",
                    options={"maxiter": _GAP_POLISH_ITERATIONS},
                )
    return best, best_cost


def _validated_jacobian(
    evaluate: Callable[[np.ndarray], np.ndarray],
    z: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    *,
    zero_columns: tuple[int, ...] = (),
) -> np.ndarray:
    """Fourth-order admissible differences, independently checked at half-step.

    Both smaller and larger stencils are tried: shrinking alone amplifies kernel
    evaluation noise. Domain exclusion is distinct from failure of a valid solve.
    """
    f0 = evaluate(z)
    columns = []
    for i in range(len(z)):
        if i in zero_columns:
            columns.append(np.zeros_like(f0))
            continue
        cache: dict[float, np.ndarray | None] = {0.0: f0}

        def at(
            delta: float, i: int = i, cache: dict[float, np.ndarray | None] = cache
        ) -> np.ndarray | None:
            if delta in cache:
                return cache[delta]
            trial = z.copy()
            trial[i] += delta
            if not lower[i] <= trial[i] <= upper[i] or trial[i] == z[i]:
                cache[delta] = None
                return None
            try:
                value = evaluate(trial)
            except (mm.NoFiniteChemicalPotentialError, NonFiniteModelError):
                value = None
            cache[delta] = value
            return value

        def difference(h: float) -> np.ndarray | None:
            plus, minus, twoplus, twominus = at(h), at(-h), at(2 * h), at(-2 * h)
            if (
                plus is not None
                and minus is not None
                and twoplus is not None
                and twominus is not None
            ):
                return np.asarray((8 * (plus - minus) - (twoplus - twominus)) / (12 * h))
            for direction in (1.0, -1.0):
                values = []
                for k in (1, 2, 3, 4):
                    value = at(direction * k * h)
                    if value is None:
                        break
                    values.append(value - f0)
                if len(values) == 4:
                    return np.asarray(
                        (48 * values[0] - 36 * values[1] + 16 * values[2] - 3 * values[3])
                        / (12 * direction * h)
                    )
            return None

        initial = _derivative_step(z[i])
        steps = [initial]
        for k in range(1, 25):
            if k <= 8:
                steps.append(initial * 2**k)
            steps.append(initial * 2.0 ** (-k))
        for h in steps:
            full, half = difference(h), difference(h / 2)
            if full is None or half is None:
                continue
            error = np.linalg.norm(half - full)
            if error <= _DERIVATIVE_RTOL * max(np.linalg.norm(half), 1e-8):
                columns.append((16 * half - full) / 15)
                break
        else:
            raise DerivativeValidationError("No validated admissible derivative stencil")
    return np.asarray(columns).T


def _projected_optimality(
    jac: np.ndarray, residual: np.ndarray, x: np.ndarray, lower: np.ndarray, upper: np.ndarray
) -> float:
    gradient = jac.T @ residual
    norms = np.linalg.norm(jac, axis=0)
    distance = np.where(gradient > 0.0, x - lower, upper - x)
    projected = np.abs(gradient) * np.minimum(1.0, np.maximum(0.0, distance))
    denominator = norms * max(1.0, float(np.linalg.norm(residual)))
    return float(
        np.max(
            np.divide(projected, denominator, out=np.zeros_like(projected), where=denominator > 0)
        )
    )


def _bound_binds(
    jac: np.ndarray, residual: np.ndarray, x: np.ndarray, lower: np.ndarray, upper: np.ndarray
) -> list[bool]:
    """#325: whether each coordinate's bound holds the stage away from its unconstrained optimum.

    A coordinate binds when it lies at the edge that its descent direction points to, and its
    gradient there, measured as in `_projected_optimality` but without the projection, is above
    `_STATIONARITY_TOL`: without the bound, this stage would not pass the convergence certificate.
    """
    gradient = jac.T @ residual
    norms = np.linalg.norm(jac, axis=0)
    denominator = norms * max(1.0, float(np.linalg.norm(residual)))
    measure = np.divide(
        np.abs(gradient), denominator, out=np.zeros_like(gradient), where=denominator > 0
    )
    # Descent lowers a coordinate with a positive gradient, so it presses on the lower edge. The
    # caller keeps only parameters at a public bound, by the tolerance of `at_bounds`, so here it is
    # enough that this edge is finite and the nearer one: a coordinate tolerance would disagree with
    # that public one in log coordinates of bounds below 1.
    edge = np.where(gradient > 0.0, lower, upper)
    other = np.where(gradient > 0.0, upper, lower)
    with np.errstate(invalid="ignore"):
        touching = np.isfinite(edge) & (np.abs(x - edge) <= np.abs(x - other))
    return [bool(t and m > _STATIONARITY_TOL) for t, m in zip(touching, measure, strict=True)]


class _Engine:
    def __init__(self, request: FitRequest, mode: FitMode) -> None:
        self.request, self.mode = request, mode
        self.dpb = request.fit_mode.startswith("dpb")
        self.gap_name = "band_offset_k" if request.explicit_bands is not None else "band_gap"
        self.n = request.band_2_degeneracy / request.band_1_degeneracy
        self.values = dict(request.start)
        self.specs = {s.name: s for s in mode.parameters_for(request.scattering)}
        self.fitted = {s.name for s in self.specs.values() if s.role == "fitted"}
        self.free = self.fitted - request.held
        self.bounds = {
            name: request.bounds.get(name) or self.specs[name].fit_bounds for name in self.fitted
        }
        self.evaluations = 0
        self.recoveries = 0
        # Set when a stage optimum left another observable without a finite prediction.
        self.nonfinite_stop = False
        self.optimality: dict[str, float] = {}
        self.objectives: dict[str, float] = {}
        self.iterations = 0
        self.data = {}
        for q in mode.quantities:
            m = request.measurements[q]
            order = np.argsort(m.temperature_k, kind="stable")
            self.data[q] = (m.temperature_k[order], m.values[order])
        # Per-fit cache: at most 32 curves of at most 10000 points (~2.6 MB).
        # Its temperatures, scattering, branch and degeneracy are fixed by this engine.
        self._cached_prediction = lru_cache(maxsize=32)(self._uncached_prediction)
        self._root_provider: _CheckedRootProvider | None = _CheckedRootProvider()
        if not 0 < self.n < np.inf:
            raise ValueError("Band degeneracies must be positive")
        for quantity, count in (request.measured_points or {}).items():
            if (
                quantity not in self.mode.quantities
                or not isinstance(count, int)
                or isinstance(count, bool)
                or count < 1
            ):
                raise ValueError(f"Measured points of {quantity} must be a positive count")
        for name in self.fitted:
            b = self.bound(name)
            if not b.lower <= self.values[name] <= b.upper:
                raise ValueError("Start values outside bounds")
        if request.explicit_bands is not None:
            for name in ("m1", "mass_ratio"):
                if self.values[name] <= 0 or (name in self.fitted and self.bound(name).lower < 0):
                    raise ValueError(f"{name} must remain on the positive mass branch")
        elif self.dpb and self.values["m_eff"] == 0:
            # P13: zero selects no carrier branch, as in the legacy fit.
            raise ValueError("The start band mass is outside the bounds of its carrier branch.")
        if not self.dpb:
            mass = self.values["band_mass"]
            if mass == 0:
                raise ValueError("The start band mass is outside the bounds of its carrier branch.")
            if "hall" in self.data and np.sign(np.median(self.data["hall"][1])) == np.sign(mass):
                raise ValueError(
                    "The carrier type of the start band mass contradicts the sign of R_H."
                )

    def bound(self, name: str) -> Bounds:
        b = self.bounds[name]
        assert b is not None
        if name == "m_eff":
            lo, hi = _dpb_branch_bounds(self.request.start[name], ([b.lower], [b.upper]))
            return Bounds(float(lo[0]), float(hi[0]))
        if name == "band_mass":
            low, high = branch_bounds(b.lower, b.upper, self.request.start[name], SPB_MASS_FLOOR_ME)
            return Bounds(low, high)
        if name == "fermi_energy" and self.mode.id.startswith("spb"):
            # SPB has a μ(T) root only for sign(m)·E_F > 0: keep E_F on the mass's branch. A start
            # off the branch keeps its bounds, so that it fails as having no μ(T) root, the reason.
            sign = -1.0 if self.request.start.get("band_mass", 1.0) < 0 else 1.0
            start = self.request.start[name]
            if sign * start <= 0:
                return b
            low, high = branch_bounds(b.lower, b.upper, start, SPB_FERMI_ENERGY_FLOOR_K)
            return Bounds(low, high)
        return b

    def _uncached_prediction(
        self, q: Quantity, parameters: tuple[tuple[str, type[float], float, bool], ...]
    ) -> np.ndarray:
        if self.evaluations >= _MAX_EVALUATIONS:
            raise _BudgetReached
        self.evaluations += 1
        values = _evaluate_quantity(
            q,
            self.data[q][0],
            {name: value for name, _, value, _ in parameters},
            self.mode.id,
            self.request.scattering,
            self.n,
            root_provider=self._root_provider,
            band_1_degeneracy=self.request.band_1_degeneracy,
            band_2_degeneracy=self.request.band_2_degeneracy,
            explicit_bands=self.request.explicit_bands,
        ).copy()
        values.setflags(write=False)
        return values

    def predict(self, q: Quantity, p: Mapping[str, float]) -> np.ndarray:
        """Reuse only exact complete inputs; count physical cache misses, not lookups.

        Copies prevent callers from modifying stored predictions. Larger curves bypass
        the cache, and failed/domain-invalid evaluations are never stored by lru_cache.
        """
        # Preserve scalar type and signed zero as well as the exact numeric value.
        key = tuple(
            (name, type(value), value, bool(np.signbit(value))) for name, value in sorted(p.items())
        )
        prediction = (
            self._cached_prediction(q, key)
            if self.data[q][0].size <= 10000
            else self._uncached_prediction(q, key)
        )
        return prediction.copy()

    def amplitude(self, q: Quantity) -> str | None:
        if q == "resistivity":
            return "F" if self.request.scattering == "dis" else "A"
        if q == "hall" and self.request.explicit_bands is None:
            return "m1" if self.dpb else "band_mass"
        return None

    def profile(self, q: Quantity, p: dict[str, float]) -> None:
        name = self.amplitude(q)
        if name is None or name not in self.free:
            return
        power = 1.5 if q == "hall" else 1.0
        sign = -1.0 if name == "band_mass" and self.request.start[name] < 0 else 1.0
        shape = self.predict(q, p | {name: sign}) * _SCALE[q]
        data = self.data[q][1] * _SCALE[q]
        norm = float(np.linalg.norm(shape))
        if norm == 0:
            return
        b = self.bound(name)
        small, large = sorted((abs(b.lower), abs(b.upper)))
        if q != "hall" and b.lower < 0:
            raise ValueError("Inverse amplitude bounds must be nonnegative")
        if large <= 0:
            raise _UnattainedAmplitude("Singular amplitude interval")
        low = large ** (-power)
        high = small ** (-power) if small > 0 else np.inf
        # Normalize the shape before its dot product to avoid squaring tiny numbers.
        inverse = float(np.dot(shape / norm, data) / norm)
        inverse = float(np.clip(inverse, low, high))
        if inverse <= 0 or not np.isfinite(inverse):
            raise _UnattainedAmplitude("No finite inverse-amplitude optimum")
        p[name] = sign * inverse ** (-1.0 / power)

    def profiled_resistivity_derivative(
        self, p: Mapping[str, float], amplitude: str, relative: str
    ) -> np.ndarray | None:
        """Exact shape derivative for a free interior DPB inverse amplitude."""
        b = p[relative]
        if b <= 0:
            return None
        shape = self.predict("resistivity", dict(p) | {amplitude: 1.0}) * _SCALE["resistivity"]
        norm = float(np.linalg.norm(shape))
        if norm == 0 or not np.isfinite(norm):
            return None
        unit = shape / norm
        observed = self.data["resistivity"][1] * _SCALE["resistivity"]
        projection = float(np.dot(unit, observed))
        inverse = projection / norm
        bound = self.bound(amplitude)
        upper_inverse = 1.0 / bound.lower if bound.lower > 0 else np.inf
        if not 1.0 / bound.upper < inverse < upper_inverse:
            return None

        t = self.data["resistivity"][0]
        mass = p["m_eff"] / self.n
        gap, ef = p["band_gap"], p["fermi_energy"]
        potentials = (
            None
            if self._root_provider is None
            else self._root_provider("dpb", t, mass, ef, gap, self.n)
        )
        f0_1, f0_2 = mm.dpb_fermiInt_vs_temp(0, t, mass, gap, ef, self.n, potentials=potentials)
        band2 = f0_2 / abs(mass)
        denominator = f0_1 + b * band2
        if not np.all(np.isfinite(denominator) & (denominator > 0)):
            return None
        # q'/q is -band2/(f0_1 + b*band2). When band 2 dominates
        # the normalized shape, remove its common -1/b before centering.
        # The direct ratio is stable in the opposite limit, including b near zero.
        weight1 = f0_1 / denominator
        weights = unit**2
        log_slope = weight1 / b if np.dot(weights, weight1) < 0.5 else -band2 / denominator
        unit_derivative = unit * (log_slope - np.dot(weights, log_slope))
        derivative: np.ndarray = unit_derivative * projection + unit * np.dot(
            unit_derivative, observed
        )
        return derivative if np.all(np.isfinite(derivative)) else None

    def in_intrinsic_gap(self, parameters: Mapping[str, float]) -> bool:
        return fermi_energy_in_gap(parameters, self.request.explicit_bands)

    def upper_gap_reference(
        self,
        evaluate: Callable[[np.ndarray], np.ndarray],
        coordinates: _Coordinates,
        base: Mapping[str, float],
        point: np.ndarray,
    ) -> np.ndarray:
        """Find an equivalent interior plateau point for a free EF at the gap's upper bound.

        At the conduction edge, the carrier target and its first derivatives vanish. Moving EF
        into the gap with Eg fixed therefore preserves both the residual and its first derivative.
        Check exact residual equality before using the reference for differencing or as a seed.
        """
        names = coordinates.names
        if not self.dpb or self.gap_name not in names or "fermi_energy" not in names:
            return point
        gap_index = names.index(self.gap_name)
        if point[gap_index] != coordinates.upper[gap_index]:
            return point
        parameters = dict(base) | coordinates.decode(point)
        if not (
            self.in_intrinsic_gap(parameters)
            and parameters["fermi_energy"] == parameters[self.gap_name]
        ):
            return point
        fermi_index = names.index("fermi_energy")
        low = max(0.0, coordinates.lower[fermi_index])
        energy = low + (point[fermi_index] - low) / 2
        if not low < energy < point[fermi_index]:
            return point
        reference = point.copy()
        reference[fermi_index] = energy
        if not 0 < coordinates.decode(reference)["fermi_energy"] < parameters[self.gap_name]:
            return point
        return reference if np.array_equal(evaluate(point), evaluate(reference)) else point

    def held_gap_search_applies(
        self, q: Quantity, coordinates: _Coordinates, base: Mapping[str, float], point: np.ndarray
    ) -> bool:
        """A Seebeck stage that fits only the gap, from its upper bound, with E_F held in the gap.

        Its local search can stop in the onset layer below the bound, a higher minimum than one
        deeper in the interval, so the bounded interval is searched first.
        """
        return (
            q == "seebeck"
            and self.dpb
            and coordinates.names == ["band_gap"]
            and "fermi_energy" in self.request.held
            and point[0] == coordinates.upper[0]
            and fermi_energy_in_gap(dict(base) | coordinates.decode(point))
        )

    def held_fermi_at_gap_limit(
        self, q: Quantity, coordinates: _Coordinates, base: Mapping[str, float], point: np.ndarray
    ) -> bool:
        """The held E_F equals the gap at its upper bound, where one side of the derivative
        crosses the carrier onset, so the zero-target plateau gives the derivative instead."""
        if not (
            q == "seebeck"
            and self.dpb
            and coordinates.names == ["band_gap"]
            and "fermi_energy" in self.request.held
            and point[0] == coordinates.upper[0]
        ):
            return False
        parameters = dict(base) | coordinates.decode(point)
        return parameters["fermi_energy"] == parameters["band_gap"] and fermi_energy_in_gap(
            parameters
        )

    def jacobian(
        self,
        q: Quantity,
        evaluate: Callable[[np.ndarray], np.ndarray],
        coordinates: _Coordinates,
        base: Mapping[str, float],
        point: np.ndarray,
        *,
        terminal: bool = False,
        prediction: Callable[[np.ndarray], np.ndarray] | None = None,
    ) -> np.ndarray:
        """Certify DPB derivatives without crossing the carrier onset from inside the gap.

        Movement out of the plateau adds carriers as the distance to the edge to the power 3/2.
        The Fermi-energy derivative is zero, but the gap derivative is generally nonzero. On the
        plateau, widening the gap gives the smooth side of the same first derivative. Clip only
        the stencil, never the optimizer's bounds, and use the ordinary half-step certificate.
        At the upper gap bound, an equivalent reference can make room for a shrinking stencil
        without crossing the carrier onset. With held EF, zero-target roots provide the same
        first derivative at the edge, where the density target itself has zero derivative.
        """
        if self.held_fermi_at_gap_limit(q, coordinates, base, point):
            # The gate is specific to Seebeck, which has no profiled amplitude.
            temperatures, measurements = self.data[q]
            target = 0.0 if terminal else measurements * _SCALE[q]

            def zero_target(trial: np.ndarray) -> np.ndarray:
                if not terminal and self.evaluations >= _MAX_EVALUATIONS:
                    raise _BudgetReached
                self.evaluations += 1
                parameters = dict(base) | coordinates.decode(trial)
                gap, mass = parameters["band_gap"], parameters["m_eff"] / self.n
                with mm.independent_chemical_potential():
                    potentials = mm.dpb_chemPot_vs_temp(temperatures, gap, mass, gap, self.n)
                    prediction = _evaluate_quantity(
                        q,
                        temperatures,
                        parameters,
                        self.mode.id,
                        self.request.scattering,
                        self.n,
                        potentials=potentials,
                    )
                return prediction * _SCALE[q] - target

            if not np.array_equal(evaluate(point), zero_target(point)):
                raise DerivativeValidationError("Zero-target residual differs at the gap edge")

            return _validated_jacobian(
                zero_target, point, np.maximum(coordinates.lower, 0.0), coordinates.upper
            )

        point = self.upper_gap_reference(evaluate, coordinates, base, point)
        zero_columns: tuple[int, ...] = ()
        lower = coordinates.lower
        names = coordinates.names
        if self.dpb and ("fermi_energy" in names or self.gap_name in names):
            parameters = dict(base) | coordinates.decode(point)
            if self.in_intrinsic_gap(parameters):
                if "fermi_energy" in names:
                    zero_columns = (names.index("fermi_energy"),)
                if self.gap_name in names:
                    index = names.index(self.gap_name)
                    edge = parameters["fermi_energy"] / coordinates.scale[index]
                    if coordinates.upper[index] > edge:
                        lower = lower.copy()
                        lower[index] = min(point[index], max(lower[index], edge))
        # A constant observation has zero derivative. At the stage solve,
        # difference predictions directly to avoid cancellation from subtracting it.
        return _validated_jacobian(
            evaluate if prediction is None else prediction,
            point,
            lower,
            coordinates.upper,
            zero_columns=zero_columns,
        )

    def recovery_seeds(self, coordinates: _Coordinates) -> list[np.ndarray]:
        names, x = coordinates.names, coordinates.point
        seeds = [coordinates.multiply(x, factor) for factor in (0.5, 2.0)]
        if "m_eff" in names:
            index = names.index("m_eff")
            seed = x.copy()
            seed[index] = np.clip(0.0, coordinates.lower[index], coordinates.upper[index])
            seeds.append(seed)
        return seeds

    def populated_gap_seeds(
        self,
        residual: Callable[[np.ndarray], np.ndarray],
        coordinates: _Coordinates,
        parameters: Mapping[str, float],
        point: np.ndarray,
        cost: float,
    ) -> list[tuple[np.ndarray, float]]:
        """Select an improving physical seed on each reachable side of the fitted gap."""
        i = coordinates.names.index("fermi_energy")
        bounds = self.bound("fermi_energy")
        gap = parameters[self.gap_name]
        seeds = []
        for edge, direction, bound in ((0.0, -1.0, bounds.lower), (gap, 1.0, bounds.upper)):
            extent = direction * (bound - edge)
            if extent <= 0.0:
                continue
            step = min(extent, max(1.0, gap) / 2)
            best_seed = None
            best_cost = cost
            previous_energy = None
            for refinement in range(32):
                energy = edge + direction * step / 2**refinement
                if refinement == 0 and step == extent:
                    energy = bound
                seed = point.copy()
                seed[i] = np.clip(
                    energy / coordinates.scale[i], coordinates.lower[i], coordinates.upper[i]
                )
                decoded_energy = coordinates.decode(seed)["fermi_energy"]
                if direction * (decoded_energy - edge) <= 0.0:
                    break
                if decoded_energy == previous_energy:
                    continue
                previous_energy = decoded_energy
                error = residual(seed)
                trial_cost = float(np.dot(error, error))
                if trial_cost < best_cost:
                    best_seed, best_cost = seed, trial_cost
            if best_seed is not None and cost - best_cost > _AUDIT_RTOL * max(1.0, cost):
                seeds.append((best_seed, best_cost))
        return seeds

    def opposite_gap_seed(
        self, coordinates: _Coordinates, parameters: Mapping[str, float], point: np.ndarray
    ) -> np.ndarray | None:
        """Cross a positive gap when the fitted energy is a stencil step outside one edge."""
        gap = parameters["band_gap"]
        energy = parameters["fermi_energy"]
        if parameters["m_eff"] <= 0.0 or gap <= 0.0:
            return None
        step = np.finfo(float).eps ** 0.2 * max(1.0, gap)
        bounds = self.bound("fermi_energy")
        if 0.0 < energy - gap <= step and bounds.lower < 0.0:
            opposite_energy = max(bounds.lower, -max(1.0, gap) / 2)
            edge, direction = 0.0, -1.0
        elif 0.0 < -energy <= step and bounds.upper > gap:
            opposite_energy = min(bounds.upper, gap + max(1.0, gap) / 2)
            edge, direction = gap, 1.0
        else:
            return None
        index = coordinates.names.index("fermi_energy")
        seed = point.copy()
        seed[index] = np.clip(
            opposite_energy / coordinates.scale[index],
            coordinates.lower[index],
            coordinates.upper[index],
        )
        if direction * (coordinates.decode(seed)["fermi_energy"] - edge) <= 0.0:
            return None
        return seed

    def coupled_density_start(self) -> None:
        """Find a common descent seed for parameters shared between stages.

        Keep the public per-stage scales and require simultaneous improvement of
        each objective. The subsequent independent stage audits decide convergence.
        """
        cross_stage = {"m1", "B", "G"} & self.free
        if self.request.explicit_bands is None or not cross_stage or len(self.free) < 2:
            return
        base = dict(self.values)
        coordinates = _Coordinates(sorted(self.free), base, self.bound)

        def errors(z: np.ndarray) -> list[np.ndarray]:
            p = base | coordinates.decode(z)
            return [
                (self.predict(q, p) - self.data[q][1]) * _SCALE[q] for q in self.mode.quantities
            ]

        def residual(z: np.ndarray) -> np.ndarray:
            return np.concatenate(errors(z))

        start_costs = np.asarray([np.dot(r, r) for r in errors(coordinates.point)])
        if np.max(start_costs) <= _AUDIT_RTOL:
            return
        try:
            candidate = least_squares(
                residual,
                coordinates.point,
                bounds=(coordinates.lower, coordinates.upper),
                x_scale="jac",
                max_nfev=30,
                ftol=1e-11,
                xtol=1e-11,
                gtol=1e-8,
            )
        except mm.ChemicalPotentialError:
            # This optional joint search can cross the selected carrier branch, or try masses
            # where the populations cannot be solved or represented. The start was evaluated
            # above, so resume from it; the fit stages handle their own trial points.
            return
        trial_costs = np.asarray([np.dot(r, r) for r in errors(candidate.x)])
        tolerance = _AUDIT_RTOL * np.maximum(1.0, start_costs)
        if np.all(trial_costs <= start_costs + tolerance) and np.any(
            trial_costs < start_costs - tolerance
        ):
            self.values.update(coordinates.decode(candidate.x))
            self.recoveries += 1

    def stage(self, q: Quantity, base: Mapping[str, float]) -> tuple[dict[str, float], float]:
        """Return the stage candidate and an audit measure that rejects unchecked improvements."""
        stage = next(s for s in self.mode.stages if s.quantity == q)
        amp = self.amplitude(q)
        names = [n for n in stage.parameters if n in self.free and n != amp]
        p = dict(base)
        self.profile(q, p)
        target = self.data[q][1] * _SCALE[q]
        if not names:
            return p, 0.0
        coordinates = _Coordinates(names, p, self.bound)
        x, lower, upper = coordinates.point, coordinates.lower, coordinates.upper

        profiling = True

        def prediction(z: np.ndarray) -> np.ndarray:
            v = dict(base) | coordinates.decode(z)
            if profiling:
                self.profile(q, v)
            return self.predict(q, v) * _SCALE[q]

        def evaluate(z: np.ndarray) -> np.ndarray:
            return prediction(z) - target

        # Invalid density trials and non-finite predictions are rejected; the start must be valid,
        # and other numerical failures propagate.
        initial = evaluate(x)

        def residual(z: np.ndarray) -> np.ndarray:
            try:
                return evaluate(z)
            except (mm.NoFiniteChemicalPotentialError, NonFiniteModelError):
                return np.full_like(target, np.inf)

        relative = "G" if self.request.scattering == "dis" else "B"

        def jacobian(z: np.ndarray) -> np.ndarray:
            if (
                profiling
                and q == "resistivity"
                and self.dpb
                and self.request.explicit_bands is None
                and self.request.scattering in {"acPh", "dis"}
                and amp in self.free
                and names == [relative]
            ):
                assert amp is not None
                derivative = self.profiled_resistivity_derivative(
                    dict(base) | coordinates.decode(z), amp, relative
                )
                if derivative is not None:
                    return np.asarray(derivative[:, None] * coordinates.scale[0])
            return self.jacobian(q, evaluate, coordinates, base, z, prediction=prediction)

        def cost_at(z: np.ndarray) -> float:
            error = evaluate(z)
            return float(np.dot(error, error))

        # Independently audit scaled projected stationarity at the supplied vector.
        # An xtol/ftol exit or an unchanged candidate cannot certify convergence.
        # Keep the amplitude exactly as returned during this derivative audit.
        profiling = amp is not None and base[amp] == 0.0
        audit_residual = evaluate(x)
        try:
            start_jac = jacobian(x)
        except DerivativeValidationError:
            # Near exactly compensated bands roundoff can defeat every stencil at the stage start
            # itself. The start stays the candidate, and an infinite measure reports that this
            # stage is not certified, as for a rejected trial below, instead of failing the fit.
            return p, np.inf
        finally:
            profiling = True
        stationarity = _projected_optimality(start_jac, audit_residual, x, lower, upper)
        initial_cost = float(np.dot(initial, initial))
        best, best_cost = x, initial_cost
        flat_fermi_only = self.dpb and names == ["fermi_energy"] and self.in_intrinsic_gap(p)
        gap_searched = self.held_gap_search_applies(q, coordinates, base, x)
        origin = self.upper_gap_reference(evaluate, coordinates, base, x)
        if gap_searched and initial_cost > 0.0:
            onset = p["fermi_energy"] / coordinates.scale[0]
            best, best_cost = _held_fermi_gap_candidate(
                residual, x, float(lower[0]), initial_cost, onset
            )
            # The local solve starts from the best searched point; the edge wins ties.
            origin = best
            if origin is not x:
                self.recoveries += 1
        stationary_edge = gap_searched and origin is x and stationarity <= _STATIONARITY_TOL
        uncertified_cost = np.inf
        rejected_trial: np.ndarray | None = None

        def recovery_jacobian(z: np.ndarray) -> np.ndarray:
            nonlocal rejected_trial
            try:
                return jacobian(z)
            except DerivativeValidationError:
                rejected_trial = z
                raise

        if not flat_fermi_only and not stationary_edge:
            try:
                result = least_squares(
                    residual,
                    origin,
                    jac=recovery_jacobian,
                    bounds=(lower, upper),
                    ftol=1e-11,
                    xtol=1e-11,
                    gtol=1e-8,
                    max_nfev=250,
                )
            except DerivativeValidationError:
                # Near exactly compensated bands, S and R_H are differences of nearly equal band
                # terms, and roundoff can defeat every stencil. Keep the certified start and record
                # the lower uncertified cost, so the stage reports that it is not stationary.
                if rejected_trial is None:
                    raise
                if rejected_trial is origin:
                    # The searched point cannot be certified either: keep the certified start,
                    # so the stage reports the searched point's lower cost as uncertified.
                    best, best_cost = x, initial_cost
                uncertified_cost = cost_at(rejected_trial)
            else:
                cost = float(np.dot(result.fun, result.fun))
                # Without a search, the local solve's result replaces the start; after one, only
                # a lower cost does.
                if (origin is x and not gap_searched) or cost < best_cost:
                    best, best_cost = result.x, cost
        # Flat initial derivatives can terminate immediately in a populated/hidden-band limit.
        # A stationary full-rank nonzero-residual optimum does not need recovery.
        # Rank loss can conceal a useful direction even when its computed gradient is zero.
        deficient = np.linalg.matrix_rank(start_jac) < len(names)
        nonstationary = stationarity > _STATIONARITY_TOL
        seeds: list[tuple[np.ndarray, float | None]] = []
        best_parameters = p | coordinates.decode(best)
        if self.dpb and "fermi_energy" in names and best_cost > _AUDIT_RTOL:
            if self.in_intrinsic_gap(best_parameters):
                seeds.extend(
                    self.populated_gap_seeds(
                        residual, coordinates, best_parameters, best, best_cost
                    )
                )
            elif "band_gap" in names:
                opposite = self.opposite_gap_seed(coordinates, best_parameters, best)
                if opposite is not None:
                    seeds.append((opposite, None))
        if (
            not flat_fermi_only
            and np.linalg.norm(best - x) <= 1e-10
            and initial_cost > 1e-8
            and (deficient or nonstationary)
        ):
            seeds.extend((seed, None) for seed in self.recovery_seeds(coordinates))
        tried = {tuple(x)}
        for seed, seed_cost in seeds:
            key = tuple(seed)
            if key in tried:
                continue
            tried.add(key)
            if seed_cost is None:
                try:
                    seed_cost = cost_at(seed)
                except (mm.NoFiniteChemicalPotentialError, NonFiniteModelError):
                    continue
            elif "band_gap" in names and best_cost - seed_cost <= _AUDIT_RTOL * max(1.0, best_cost):
                continue
            self.recoveries += 1
            rejected_trial = None
            try:
                trial_result = least_squares(
                    residual,
                    seed,
                    jac=recovery_jacobian,
                    bounds=(lower, upper),
                    ftol=1e-11,
                    xtol=1e-11,
                    gtol=1e-8,
                    max_nfev=125,
                )
            except DerivativeValidationError:
                if rejected_trial is not None:
                    uncertified_cost = min(uncertified_cost, cost_at(rejected_trial))
                uncertified_cost = min(uncertified_cost, seed_cost)
                continue
            trial_cost = float(np.dot(trial_result.fun, trial_result.fun))
            if trial_cost < best_cost:
                best, best_cost = trial_result.x, trial_cost
            if best_cost - seed_cost > _AUDIT_RTOL * max(1.0, best_cost):
                try:
                    jacobian(seed)
                except DerivativeValidationError:
                    uncertified_cost = min(uncertified_cost, seed_cost)
                else:
                    best, best_cost = seed, seed_cost
        if best_cost - uncertified_cost > _AUDIT_RTOL * max(1.0, best_cost):
            stationarity = np.inf
        p.update(coordinates.decode(best))
        try:
            self.profile(q, p)
            # A stage fits one observable. Its optimum must leave the others defined: with
            # compensated data an S stage can remove band 2 (m_eff -> 0) where R_H is not finite.
            for other in self.mode.quantities:
                if other != q:
                    self.predict(other, p)
        except NonFiniteModelError:
            self.nonfinite_stop = True
            return dict(base), np.inf
        return p, stationarity

    def result(self, status: FitStatus, termination: str, consistent: bool) -> FitResult:
        residuals = {}

        # Terminal diagnostics have a bounded number of independent kernel calls
        # outside the optimization budget, always at the exact retained endpoint.
        def final_prediction(q: Quantity, p: Mapping[str, float]) -> np.ndarray:
            self.evaluations += 1
            from seeband_core.explicit_transport import independent_explicit_potentials

            with mm.independent_chemical_potential(), independent_explicit_potentials():
                return _evaluate_quantity(
                    q,
                    self.data[q][0],
                    p,
                    self.mode.id,
                    self.request.scattering,
                    self.n,
                    band_1_degeneracy=self.request.band_1_degeneracy,
                    band_2_degeneracy=self.request.band_2_degeneracy,
                    explicit_bands=self.request.explicit_bands,
                )

        unidentified: set[str] = set()
        at_bounds = self.at_bounds()
        bound_limited: set[str] = set()
        curves: dict[Quantity, np.ndarray] = {}
        for q in self.mode.quantities:
            predicted = final_prediction(q, self.values)
            curves[q] = predicted
            delta = predicted - self.data[q][1]
            magnitude = float(np.linalg.norm(self.data[q][1]))
            residuals[q] = ResidualDiagnostics(
                float(np.linalg.norm(delta) / np.sqrt(len(delta))),
                float(np.linalg.norm(delta) / magnitude) if magnitude else None,
                QUANTITY_UNITS[q],
            )
            self.objectives[q] = float(np.dot(delta * _SCALE[q], delta * _SCALE[q]))
            amp = self.amplitude(q)
            if amp in self.free:
                sign = np.sign(self.values[amp]) if amp == "band_mass" else 1.0
                shape = final_prediction(q, self.values | {amp: float(sign)})
                if np.linalg.norm(shape) == 0:
                    unidentified.add(amp)
            stage = next(s for s in self.mode.stages if s.quantity == q)
            names = [n for n in stage.parameters if n in self.free and n != amp]
            jac = np.empty((len(delta), 0))
            x = lower = upper = np.empty(0)
            if names:
                coordinates = _Coordinates(names, self.values, self.bound)
                x, lower, upper = coordinates.point, coordinates.lower, coordinates.upper

                def at_final(
                    z: np.ndarray,
                    q: Quantity = q,
                    coordinates: _Coordinates = coordinates,
                ) -> np.ndarray:
                    return final_prediction(q, self.values | coordinates.decode(z)) * _SCALE[q]

                try:
                    jac = self.jacobian(q, at_final, coordinates, self.values, x, terminal=True)
                except DerivativeValidationError:
                    # A stall at an uncertified stage start has no certified terminal derivative
                    # either, so its optimality is left out. Any other result needs one.
                    if termination != "derivative_search_stall":
                        raise
                    self.optimality.pop(q, None)
                    continue
                unidentified.update(
                    n for n, column in zip(names, jac.T, strict=True) if np.linalg.norm(column) == 0
                )
            # Include the analytic reciprocal-amplitude direction in the same
            # terminal-vector gradient, even if the budget interrupted a sweep.
            if amp in self.free:
                assert amp is not None
                power = 1.5 if q == "hall" else 1.0
                inverse = abs(self.values[amp]) ** (-power)
                edges = sorted((abs(self.bound(amp).lower), abs(self.bound(amp).upper)))
                inv_low = edges[1] ** (-power) / inverse
                inv_high = edges[0] ** (-power) / inverse if edges[0] else np.inf
                jac = np.column_stack((jac, predicted * _SCALE[q]))
                x = np.append(x, 1.0)
                lower = np.append(lower, inv_low)
                upper = np.append(upper, inv_high)
            self.optimality[q] = (
                _projected_optimality(jac, delta * _SCALE[q], x, lower, upper)
                if jac.shape[1]
                else 0.0
            )
            if status == "converged" and jac.shape[1]:
                columns = names + ([amp] if amp in self.free else [])
                bound_limited.update(
                    name
                    for name, binds in zip(
                        columns,
                        _bound_binds(jac, delta * _SCALE[q], x, lower, upper),
                        strict=True,
                    )
                    if binds and name in at_bounds
                )
        issues = active_issue_ids(
            self.mode,
            self.request.scattering,
            self.values,
            self.n,
            extrapolated=self.request.extrapolated,
            explicit_bands=self.request.explicit_bands,
        )
        found = None
        if status == "converged":
            # The engine's documented errors (5 % S and ρ, 10 % R_H, with its floors), from the
            # model's curves: the residuals can scale them up, never down, so smooth or noise-free
            # data do not shrink every standard error with their residuals (D33).
            sigma = _documented_sigma(
                {q: final_prediction(q, self.values) for q in self.mode.quantities},
                {q: self.data[q][1] for q in self.mode.quantities},
            )

            # A quantity of n interpolated points from m measured ones counts as m points: each
            # residual weighs m/n, as in the engine (`assess` takes the counts).
            weight = {
                q: np.sqrt(min(n, (self.request.measured_points or {}).get(q, n)) / n)
                for q in self.mode.quantities
                for n in (len(self.data[q][1]),)
            }

            def whitened(p: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
                return {
                    q: weight[q]
                    * (final_prediction(q, self.values | dict(p)) - self.data[q][1])
                    / sigma[q]
                    for q in self.mode.quantities
                }

            assessed = [n for n in sorted(self.free) if n not in at_bounds]
            found = assess(
                whitened,
                self.values,
                assessed,
                {n: self.bound(n) for n in self.free},
                {q: self.data[q][1] / sigma[q] for q in self.mode.quantities},
                domain_errors=(mm.ChemicalPotentialError, NonFiniteModelError),
                scale_floors=dict.fromkeys(
                    ("fermi_energy", "band_gap", "band_offset_k"),
                    max(float(np.max(self.data[q][0])) for q in self.mode.quantities),
                ),
                noise_floor=1.0,
                counts=self.request.measured_points,
            )
            if self.request.explicit_bands is None and "band_gap" in assessed:
                found = _with_unseen_band_2(found, whitened, self.values, assessed, self.data)
                unidentified.update(
                    n for n, p in found.by_parameter.items() if "band_unseen" in p.reasons
                )
        return FitResult(
            dict(self.values),
            status,
            self.iterations if self.mode.iterative else None,
            parameter_errors={},
            at_bounds=tuple(at_bounds),
            known_issues=tuple(issues),
            held=tuple(sorted(self.request.held)),
            algorithm="verified-sequential-v2",
            diagnostics=FitDiagnostics(
                termination,
                consistent,
                dict(self.objectives),
                dict(self.optimality),
                self.evaluations,
                self.recoveries,
                residuals,
                tuple(sorted(unidentified)),
                identifiability=found,
                bound_limited=tuple(n for n in at_bounds if n in bound_limited),
                stated_errors=_stated_error_chi2(
                    curves, self.data, len(self.free), self.request.measured_points
                ),
            ),
        )

    def at_bounds(self) -> list[str]:
        """The free parameters within 1e-6, relative, of a finite public bound."""
        found: list[str] = []
        for n in sorted(self.free):
            b = self.bound(n)
            v = self.values[n]
            if any(
                np.isfinite(edge) and abs(v - edge) <= 1e-6 * max(abs(edge), 1.0)
                for edge in (b.lower, b.upper)
            ):
                found.append(n)
        return found


def _failed(
    request: FitRequest,
    engine: _Engine | None,
    error: Exception,
    termination: str = "numerical_failure",
) -> FitResult:
    from seeband_core.band_models import _failure_message, _log_failure

    _log_failure(error)
    if isinstance(error, DerivativeValidationError):
        termination = "derivative_validation_failure"
    return FitResult(
        dict(request.start),
        "failed",
        message=(
            "The fit derivative could not be verified in the admissible domain."
            if isinstance(error, DerivativeValidationError)
            else _failure_message(error)
        ),
        held=tuple(sorted(request.held)),
        algorithm="verified-sequential-v2",
        diagnostics=FitDiagnostics(
            termination,
            False,
            {},
            {},
            engine.evaluations if engine else 0,
            engine.recoveries if engine else 0,
            {},
            (),
        ),
    )


# P35 (#265): plain sweeps are kept while each sweep shortens the step by at least this factor.
_SWEEP_CONTRACTION = 0.9


class _SweepAcceleration:
    """Locate the sweep fixed point when plain sweeps do not contract.

    A sweep maps a free vector v to G(v), the result of every stage in turn. The estimator is the
    fixed point v = G(v), where each stage is conditionally optimal; the stage audits certify it.
    Plain sweeps are block Gauss-Seidel and approach it only when G contracts there. With a
    shared band parameter its linearization can have an eigenvalue above one, as for DPB
    ionized (≈1.05) and acPhDis (≈2.6) on #265's samples, and the sweeps then drift away.

    After a step that grows, or two in a row that do not shrink by `_SWEEP_CONTRACTION`, the next
    sweep starts from the Anderson (type II) combination of the recent sweeps, which for a linear
    map is GMRES on v − G(v) and needs no contraction. This changes only where a sweep starts:
    every returned vector is a sweep output, audited as before. An extrapolated start outside the
    bounds is clipped, and one that has no valid prediction restarts the history.
    """

    def __init__(self, engine: _Engine) -> None:
        self.engine = engine
        self.names = sorted(engine.free)
        self.coordinates = _Coordinates(self.names, engine.values, engine.bound)
        self.window = len(self.names)
        self.inputs: list[np.ndarray] = []
        self.outputs: list[np.ndarray] = []
        self.active = False

    def _encode(self, parameters: Mapping[str, float]) -> np.ndarray:
        return self.coordinates.encode(np.array([parameters[n] for n in self.names], dtype=float))

    def record(self, start: Mapping[str, float], end: Mapping[str, float]) -> None:
        self.inputs.append(self._encode(start))
        self.outputs.append(self._encode(end))
        del self.inputs[: -self.window - 1], self.outputs[: -self.window - 1]

    def _restart(self) -> None:
        del self.inputs[:-1], self.outputs[:-1]

    def next_start(self, final: dict[str, float]) -> dict[str, float]:
        steps = [g - v for v, g in zip(self.inputs, self.outputs, strict=True)]
        norms = [float(np.linalg.norm(f)) for f in steps]
        if not self.active:
            ratios = [b / a for a, b in zip(norms, norms[1:], strict=False) if a > 0]
            # A growing step, or two in a row that shrink by less than the contraction factor.
            self.active = bool(ratios) and (
                ratios[-1] >= 1.0 or (len(ratios) >= 2 and min(ratios[-2:]) >= _SWEEP_CONTRACTION)
            )
            if not self.active:
                return final
            # The sweeps that showed the slow mode, without the larger transient before them.
            del self.inputs[:-3], self.outputs[:-3]
            steps = steps[-3:]
        if len(steps) < 2 or not np.all(np.isfinite(steps)):
            return final
        # Columns are successive differences of the steps and of the sweep outputs.
        step_changes = np.diff(np.asarray(steps), axis=0).T
        output_changes = np.diff(np.asarray(self.outputs), axis=0).T
        gamma = np.linalg.lstsq(step_changes, steps[-1], rcond=None)[0]
        candidate = np.clip(
            self.outputs[-1] - output_changes @ gamma,
            self.coordinates.lower,
            self.coordinates.upper,
        )
        if not np.all(np.isfinite(candidate)):
            self._restart()
            return final
        start = final | self.coordinates.decode(candidate)
        try:
            for q in self.engine.mode.quantities:
                p = dict(start)
                self.engine.profile(q, p)
                self.engine.predict(q, p)
        except (mm.ChemicalPotentialError, NonFiniteModelError, _UnattainedAmplitude):
            self._restart()
            return final
        return start


def fit_verified(
    request: FitRequest, mode: FitMode, on_iteration: IterationCallback | None = None
) -> FitResult:
    """Fit each declared stage and audit every stage at the exact returned vector."""
    if grain_boundary.has_grain_boundary(request.scattering):
        # No declared stage holds the grain-boundary parameters, which would never move.
        raise ValueError("Grain boundaries use fit-engine-v1")
    engine: _Engine | None = None
    callback_error: Exception | None = None
    try:
        engine = _Engine(request, mode)
        # The S stage precedes rho, but an explicit measured vector includes rho.
        # Profile a free zero conductivity amplitude before computing the first curve.
        if request.explicit_bands is not None and "resistivity" in mode.quantities:
            amplitude = engine.amplitude("resistivity")
            if amplitude is not None and amplitude in engine.free and engine.values[amplitude] == 0:
                engine.profile("resistivity", engine.values)
        # Require a valid start before the optimizer may reject invalid trial points.
        for q in mode.quantities:
            p = dict(engine.values)
            engine.profile(q, p)
            engine.predict(q, p)
            # Establish a finite profiled endpoint before any nonlinear stage can
            # consume the shared budget, including a permitted free A=0 start.
            engine.values = p
        engine.coupled_density_start()
        history: list[np.ndarray] = []
        sweeps = _SweepAcceleration(engine)
        conflict = _StageConflict(engine)
        for iteration in range(1, (mode.max_iterations or 1) + 1):
            sweep_start = dict(engine.values)
            uncertified_improvement = False
            for q in mode.quantities:
                engine.values, stationarity = engine.stage(q, engine.values)
                uncertified_improvement |= bool(np.isinf(stationarity))
            engine.iterations = iteration
            if mode.iterative and on_iteration is not None:
                try:
                    on_iteration(IterationUpdate(iteration, dict(engine.values)))
                except FitStopped:
                    return engine.result("stopped", "callback", False)
                except Exception as error:
                    callback_error = error
                    break
            if engine.nonfinite_stop:
                return engine.result("stalled", "non_finite_prediction", False)
            if uncertified_improvement:
                return engine.result("stalled", "derivative_search_stall", False)
            final = dict(engine.values)
            conflict.record(final)
            consistent = True
            for q in mode.quantities:
                before = engine.predict(q, final) * _SCALE[q] - engine.data[q][1] * _SCALE[q]
                candidate, stationarity = engine.stage(q, final)
                if engine.nonfinite_stop:
                    return engine.result("stalled", "non_finite_prediction", False)
                if np.isinf(stationarity):
                    return engine.result("stalled", "derivative_search_stall", False)
                after = engine.predict(q, candidate) * _SCALE[q] - engine.data[q][1] * _SCALE[q]
                old, new = float(np.dot(before, before)), float(np.dot(after, after))
                gain = max(0.0, old - new)
                engine.optimality[q] = stationarity
                if gain > _AUDIT_RTOL * max(1.0, old) or stationarity > _STATIONARITY_TOL:
                    consistent = False
            if consistent and conflict.undone():
                return engine.result("stalled", "stages_conflict", False)
            if consistent:
                return engine.result("converged", "conditional_stage_optima", True)
            vector = np.array([final[n] for n in sorted(engine.free)])
            if any(np.allclose(vector, v, rtol=1e-10, atol=1e-12) for v in history):
                return engine.result("stalled", "cycle_or_stall", False)
            history.append(vector)
            sweeps.record(sweep_start, final)
            engine.values = sweeps.next_start(final)
        if callback_error is None:
            return engine.result("iteration_limit", "sweep_budget", False)
    except _BudgetReached:
        assert engine is not None
        try:
            return engine.result("iteration_limit", "evaluation_budget", False)
        except (ValueError, OverflowError, FloatingPointError) as error:
            return _failed(request, engine, error, "budget_before_valid_endpoint")
    except MemoryError:
        raise
    except Exception as error:
        return _failed(request, engine, error)
    assert callback_error is not None
    raise callback_error


STAGE_CONFLICT_RATIO = 2.0


class _StageConflict:
    """Whether the stages, each at its own conditional optimum, have undone one another.

    Each stage fits only its own parameters, so a later stage can move the shared ones where an
    earlier quantity fits much worse, and the sweep can settle there with every stage at its
    conditional optimum and the data as a whole badly missed. At the end of each sweep this keeps
    χ² over every quantity under the documented default errors (`fit_engine.error_model`, σ from
    the data, so the same σ for every sweep), and a settled end is undone when its χ² is above
    `STAGE_CONFLICT_RATIO` times the best earlier sweep end, plus 1. The fit then returns the last
    sweep's values, as a stalled result. S always has its absolute floor; a ρ or R_H measured as
    exactly 0 at every point has no error scale and is left out. Every verified fit with more than
    one quantity has the check, SPB and explicit DPB as well as legacy DPB.
    """

    def __init__(self, engine: _Engine) -> None:
        from seeband_core.fit_engine import error_model

        self.engine = engine
        errors = error_model(tuple(engine.mode.quantities))
        self.sigma: dict[Quantity, np.ndarray] = {}
        for q in engine.mode.quantities:
            data = np.asarray(engine.data[q][1], dtype=float)
            sigma = errors.sigma(q, data, data)
            if np.all(sigma > 0):
                self.sigma[q] = sigma
        self.ends: list[float] = []

    def chi2(self, values: Mapping[str, float]) -> float:
        total = 0.0
        for q, sigma in self.sigma.items():
            r = (self.engine.predict(q, values) - self.engine.data[q][1]) / sigma
            total += float(np.dot(r, r))
        return total

    def record(self, values: Mapping[str, float]) -> None:
        if len(self.engine.mode.quantities) > 1:
            self.ends.append(self.chi2(values))

    def undone(self) -> bool:
        earlier = [c for c in self.ends[:-1] if np.isfinite(c)]
        if not earlier or not np.isfinite(self.ends[-1]):
            return False
        return self.ends[-1] > STAGE_CONFLICT_RATIO * min(earlier) + 1.0


def fitted_bounds(request: FitRequest, mode: FitMode) -> dict[str, Bounds]:
    """The bounds each fitted parameter of `request` can take, after its carrier-branch limit.

    `mode` is the mode with this scattering's parameters, as `fit_verified` takes it. A request the
    verified fit would refuse raises the same error.
    """
    engine = _Engine(request, mode)
    return {name: engine.bound(name) for name in sorted(engine.fitted)}


def fitted_predictor(
    request: FitRequest, mode: FitMode
) -> Callable[[Mapping[str, float]], dict[Quantity, np.ndarray]]:
    """The model's value of each quantity of `mode` at the request's temperatures, in their order.

    It evaluates as a verified fit does, without reusing roots, and raises
    `mm.ChemicalPotentialError` or `NonFiniteModelError` outside the model's domain.
    """
    ratio = request.band_2_degeneracy / request.band_1_degeneracy
    temperatures = {
        q: np.asarray(request.measurements[q].temperature_k, dtype=float) for q in mode.quantities
    }

    def predict(parameters: Mapping[str, float]) -> dict[Quantity, np.ndarray]:
        return {
            q: _evaluate_quantity(
                q,
                t,
                parameters,
                mode.id,
                request.scattering,
                ratio,
                band_1_degeneracy=request.band_1_degeneracy,
                band_2_degeneracy=request.band_2_degeneracy,
                explicit_bands=request.explicit_bands,
            )
            for q, t in temperatures.items()
        }

    return predict


def evaluate(
    model_id: str,
    fit_mode: str,
    parameters: Mapping[str, float],
    temperature_k: np.ndarray,
    scattering: str | None,
    degen: float = 1.0,
    *,
    quantities: tuple[Quantity, ...] | None = None,
    check_finite: bool = True,
    band_1_degeneracy: float = 1.0,
    band_2_degeneracy: float | None = None,
    explicit_bands: ExplicitBands | None = None,
) -> dict[Quantity, np.ndarray]:
    """Evaluate built-in measured quantities on the supplied temperatures in core units."""
    from seeband_core.model_descriptions import explicit_dpb_description, load_desktop_descriptions

    if model_id not in ("spb", "dpb") or not fit_mode.startswith(model_id + "_"):
        raise ValueError("Unknown built-in model")
    mode = (
        explicit_dpb_description(explicit_bands.uses_fermi_energy).fit_mode(fit_mode)
        if explicit_bands is not None and model_id == "dpb"
        else load_desktop_descriptions()[model_id].fit_mode(fit_mode)
    )
    mode.parameters_for(scattering)
    if not (0 < degen < np.inf and 0 < band_1_degeneracy < np.inf):
        raise ValueError("Band degeneracies must be positive")
    selected = mode.quantities if quantities is None else quantities
    if any(q not in mode.quantities for q in selected):
        raise ValueError("Quantity is not available for this fit mode")
    if explicit_bands is not None:
        from seeband_core.explicit_transport import explicit_curves
        from seeband_core.fit_quality import CURVE_NAMES

        if model_id != "dpb" or band_2_degeneracy is None:
            raise ValueError("Explicit DPB requires both absolute valley multiplicities")
        # S alone needs no conductivity scale, so it stays available where rho and R_H are not.
        curves = explicit_curves(
            explicit_bands,
            fit_mode,
            parameters,
            temperature_k,
            scattering,
            band_1_degeneracy,
            band_2_degeneracy,
            kind="seebeck" if tuple(selected) == ("seebeck",) else "measured",
        )
        return {q: curves[CURVE_NAMES[q]] for q in selected}
    return {
        q: _evaluate_quantity(
            q,
            temperature_k,
            parameters,
            fit_mode,
            scattering,
            degen,
            check_finite,
            band_1_degeneracy=band_1_degeneracy,
        )
        for q in selected
    }


# A band 2 past this many T_max on its empty side of E_F is probed (`band_composition`), by moving
# it `DISTANT_BAND_PUSH`·T_max further out, or failing that, these shorter pushes.
_PROBE_PUSHES = (100.0, 30.0, 15.0)
# The parameters a band 2 the data do not see leaves undetermined, where they are assessed.
_BAND_2_PARAMETERS = ("band_gap", "m_eff", "B", "G", "D")


def _stated_error_chi2(
    curves: Mapping[Quantity, np.ndarray],
    data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
    fitted: int,
    measured: Mapping[Quantity, int] | None = None,
) -> StatedErrorChi2 | None:
    """χ² of the returned `curves` under the documented default errors; None where a curve is not
    finite. A quantity of n interpolated points from m measured ones (`measured`) counts as
    min(n, m) points, each residual weighing m/n in χ², as in the engine. See `StatedErrorChi2`."""
    from seeband_core.fit_engine import error_model

    if not all(np.all(np.isfinite(c)) for c in curves.values()):
        return None
    errors = error_model(tuple(curves))
    by_quantity: dict[Quantity, float] = {}
    counted: dict[Quantity, int] = {}
    for q, curve in curves.items():
        values = np.asarray(data[q][1], dtype=float)
        if q != "seebeck" and not np.any(values):
            continue  # a ρ or R_H measured as 0 at every point has no error scale
        sigma = errors.sigma(q, values, values)
        r = (curve - values) / sigma
        counted[q] = min(len(values), int((measured or {}).get(q, len(values))))
        by_quantity[q] = float(np.dot(r, r)) * counted[q] / len(values)
    chi2 = float(sum(by_quantity.values()))
    dof = sum(counted.values()) - fitted
    return StatedErrorChi2(
        {q: float(errors.values[q]) for q in by_quantity},
        {q: errors.floor(q, np.asarray(data[q][1], dtype=float)) for q in by_quantity},
        chi2,
        dof,
        chi2 / dof if dof > 0 else None,
        by_quantity,
        tuple(q for q in curves if q not in by_quantity),
        counted,
    )


def _documented_sigma(
    predicted: Mapping[Quantity, np.ndarray], data: Mapping[Quantity, np.ndarray]
) -> dict[Quantity, np.ndarray]:
    """σ of each point under the engine's documented default errors, from the model's curves
    with the floors from the data (`fit_engine.error_model`)."""
    from seeband_core.fit_engine import error_model

    errors = error_model(tuple(predicted))
    return {
        q: errors.sigma(q, np.asarray(predicted[q], dtype=float), np.asarray(data[q], dtype=float))
        for q in predicted
    }


def _with_unseen_band_2(
    found: Identifiability,
    whitened: Callable[[Mapping[str, float]], Mapping[Quantity, np.ndarray]],
    values: Mapping[str, float],
    assessed: list[str],
    data: Mapping[Quantity, tuple[np.ndarray, np.ndarray]],
) -> Identifiability:
    """`found`, with band 2's parameters not determined where the data do not see band 2.

    Band 2 of a legacy DPB fit (band 1 a valence band at 0, band 2 at `band_gap` of the type of
    sign(m_eff)) is a candidate past `DISTANT_BAND_REACH`·T_max on its empty side of the 0 K E_F.
    It is unseen when moving it further out raises χ² by less than 1, each quantity's part under
    the errors the assessment scaled for it (`identifiability.scaled_rise`). A probe that fails
    at every push leaves those parameters not assessed. Local errors at the fit are flat in that
    direction to rounding, so without the probe such a gap could get a small error on smooth
    data.
    """
    from seeband_core.band_composition import distant_bands

    t_max = max(float(np.max(t)) for t, _ in data.values())
    sign = 1.0 if values["m_eff"] > 0 else -1.0
    far = distant_bands((-1.0, sign), (0.0, values["band_gap"]), values["fermi_energy"], t_max)
    if not far[1]:
        return found

    errors = (mm.ChemicalPotentialError, NonFiniteModelError, ArithmeticError, ValueError)
    rise = None
    try:
        here = {q: np.asarray(r, dtype=float) for q, r in whitened(values).items()}
    except errors:
        here = None
    if here is not None and all(np.all(np.isfinite(r)) for r in here.values()):
        for push in _PROBE_PUSHES:
            moved = {**values, "band_gap": values["band_gap"] + sign * push * t_max}
            try:
                there = {q: np.asarray(r, dtype=float) for q, r in whitened(moved).items()}
            except errors:
                continue
            if all(np.all(np.isfinite(r)) for r in there.values()):
                rise = scaled_rise(here, there, found.noise)
                break
    if rise is not None and rise >= 1.0:
        return found
    identification: Identification = "not_determined" if rise is not None else "not_assessed"
    reason: IdentificationReason = "band_unseen" if rise is not None else "band_probe_failed"
    by_parameter = dict(found.by_parameter)
    for name in _BAND_2_PARAMETERS:
        if name in assessed and name in by_parameter:
            before = by_parameter[name]
            by_parameter[name] = ParameterIdentifiability(
                identification, (*before.reasons, reason), None, None
            )
    return dataclasses.replace(found, by_parameter=by_parameter)

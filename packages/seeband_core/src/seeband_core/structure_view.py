"""The inputs of the strict structure step: S and R_H alone, fixed before any search.

The strict structure step of explicit DPB (`strict_refine`) takes the band structure from S and
R_H only. `StructureView` holds everything it may read: the measured points of those two
quantities as measured (never interpolated), their σ fixed from the data, the filling and the
held slope of the band offset, the parameters held and their values, and the bounds. It is built
before any start is made, from the S and R_H measurements alone: a resistivity measurement is
never read, so no part of it (its values, its temperatures, its presence) can reach the
structure. Removing ρ leaves R_H in use and B unchanged.

Scope: explicit DPB, acoustic phonons without grain boundaries, filled by μ at 300 K or by a
fixed n − p. Anything else is refused with a reason, not
fitted another way.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import isfinite

import numpy as np

from seeband_core.engine_search import ErrorModel, error_model
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import Bounds, ExplicitBands, Measurement, Quantity

STRUCTURE_QUANTITIES: tuple[Quantity, Quantity] = ("seebeck", "hall")
# Parameters of the structure, in the order of the free coordinates. `mu_300_k` only where the
# filling is μ at 300 K; m1 and B are structural where R_H is used.
STRUCTURE_PARAMETERS = ("band_offset_k", "mass_ratio", "mu_300_k", "m1", "B")
# Parameters searched in log: positive magnitudes whose ratios matter.
LOG_PARAMETERS = frozenset({"mass_ratio", "m1", "B"})
# Energies in K are energy / k_B.
PARAMETER_UNITS = {"band_offset_k": "K", "mass_ratio": "", "mu_300_k": "K", "m1": "m_e", "B": ""}
SUPPORTED_SCATTERING = ("acPh",)
# user: held by the request; no_hall / one_temperature: held by the route at B₀; data: free,
# kept free only if its profile on S + R_H is closed on both sides within the bounds
# (`strict_refine.fit_structure`), else refit at B₀.
B_RULES = ("user", "no_hall", "one_temperature", "data")


class StructureRefusal(ValueError):
    """The strict structure step does not cover this request; `code` says why."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Channel:
    """One quantity's measured points as measured, and their σ fixed from the data."""

    temperature_k: np.ndarray
    values: np.ndarray
    sigma: np.ndarray
    dropped: int = 0  # points not finite or at T ≤ 0

    @property
    def size(self) -> int:
        return int(self.values.size)


@dataclass(frozen=True)
class Assumption:
    """A value the structure is conditional on: what, at which value, from where, at which stage."""

    name: str
    value: float
    unit: str
    source: str  # "user" (held by the request) or "route" (the route holds it)
    reason: str


@dataclass(frozen=True)
class StructureView:
    """What the strict structure step may read (see the module docstring)."""

    settings: ExplicitBands
    scattering: str
    n1: float
    n2: float
    seebeck: Channel
    hall: Channel | None
    hall_reason: str | None  # why R_H is not used, where it is not
    values: Mapping[str, float]  # every structural parameter's start (held ones: their value)
    free: tuple[str, ...]
    bounds: Mapping[str, Bounds]
    assumptions: tuple[Assumption, ...] = field(default=())
    # The start came from a step that used ρ (Smart start, an earlier fit with ρ); the strict
    # path then takes nothing from it.
    start_uses_rho: bool = False
    # How B is set (`B_RULES`), one decision for screening, projection, refinement, profiles
    # and ν; and the bounds of B from the request, kept when B is held.
    b_rule: str = "data"
    b_bounds: Bounds | None = None

    @property
    def hall_temperatures(self) -> int:
        """Distinct R_H temperatures: a repeated temperature is not new information on T."""
        return 0 if self.hall is None else int(np.unique(self.hall.temperature_k).size)

    @property
    def uses_hall(self) -> bool:
        return self.hall is not None

    @property
    def points(self) -> int:
        return self.seebeck.size + (self.hall.size if self.hall is not None else 0)

    @property
    def projects_m1(self) -> bool:
        """Whether m1 is solved in closed form from R_H rather than searched: at a fitted μ(300 K)
        a common mass scale leaves S unchanged and scales R_H as m1^(−3/2) (densities ∝ m1^(3/2)
        at the same μ(T)). At a fixed n − p the mass changes the filling, so it is searched."""
        return self.uses_hall and self.settings.uses_chemical_potential and "m1" in self.free

    def fingerprint(self) -> str:
        """A digest of every input, for tests that the structure does not depend on ρ."""
        digest = hashlib.sha256()
        for channel in (self.seebeck, self.hall):
            if channel is not None:
                for array in (channel.temperature_k, channel.values, channel.sigma):
                    digest.update(np.ascontiguousarray(array, dtype=float).tobytes())
        digest.update(
            repr(
                (
                    self.settings,
                    self.scattering,
                    self.n1,
                    self.n2,
                    self.hall_reason,
                    sorted(self.values.items()),
                    self.free,
                    sorted((k, (b.lower, b.upper)) for k, b in self.bounds.items()),
                    self.assumptions,
                    self.start_uses_rho,
                    self.b_rule,
                    self.b_bounds,
                )
            ).encode()
        )
        return digest.hexdigest()


def default_bounds(settings: ExplicitBands) -> dict[str, Bounds]:
    """The app's fit bounds of the structural parameters for this filling (explicit DPB, R_H)."""
    description = explicit_dpb_description(False, settings.uses_chemical_potential)
    out: dict[str, Bounds] = {}
    for p in description.fit_mode("dpb_s_rho_rh").parameters_for("acPh"):
        if p.name in STRUCTURE_PARAMETERS and p.fit_bounds is not None:
            out[p.name] = p.fit_bounds
    return out


def _channel(
    quantity: Quantity, measurement: Measurement, errors: ErrorModel
) -> tuple[Channel | None, str | None]:
    t = np.asarray(measurement.temperature_k, dtype=float)
    y = np.asarray(measurement.values, dtype=float)
    keep = np.isfinite(t) & np.isfinite(y) & (t > 0)
    dropped = int(keep.size - np.count_nonzero(keep))
    t, y = t[keep], y[keep]
    if y.size == 0:
        return None, f"no usable {quantity} points"
    order = np.argsort(t, kind="stable")
    t, y = t[order], y[order]
    sigma = np.asarray(errors.sigma(quantity, y, y), dtype=float)
    if not (np.isfinite(sigma).all() and np.all(sigma > 0)):
        return None, f"no usable error scale for {quantity}"
    return Channel(t, y, sigma, dropped), None


def build_structure_view(
    measurements: Mapping[Quantity, Measurement],
    settings: ExplicitBands,
    scattering: str,
    start: Mapping[str, float],
    *,
    held: frozenset[str] = frozenset(),
    bounds: Mapping[str, Bounds] | None = None,
    n1: float = 1.0,
    n2: float = 1.0,
    relative_errors: Mapping[Quantity, float] | None = None,
    absolute_errors: Mapping[Quantity, float] | None = None,
    start_uses_rho: bool = False,
) -> StructureView:
    """The structure step's view of a request. Only `measurements["seebeck"]` and
    `measurements["hall"]` are read; σ comes from the documented error model applied to the
    measured values themselves, so it is fixed for the whole step.

    `held` names structural parameters that keep their `start` value. Without a usable R_H, B is
    held (its start, default 1) and, at a fitted μ(300 K), so is m1, which S alone cannot set;
    both are recorded as assumptions."""
    _check_scope(settings, scattering, n1, n2, measurements)
    quantities = [q for q in STRUCTURE_QUANTITIES if q in measurements]
    errors = error_model(
        quantities,
        {q: v for q, v in (relative_errors or {}).items() if q in quantities} or None,
        {q: v for q, v in (absolute_errors or {}).items() if q in quantities} or None,
    )
    seebeck, reason = _channel("seebeck", measurements["seebeck"], errors)
    if seebeck is None:
        raise StructureRefusal("no_seebeck", reason or "no usable S")
    hall: Channel | None = None
    hall_reason: str | None = "no R_H measured"
    if "hall" in measurements:
        hall, hall_reason = _channel("hall", measurements["hall"], errors)

    names = [n for n in STRUCTURE_PARAMETERS if n != "mu_300_k" or settings.uses_chemical_potential]
    values = _start_values(names, start)
    route_held, assumptions = _route_assumptions(
        settings, values, held, hall is not None, start_uses_rho
    )
    b_rule = _b_rule(held, hall)
    if b_rule == "one_temperature":
        route_held.add("B")
        assumptions.append(Assumption("B", values["B"], "", "route", "R_H at one temperature only"))
    b_bounds = {**default_bounds(settings), **(bounds or {})}.get("B")
    if b_rule != "user" and b_bounds is not None:
        if not b_bounds.lower <= values["B"] <= b_bounds.upper:
            raise StructureRefusal("b0_outside_bounds", "B₀ is outside the bounds of B")
    assumptions += [
        Assumption(n, values[n], PARAMETER_UNITS[n], "user", "held by the request")
        for n in sorted(set(held) & set(names) - route_held)
    ]
    free = tuple(n for n in names if n not in held and n not in route_held)
    for n in sorted(set(held) & set(names)):
        b = (bounds or {}).get(n)
        if b is not None and not b.lower <= values[n] <= b.upper:
            raise StructureRefusal("held_outside_bounds", f"{n} is held outside its bounds")
    return StructureView(
        settings=settings,
        scattering=scattering,
        n1=float(n1),
        n2=float(n2),
        seebeck=seebeck,
        hall=hall,
        hall_reason=hall_reason if hall is None else None,
        values=values,
        free=free,
        bounds=_free_bounds(settings, free, bounds),
        assumptions=tuple(assumptions),
        start_uses_rho=start_uses_rho,
        b_rule=b_rule,
        b_bounds=b_bounds,
    )


def _b_rule(held: frozenset[str], hall: Channel | None) -> str:
    if "B" in held:
        return "user"
    if hall is None:
        return "no_hall"
    return "one_temperature" if np.unique(hall.temperature_k).size < 2 else "data"


def _check_scope(
    settings: ExplicitBands,
    scattering: str,
    n1: float,
    n2: float,
    measurements: Mapping[Quantity, Measurement],
) -> None:
    if scattering not in SUPPORTED_SCATTERING:
        raise StructureRefusal(
            "scattering_not_covered",
            f"The strict structure step covers {', '.join(SUPPORTED_SCATTERING)} only",
        )
    if settings.uses_fermi_energy:
        raise StructureRefusal(
            "filling_not_covered",
            "The strict structure step takes the filling as μ(300 K) or a fixed n − p",
        )
    if not (isfinite(n1) and isfinite(n2) and n1 > 0 and n2 > 0):
        raise StructureRefusal("valleys_invalid", "Valley numbers must be positive")
    if "seebeck" not in measurements:
        raise StructureRefusal("no_seebeck", "The structure step needs S")


def _start_values(names: Sequence[str], start: Mapping[str, float]) -> dict[str, float]:
    values: dict[str, float] = {}
    for n in names:
        if n == "B":
            values[n] = float(start.get("B", 1.0))
        elif n in start:
            values[n] = float(start[n])
        else:
            raise StructureRefusal("missing_start", f"The start needs {n}")
        if n in LOG_PARAMETERS and not values[n] > 0:
            raise StructureRefusal("start_invalid", f"{n} must be positive")
    return values


def _route_assumptions(
    settings: ExplicitBands,
    values: dict[str, float],
    held: frozenset[str],
    has_hall: bool,
    start_uses_rho: bool,
) -> tuple[set[str], list[Assumption]]:
    """What the route holds without a usable R_H: B, and at a fitted μ(300 K) also m1. A value
    the route holds is not taken from a start that ρ took part in: there it is 1 (`values`
    is changed accordingly), unless the user held it."""
    if has_hall:
        return set(), []
    if start_uses_rho:
        for name in ("B", "m1"):
            if name not in held:
                values[name] = 1.0
    route_held = {"B"}
    assumptions = [
        Assumption("B", values["B"], "", "user" if "B" in held else "route", "no usable R_H")
    ]
    if settings.uses_chemical_potential:
        route_held.add("m1")
        assumptions.append(
            Assumption(
                "m1",
                values["m1"],
                "m_e",
                "user" if "m1" in held else "route",
                "S alone does not set the mass scale at a fitted μ(300 K)",
            )
        )
    return route_held, assumptions


def _free_bounds(
    settings: ExplicitBands, free: Sequence[str], bounds: Mapping[str, Bounds] | None
) -> dict[str, Bounds]:
    limits = dict(default_bounds(settings))
    limits.update({n: b for n, b in (bounds or {}).items() if n in STRUCTURE_PARAMETERS})
    for n in free:
        if n not in limits:
            raise StructureRefusal("missing_bounds", f"No bounds for {n}")
        b = limits[n]
        if not (b.lower < b.upper) or (n in LOG_PARAMETERS and not b.lower > 0):
            raise StructureRefusal("bounds_invalid", f"The bounds of {n} are not usable")
    return {n: limits[n] for n in free}

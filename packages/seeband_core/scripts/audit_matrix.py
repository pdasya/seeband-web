"""P32 transport and fit audit matrix (#262), with its independent reference.

The reference below imports nothing from `seeband_core`. It computes the parabolic-band
observables from the documented conventions (`seeband-transport-physics`, `desktop-modes.md`,
`transport.py` docstring) with adaptive quadrature of the unnormalised Fermi integrals, a bracketed
charge-balance root for mu(T) and the Putley sum for two-band Hall. Only the conventions are shared
with the core: its fixed-node quadrature, its scaled Fermi integrals and its root solver are not.

`tests/test_audit_matrix.py` loads this file with `runpy` and checks the matrix. Running it writes
the versioned results to `tests/fixtures/physics/p32.json`:

    uv run python packages/seeband_core/scripts/audit_matrix.py

Energies are in K (E / k_B). Parameters are core values, as `CurveRequest.parameters` holds them.
Seebeck is in V/K, resistivity in ohm m and Hall in m^3/C.
"""

from __future__ import annotations

import json
import math
import platform
import subprocess
import sys
import warnings
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np
from scipy import constants
from scipy.integrate import IntegrationWarning, quad
from scipy.optimize import brentq
from scipy.special import expit

KB = constants.Boltzmann  # J/K
E = constants.elementary_charge  # C
HBAR = constants.hbar  # J s
ME = constants.m_e  # kg
KB_OVER_E = KB / E  # V/K

# Energy exponent lambda = r_tau + 1/2 of each mechanism, as documented.
LAMBDA = {"acPh": 0.0, "dis": 0.0, "acPhDis": 0.0, "ionized": 2.0}
MECHANISMS = ("acPh", "dis", "acPhDis", "ionized")

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "tests" / "fixtures" / "physics" / "p32.json"


# --- Independent reference --------------------------------------------------------------------


@cache
def scaled_fermi(order: float, eta: float) -> float:
    """F_j(eta) exp(-min(eta, 0)), F_j unnormalised: integral of t^j / (1 + e^(t - eta)) over t > 0.

    With t = u^2 the integrand 2 u^(2j+1) / (1 + e^(u^2 - eta)) has no endpoint singularity for
    j = -1/2. Adaptive quadrature is split at the Fermi level and past its window.
    """
    power = 2.0 * order + 1.0
    if eta <= 0.0:
        # e^(-eta) / (1 + e^(t - eta)) = e^(-t) / (1 + e^(eta - t)).
        def integrand(u: float) -> float:
            return 2.0 * u**power * math.exp(-u * u) * expit(u * u - eta)

        edges = [0.0, 1.0, 3.0, 6.0, 12.0, math.inf]
    else:

        def integrand(u: float) -> float:
            return 2.0 * u**power * expit(eta - u * u)

        root = math.sqrt(eta)
        edges = sorted({0.0, max(root - 8.0 / max(root, 1.0), 0.0), root})
        edges += [math.sqrt(eta + 8.0), math.sqrt(eta + 40.0), math.sqrt(eta + 80.0), math.inf]
    total = 0.0
    for low, high in zip(edges[:-1], edges[1:], strict=True):
        if high <= low:
            continue
        value, _ = quad(integrand, low, high, epsabs=0.0, epsrel=1e-13, limit=400)
        total += value
    return total


def fermi(order: float, eta: float) -> float:
    return scaled_fermi(order, eta) * math.exp(min(eta, 0.0))


def band_density(edge_relative_k: float, sign: float, weight: float, t: float) -> float:
    """Carriers of one band in units of (2 m_e k_B / (2 pi^2 hbar^2)... ), i.e. w T^1.5 F_1/2.

    At T = 0, F_1/2(x) T^1.5 -> (2/3) max(x T, 0)^1.5.
    """
    x_t = sign * edge_relative_k
    if t == 0.0:
        return weight * (2.0 / 3.0) * max(x_t, 0.0) ** 1.5
    return weight * t**1.5 * fermi(0.5, x_t / t)


@dataclass(frozen=True)
class Bands:
    """Parabolic bands. Band 1 has its edge at 0; band 2, if any, at `gap_k`.

    `sign` is +1 for a conduction band and -1 for a valence band. `population` is the density
    weight relative to band 1: N2/N1 |m2/m1|^1.5.
    """

    sign_1: float
    fermi_energy_k: float
    sign_2: float | None = None
    gap_k: float = 0.0
    population: float = 0.0


def chemical_potential(bands: Bands, t: float) -> float:
    """Conserve the signed carrier excess of T = 0 with a bracketed root in mu."""

    def balance(mu: float, temperature: float) -> float:
        total = bands.sign_1 * band_density(mu, bands.sign_1, 1.0, temperature)
        if bands.sign_2 is not None:
            total += bands.sign_2 * band_density(
                mu - bands.gap_k, bands.sign_2, bands.population, temperature
            )
        return total

    target = balance(bands.fermi_energy_k, 0.0)

    def f(mu: float) -> float:
        return balance(mu, t) - target

    centre = bands.fermi_energy_k
    if bands.sign_2 is not None and target == 0.0:
        centre = 0.5 * bands.gap_k
    step = 10.0 * t
    low, high = centre - step, centre + step
    while f(low) > 0.0:
        low -= step
        step *= 2.0
    step = 10.0 * t
    while f(high) < 0.0:
        high += step
        step *= 2.0
    return brentq(f, low, high, xtol=1e-12 * max(1.0, t), rtol=4 * np.finfo(float).eps, maxiter=500)


@dataclass(frozen=True)
class Channel:
    """One band at one temperature: reduced potential, sign, absolute mass (m_e), valleys."""

    eta: float
    sign: float
    mass: float
    valleys: float
    amplitude: float  # sigma = amplitude * F_lambda(eta), S/m


def channel_observables(channel: Channel, lam: float, t: float) -> dict[str, float]:
    f_lam = fermi(lam, channel.eta)
    f_next = fermi(lam + 1.0, channel.eta)
    seebeck = (
        -channel.sign * KB_OVER_E * ((lam + 2.0) * f_next / ((lam + 1.0) * f_lam) - channel.eta)
    )
    sigma = channel.amplitude * f_lam
    # R_H sigma^2 = -s r_H sigma^2 / (e n), r_H = (3/2) F_1/2 (2l+1/2) F_(2l-1/2) / ((l+1)^2 F_l^2).
    # F_1/2 cancels against n, so R sigma^2 needs F_(2l-1/2) only.
    density_scale = (
        channel.valleys * (2.0 * channel.mass * ME * KB * t) ** 1.5 / (2.0 * math.pi**2 * HBAR**3)
    )
    hall_sigma2 = (
        -channel.sign
        * 1.5
        * (2.0 * lam + 0.5)
        * fermi(2.0 * lam - 0.5, channel.eta)
        / (lam + 1.0) ** 2
        * channel.amplitude**2
        / (E * density_scale)
        if channel.mass > 0
        else math.nan
    )
    return {"seebeck": seebeck, "sigma": sigma, "hall_sigma2": hall_sigma2}


def combine(channels: list[dict[str, float]]) -> dict[str, float]:
    sigma = sum(c["sigma"] for c in channels)
    return {
        "seebeck": sum(c["sigma"] * c["seebeck"] for c in channels) / sigma,
        "resistivity": 1.0 / sigma,
        "hall": sum(c["hall_sigma2"] for c in channels) / sigma**2,
        "sigma": sigma,
    }


def amplitude_1(mechanism: str, p: dict[str, float], t: float) -> float:
    """Band-1 conductivity prefactor of each documented law, before F_lambda."""
    if mechanism == "acPh":
        return p.get("A", 1.0)
    if mechanism == "dis":
        return p.get("F", 1.0) * t
    if mechanism == "acPhDis":
        return p.get("A", 1.0) * t / (300.0 * p.get("C", 1.0) + t)
    return p.get("A", 1.0) * (t / 300.0) ** 3


def relative_2(mechanism: str, p: dict[str, float], t: float, ratio: float) -> float:
    """sigma2 prefactor over sigma1 prefactor: (weight) / |m_eff / (N2/N1)|."""
    if mechanism == "dis":
        weight = p.get("G", 1.0)
    elif mechanism == "acPhDis":
        weight = p.get("B", 1.0) * (300.0 * p.get("C", 1.0) + t) / (300.0 * p.get("D", 1.0) + t)
    else:
        weight = p.get("B", 1.0)
    return weight / abs(ratio)


def reference_curves(
    model: str,
    mode: str,
    mechanism: str,
    p: dict[str, float],
    temperatures: np.ndarray,
    n1: float = 1.0,
    n2: float = 1.0,
) -> dict[str, np.ndarray]:
    """Expected S, rho and R_H of a public measured curve, in core units."""
    lam = LAMBDA[mechanism]
    out: dict[str, list[float]] = {"seebeck": [], "resistivity": [], "hall": [], "mu": []}
    # S-only modes have no amplitudes; their implicit band-2 weight is 1, and acPhDis reduces to
    # the single-law weight because C and D are absent.
    p = dict(p)
    if mode.endswith("_s"):
        p = {k: v for k, v in p.items() if k not in ("A", "B", "C", "D", "F", "G")}
        if mechanism == "acPhDis":
            mechanism = "acPh"
    for t in map(float, temperatures):
        if model == "spb":
            mass = p["band_mass"]
            s = math.copysign(1.0, mass)
            mu = chemical_potential(Bands(s, p["fermi_energy"]), t)
            channel = Channel(s * mu / t, s, abs(mass), 1.0, amplitude_1(mechanism, p, t))
            values = combine([channel_observables(channel, lam, t)])
        else:
            degen = n2 / n1
            m_eff = p["m_eff"]
            s2 = math.copysign(1.0, m_eff)
            bands = Bands(-1.0, p["fermi_energy"], s2, p["band_gap"], degen * abs(m_eff) ** 1.5)
            mu = chemical_potential(bands, t)
            m1 = p.get("m1", 1.0)
            a1 = amplitude_1(mechanism, p, t)
            a2 = a1 * relative_2(mechanism, p, t, m_eff / degen)
            first = Channel(-mu / t, -1.0, m1, n1, a1)
            second = Channel(s2 * (mu - p["band_gap"]) / t, s2, m1 * abs(m_eff), n2, a2)
            values = combine(
                [channel_observables(first, lam, t), channel_observables(second, lam, t)]
            )
        for key in ("seebeck", "resistivity", "hall"):
            out[key].append(values[key])
        out["mu"].append(mu)
    return {key: np.array(value) for key, value in out.items()}


# --- The matrix ----------------------------------------------------------------------------------

TEMPERATURES_K = (50.0, 1000.0, 12)
SCATTERING = {"A": 3.0e4, "B": 1.0, "C": 1.2, "D": 0.7, "F": 150.0, "G": 1.3}


@dataclass(frozen=True)
class Case:
    """A declared physical input. `regime` names what it covers."""

    id: str
    model: str
    regime: str
    bands: dict[str, float]
    n1: float = 1.0
    n2: float = 1.0
    scattering: dict[str, float] = field(default_factory=lambda: dict(SCATTERING))


CASES: tuple[Case, ...] = (
    Case("spb_hole", "spb", "valence band, holes", {"band_mass": -1.3, "fermi_energy": -400.0}),
    Case(
        "spb_electron_dilute",
        "spb",
        "conduction band, nondegenerate at high T",
        {"band_mass": 0.7, "fermi_energy": 60.0},
    ),
    Case(
        "spb_electron_degenerate",
        "spb",
        "conduction band, degenerate",
        {"band_mass": 2.0, "fermi_energy": 1500.0},
    ),
    Case(
        "dpb_gap_hole",
        "dpb",
        "VB+CB with a gap, hole doped, bipolar onset (band inputs of P35)",
        {"m_eff": 1.2, "band_gap": 450.0, "fermi_energy": -180.0, "m1": 0.8},
    ),
    Case(
        "dpb_gap_electron",
        "dpb",
        "VB+CB with a gap, electron doped",
        {"m_eff": 0.6, "band_gap": 1200.0, "fermi_energy": 1300.0, "m1": 1.1},
    ),
    Case(
        "dpb_overlap",
        "dpb",
        "VB+CB overlapping (semimetal)",
        {"m_eff": 1.0, "band_gap": -300.0, "fermi_energy": -100.0, "m1": 0.5},
    ),
    Case(
        "dpb_compensated",
        "dpb",
        "VB+CB intrinsic, equal masses and weights: S and R_H vanish",
        {"m_eff": 1.0, "band_gap": 600.0, "fermi_energy": 300.0, "m1": 1.0},
        scattering=dict(SCATTERING, B=1.0, G=1.0, C=1.0, D=1.0),
    ),
    Case(
        "dpb_compensated_unequal",
        "dpb",
        "VB+CB intrinsic, unequal masses: near-cancelling S and R_H",
        {"m_eff": 0.35, "band_gap": 900.0, "fermi_energy": 450.0, "m1": 0.9},
    ),
    Case(
        "dpb_two_valence_below",
        "dpb",
        "VB+VB, band 2 below band 1, both occupied",
        {"m_eff": -2.0, "band_gap": -250.0, "fermi_energy": -400.0, "m1": 0.7},
    ),
    Case(
        "dpb_two_valence_above",
        "dpb",
        "VB+VB, band 2 above band 1",
        {"m_eff": -0.5, "band_gap": 150.0, "fermi_energy": -100.0, "m1": 1.4},
    ),
    Case(
        "dpb_valleys",
        "dpb",
        "VB+CB, N1 = 2 and N2 = 6 valleys, unequal masses",
        {"m_eff": 0.4, "band_gap": 700.0, "fermi_energy": -50.0, "m1": 0.6},
        n1=2.0,
        n2=6.0,
    ),
)


def temperatures() -> np.ndarray:
    low, high, points = TEMPERATURES_K
    return np.linspace(low, high, points)


def registry_entries() -> list[tuple[str, str, str]]:
    """(model, mode, mechanism) of every registered mode and scattering law."""
    from seeband_core.grain_boundary import GB_SCATTERING
    from seeband_core.model_catalog import registry

    return [
        (description.id, mode.id, mechanism)
        for description in registry.descriptions()
        # The audit covers SPB and DPB; three bands need a band structure (#282).
        if description.id in ("spb", "dpb")
        for mode in description.fit_modes
        for mechanism in mode.scattering
        # Grain boundaries add one energy-independent factor per band; test_grain_boundary checks
        # them against the bulk laws here.
        if mechanism not in GB_SCATTERING
    ]


def mode_parameters(mode_id: str, model: str, case: Case) -> dict[str, float]:
    """Every parameter of the mode, in core units, from the case and the mode defaults."""
    from seeband_core.model_catalog import registry
    from seeband_core.model_scales import default_start

    mode = registry.get(model).describe().fit_mode(mode_id)
    values = default_start(mode)
    values.update({k: v for k, v in case.bands.items() if k in values})
    values.update({k: v for k, v in case.scattering.items() if k in values})
    return values


QUANTITY_CURVES = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
UNITS = {"seebeck": "V/K", "resistivity": "ohm m", "hall": "m^3/C", "temperature": "K"}
# |actual - expected| <= RTOL |expected| + ATOL_SCALE * max|expected| over the curve. The absolute
# term only matters where S or R_H crosses or approaches zero (compensation); rho is positive.
# Observed agreement at 7136b58 is below 1e-12 for every row; the tolerances leave a margin for
# other platforms without hiding a convention or formula change, which moves curves by > 1e-3.
RTOL = {"seebeck": 1e-9, "resistivity": 1e-9, "hall": 1e-9}
ATOL_SCALE = {"seebeck": 1e-10, "resistivity": 0.0, "hall": 1e-10}
# Floors for an exactly compensated curve, whose scale is 0: far below any measured value.
ATOL_FLOOR = {"seebeck": 1e-15, "resistivity": 0.0, "hall": 1e-21}


def public_curve(model: str, mode: str, mechanism: str, p, case: Case):
    from seeband_core.model_catalog import registry
    from seeband_core.model_interface import CurveRequest

    low, high, points = TEMPERATURES_K
    return registry.get(model).calculate(
        CurveRequest(mode, p, low, high, points, mechanism, "measured", case.n1, case.n2)
    )


def forward_row(model: str, mode: str, mechanism: str, case: Case) -> dict:
    """Compare one public curve with the reference; record per-quantity errors."""
    from seeband_core.model_catalog import registry

    p = mode_parameters(mode, model, case)
    quantities = registry.get(model).describe().fit_mode(mode).quantities
    t = temperatures()
    expected = reference_curves(model, mode, mechanism, p, t, case.n1, case.n2)
    row: dict = {
        "model": model,
        "mode": mode,
        "mechanism": mechanism,
        "case": case.id,
        "parameters": p,
        "n1": case.n1,
        "n2": case.n2,
        "errors": {},
    }
    try:
        result = public_curve(model, mode, mechanism, p, case)
    except Exception as error:  # recorded, the test decides
        row["outcome"] = "raised"
        row["error"] = f"{type(error).__name__}: {error}"
        return row
    ok = True
    for quantity in quantities:
        actual = np.asarray(result.curves[QUANTITY_CURVES[quantity]], dtype=float)
        reference = expected[quantity]
        scale = float(np.max(np.abs(reference)))
        difference = np.abs(actual - reference)
        allowed = (
            RTOL[quantity] * np.abs(reference) + ATOL_SCALE[quantity] * scale + ATOL_FLOOR[quantity]
        )
        finite = bool(np.all(np.isfinite(actual)))
        within = finite and bool(np.all(difference <= allowed))
        with np.errstate(divide="ignore", invalid="ignore"):
            relative = np.where(reference != 0, difference / np.abs(reference), np.inf)
        row["errors"][quantity] = {
            # None, not inf, where the reference is exactly 0, so the file stays strict JSON.
            "max_relative": (
                float(np.max(relative)) if finite and np.all(np.isfinite(relative)) else None
            ),
            "max_absolute": float(np.max(difference)) if finite else None,
            "max_over_scale": float(np.max(difference) / scale) if finite and scale else None,
            "curve_scale": scale,
            "within_tolerance": within,
        }
        if quantity == "resistivity":
            row["errors"][quantity]["positive"] = finite and bool(np.all(actual > 0))
            within = within and row["errors"][quantity]["positive"]
        ok = ok and within
    row["outcome"] = "agrees" if ok else "disagrees"
    return row


def forward_cases(model: str) -> list[Case]:
    return [case for case in CASES if case.model == model]


def forward_matrix() -> list[dict]:
    return [
        forward_row(model, mode, mechanism, case)
        for model, mode, mechanism in registry_entries()
        for case in forward_cases(model)
    ]


# --- Domain classification --------------------------------------------------------------------


@dataclass(frozen=True)
class DomainCase:
    """A request whose outcome the matrix pins. `expected` is one of the four outcomes."""

    id: str
    model: str
    mode: str
    mechanism: str
    parameters: dict[str, float]
    expected: str  # invalid_domain | not_representable | numerical_failure | success
    codes: tuple[str, ...] = ()
    temperatures_k: tuple[float, float, int] = TEMPERATURES_K
    note: str = ""


DOMAIN_CASES: tuple[DomainCase, ...] = (
    DomainCase(
        "spb_electron_negative_fermi",
        "spb",
        "spb_s_rho",
        "acPh",
        {"band_mass": 0.7, "fermi_energy": -50.0},
        "invalid_domain",
        ("chemical_potential_spb_fermi_energy",),
        note="An empty band has no finite root for zero density.",
    ),
    DomainCase(
        "spb_zero_mass",
        "spb",
        "spb_s_rho_rh",
        "dis",
        {"band_mass": 0.0, "fermi_energy": 100.0},
        "invalid_domain",
        ("chemical_potential_zero_mass",),
    ),
    DomainCase(
        "dpb_two_valence_fermi_above",
        "dpb",
        "dpb_s_rho",
        "ionized",
        {"m_eff": -1.0, "band_gap": 100.0, "fermi_energy": 200.0},
        "invalid_domain",
        ("chemical_potential_dpb_fermi_energy",),
        note="Two valence bands need E_F below the upper edge.",
    ),
    DomainCase(
        "dpb_wide_gap_low_t",
        "dpb",
        "dpb_s_rho_rh",
        "acPh",
        {"m_eff": 1.0, "band_gap": 3000.0, "fermi_energy": 1500.0, "m1": 1.0, "A": 3e4},
        "not_representable",
        ("no_carriers",),
        (0.5, 2.0, 4),
        note="N4: E_g/2T >> 700; rho and R_H are null, S is kept.",
    ),
    DomainCase(
        "spb_zero_amplitude",
        "spb",
        "spb_s_rho",
        "ionized",
        {"band_mass": -1.0, "fermi_energy": -300.0, "A": 0.0},
        "not_representable",
        ("non_finite_result",),
        note="N5: A = 0 is a model with no conduction; S stays finite.",
    ),
    DomainCase(
        "dpb_ionized_zero_amplitude",
        "dpb",
        "dpb_s_rho",
        "ionized",
        {"m_eff": 1.2, "band_gap": 450.0, "fermi_energy": -180.0, "A": 0.0, "B": 0.8},
        "not_representable",
        ("non_finite_result",),
    ),
    DomainCase(
        "spb_hole_healthy",
        "spb",
        "spb_s_rho_rh",
        "ionized",
        {"band_mass": -1.3, "fermi_energy": -400.0, "A": 3e4},
        "success",
    ),
    DomainCase(
        "dpb_gap_healthy",
        "dpb",
        "dpb_s_rho_rh",
        "dis",
        {"m_eff": 1.2, "band_gap": 450.0, "fermi_energy": -180.0, "F": 150.0, "G": 1.3, "m1": 0.8},
        "success",
    ),
)


def classify(case: DomainCase) -> dict:
    """Run a case through `partial_curve`, the API's path, and name its outcome.

    invalid_domain: the request is rejected before any value (no finite mu root, zero mass).
    not_representable: the call succeeds but a quantity is null with `no_carriers` or
    `non_finite_result`, i.e. the absolute value is not representable, while S remains.
    numerical_failure: a quantity is null with `calculation_failed`, or the call raises otherwise.
    success: every requested value finite, rho positive.
    """
    from seeband_core.math_module import NoFiniteChemicalPotentialError
    from seeband_core.model_catalog import registry
    from seeband_core.model_interface import CurveRequest
    from seeband_core.partial_calculation import partial_curve

    model = registry.get(case.model)
    mode = model.describe().fit_mode(case.mode)
    from seeband_core.model_scales import default_start

    p = default_start(mode) | case.parameters
    low, high, points = case.temperatures_k
    request = CurveRequest(case.mode, p, low, high, points, case.mechanism, "measured")
    try:
        curve, issues = partial_curve(model, request)
    except NoFiniteChemicalPotentialError as error:
        return {"outcome": "invalid_domain", "codes": [getattr(error, "code", None)]}
    except Exception as error:
        return {"outcome": "numerical_failure", "codes": [type(error).__name__]}
    codes = sorted({issue.code for issue in issues})
    seebeck = np.asarray(curve.curves[QUANTITY_CURVES["seebeck"]], dtype=float)
    seebeck_finite = bool(np.all(np.isfinite(seebeck)))
    if "calculation_failed" in codes:
        outcome = "numerical_failure"
    elif codes:
        outcome = "not_representable"
    else:
        values = [np.asarray(v, dtype=float) for v in curve.curves.values()]
        finite = all(np.all(np.isfinite(v)) for v in values)
        rho = curve.curves.get(QUANTITY_CURVES["resistivity"])
        positive = rho is None or bool(np.all(np.asarray(rho) > 0))
        outcome = "success" if finite and positive else "numerical_failure"
    return {"outcome": outcome, "codes": codes, "seebeck_finite": seebeck_finite}


# --- Conditional fits -------------------------------------------------------------------------

# One identifiable parameter per mode, freed alone from a deliberate displacement.
CONDITIONAL_PARAMETER = {
    "spb_s": "fermi_energy",
    "spb_s_rho": "fermi_energy",
    "spb_s_rho_rh": "band_mass",
    "dpb_s": "fermi_energy",
    "dpb_s_rho": "band_gap",
    "dpb_s_rho_rh": "m1",
}
CONDITIONAL_CASE = {"spb": "spb_hole", "dpb": "dpb_gap_hole"}
DISPLACEMENT = 1.05


def conditional_fit(model_id: str, mode_id: str, mechanism: str) -> dict:
    """Fit one parameter, the others held at truth, on noise-free public curves."""
    from seeband_core.model_catalog import registry
    from seeband_core.model_interface import FitRequest, Measurement

    case = next(c for c in CASES if c.id == CONDITIONAL_CASE[model_id])
    model = registry.get(model_id)
    mode = model.describe().fit_mode(mode_id)
    truth = mode_parameters(mode_id, model_id, case)
    curve = public_curve(model_id, mode_id, mechanism, truth, case)
    data = {
        q: Measurement(curve.temperature_k, np.asarray(curve.curves[QUANTITY_CURVES[q]]))
        for q in mode.quantities
    }
    name = CONDITIONAL_PARAMETER[mode_id]
    fitted = {s.name for s in mode.parameters_for(mechanism) if s.role == "fitted"}
    start = dict(truth) | {name: truth[name] * DISPLACEMENT}
    result = model.fit(
        FitRequest(
            mode_id,
            data,
            start,
            scattering=mechanism,
            band_1_degeneracy=case.n1,
            band_2_degeneracy=case.n2,
            held=frozenset(fitted - {name}),
        )
    )
    diagnostics = result.diagnostics
    return {
        "model": model_id,
        "mode": mode_id,
        "mechanism": mechanism,
        "case": case.id,
        "parameter": name,
        "truth": truth[name],
        "start": start[name],
        "fitted": result.parameters[name],
        "relative_error": abs(result.parameters[name] / truth[name] - 1.0),
        "status": result.status,
        "algorithm": result.algorithm,
        "at_bounds": list(result.at_bounds),
        "termination": diagnostics.termination if diagnostics else None,
        "evaluations": diagnostics.evaluations if diagnostics else None,
        "relative_l2": (
            {q: r.relative_l2 for q, r in diagnostics.residuals.items()} if diagnostics else None
        ),
    }


def conditional_fits() -> list[dict]:
    return [conditional_fit(*entry) for entry in registry_entries()]


def joint_fit(model_id: str, mode_id: str, mechanism: str) -> dict:
    """All fitted parameters free from alternating +-5 % starts, as in #265. Recorded, not asserted.

    A converged status here says that the stage optima were certified, not that the inverse is
    unique; an unconverged one is the truthful result. Neither is a claim of joint recovery.
    """
    from seeband_core.model_catalog import registry
    from seeband_core.model_interface import FitRequest, Measurement

    case = next(c for c in CASES if c.id == CONDITIONAL_CASE[model_id])
    model = registry.get(model_id)
    mode = model.describe().fit_mode(mode_id)
    truth = mode_parameters(mode_id, model_id, case)
    curve = public_curve(model_id, mode_id, mechanism, truth, case)
    data = {
        q: Measurement(curve.temperature_k, np.asarray(curve.curves[QUANTITY_CURVES[q]]))
        for q in mode.quantities
    }
    fitted = [s for s in mode.parameters_for(mechanism) if s.role == "fitted"]
    start = dict(truth)
    for index, spec in enumerate(fitted):
        factor = 1.05 if index % 2 == 0 else 0.95
        value = truth[spec.name] * factor
        if spec.fit_bounds is not None:
            value = min(max(value, spec.fit_bounds.lower), spec.fit_bounds.upper)
        start[spec.name] = value
    result = model.fit(
        FitRequest(
            mode_id,
            data,
            start,
            scattering=mechanism,
            band_1_degeneracy=case.n1,
            band_2_degeneracy=case.n2,
        )
    )
    diagnostics = result.diagnostics
    return {
        "model": model_id,
        "mode": mode_id,
        "mechanism": mechanism,
        "case": case.id,
        "free": [s.name for s in fitted],
        "status": result.status,
        "termination": diagnostics.termination if diagnostics else None,
        "evaluations": diagnostics.evaluations if diagnostics else None,
        "at_bounds": list(result.at_bounds),
        "relative_parameter_errors": {
            s.name: abs(result.parameters[s.name] / truth[s.name] - 1.0)
            if truth[s.name]
            else abs(result.parameters[s.name])
            for s in fitted
        },
        "relative_l2": (
            {q: r.relative_l2 for q, r in diagnostics.residuals.items()} if diagnostics else None
        ),
    }


# --- Results file -----------------------------------------------------------------------------


def _git(*arguments: str) -> str | None:
    try:
        return subprocess.run(
            ["git", *arguments], capture_output=True, text=True, check=True, cwd=ROOT
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def revision() -> dict:
    """The commit the matrix ran on, and whether the core differed from it.

    The results file is committed after it is written, so it records its parent commit.
    """
    changed = _git("status", "--porcelain", "--", "src")
    return {"commit": _git("rev-parse", "HEAD"), "core_source_modified": bool(changed)}


def summary(rows: list[dict]) -> dict:
    table: dict[str, dict[str, str]] = {}
    for row in rows:
        cell = table.setdefault(row["mode"], {}).setdefault(row["mechanism"], [0, 0])
        cell[0] += row["outcome"] == "agrees"
        cell[1] += 1
    return {
        mode: {mechanism: f"{a}/{n}" for mechanism, (a, n) in cells.items()}
        for mode, cells in table.items()
    }


def main() -> None:
    import numpy
    import scipy
    from seeband_core import __version__ as core_version

    # The core warns on purpose in pinned domain cases; the reference must not warn at all.
    warnings.simplefilter("ignore", RuntimeWarning)
    warnings.simplefilter("error", IntegrationWarning)
    rows = forward_matrix()
    domain = [{"id": c.id, "expected": c.expected, **classify(c)} for c in DOMAIN_CASES]
    fits = conditional_fits()
    low, high, points = TEMPERATURES_K
    TARGET.write_text(
        json.dumps(
            {
                "description": (
                    "P32 audit matrix: public measured curves of every registered model, mode and "
                    "mechanism against an independent quadrature and charge-balance reference, "
                    "domain outcomes of known failures, and one-parameter conditional fits. "
                    "Inputs are synthetic and noise-free."
                ),
                "revision": revision(),
                "core_version": core_version,
                "environment": {
                    "python": platform.python_version(),
                    "numpy": numpy.__version__,
                    "scipy": scipy.__version__,
                },
                "units": UNITS,
                "temperature_grid_k": {"min": low, "max": high, "points": points},
                "tolerance": {
                    "relative": RTOL,
                    "absolute_over_curve_scale": ATOL_SCALE,
                    "absolute_floor": ATOL_FLOOR,
                },
                "cases": [
                    {
                        "id": c.id,
                        "model": c.model,
                        "regime": c.regime,
                        "bands": c.bands,
                        "n1": c.n1,
                        "n2": c.n2,
                        "scattering": c.scattering,
                    }
                    for c in CASES
                ],
                "summary": summary(rows),
                "forward": rows,
                "domain": domain,
                "conditional_fits": fits,
                "joint_recovery": {
                    "decision": (
                        "Not claimed. One-parameter fits with the others held test conditional "
                        "recovery only. The all-free fits below are recorded, not asserted. "
                        "#265 (P35) found the ionized and acPhDis sweeps repelling and starts "
                        "them from an Anderson combination; identifiability is #180 (P23)."
                    ),
                    "fits": [joint_fit(*entry) for entry in registry_entries()],
                },
            },
            indent=1,
            sort_keys=False,
            allow_nan=False,
        )
        + "\n"
    )
    failures = [r for r in rows if r["outcome"] != "agrees"]
    sys.stdout.write(f"{len(rows) - len(failures)}/{len(rows)} forward curves agree; {TARGET}\n")
    for row in failures:
        failed = (row["model"], row["mode"], row["mechanism"], row["case"], row.get("error"))
        sys.stdout.write(f"  {failed}\n")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()

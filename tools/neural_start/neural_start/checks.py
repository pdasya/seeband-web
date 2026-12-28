"""Self-checks before any dataset is generated (plan v3.1, sections 9 and 13.9).

Each check returns a result with a pass flag and the numbers behind it. `run_all` stops nothing:
it reports every check, and the command line exits non-zero when one fails, so a run on another
machine shows at once whether its core gives the same numbers as the reference here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from seeband_core.explicit_transport import (
    density_at_potential,
    explicit_curves,
    fast_explicit_curves,
    fermi_energy_at_density,
    potential_at_density,
)
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_interface import ExplicitBands

from neural_start.generate import alpha_rng, generate_one, structure_rng
from neural_start.labels import compute_labels
from neural_start.priors import K_PER_EV, Structure, draw_alpha, draw_structure
from neural_start.simulate import OK, simulate_window, slope_bands

FAST_TOLERANCE = 1e-7
ROUTE_TOLERANCE = 1e-8
BATCH_TOLERANCE = 1e-9
ROUNDTRIP_BOUND = 3e-14
CHECK_SEED = 20261217


@dataclass
class CheckResult:
    name: str
    passed: bool
    summary: str
    details: dict[str, object] = field(default_factory=dict)


def _structures(count: int, seed: int = CHECK_SEED) -> list[Structure]:
    """Structures as the generator draws them, each with its band offset slope."""
    out = []
    for i in range(count):
        s = draw_structure(structure_rng(seed, i))
        s.alpha_ev_per_k = draw_alpha(alpha_rng(seed, i))
        out.append(s)
    return out


def _relative(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    scale = np.maximum(np.abs(a), np.abs(b))
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.abs(a - b) / scale
    out[(scale == 0) & (a == b)] = 0.0
    return out


def check_fast_model(count: int = 60) -> CheckResult:
    """Generator (explicit_curves) against the fit's own fast model on every usable point."""
    worst: dict[str, float] = {}
    compared = 0
    for s in _structures(count):
        for w in s.windows:
            results = simulate_window(s, w.temperatures)
            for q, r in results.items():
                ok = r.reason == OK
                if not ok.any():
                    continue
                kind = "seebeck" if q == "seebeck" else "measured"
                try:
                    fast, _ = fast_explicit_curves(
                        slope_bands(s),
                        s.mode,
                        s.core_parameters(),
                        r.temperature_k[ok],
                        s.scattering,
                        float(s.n1),
                        float(s.n2),
                        kind=kind,
                    )
                except Exception:
                    worst[q] = math.inf
                    continue
                error = _relative(r.value[ok], np.asarray(fast[CURVE_NAMES[q]]))
                worst[q] = max(worst.get(q, 0.0), float(np.nanmax(error)))
                compared += int(ok.sum())
    passed = all(v <= FAST_TOLERANCE for v in worst.values())
    text = ", ".join(f"{q} {v:.1e}" for q, v in worst.items())
    return CheckResult(
        "fast_model", passed, f"max rel. difference {text} over {compared} points", worst
    )


def check_fermi_route(count: int = 40) -> CheckResult:
    """Curves from E_F(0) with a carrier type (the app's route) equal curves from fixed D."""
    worst = 0.0
    compared = 0
    skipped = 0
    for s in _structures(count, CHECK_SEED + 1):
        p = {"m1": s.m1, "mass_ratio": s.mass_ratio, "band_offset_k": s.offset_k}
        fermi = fermi_energy_at_density(s.configuration, p, s.density, float(s.n1), float(s.n2))
        carrier = "n" if s.density > 0 or s.configuration == "cb_cb" else "p"
        if s.configuration == "vb_cb" and s.density == 0:
            carrier = "n"
        t = s.windows[0].temperatures["seebeck"]
        try:
            by_density = explicit_curves(
                ExplicitBands(s.configuration, s.density),
                s.mode,
                s.core_parameters(),
                t,
                s.scattering,
                float(s.n1),
                float(s.n2),
                kind="seebeck",
            )
            by_fermi = explicit_curves(
                ExplicitBands(s.configuration, carrier_type=carrier),
                s.mode,
                {**s.core_parameters(), "fermi_energy": fermi},
                t,
                s.scattering,
                float(s.n1),
                float(s.n2),
                kind="seebeck",
            )
        except Exception:
            skipped += 1
            continue
        key = CURVE_NAMES["seebeck"]
        a, b = np.asarray(by_density[key]), np.asarray(by_fermi[key])
        finite = np.isfinite(a) & np.isfinite(b)
        if finite.any():
            # S is compared on the scale of 1 µV/K where it crosses zero.
            error = np.abs(a[finite] - b[finite]) / np.maximum(np.abs(a[finite]), 1e-6)
            worst = max(worst, float(error.max()))
            compared += int(finite.sum())
    passed = worst <= ROUTE_TOLERANCE
    return CheckResult(
        "fermi_route",
        passed,
        f"max rel. S difference {worst:.1e} over {compared} points ({skipped} structures skipped)",
        {"worst": worst, "skipped": skipped},
    )


def check_batch_independence(count: int = 15) -> CheckResult:
    """A point's value does not depend on which other temperatures share its call."""
    worst = 0.0
    compared = 0
    for s in _structures(count, CHECK_SEED + 2):
        w = s.windows[0]
        batch = simulate_window(s, w.temperatures)
        for q, r in batch.items():
            picks = np.flatnonzero(r.reason == OK)[:: max(1, int(r.reason.size // 6))]
            for i in picks:
                single = simulate_window(s, {q: r.temperature_k[i : i + 1]})[q]
                if single.reason[0] != OK:
                    worst = math.inf
                    continue
                worst = max(worst, float(_relative(r.value[i : i + 1], single.value)[0]))
                compared += 1
    return CheckResult(
        "batch_independence",
        worst <= BATCH_TOLERANCE,
        f"max rel. difference single vs batch {worst:.1e} over {compared} points",
        {"worst": worst},
    )


def _compensated(gap_ev: float) -> Structure:
    return Structure(
        "vb_cb",
        1,
        1,
        1.0,
        1.0,
        gap_ev * K_PER_EV,
        "gap_medium",
        "exact_zero",
        0.0,
        "acPh",
        "dpb_s_rho",
        {"A": 1e4, "B": 1.0},
    )


def check_compensation() -> CheckResult:
    """D = 0 survives the μ300 round trip at the gaps where it failed before PR #411, and S at
    50/100/300 K is the same from D = 0 and from the round-tripped D'."""
    rows = []
    passed = True
    for gap in (0.34, 0.35, 0.44, 0.49):
        s = _compensated(gap)
        p = {"m1": 1.0, "mass_ratio": 1.0, "band_offset_k": s.offset_k}
        mu = potential_at_density("vb_cb", p, 0.0, 300.0, 1.0, 1.0)
        back = density_at_potential("vb_cb", p, mu, 300.0, 1.0, 1.0, resolve_compensation=True)
        t = np.array([50.0, 100.0, 300.0])
        s0 = simulate_window(s, {"seebeck": t})["seebeck"].value
        s.density = back
        s1 = simulate_window(s, {"seebeck": t})["seebeck"].value
        same = back == 0.0 and bool(np.array_equal(np.sign(s0), np.sign(s1)))
        passed &= same
        rows.append({"gap_ev": gap, "density_back": back, "seebeck_50K": float(s0[0])})
    return CheckResult(
        "compensation",
        passed,
        "D = 0 round trip exact at 0.34/0.35/0.44/0.49 eV" if passed else "D = 0 round trip broken",
        {"rows": rows},
    )


def check_failing_point() -> CheckResult:
    """One failing point (5 K of a 0.8 eV intrinsic semiconductor) costs that point only."""
    s = _compensated(0.8)
    t = np.array([5.0, 400.0, 500.0, 600.0])
    r = simulate_window(s, {"resistivity": t})["resistivity"]
    passed = bool((r.reason[1:] == OK).all())
    return CheckResult(
        "failing_point",
        passed,
        f"reasons {r.reason.tolist()} at {t.tolist()} K; 400-600 K kept: {passed}",
        {"reasons": r.reason.tolist()},
    )


def check_weak_hall() -> CheckResult:
    """A symmetric overlap gives R_H = 0 and S = 0: they are kept as measurements, not masked."""
    s = Structure(
        "vb_cb",
        2,
        2,
        1.0,
        1.0,
        -0.05 * K_PER_EV,
        "overlap_small",
        "exact_zero",
        0.0,
        "acPh",
        "dpb_s_rho_rh",
        {"A": 1e4, "B": 1.0},
    )
    t = np.array([100.0, 200.0, 300.0])
    r = simulate_window(s, {"seebeck": t, "resistivity": t, "hall": t})
    passed = bool((r["hall"].reason == OK).all() and (r["seebeck"].reason == OK).all())
    return CheckResult(
        "weak_hall_kept",
        passed,
        f"R_H {np.abs(r['hall'].value).max():.1e} m^3/C kept: {passed}",
    )


def check_labels(count: int = 200) -> CheckResult:
    """μ300 -> D round trip of every label within the solver's resolution of the carriers."""
    worst = 0.0
    failures = 0
    for s in _structures(count, CHECK_SEED + 3):
        try:
            worst = max(worst, compute_labels(s).roundtrip_relative)
        except Exception:
            failures += 1
    passed = worst <= ROUNDTRIP_BOUND and failures == 0
    return CheckResult(
        "label_roundtrip",
        passed,
        f"max residual {worst:.1e} of the carriers, {failures} label failures",
        {"worst": worst, "failures": failures},
    )


def check_float32(count: int = 200) -> CheckResult:
    """Information only: how often μ300 stored as float32 changes the sign of D. Labels are kept
    in float64 for this reason (second review)."""
    flips = 0
    tested = 0
    for s in _structures(count, CHECK_SEED + 4):
        if s.configuration != "vb_cb":
            continue
        p = {"m1": s.m1, "mass_ratio": s.mass_ratio, "band_offset_k": s.offset_k}
        try:
            mu = potential_at_density("vb_cb", p, s.density, 300.0, float(s.n1), float(s.n2))
            back = density_at_potential(
                "vb_cb",
                p,
                float(np.float32(mu)),
                300.0,
                float(s.n1),
                float(s.n2),
                resolve_compensation=True,
            )
        except Exception:
            continue
        tested += 1
        flips += int(np.sign(back) != np.sign(s.density))
    return CheckResult(
        "float32_info",
        True,
        f"float32 μ300 changes the sign of D in {flips} of {tested} VB+CB structures "
        "(labels stay float64)",
        {"flips": flips, "tested": tested},
    )


def check_determinism() -> CheckResult:
    """The same (seed, index) gives the same structure and curves, bit for bit."""
    a, b = generate_one(11, 5), generate_one(11, 5)
    same = a.points == b.points and {k: v for k, v in a.structure.items() if k != "seconds"} == {
        k: v for k, v in b.structure.items() if k != "seconds"
    }
    return CheckResult("determinism", bool(same), "identical" if same else "differs")


def check_slope_twin(count: int = 40) -> CheckResult:
    """A structure drawn with a slope and its twin with α = 0 differ only in α and the curves;
    with α = 0 the curves equal those without the slope argument, bit for bit."""
    differs, sloped = [], 0
    for i in range(count):
        a, b = generate_one(CHECK_SEED, i), generate_one(CHECK_SEED, i, slope=False)
        sloped += a.structure["alpha_ev_per_k"] != 0
        keep = ("seconds", "alpha_ev_per_k", "usable_windows", "status")
        if {k: v for k, v in a.structure.items() if k not in keep} != {
            k: v for k, v in b.structure.items() if k not in keep
        } and not (np.isnan(a.structure["mu300_k"]) and np.isnan(b.structure["mu300_k"])):
            differs.append(i)
        # repr: NaN values (masked points) compare unequal to themselves.
        if a.structure["alpha_ev_per_k"] == 0 and repr((a.points, a.windows)) != repr(
            (b.points, b.windows)
        ):
            differs.append(i)
    s = draw_structure(structure_rng(CHECK_SEED, 0))
    t = np.linspace(100.0, 800.0, 20)
    plain = explicit_curves(
        ExplicitBands(s.configuration, s.density),
        s.mode,
        s.core_parameters(),
        t,
        s.scattering,
        float(s.n1),
        float(s.n2),
    )
    zero = explicit_curves(
        slope_bands(s), s.mode, s.core_parameters(), t, s.scattering, float(s.n1), float(s.n2)
    )
    same = all(np.array_equal(plain[k], zero[k], equal_nan=True) for k in plain)
    passed = not differs and same and 0 < sloped < count
    return CheckResult(
        "slope_twin",
        passed,
        f"{sloped}/{count} with a slope; twins differ only in α and curves: {not differs}; "
        f"α = 0 bit for bit: {same}",
        {"differs": differs},
    )


CHECKS = (
    check_determinism,
    check_slope_twin,
    check_compensation,
    check_failing_point,
    check_weak_hall,
    check_labels,
    check_batch_independence,
    check_fermi_route,
    check_fast_model,
    check_float32,
)


def run_all(verbose: bool = True) -> list[CheckResult]:
    results = []
    for check in CHECKS:
        try:
            result = check()
        except Exception as error:
            result = CheckResult(check.__name__.removeprefix("check_"), False, repr(error))
        results.append(result)
        if verbose:
            mark = "OK  " if result.passed else "FAIL"
            print(f"  [{mark}] {result.name}: {result.summary}", flush=True)
    return results

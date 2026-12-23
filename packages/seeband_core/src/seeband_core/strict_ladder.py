"""Offline checks of the band ladder: is band 2 needed, by S and R_H alone, and, as a separate
check only, B taken from ρ for two bands of one type.

Band 2 is kept only if it lowers Q(S, R_H) below the one-band answer by more than
3 ln N · max(1, Q/ν), the threshold the nested grid uses (BIC for the offset, the ratio and B). With
B held band 2 adds two parameters, so the outcome at 2 ln N is reported beside it; 3 ln N decides.
The one-band answer puts band 2 `FAR_EV` away with m2/m1 = 1, as the nested grid's far fit does.

`fit_b_from_rho` alternates the structure step at a held B with A and B fitted to ρ at the held
structure, until no value moves by more than `ROUND_TOLERANCE`. It breaks the rule that only S and
R_H set the structure; its result is conditional on pure acPh scattering and is never a default.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import exp, log

import numpy as np
from scipy.optimize import minimize_scalar

from seeband_core.model_interface import Bounds, Measurement
from seeband_core.nested_grid import K_PER_EV
from seeband_core.strict_refine import (
    DEFAULT_SETTINGS,
    Candidate,
    RhoStep,
    SearchSettings,
    StrictResult,
    StructureFit,
    _with_held,
    fit_amplitude,
    fit_structure,
    refine_structure,
)
from seeband_core.structure_view import StructureView

FAR_EV = 2.0
B_FROM_RHO_BOUNDS = Bounds(0.1, 10.0)
ROUND_TOLERANCE = 0.01
MAX_ROUNDS = 30
_SIDE = {"vb_cb": 1.0, "vb_vb": -1.0, "cb_cb": 1.0}  # where band 2 lies when it is far


@dataclass(frozen=True)
class BandTwoTest:
    kept: bool
    reason: str
    q_two: float | None = None
    q_one: float | None = None
    threshold: float | None = None  # 3 ln N · max(1, Q/ν)
    kept_at_2_ln_n: bool | None = None
    one_band: StrictResult | None = None


@dataclass(frozen=True)
class LadderFit:
    fit: StructureFit
    band_two: BandTwoTest


def band_two_test(
    view: StructureView,
    two: StrictResult,
    settings: SearchSettings = DEFAULT_SETTINGS,
) -> BandTwoTest:
    """Whether band 2 lowers Q(S, R_H) enough over the one-band answer to be kept."""
    held_by_user = {a.name for a in view.assumptions if a.source == "user"}
    if {"band_offset_k", "mass_ratio"} & held_by_user:
        return BandTwoTest(True, "band 2 held by the request")
    if two.q is None or two.delta is None:
        return BandTwoTest(True, "not assessed: no exact Q or ν ≤ 0", two.q)
    far = _SIDE[view.settings.band_configuration] * FAR_EV * K_PER_EV
    one_view = _with_held(view, "band_offset_k", far, "one band: band 2 far")
    one_view = _with_held(one_view, "mass_ratio", 1.0, "one band: band 2 far")
    if "B" in one_view.free:
        one_view = _with_held(one_view, "B", view.values["B"], "one band: band 2 far")
    one_view = replace(one_view, b_rule="user")
    one = refine_structure(one_view, _one_band_starts(two, far), settings, profiles=False)
    if one.q is None:
        return BandTwoTest(True, "the one-band answer has no exact Q", two.q, None, None, None, one)
    nu = view.points - len(view.free)
    scale = max(1.0, two.q / nu)
    n = view.points
    gain = one.q - two.q
    kept = gain > 3.0 * log(n) * scale
    reason = "band 2 lowers Q(S, R_H) enough" if kept else "band 2 not needed by S and R_H"
    return BandTwoTest(
        kept, reason, two.q, one.q, 3.0 * log(n) * scale, gain > 2.0 * log(n) * scale, one
    )


def _one_band_starts(two: StrictResult, far: float) -> list[Candidate]:
    """From the two-band answer, with μ(300 K) kept from band 1's edge or, where band 2 held the
    carriers, moved to the same depth below the far band 2's edge."""
    values = dict(two.values)
    mu, offset = values["mu_300_k"], values["band_offset_k"]
    base = {**values, "band_offset_k": far, "mass_ratio": 1.0}
    return [
        Candidate("one band from band 1", base),
        Candidate("one band from band 2", {**base, "mu_300_k": far + (mu - offset)}),
    ]


def fit_ladder(
    view: StructureView,
    candidates: Sequence[Candidate] = (),
    settings: SearchSettings = DEFAULT_SETTINGS,
) -> LadderFit:
    """The structure step under the Hall rule for B, then the band 2 test. Where band 2 is not
    needed the one-band answer is the result and its offset and ratio carry no information."""
    fit = fit_structure(view, candidates, settings)
    test = band_two_test(view, fit.result, settings)
    if not test.kept and test.one_band is not None:
        fit = replace(fit, result=test.one_band)
    return LadderFit(fit, test)


@dataclass(frozen=True)
class RhoRound:
    b: float  # B the structure of this round was fitted at
    q: float | None
    chi2_rho: float | None
    a: float | None
    b_next: float | None = None  # B that ρ prefers at this round's structure


@dataclass(frozen=True)
class BFromRho:
    ladder: LadderFit
    b: float  # B of the returned structure
    outcome: str  # "converged", "B at bound", "oscillates", "not converged" or "rho step failed"
    rounds: tuple[RhoRound, ...]
    rho: RhoStep | None


def fit_b_from_rho(
    view: StructureView,
    candidates: Sequence[Candidate],
    resistivity: Measurement,
    *,
    a_bounds: Bounds,
    settings: SearchSettings = DEFAULT_SETTINGS,
    relative_error: float | None = None,
    absolute_error_ohm_m: float | None = None,
) -> BFromRho:
    """Structure at a held B, then A and B from ρ at that structure, repeated; then the band 2
    test at the last B. Conditional on pure acPh scattering. As a check it sets B even where the
    request held it."""
    b = float(view.values["B"])
    rounds: list[RhoRound] = []
    previous: Mapping[str, float] | None = None
    outcome = "not converged"
    rho: RhoStep | None = None
    starts = list(candidates)
    fit: StructureFit | None = None
    b_next: float | None = None
    for _ in range(MAX_ROUNDS):
        held = replace(
            _with_held(view, "B", b, "B from ρ (if scattering is pure acPh)"), b_rule="user"
        )
        fit = fit_structure(held, starts, settings)
        values = dict(fit.result.values)
        b_next, rho = _b_from_rho(
            held, values, resistivity, a_bounds, relative_error, absolute_error_ohm_m
        )
        rounds.append(
            RhoRound(
                b, fit.result.q, rho.chi2 if rho else None, rho.amplitude if rho else None, b_next
            )
        )
        if b_next is None:
            outcome = "rho step failed"
            break
        if not _moved(previous, values) and _same_b(b_next, b):
            outcome = "converged"
            break
        if any(_same_b(b_next, r.b) for r in rounds[:-1]):
            # ρ sends B back to a value already tried: a cycle with no fixed point between.
            outcome = "oscillates"
            break
        previous, b = values, b_next
        starts = [Candidate("previous round", {**values, "B": b}), *candidates]
    b = rounds[-1].b
    if outcome == "converged" and (
        b <= B_FROM_RHO_BOUNDS.lower * (1 + 1e-6) or b >= B_FROM_RHO_BOUNDS.upper * (1 - 1e-6)
    ):
        outcome = "B at bound"
    final = replace(
        _with_held(view, "B", b, "B from ρ (if scattering is pure acPh)"), b_rule="user"
    )
    assert fit is not None
    test = band_two_test(final, fit.result, settings)
    if not test.kept and test.one_band is not None:
        fit = replace(fit, result=test.one_band)
    return BFromRho(LadderFit(fit, test), b, outcome, tuple(rounds), rho)


def _same_b(x: float, y: float) -> bool:
    return abs(log(x / y)) <= log(1.0 + ROUND_TOLERANCE)


def _moved(previous: Mapping[str, float] | None, values: Mapping[str, float]) -> bool:
    if previous is None:
        return True
    for name, value in values.items():
        old = previous.get(name)
        if old is None:
            return True
        scale = max(abs(old), abs(value), 1.0)
        if abs(value - old) > ROUND_TOLERANCE * scale:
            return True
    return False


def _b_from_rho(
    view: StructureView,
    values: Mapping[str, float],
    resistivity: Measurement,
    a_bounds: Bounds,
    relative_error: float | None,
    absolute_error_ohm_m: float | None,
) -> tuple[float | None, RhoStep | None]:
    """B within `B_FROM_RHO_BOUNDS` minimising χ²(ρ) with A in closed form at each B."""

    def step(log_b: float) -> RhoStep:
        return fit_amplitude(
            view,
            {**values, "B": exp(log_b)},
            resistivity,
            bounds=a_bounds,
            relative_error=relative_error,
            absolute_error_ohm_m=absolute_error_ohm_m,
        )

    def chi2(log_b: float) -> float:
        s = step(log_b)
        return s.chi2 if s.status == "fitted" and s.chi2 is not None else np.inf

    lo, hi = log(B_FROM_RHO_BOUNDS.lower), log(B_FROM_RHO_BOUNDS.upper)
    grid = np.linspace(lo, hi, 9)
    scores = [chi2(x) for x in grid]
    k = int(np.argmin(scores))
    if not np.isfinite(scores[k]):
        return None, step(log(values["B"]))
    a, c = grid[max(k - 1, 0)], grid[min(k + 1, len(grid) - 1)]
    best = minimize_scalar(chi2, bounds=(a, c), method="bounded", options={"xatol": 1e-4})
    x = float(best.x) if best.fun <= scores[k] else float(grid[k])
    b = min(max(exp(x), B_FROM_RHO_BOUNDS.lower), B_FROM_RHO_BOUNDS.upper)  # exp(ln 10) > 10
    return b, step(log(b))

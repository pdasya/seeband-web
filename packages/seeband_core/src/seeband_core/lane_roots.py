"""Brent's method on many independent brackets at once.

`brentq_lanes` takes the same steps as `scipy.optimize.brentq` on each bracket, in the same
floating-point operations, so each root is the one `brentq` finds, to the last bit. Only the loop
over brackets moves into numpy: the function is called once per step for every bracket still
open, which is what makes solving μ(T) at many temperatures fast.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LaneRoots:
    """Each bracket's root, and why a bracket has none.

    `failure` is "" where a root was found, "nan" where the function gave NaN, as for a lane it
    failed itself, "sign" where the ends' values have one sign, and "maxiter" where the iterations
    ran out: where `brentq` raises a ValueError, or for "maxiter" a RuntimeError.
    """

    root: np.ndarray
    failure: np.ndarray
    # Where a "nan" lane met NaN, for brentq's message.
    nan_at: np.ndarray
    maxiter: int

    def error(self, index: int) -> ValueError | RuntimeError | None:
        """The exception `brentq` raises for this bracket, with its message, or None."""
        failure = self.failure[index]
        if failure == "nan":
            x = float(self.nan_at[index])
            return ValueError(f"The function value at x={x} is NaN; solver cannot continue.")
        if failure == "sign":
            return ValueError("f(a) and f(b) must have different signs")
        if failure == "maxiter":
            return RuntimeError(f"Failed to converge after {self.maxiter} iterations.")
        return None


def brentq_lanes(
    f: Callable[[np.ndarray, np.ndarray], np.ndarray],
    a: np.ndarray,
    b: np.ndarray,
    fa: np.ndarray,
    fb: np.ndarray,
    *,
    lanes: np.ndarray,
    xtol: float,
    rtol: float,
    maxiter: int,
) -> LaneRoots:
    """Find a root in each bracket [a, b] whose ends have values fa and fb of opposite sign.

    f(x, numbers) gives the values at x for the brackets whose `lanes` entries are `numbers`; it
    returns NaN for a lane it has failed, and that lane stops. The ends' values are passed in, as
    the caller has them from bracketing; `brentq` would compute the same values again.
    """
    # The names are those of scipy's brentq.c: the current and previous iterates, the far end of
    # the bracket ("block"), and the previous and current steps.
    size = len(a)
    xpre, xcur = np.array(a, dtype=float), np.array(b, dtype=float)
    fpre, fcur = np.array(fa, dtype=float), np.array(fb, dtype=float)
    root = np.full(size, np.nan)
    failure = np.full(size, "", dtype="<U7")
    xblk, fblk = np.zeros(size), np.zeros(size)
    spre, scur = np.zeros(size), np.zeros(size)

    nan_at = np.where(np.isnan(fpre), xpre, xcur)
    nan = np.isnan(fpre) | np.isnan(fcur)
    failure[nan] = "nan"
    done = nan.copy()
    for ends_value, ends in ((fpre, xpre), (fcur, xcur)):
        zero = ~done & (ends_value == 0)
        root[zero] = ends[zero]
        done |= zero
    same_sign = ~done & (np.signbit(fpre) == np.signbit(fcur))
    failure[same_sign] = "sign"
    done |= same_sign

    for _ in range(maxiter):
        open_ = np.flatnonzero(~done)
        if open_.size == 0:
            break
        xp, xc, xb = xpre[open_], xcur[open_], xblk[open_]
        fp, fc, fb_ = fpre[open_], fcur[open_], fblk[open_]
        sp, sc = spre[open_], scur[open_]

        straddle = (fp != 0) & (fc != 0) & (np.signbit(fp) != np.signbit(fc))
        xb = np.where(straddle, xp, xb)
        fb_ = np.where(straddle, fp, fb_)
        sp = np.where(straddle, xc - xp, sp)
        sc = np.where(straddle, xc - xp, sc)

        swap = np.abs(fb_) < np.abs(fc)
        xp = np.where(swap, xc, xp)
        xc, xb = np.where(swap, xb, xc), np.where(swap, xp, xb)
        fp = np.where(swap, fc, fp)
        fc, fb_ = np.where(swap, fb_, fc), np.where(swap, fp, fb_)

        delta = (xtol + rtol * np.abs(xc)) / 2
        sbis = (xb - xc) / 2
        converged = (fc == 0) | (np.abs(sbis) < delta)

        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            interpolate = xp == xb
            secant = -fc * (xc - xp) / (fc - fp)
            dpre = (fp - fc) / (xp - xc)
            dblk = (fb_ - fc) / (xb - xc)
            inverse_quadratic = -fc * (fb_ * dblk - fp * dpre) / (dblk * dpre * (fb_ - fp))
        stry = np.where(interpolate, secant, inverse_quadratic)
        try_step = (np.abs(sp) > delta) & (np.abs(fc) < np.abs(fp))
        good = try_step & (2 * np.abs(stry) < np.minimum(np.abs(sp), 3 * np.abs(sbis) - delta))
        sp, sc = np.where(good, sc, sbis), np.where(good, stry, sbis)

        step = np.where(np.abs(sc) > delta, sc, np.where(sbis > 0, delta, -delta))
        xp, fp = xc, fc
        xnext = xc + step

        root[open_[converged]] = xc[converged]
        done[open_[converged]] = True
        moving = ~converged
        step_lanes = open_[moving]
        xpre[step_lanes], fpre[step_lanes] = xp[moving], fp[moving]
        xblk[step_lanes], fblk[step_lanes] = xb[moving], fb_[moving]
        spre[step_lanes], scur[step_lanes] = sp[moving], sc[moving]
        xcur[step_lanes] = xnext[moving]
        if step_lanes.size:
            values = f(xnext[moving], lanes[step_lanes])
            fcur[step_lanes] = values
            stopped = np.isnan(values)
            failure[step_lanes[stopped]] = "nan"
            nan_at[step_lanes[stopped]] = xnext[moving][stopped]
            done[step_lanes[stopped]] = True
    left = ~done
    failure[left] = "maxiter"
    root[left] = xcur[left]
    return LaneRoots(root, failure, nan_at, maxiter)

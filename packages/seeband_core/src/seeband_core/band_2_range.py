"""How far the band offset Δ and m2/m1 of explicit DPB can move while S (+ R_H) fits as well.

Runs after the fit has chosen a layout (`neural_band_fit`) and never changes the choice. From it
each of Δ and m2/m1 is held at values further and further away, separately up and down, with
everything else refitted, until the χ² of S (+ R_H) leaves its window; the end is then narrowed to
0.005 eV or 5 %. Each value is tried in up to three ways, cheapest first, and is an end only if all
of them say so:

1. a joint refit of all data with the bands' relative weight B free;
2. the two-step refit of the search, whose S step holds B at 1: with it alone the range is too
   narrow where the true B is far from 1;
3. fits with both Δ and m2/m1 held, along the other one: where the model misses ρ, step 2 follows ρ
   away from layouts that fit S.

The third way costs most and runs only on the value an end is narrowed to. While an end is
narrowed, the second runs only once it has reached further than the first. Where all ends close, a
few values past them, further and further apart, are tried by the first two ways: χ² can fall into
its window again.
The χ² window is a practical tolerance and not a confidence level, and it holds for the slope of Δ
with temperature the request gives.
"""

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol

from seeband_core.model_interface import Bounds, FitResult
from seeband_core.nested_grid import K_PER_EV, grid_score

OFFSET, RATIO = "band_offset_k", "mass_ratio"
# In eV for Δ, in ln for m2/m1.
STEP = {OFFSET: 0.03, RATIO: math.log(1.3)}
FINE = {OFFSET: 0.005, RATIO: math.log(1.05)}
FAR = {OFFSET: 0.1, RATIO: math.log(2.0)}
FAR_GROWTH = 1.5
# Steps of the first size; each later one is twice the one before.
EVEN_STEPS = 4
VALLEY_MOVES = 3
# Refits in one check, the same on every computer, and the time that stops it on a slow one.
MAX_FITS, BUDGET_S = 200, 80.0
# The lowest m2/m1 looked at where its lower bound is 0.
RATIO_FLOOR = 0.01

EndKind = Literal["closed", "edge", "failed", "stopped"]


@dataclass(frozen=True)
class End:
    """The last value inside the χ² window in one direction, and why the range ends there."""

    value: float
    kind: EndKind


class Search(Protocol):
    """What the check needs of the search that chose the layout."""

    box: dict[str, Bounds]

    def fit_free(
        self, start: Mapping[str, float], boxes: Mapping[str, Bounds]
    ) -> FitResult | None: ...

    def fit_joint(self, start: Mapping[str, float], held: str) -> FitResult | None: ...

    def fit_layout(self, near: FitResult, offset_k: float, ratio: float) -> FitResult | None: ...


@dataclass
class RangeCheck:
    search: Search
    chosen: FitResult
    window: float
    on_fit: Callable[[int], None] = lambda _: None
    budget_s: float = BUDGET_S
    fits: int = 0
    # False once the refits or the time ran out before all closed ends were looked past.
    complete: bool = True
    pool: list[FitResult] = field(default_factory=list)
    began: float = field(default_factory=time.monotonic)

    def run(self) -> dict[str, tuple[End, End]]:
        ends = {name: (self._end(name, -1), self._end(name, 1)) for name in self.search.box}
        if all(end.kind == "closed" for pair in ends.values() for end in pair):
            for name, pair in ends.items():
                for direction, end in zip((-1, 1), pair, strict=True):
                    self.complete = self.complete and self._look_past(name, end.value, direction)
        return ends

    def _exhausted(self) -> bool:
        return self.fits >= MAX_FITS or time.monotonic() - self.began > self.budget_s

    def _count(self, result: FitResult | None) -> FitResult | None:
        if result is None or not math.isfinite(grid_score(result)):
            return None
        self.pool.append(result)
        return result

    def _tick(self) -> None:
        self.fits += 1
        self.on_fit(self.fits)

    def _core(self, name: str, x: float) -> float:
        b = self.search.box[name]
        value = x * K_PER_EV if name == OFFSET else math.exp(x)
        return min(max(value, b.lower), b.upper)

    def _edge(self, name: str, direction: int) -> float:
        b = self.search.box[name]
        value = b.upper if direction > 0 else b.lower
        if name == RATIO and value <= 0:
            value = min(RATIO_FLOOR, self.chosen.parameters[RATIO])
        return _scaled(name, value)

    def _inside(self, result: FitResult | None) -> bool:
        return result is not None and grid_score(result) <= self.window

    def _refit(self, name: str, x: float, near: FitResult) -> FitResult | None:
        """The second way, with `name` held at `x`."""
        other = {k: v for k, v in self.search.box.items() if k != name}
        self._tick()
        return self._count(
            self.search.fit_free(dict(near.parameters) | {name: self._core(name, x)}, other)
        )

    def _joint(self, name: str, x: float, near: FitResult | None) -> FitResult | None:
        """The first way, with `name` held at `x`."""
        if near is None:
            return None
        self._tick()
        held = dict(near.parameters) | {name: self._core(name, x)}
        return self._count(self.search.fit_joint(held, name))

    def _two_ways(self, name: str, x: float, near: FitResult) -> tuple[FitResult | None, bool]:
        """The better refit at `x` by the first two ways, and whether the joint one was not inside
        and the two-step one was."""
        joint = self._joint(name, x, near)
        if self._inside(joint):
            return joint, False
        two_step = self._refit(name, x, near)
        if self._inside(two_step):
            return two_step, True
        return _better(two_step, _better(joint, self._joint(name, x, two_step))), False

    def _along_the_other(self, name: str, x: float, near: FitResult) -> FitResult | None:
        """The third way: the other of Δ and m2/m1 held too, followed to its lowest χ². None where
        nothing is inside and a refit has no result: it could have been the one inside."""
        other = RATIO if name == OFFSET else OFFSET
        value = self._core(name, x)
        low, high = -math.inf, math.inf
        centre = _scaled(other, near.parameters[other])
        step = STEP[other]
        if other in self.search.box:
            low, high = self._edge(other, -1), self._edge(other, 1)
        else:
            low = high = centre
        tried: dict[float, FitResult | None] = {}

        def score(y: float) -> float:
            y = min(max(y, low), high)
            if y not in tried:
                self._tick()
                held = self._core(other, y) if other in self.search.box else near.parameters[other]
                layout = (value, held) if name == OFFSET else (held, value)
                tried[y] = self._count(self.search.fit_layout(near, *layout))
            found = tried[y]
            return math.inf if found is None else grid_score(found)

        for _ in range(VALLEY_MOVES):
            for y in (centre, centre - step, centre + step):
                if score(y) <= self.window:
                    return tried[min(max(y, low), high)]
                if self._exhausted():
                    break
            lowest = min(tried, key=score)
            if lowest == centre:
                step /= 2
            centre = lowest
        return None if None in tried.values() else tried[min(tried, key=score)]

    def _end(self, name: str, direction: int) -> End:
        edge = self._edge(name, direction)
        x, near = _scaled(name, self.chosen.parameters[name]), self.chosen
        step, taken, both = STEP[name], 0, False
        while (edge - x) * direction > 1e-9:
            if self._exhausted():
                return End(self._core(name, x), "stopped")
            y = x + direction * step
            if (y - edge) * direction >= 0:
                y = edge
            found, further = self._two_ways(name, y, near)
            both = both or further
            if found is None:
                found = self._along_the_other(name, y, near)
                if found is None:
                    return End(self._core(name, x), "stopped" if self._exhausted() else "failed")
            if self._inside(found):
                x, near = y, found
            else:
                x, near, kind = self._narrowed(name, x, y, near, both)
                if kind is not None:
                    return End(self._core(name, x), kind)
            taken += 1
            if taken >= EVEN_STEPS:
                step *= 2
        return End(self._core(name, x), "edge")

    def _narrowed(
        self, name: str, inside: float, outside: float, near: FitResult, both: bool
    ) -> tuple[float, FitResult, EndKind | None]:
        """`inside` moved to within FINE of a value outside by all ways, its refit, and the kind of
        end; None where the third way brings `outside` itself inside, so that the range goes on."""
        while inside != outside:
            beyond = outside
            while abs(beyond - inside) > FINE[name]:
                if self._exhausted():
                    return inside, near, "stopped"
                middle = (inside + beyond) / 2
                found = self._joint(name, middle, near)
                if both and not self._inside(found):
                    found = self._refit(name, middle, near)
                if found is not None and self._inside(found):
                    inside, near = middle, found
                else:
                    beyond = middle
            found = None
            if beyond != outside and not both:
                found = self._refit(name, beyond, near)
                both = self._inside(found)
            if not self._inside(found):
                found = self._along_the_other(name, beyond, near)
            if found is None or not self._inside(found):
                kind: EndKind = "failed" if found is None else "closed"
                return inside, near, "stopped" if self._exhausted() else kind
            inside, near = beyond, found
        return inside, near, None

    def _look_past(self, name: str, value: float, direction: int) -> bool:
        """Tries values from an end to the bound and on it; False where the check had to stop first.
        What it finds inside the window joins `pool`."""
        edge, step, x = self._edge(name, direction), FAR[name], _scaled(name, value)
        while (edge - x) * direction > FINE[name]:
            if self._exhausted():
                return False
            x += direction * step
            if (x - edge) * direction > 0:
                x = edge
            self._two_ways(name, x, self.chosen)
            step *= FAR_GROWTH
        return True


def _scaled(name: str, value: float) -> float:
    return value / K_PER_EV if name == OFFSET else math.log(value)


def past_end(name: str, value: float, ends: tuple[End, End]) -> bool:
    """Whether a value lies beyond a closed end by more than the end is narrowed to."""
    (low, high), x = ends, _scaled(name, value)
    return (low.kind == "closed" and x < _scaled(name, low.value) - FINE[name]) or (
        high.kind == "closed" and x > _scaled(name, high.value) + FINE[name]
    )


def _better(a: FitResult | None, b: FitResult | None) -> FitResult | None:
    if a is None or b is None:
        return b if a is None else a
    return a if grid_score(a) <= grid_score(b) else b


__all__ = ["BUDGET_S", "End", "RangeCheck", "past_end"]

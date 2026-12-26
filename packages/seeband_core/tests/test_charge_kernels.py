"""The compiled Newton loop of the charge balance gives the numpy loop's roots (#448).

Two bands give the same bits where numpy's `exp` and `log` are libm's, as on macOS and Linux
arm64. Elsewhere the roots may differ in their last bits: on x86-64, numpy's SIMD `exp` and `log`
differ from libm's, and on Linux arm64 three bands differed by up to 216 ulps of μ (2.9e-14
relative), where numpy adds three terms otherwise than a loop. Both roots pass the same charge
check; here they must agree to `REDUCED_TOLERANCE` in μ/T and in each population.
"""

import math
from collections.abc import Callable, Iterator

import numpy as np
import pytest
from seeband_core import band_composition, charge_kernels, explicit_transport, fermi_kernels
from seeband_core.band_composition import BandComposition, ParabolicBand, chemical_potentials
from seeband_core.model_interface import ExplicitBands

TEMPERATURES = np.linspace(50.0, 800.0, 31)
# A hundred times the largest difference seen, 6e-13 in μ/T, and below the charge tolerance.
REDUCED_TOLERANCE = 1e-10

Solve = Callable[[], object]


def _explicit_cases(count: int) -> Iterator[Solve]:
    rng = np.random.default_rng(448)
    for trial in range(count):
        config = ["vb_cb", "vb_vb", "cb_cb"][trial % 3]
        sign = {"vb_vb": -1.0, "cb_cb": 1.0}.get(config, float(rng.choice([-1.0, 1.0])))
        doping = sign * 10 ** rng.uniform(20, 28)
        masses = 10 ** rng.uniform(-2, 1.5, 2)
        valleys = np.array([1.0, float(rng.integers(1, 12))])
        edges = np.array([0.0, rng.uniform(-5000, 5000)])
        guess = np.full(TEMPERATURES.shape, edges[1] / 2) if trial % 2 else None
        # Edges that move with temperature: a read-only array with a row per temperature.
        slope = 0.0 if trial % 4 < 2 else float(rng.uniform(-5e-4, 5e-4))
        settings = ExplicitBands(config, doping, None, band_offset_slope_ev_per_k=slope)
        yield (
            lambda s=settings, m=masses, v=valleys, e=edges, g=guess: (
                explicit_transport._fast_potentials_uncached(s, m, v, e, TEMPERATURES, g)
            )
        )


def _composition_cases(count: int) -> Iterator[Solve]:
    rng = np.random.default_rng(449)
    made = 0
    while made < count:
        size = int(rng.integers(1, 4))
        bands = tuple(
            ParabolicBand(
                f"b{i}",
                str(rng.choice(["vb", "cb"])),  # type: ignore[arg-type]
                valleys=int(rng.integers(1, 7)),
                edge_offset_k=0.0 if i == 0 else float(rng.uniform(-3000, 3000)),
                mass_ratio=1.0 if i == 0 else float(10 ** rng.uniform(-1.5, 1.5)),
            )
            for i in range(size)
        )
        try:
            composition = BandComposition(
                bands, float(rng.uniform(-2000, 2000)), float(10 ** rng.uniform(-1.5, 1))
            )
        except ValueError:
            continue
        made += 1
        yield lambda c=composition: chemical_potentials(c, TEMPERATURES, fast=True)


def _outcome(solve: Solve) -> object:
    try:
        return solve()
    except Exception as error:
        return f"{type(error).__name__}: {error}"


def _arrays(outcome: object) -> list[np.ndarray]:
    if isinstance(outcome, band_composition.ChemicalPotentials):
        return [outcome.mu_k, outcome.offsets_k, outcome.populations_per_m3]
    assert isinstance(outcome, tuple)
    return [np.asarray(a) for a in outcome]


def _agree(compiled: object, numpy_loop: object, bits: bool) -> bool:
    if isinstance(compiled, str) or isinstance(numpy_loop, str):
        return compiled == numpy_loop
    first, second = _arrays(compiled), _arrays(numpy_loop)
    if bits:
        return all(np.array_equal(a, b, equal_nan=True) for a, b in zip(first, second, strict=True))
    reduced = np.abs(first[0] - second[0]) / TEMPERATURES
    populations = np.allclose(first[2], second[2], rtol=REDUCED_TOLERANCE, atol=0.0)
    return bool(np.all(reduced <= REDUCED_TOLERANCE)) and populations


@pytest.mark.parametrize(
    "cases, two_bands",
    [(_explicit_cases, True), (_composition_cases, False)],
    ids=["explicit", "composition"],
)
def test_the_compiled_loop_gives_the_numpy_roots(
    cases: Callable[[int], Iterator[Solve]],
    two_bands: bool,
    numpy_is_libm: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bits = two_bands and numpy_is_libm
    calls = 0
    kernel = band_composition.newton_balance

    def counted(*arguments: object) -> bool:
        nonlocal calls
        calls += 1
        return bool(kernel(*arguments))

    different = 0
    for solve in cases(300):
        with monkeypatch.context() as patch:
            patch.setattr(band_composition, "newton_balance", counted)
            compiled = _outcome(solve)
        with monkeypatch.context() as patch:
            patch.setattr(band_composition.ChargeBalance, "_can_compile", lambda self: False)
            numpy_loop = _outcome(solve)
        different += not _agree(compiled, numpy_loop, bits)

    assert calls > 100
    assert different == 0


def test_a_division_by_zero_gives_nan_as_numpy_does() -> None:
    # numba's default error model raises ZeroDivisionError where numpy gives inf or NaN, which
    # changed a fit. Order -1 and no weights: 0/0 where the window's moment is divided by j + 1.
    empty = np.zeros(0)

    assert math.isnan(fermi_kernels._scaled_integral(-1.0, 50.0, 0.0, *[empty] * 8))


@pytest.mark.parametrize(
    "kernel",
    [
        charge_kernels.newton_balance,
        charge_kernels._logsumexp,
        charge_kernels._tabulated,
        fermi_kernels.scaled_integrals,
        fermi_kernels._scaled_integral,
        fermi_kernels.tabulated_integrals,
    ],
)
def test_every_kernel_takes_numpy_errors(kernel: object) -> None:
    assert kernel.targetoptions["error_model"] == "numpy"  # type: ignore[attr-defined]

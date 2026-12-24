"""The compiled Newton loop of the charge balance gives the numpy roots to the last bit (#448)."""

from collections.abc import Iterator

import numpy as np
import pytest
from seeband_core import band_composition, charge_kernels, explicit_transport, fermi_kernels
from seeband_core.model_interface import ExplicitBands

TEMPERATURES = np.linspace(50.0, 800.0, 31)


Case = tuple[str, float, np.ndarray, np.ndarray, np.ndarray, bool, float]


def _cases(count: int) -> Iterator[Case]:
    rng = np.random.default_rng(448)
    for trial in range(count):
        config = ["vb_cb", "vb_vb", "cb_cb"][trial % 3]
        sign = {"vb_vb": -1.0, "cb_cb": 1.0}.get(config, float(rng.choice([-1.0, 1.0])))
        yield (
            config,
            sign * 10 ** rng.uniform(20, 28),
            10 ** rng.uniform(-2, 1.5, 2),
            np.array([1.0, float(rng.integers(1, 12))]),
            np.array([0.0, rng.uniform(-5000, 5000)]),
            bool(trial % 2),
            # Edges that move with temperature, a read-only array of every lane's edges.
            0.0 if trial % 4 < 2 else float(rng.uniform(-5e-4, 5e-4)),
        )


def _roots(case: Case, compiled: bool) -> object:
    config, doping, masses, valleys, edges, guessed, slope = case
    guess = np.full(TEMPERATURES.shape, edges[1] / 2) if guessed else None
    original = band_composition.ChargeBalance._can_compile
    try:
        if not compiled:
            band_composition.ChargeBalance._can_compile = lambda self: False  # type: ignore[method-assign]
        with np.errstate(all="ignore"):
            return explicit_transport._fast_potentials_uncached(
                ExplicitBands(config, doping, None, band_offset_slope_ev_per_k=slope),
                masses,
                valleys,
                edges,
                TEMPERATURES,
                guess,
            )
    except Exception as error:
        return type(error).__name__
    finally:
        band_composition.ChargeBalance._can_compile = original  # type: ignore[method-assign]


def _same(first: object, second: object) -> bool:
    if isinstance(first, str) or isinstance(second, str):
        return first == second
    assert isinstance(first, tuple) and isinstance(second, tuple)
    return all(np.array_equal(a, b, equal_nan=True) for a, b in zip(first, second, strict=True))


def test_the_compiled_loop_gives_the_numpy_roots_of_random_band_pairs() -> None:
    different = [case for case in _cases(300) if not _same(_roots(case, True), _roots(case, False))]

    assert different == []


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
def test_a_division_by_zero_gives_what_numpy_gives(kernel: object) -> None:
    # numba's default raises ZeroDivisionError where numpy gives inf or NaN, which changed fits.
    assert kernel.targetoptions["error_model"] == "numpy"  # type: ignore[attr-defined]

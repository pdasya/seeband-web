"""Explicit DPB μ(T) solved at every temperature at once gives the one-at-a-time bits."""

import warnings

import numpy as np
import pytest
from seeband_core import explicit_transport as et
from seeband_core.model_interface import ExplicitBands


def _outcome(solve, *args):
    try:
        return "ok", tuple(np.asarray(a) for a in solve(*args))
    except Exception as error:
        return "error", (type(error), str(error), error.args)


def _same(first, second, bits: bool = True) -> bool:
    if first[0] != second[0]:
        return False
    if first[0] == "error":
        return bool(first[1] == second[1])
    return all(
        a.shape == b.shape
        and a.dtype == b.dtype
        and (a.tobytes() == b.tobytes() if bits else np.allclose(a, b, rtol=1e-10, atol=0.0))
        for a, b in zip(first[1], second[1], strict=True)
    )


def _cases(seed: int, count: int, extreme: bool):
    rng = np.random.default_rng(seed)
    for trial in range(count):
        configuration = ("vb_vb", "vb_cb", "cb_cb")[trial % 3]
        span = (1e-12, 1e6) if extreme else (0.01, 20.0)
        masses = np.exp(rng.uniform(np.log(span[0]), np.log(span[1]), 2))
        valleys = rng.integers(1, 7, 2).astype(float)
        offset = rng.choice(
            [0.0, rng.uniform(-3e6 if extreme else -3000, 3e6 if extreme else 3000), -2.0, 1e-9]
        )
        sign = {"vb_vb": -1, "cb_cb": 1, "vb_cb": rng.choice([-1, 0, 1])}[configuration]
        density = sign * 10 ** rng.uniform(-60, 90) if extreme else sign * 10 ** rng.uniform(14, 28)
        if extreme:
            temperatures = np.sort(10 ** rng.uniform(-4, 7, rng.integers(1, 30)))
        else:
            temperatures = np.sort(rng.uniform(1.0, 1200.0, rng.integers(1, 30)))
        yield (
            ExplicitBands(configuration, float(density)),
            masses,
            valleys,
            np.array([0.0, offset]),
            temperatures,
        )


@pytest.mark.parametrize("extreme", [False, True])
def test_lanes_give_the_one_at_a_time_roots_and_errors_to_the_bit(extreme, numpy_is_libm):
    # The lanes take compiled integrals with libm's exp and pow, one at a time numpy's: on x86-64
    # with AVX-512 these differ in the last bit, and the roots then agree to 1e-10, not bit for bit.
    failures = 0
    for case in _cases(11 if extreme else 5, 90, extreme):
        alone = _outcome(et._solve_potentials_one, *case)
        together = _outcome(et._solve_potentials, *case)
        assert _same(alone, together, numpy_is_libm), case
        failures += alone[0] == "error"
    if extreme:
        # The extreme inputs must reach the errors, or the comparison does not test them.
        assert failures > 0


def test_a_caller_that_traps_floating_point_errors_gets_the_one_at_a_time_solve(monkeypatch):
    calls = []
    one = et._solve_potentials_one

    def counted(*args):
        calls.append(1)
        return one(*args)

    monkeypatch.setattr(et, "_solve_potentials_one", counted)
    case = next(_cases(5, 1, False))
    with np.errstate(over="raise"):
        _outcome(et._solve_potentials, *case)
    assert calls
    calls.clear()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _outcome(et._solve_potentials, *case)
    assert calls
    calls.clear()
    _outcome(et._solve_potentials, *case)
    assert not calls


def test_an_overflowing_bracket_raises_what_the_one_at_a_time_solve_raises():
    case = (ExplicitBands("vb_cb", 1e20), np.array([1.0, 1.0]), np.ones(2), np.array([0.0, 1e300]))
    temperatures = np.array([10.0, 300.0])
    alone = _outcome(et._solve_potentials_one, *case, temperatures)
    together = _outcome(et._solve_potentials, *case, temperatures)
    assert _same(alone, together)

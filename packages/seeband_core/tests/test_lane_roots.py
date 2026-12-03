"""Brent's method on many brackets at once takes brentq's steps, to the last bit."""

import math

import numpy as np
import pytest
from scipy.optimize import brentq
from seeband_core.lane_roots import brentq_lanes

RNG = np.random.default_rng(7)
COUNT = 400
CENTERS = RNG.normal(0, 3, COUNT)
SLOPES = RNG.uniform(0.01, 50, COUNT)
KINDS = RNG.integers(0, 4, COUNT)
LOWER = CENTERS - RNG.uniform(0.1, 40, COUNT)
UPPER = CENTERS + RNG.uniform(0.1, 40, COUNT)


def scalar(x: float, lane: int) -> float:
    # Smooth, flat, cusped and wiggly roots exercise interpolation, extrapolation and bisection.
    shifted = x - CENTERS[lane]
    if KINDS[lane] == 0:
        return math.tanh(SLOPES[lane] * shifted)
    if KINDS[lane] == 1:
        return SLOPES[lane] * shifted**3 + 1e-3 * shifted
    if KINDS[lane] == 2:
        return math.copysign(abs(shifted) ** 0.3, shifted)
    return math.atan(SLOPES[lane] * shifted) + 0.1 * math.sin(5 * x)


def lanes_function(x: np.ndarray, lanes: np.ndarray) -> np.ndarray:
    return np.array([scalar(float(value), int(lane)) for value, lane in zip(x, lanes, strict=True)])


@pytest.mark.parametrize(
    ("xtol", "rtol", "maxiter"),
    [
        (np.nextafter(0.0, 1.0), 4 * np.finfo(float).eps, 256),
        (2e-12, 8.9e-16, 100),
        (1e-3, 1e-3, 5),
    ],
)
def test_each_root_is_brentqs_to_the_bit(xtol, rtol, maxiter):
    lanes = np.arange(COUNT)
    lower, upper = lanes_function(LOWER, lanes), lanes_function(UPPER, lanes)
    found = brentq_lanes(
        lanes_function,
        LOWER,
        UPPER,
        lower,
        upper,
        lanes=lanes,
        xtol=xtol,
        rtol=rtol,
        maxiter=maxiter,
    )
    for lane in lanes:
        try:
            root = brentq(
                scalar,
                LOWER[lane],
                UPPER[lane],
                args=(lane,),
                xtol=xtol,
                rtol=rtol,
                maxiter=maxiter,
            )
        except RuntimeError:
            assert found.failure[lane] == "maxiter"
            continue
        assert found.failure[lane] == ""
        assert np.float64(root).tobytes() == found.root[lane].tobytes()


def test_a_lane_whose_function_fails_stops_alone():
    def failing(x: np.ndarray, lanes: np.ndarray) -> np.ndarray:
        values = x - 1.0
        return np.where(lanes == 1, np.nan, values)

    found = brentq_lanes(
        failing,
        np.zeros(3),
        np.full(3, 3.0),
        np.full(3, -1.0),
        np.full(3, 2.0),
        lanes=np.arange(3),
        xtol=1e-12,
        rtol=4 * np.finfo(float).eps,
        maxiter=100,
    )
    assert list(found.failure) == ["", "nan", ""]
    np.testing.assert_allclose(found.root[[0, 2]], 1.0, rtol=0, atol=1e-12)


def test_an_end_at_a_root_is_the_root():
    found = brentq_lanes(
        lambda x, lanes: x,
        np.array([0.0, -1.0]),
        np.array([1.0, 0.0]),
        np.array([0.0, -1.0]),
        np.array([1.0, 0.0]),
        lanes=np.arange(2),
        xtol=1e-12,
        rtol=4 * np.finfo(float).eps,
        maxiter=100,
    )
    assert list(found.root) == [0.0, 0.0]
    assert list(found.failure) == ["", ""]


def test_nan_at_an_end_and_one_sign_fail_as_brentq_raises():
    found = brentq_lanes(
        lambda x, lanes: x,
        np.array([-1.0, 1.0, -0.0]),
        np.array([1.0, 2.0, 1.0]),
        np.array([np.nan, 1.0, -0.0]),
        np.array([1.0, 2.0, 1.0]),
        lanes=np.arange(3),
        xtol=1e-12,
        rtol=4 * np.finfo(float).eps,
        maxiter=100,
    )
    assert list(found.failure) == ["nan", "sign", ""]
    assert found.root[2].tobytes() == np.float64(-0.0).tobytes()


def test_failures_carry_brentqs_exceptions():
    def step(x: float) -> float:
        return math.nan if x > 0.5 else x - 0.7

    def cusp(x: float) -> float:
        return math.copysign(abs(x - 0.3) ** 0.2, x - 0.3)

    for scalar_f, maxiter in ((step, 100), (cusp, 3), (lambda x: x * x + 1, 100)):
        with pytest.raises((ValueError, RuntimeError)) as caught:
            brentq(scalar_f, 0.0, 1.0, maxiter=maxiter)
        found = brentq_lanes(
            lambda x, lanes, f=scalar_f: np.array([f(float(value)) for value in x]),
            np.array([0.0]),
            np.array([1.0]),
            np.array([scalar_f(0.0)]),
            np.array([scalar_f(1.0)]),
            lanes=np.arange(1),
            xtol=2e-12,
            rtol=8.881784197001252e-16,
            maxiter=maxiter,
        )
        error = found.error(0)
        assert type(error) is type(caught.value)
        assert str(error) == str(caught.value)

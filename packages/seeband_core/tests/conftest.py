"""Extended cases are long regressions: skipped by default, run with `-m extended` or by name."""

from pathlib import Path

import pytest


def _named(config: pytest.Config) -> list[str]:
    """Node ids given on the command line, relative to the root like `item.nodeid`."""
    named = []
    for argument in config.args:
        path, separator, rest = argument.partition("::")
        if not separator:
            continue
        try:
            relative = Path(path).resolve().relative_to(config.rootpath).as_posix()
        except ValueError:
            relative = path
        named.append(f"{relative}::{rest}")
    return named


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.option.markexpr:  # -m decides on its own, `-m extended` included
        return
    named = _named(config)
    skip = pytest.mark.skip(reason="extended regression: run with -m extended or name the test")
    for item in items:
        if item.get_closest_marker("extended") is None:
            continue
        if any(item.nodeid == n or item.nodeid.startswith((f"{n}[", f"{n}::")) for n in named):
            continue
        item.add_marker(skip)


@pytest.fixture(autouse=True)
def short_range_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """The range check of a DPB fit is tested in test_band_2_range; whole it triples the time."""
    monkeypatch.setattr("seeband_core.band_2_range.MAX_FITS", 20)


@pytest.fixture(scope="session")
def numpy_is_libm() -> bool:
    """Whether numpy's array exp, log, log1p and pow give libm's bits, as compiled loops do.

    True on macOS and Linux arm64; false on x86-64 with AVX-512, where numpy has SIMD versions
    that differ in the last bit. Bit-for-bit comparisons of compiled and numpy code hold only here.
    """
    import math

    import numpy as np

    values = np.random.default_rng(1).uniform(-700.0, 700.0, 20000)
    positive = np.abs(values) / 7 + 1e-3
    return all(
        np.array_equal(numpy_f(x), np.array([libm_f(v) for v in x]))
        for numpy_f, libm_f, x in [
            (np.exp, math.exp, values),
            (np.log, math.log, positive),
            (np.log1p, math.log1p, positive),
            (lambda x: x**-2.0, lambda v: v**-2.0, positive),
            (lambda x: x**1.5, lambda v: v**1.5, positive),
        ]
    )

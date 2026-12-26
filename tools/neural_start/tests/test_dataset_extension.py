"""A set extended from N to M structures equals one generated with M at once (pilot 3 plan:
3M now, 5M later without regenerating the first 3M)."""

import numpy as np
import pytest
from neural_start.generate import generate, load


def test_extended_set_equals_a_set_made_at_once(tmp_path) -> None:
    whole = generate(tmp_path / "whole", 60, 7, 1, progress=False)
    generate(tmp_path / "grown", 35, 7, 1, progress=False)
    grown = generate(tmp_path / "grown", 60, 7, 1, progress=False)
    assert grown["count"] == 60 and grown["extended_from"] == [35]
    a, b = load(tmp_path / "whole"), load(tmp_path / "grown")
    assert set(a) == set(b) and whole["count"] == 60
    for key in a:
        if "seconds" in key:
            continue
        assert np.array_equal(a[key], b[key], equal_nan=a[key].dtype.kind == "f"), key


def test_a_set_is_never_shrunk_or_mixed(tmp_path) -> None:
    generate(tmp_path / "s", 30, 7, 1, progress=False)
    with pytest.raises(SystemExit):
        generate(tmp_path / "s", 20, 7, 1, progress=False)
    with pytest.raises(SystemExit):
        generate(tmp_path / "s", 40, 8, 1, progress=False)

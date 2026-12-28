"""Fast checks of the neural-start generator; the full self-checks run with `neural_start check`."""

from pathlib import Path

import numpy as np
from neural_start import checks
from neural_start.generate import generate, load
from neural_start.report import build_report


def test_structures_are_reproducible() -> None:
    assert checks.check_determinism().passed


def test_compensation_round_trip_is_exact() -> None:
    assert checks.check_compensation().passed


def test_one_failing_point_masks_only_that_point() -> None:
    assert checks.check_failing_point().passed


def test_weak_hall_is_kept() -> None:
    assert checks.check_weak_hall().passed


def test_labels_round_trip() -> None:
    assert checks.check_labels(count=30).passed


def test_generator_matches_fit_model() -> None:
    assert checks.check_fast_model(count=6).passed


def test_dataset_does_not_depend_on_process_count(tmp_path: Path) -> None:
    generate(tmp_path / "one", 12, 3, 1, progress=False)
    generate(tmp_path / "two", 12, 3, 2, progress=False)
    a, b = load(tmp_path / "one"), load(tmp_path / "two")
    for key in a:
        if key != "structure_seconds":
            assert np.array_equal(a[key], b[key], equal_nan=a[key].dtype.kind == "f"), key
    assert "Structure status" in build_report(tmp_path / "one")


def test_net_targets_map_back_to_app_parameters(tmp_path: Path) -> None:
    """Targets of the true structure -> app parameters give back its E_F(0), offset and ratio."""
    from neural_start.features import build_examples
    from neural_start.fitcheck import physical_values
    from neural_start.pilot import _windows_for_fits

    generate(tmp_path / "d", 40, 4, 1, progress=False)
    data = load(tmp_path / "d")
    for variant in ("a", "b"):
        ex = build_examples(data, variant)
        index = np.arange(len(ex.structure))
        windows = _windows_for_fits(data, ex, index, ex.points)
        for w, e in zip(windows, index, strict=True):
            values = physical_values(
                w, ex.targets[e], bool(ex.zero_density[e] == 1), bool(ex.zero_gap[e] == 1), variant
            )
            assert values is not None
            assert abs(values["band_offset_k"] - w.truth["band_offset_k"]) < 1e-6
            assert abs(np.log(values["mass_ratio"] / w.truth["mass_ratio"])) < 1e-9
            assert abs(values["fermi_energy"] - w.truth["fermi_energy"]) < 1e-3

"""The KPB and TPB generators against the site's fit model and an independent calculation."""

from pathlib import Path

import numpy as np
import pytest
from neural_start import composition_checks, composition_gen, kpb, kpb_features, tpb, tpb_features
from neural_start.boltzmann import Transport
from neural_start.composition_checks import cells, check_site_model
from neural_start.composition_gen import ConfigurationError, fermi_energy_for, simulate_window
from neural_start.features import GLOBAL_NAMES
from neural_start.generate import STATUS, generate, load, structure_rng
from neural_start.simulate import MIN_POINTS, OK
from seeband_core.band_composition import composition_curves

MODULES = {"kpb": kpb, "tpb": tpb}


@pytest.mark.parametrize("model", MODULES)
def test_curves_are_the_sites_for_every_law_and_mode(model: str) -> None:
    result = check_site_model(model)
    assert result.passed, result.details


@pytest.mark.parametrize("model", MODULES)
def test_the_site_check_catches_seebeck_in_the_s_only_mode(
    model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S computed without boundaries, weights and crossovers."""

    def old(s, quantity, t):
        mode = "s" if quantity == "seebeck" else s.core_mode
        curves = composition_curves(s.composition(), t, s.scattering, mode, s.amplitude)
        return np.asarray(curves[composition_gen._CURVE[quantity]], dtype=float)

    monkeypatch.setattr(composition_gen, "_call", old)
    worst = check_site_model(model).details["worst"]
    wrong = {tuple(key.split()[:2]) for key, ratio in worst.items() if ratio > 1.0}
    expected = {
        (law, mode)
        for law, mode in cells(model)
        if mode != f"{model}_s" and (law.endswith("GB") or law == "acPhDis")
    }
    assert wrong == expected


@pytest.mark.parametrize("model", MODULES)
def test_curves_follow_the_boltzmann_equation(model: str) -> None:
    """Two structures of every law and mode, three temperatures of each quantity."""
    left = dict.fromkeys(cells(model), 2)
    for i in range(1000):
        s = MODULES[model].draw_structure(structure_rng(5, i))
        cell = (s.scattering, s.mode)
        if not left[cell]:
            continue
        try:
            s.fermi_energy_k = fermi_energy_for(s)
        except ConfigurationError:
            continue
        results = simulate_window(s, s.windows[0].temperatures)
        if any((r.reason == OK).sum() < 3 for r in results.values()):
            continue
        left[cell] -= 1
        for q, r in results.items():
            ok = np.flatnonzero(r.reason == OK)
            for k in ok[[0, ok.size // 2, -1]]:
                got = Transport(s).curves(float(r.temperature_k[k]))[q]
                absolute = 1e-9 if q == "seebeck" else 0.0
                assert r.value[k] == pytest.approx(got, rel=1e-5, abs=absolute), (i, *cell, q)
        if not any(left.values()):
            return
    raise AssertionError(f"not covered: {left}")


@pytest.mark.parametrize("model", MODULES)
def test_a_window_keeps_the_mode_its_curves_were_computed_in(model: str, tmp_path: Path) -> None:
    """A window that lost ρ would be read as S-only although its S has weights and its R_H is
    there; the first 60 structures of this seed hold such windows."""
    generate(tmp_path, 60, 31, 2, progress=False, model=model)
    data = load(tmp_path)
    features = {"kpb": kpb_features.kpb_examples, "tpb": tpb_features.tpb_examples}[model](data)
    drawn = data["structure_mode"].astype(int)[
        np.searchsorted(data["structure_index"], features.structure)
    ]
    s_only = features.mode == 0
    assert (s_only == (drawn == 0)).all()
    assert not features.globals_[s_only, GLOBAL_NAMES.index("has_hall")].any()
    assert (features.points[~s_only, 1, :, 2].sum(axis=1) >= MIN_POINTS).all()
    asked = data["structure_mode"][data["window_structure"]] != 0
    assert (data["window_usable"][asked] == 0).any()


def test_ionized_weights_are_drawn_inside_the_bounds() -> None:
    seen = 0
    for i in range(400):
        s = tpb.draw_structure(structure_rng(31, i))
        if s.scattering != "ionized" or s.mode == "tpb_s":
            continue
        bounds = tpb.mode_bounds(s.mode, s.scattering)
        for k in (1, 2):
            b = bounds[f"b{k + 1}.weight"]
            assert b.lower < s.weights[k] < b.upper
            spread = np.log(s.weights[k] / s.ratios[k] ** 2)
            assert abs(spread) < 5 * tpb.IONIZED_LOG_SPREAD
        seen += 1
    assert seen > 20


@pytest.mark.parametrize("model", MODULES)
def test_exact_compensation_keeps_both_types_of_band_1(model: str) -> None:
    """At n = p the boundary belongs to band 1's carriers, whichever type they are."""
    kept = {"cb": 0, "vb": 0}
    for i in range(1500):
        s = MODULES[model].draw_structure(structure_rng(31, i))
        if s.density != 0 or not s.scattering.endswith("GB"):
            continue
        s.fermi_energy_k = fermi_energy_for(s)
        assert composition_gen._boundary_side(s) == "", i
        kept[s.types[0]] += 1
    assert min(kept.values()) > 0


def test_a_boundary_on_the_side_of_rounding_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    index = next(
        i
        for i in range(1500)
        if (s := kpb.draw_structure(structure_rng(31, i))).density == 0
        and s.scattering.endswith("GB")
        and s.types[0] == "cb"
    )
    assert STATUS[int(_status(index))] != "outside_bounds"
    fermi_energy = fermi_energy_for(kpb.draw_structure(structure_rng(31, index)))
    monkeypatch.setattr(composition_gen, "zero_temperature_excess", lambda _: -1.0)
    monkeypatch.setattr(composition_gen, "fermi_energy_for", lambda _: fermi_energy)
    assert STATUS[int(_status(index))] == "outside_bounds"


def _status(index: int) -> float:
    return kpb.generate_one(31, index).structure["status"]


@pytest.mark.parametrize("model", MODULES)
def test_the_site_check_needs_every_quantity_of_a_mode(
    model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def seebeck_only(s, t):
        return {q: r for q, r in simulate_window(s, t).items() if q == "seebeck"}

    monkeypatch.setattr(composition_checks, "simulate_window", seebeck_only)
    result = check_site_model(model, per_cell=1)
    assert not result.passed
    assert set(result.details["missing"]) == {
        f"{law} {mode}" for law, mode in cells(model) if mode != f"{model}_s"
    }

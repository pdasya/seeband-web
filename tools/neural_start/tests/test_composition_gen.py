"""The KPB and TPB generators against the site's fit model and an independent calculation."""

import numpy as np
import pytest
from neural_start import composition_gen, kpb, tpb
from neural_start.boltzmann import Transport
from neural_start.composition_checks import cells, check_site_model
from neural_start.composition_gen import ConfigurationError, fermi_energy_for, simulate_window
from neural_start.generate import structure_rng
from neural_start.simulate import OK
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
    """The error of generator 0.2.0: S without boundaries, weights and crossovers."""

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

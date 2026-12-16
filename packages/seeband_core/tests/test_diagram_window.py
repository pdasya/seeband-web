"""The band diagram's window (`diagram_window`): masses show, energies stay in view."""

import numpy as np
import pytest
from seeband_core import diagram_window as w
from seeband_core.model_catalog import registry
from seeband_core.model_interface import BandDiagramRequest, BandStructure, ExplicitBands

EV = w.MIN_MARGIN_K / 0.1


def test_the_window_keeps_the_gap_a_third_of_the_height() -> None:
    assert w.energy_window_k([0.0, 0.3 * EV, -0.05 * EV]) == pytest.approx([-0.40 * EV, 0.65 * EV])


def test_a_narrow_gap_gets_at_least_a_tenth_of_an_ev_each_side() -> None:
    assert w.energy_window_k([0.0, 0.02 * EV]) == pytest.approx([-0.1 * EV, 0.12 * EV])


def test_the_window_stays_within_minus_5_to_10_ev() -> None:
    assert w.energy_window_k([0.0, 8.0 * EV]) == pytest.approx([-5.0 * EV, 10.0 * EV])


def test_the_reference_mass_is_the_electron_mass_unless_every_band_is_light() -> None:
    assert w.reference_mass_me([0.5, -2.0]) == 1.0
    assert w.reference_mass_me([0.05, 0.06]) == pytest.approx(0.2)
    assert w.reference_mass_me([0.0, float("nan")]) == 1.0


def _explicit(m1: float, ratio: float = 2.0) -> dict[str, np.ndarray]:
    parameters = {
        "mass_ratio": ratio,
        "band_offset_k": 1500.0,
        "fermi_energy": -300.0,
        "m1": m1,
    }
    result = registry.get("dpb").band_diagram(
        BandDiagramRequest(
            "dpb_s",
            parameters,
            explicit_bands=ExplicitBands("vb_cb"),
        )
    )
    assert result.energy_window_k == pytest.approx([-2100.0, 3300.0])
    return {"k": result.wavevector_nm_inv, **result.curves}


def test_m1_changes_how_steep_both_dpb_bands_look() -> None:
    # Before, k followed the heaviest band, so doubling m₁ (and m₂ with it) left the picture as
    # it was. Now the same k axis serves both, and both bands are half as steep.
    light, heavy = _explicit(1.0), _explicit(2.0)
    np.testing.assert_array_equal(light["k"], heavy["k"])
    np.testing.assert_allclose(heavy["band_1_energy_k"], light["band_1_energy_k"] / 2)
    np.testing.assert_allclose(
        heavy["band_2_energy_k"] - 1500.0, (light["band_2_energy_k"] - 1500.0) / 2
    )


def test_the_mass_ratio_moves_band_2_alone() -> None:
    before, after = _explicit(1.0, 2.0), _explicit(1.0, 4.0)
    np.testing.assert_array_equal(before["band_1_energy_k"], after["band_1_energy_k"])
    np.testing.assert_allclose(
        after["band_2_energy_k"] - 1500.0, (before["band_2_energy_k"] - 1500.0) / 2
    )


def test_three_bands_share_the_window_and_each_mass_shows() -> None:
    model = registry.get("tpb")
    structure = BandStructure(("vb", "cb", "vb"), (1, 1, 1))
    parameters = {
        "fermi_energy": -200.0,
        "b2.edge_offset_k": 1500.0,
        "b3.edge_offset_k": -400.0,
        "b1.mass_me": 1.0,
        "b2.mass_ratio": 0.7,
        "b3.mass_ratio": 1.5,
        "b2.weight": 1.0,
        "b3.weight": 1.0,
        "A": 5e4,
        "F": 200.0,
        "b1.crossover_ratio": 0.0,
        "b2.crossover_ratio": 0.1,
        "b3.crossover_ratio": 1.0,
    }

    def draw(**changes: float):
        return model.band_diagram(
            BandDiagramRequest("tpb_s_rho_rh", parameters | changes, band_structure=structure)
        )

    base, heavier = draw(), draw(**{"b1.mass_me": 2.0})
    assert base.energy_window_k == pytest.approx([-2300.0, 3400.0])
    np.testing.assert_array_equal(base.wavevector_nm_inv, heavier.wavevector_nm_inv)
    np.testing.assert_allclose(
        heavier.curves["band_1_energy_k"], base.curves["band_1_energy_k"] / 2
    )

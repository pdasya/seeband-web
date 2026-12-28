"""Start values from the data (`smart_start`): carrier type from S, then a short pre-fit."""

import dataclasses

import numpy as np
import pytest
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.smart_start import (
    PLACEMENT_K,
    PREFIT_POINTS,
    _thinned,
    carrier_type_of,
    placed_start,
    smart_start,
)

T = np.linspace(300.0, 700.0, 17)
SPB_TRUTH = {"band_mass": 1.5, "fermi_energy": 300.0, "A": 2e4, "C": 100.0, "F": 4000.0}
SPB_BOUNDS = {
    "band_mass": Bounds(-100.0, 100.0),
    "fermi_energy": Bounds(-34813.0, 34813.0),
    "A": Bounds(0.1, 1e7),
}


def _spb_request(truth: dict, start: dict, mode: str = "spb_s_rho_rh") -> FitRequest:
    curves = (
        registry.get("spb")
        .calculate(CurveRequest(mode, truth, float(T[0]), float(T[-1]), len(T), "acPh"))
        .curves
    )
    quantities = {"spb_s": ("seebeck",), "spb_s_rho_rh": ("seebeck", "resistivity", "hall")}[mode]
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in quantities}
    bounds = SPB_BOUNDS if mode != "spb_s" else {"fermi_energy": SPB_BOUNDS["fermi_energy"]}
    return FitRequest(mode, data, start, bounds, "acPh", algorithm="fit-engine-v1")


def _seebeck(values: list[float]) -> FitRequest:
    t = np.linspace(300.0, 300.0 + 50.0 * (len(values) - 1), len(values))
    return FitRequest("spb_s", {"seebeck": Measurement(t, np.array(values))}, {"band_mass": 1.01})


def test_carrier_type_comes_from_the_coolest_lobe_of_s() -> None:
    assert carrier_type_of(_seebeck([-80e-6, -100e-6, -120e-6, -130e-6, -125e-6])) == ("n", True)
    assert carrier_type_of(_seebeck([90e-6, 120e-6, 140e-6, 100e-6, -20e-6, -60e-6])) == (
        "p",
        True,
    )


def test_carrier_type_chosen_by_the_user_wins_over_s() -> None:
    request = dataclasses.replace(
        _seebeck([-80e-6, -100e-6, -120e-6, -130e-6, -125e-6]),
        explicit_bands=ExplicitBands("vb_cb", carrier_type="p"),
    )
    assert carrier_type_of(request) == ("p", False)


def test_too_few_points_of_one_sign_still_give_that_sign() -> None:
    assert carrier_type_of(_seebeck([-80e-6, -100e-6, -120e-6])) == ("n", True)
    assert carrier_type_of(_seebeck([80e-6, -100e-6, 120e-6])) == (None, False)


def test_interpolated_s_gives_no_carrier_type() -> None:
    request = dataclasses.replace(
        _seebeck([-80e-6, -100e-6, -120e-6, -130e-6, -125e-6]), measured_points={"seebeck": 2}
    )
    assert carrier_type_of(request) == (None, False)


def test_one_band_mass_and_fermi_energy_take_the_sign_of_the_carrier_type_unless_held() -> None:
    request = _seebeck([-80e-6, -100e-6, -120e-6, -130e-6])
    assert placed_start(request, "n")["band_mass"] == pytest.approx(1.01)
    assert placed_start(request, "p")["band_mass"] == pytest.approx(-1.01)
    flipped = dataclasses.replace(request, start={"band_mass": 1.01, "fermi_energy": 100.0})
    assert placed_start(flipped, "p") == {"band_mass": -1.01, "fermi_energy": -100.0}
    held = dataclasses.replace(request, held=frozenset({"band_mass"}))
    assert placed_start(held, "p")["band_mass"] == pytest.approx(1.01)


def test_a_held_one_band_value_of_the_other_sign_keeps_the_whole_start() -> None:
    # A mass and E_F of opposite signs have no μ root, so neither turns alone.
    request = dataclasses.replace(
        _seebeck([80e-6, 100e-6, 120e-6, 130e-6]),
        start={"band_mass": 1.01, "fermi_energy": 100.0},
        held=frozenset({"fermi_energy"}),
    )
    assert placed_start(request, "p") == {"band_mass": 1.01, "fermi_energy": 100.0}


@pytest.mark.parametrize(
    ("configuration", "carrier", "fermi_energy"),
    [
        ("vb_cb", "n", 1000.0 + PLACEMENT_K),
        ("vb_cb", "p", -PLACEMENT_K),
        # Already below both VB edges, so p-type as it is: it stays.
        ("vb_vb", "p", -100.0),
        ("cb_cb", "n", PLACEMENT_K),
        # No band of that type: E_F stays, so the fit shows the mismatch.
        ("cb_cb", "p", -100.0),
    ],
)
def test_fermi_energy_goes_inside_the_innermost_band_of_the_carrier_type(
    configuration: str, carrier: str, fermi_energy: float
) -> None:
    request = FitRequest(
        "dpb_s",
        {},
        {"mass_ratio": 1.0, "band_offset_k": 1000.0, "fermi_energy": -100.0, "m1": 1.0},
        explicit_bands=ExplicitBands(configuration),  # type: ignore[arg-type]
    )
    assert placed_start(request, carrier)["fermi_energy"] == pytest.approx(fermi_energy)  # type: ignore[arg-type]


def test_fermi_energy_above_the_vbs_moves_inside_the_highest() -> None:
    request = FitRequest(
        "dpb_s",
        {},
        {"mass_ratio": 1.0, "band_offset_k": 1000.0, "fermi_energy": 1500.0, "m1": 1.0},
        explicit_bands=ExplicitBands("vb_vb"),
    )
    assert placed_start(request, "p")["fermi_energy"] == pytest.approx(1000.0 - PLACEMENT_K)


def test_a_placed_fermi_energy_stays_inside_its_bounds() -> None:
    request = FitRequest(
        "dpb_s",
        {},
        {"mass_ratio": 1.0, "band_offset_k": 1000.0, "fermi_energy": -100.0, "m1": 1.0},
        bounds={"fermi_energy": Bounds(-200.0, 1050.0)},
        explicit_bands=ExplicitBands("vb_cb"),
    )
    assert placed_start(request, "n")["fermi_energy"] == 1050.0


@pytest.mark.parametrize("offset", [-2000.0, -300.0])
def test_overlapping_bands_place_fermi_energy_on_the_side_of_the_carrier_type(
    offset: float,
) -> None:
    # The CB edge lies below the VB edge (0 K): only above both are all carriers electrons at
    # T = 0, and only below both all holes.
    request = FitRequest(
        "dpb_s",
        {},
        {"mass_ratio": 1.0, "band_offset_k": offset, "fermi_energy": -50.0, "m1": 1.0},
        explicit_bands=ExplicitBands("vb_cb"),
    )
    assert placed_start(request, "n")["fermi_energy"] == pytest.approx(PLACEMENT_K)
    assert placed_start(request, "p")["fermi_energy"] == pytest.approx(offset - PLACEMENT_K)


def test_three_bands_place_fermi_energy_by_their_types() -> None:
    request = FitRequest(
        "tpb_s",
        {},
        {"fermi_energy": 100.0, "b2.edge_offset_k": 500.0, "b3.edge_offset_k": -500.0},
        band_structure=BandStructure(("vb", "cb", "vb"), (1, 1, 1)),
    )
    assert placed_start(request, "n")["fermi_energy"] == pytest.approx(500.0 + PLACEMENT_K)
    assert placed_start(request, "p")["fermi_energy"] == pytest.approx(-PLACEMENT_K)


def test_thinning_keeps_the_ends_and_spreads_the_rest() -> None:
    thin = _thinned(Measurement(T[::-1], T[::-1] * 2.0), PREFIT_POINTS)
    assert thin.temperature_k.tolist() == [300.0, 400.0, 500.0, 600.0, 700.0]
    assert thin.values.tolist() == [600.0, 800.0, 1000.0, 1200.0, 1400.0]


DEFAULT_START = {**SPB_TRUTH, "band_mass": 1.0, "fermi_energy": 100.0, "A": 4e4}


def test_a_p_type_sample_from_the_default_n_type_start_lands_near_the_data() -> None:
    truth = SPB_TRUTH | {"band_mass": -1.5, "fermi_energy": -300.0}
    request = _spb_request(truth, DEFAULT_START)
    found = smart_start("spb", request)
    assert found.carrier_type == "p" and found.carrier_type_from_s
    assert found.values["band_mass"] < 0
    assert found.source == "prefit"
    assert found.chi2 is not None and found.chi2_given is not None
    assert found.chi2 < 1e-2 * found.chi2_given
    assert found.values["fermi_energy"] == pytest.approx(truth["fermi_energy"], rel=0.05)


def test_a_start_with_no_curve_still_gets_one() -> None:
    # A VB with E_F above its edge holds no carriers: the start it was given has no curve.
    request = _spb_request(SPB_TRUTH, DEFAULT_START | {"band_mass": -1.0})
    found = smart_start("spb", request)
    assert found.chi2_given is None
    assert found.chi2 is not None and found.values["band_mass"] > 0


def test_the_answer_is_never_worse_than_the_start_it_was_given() -> None:
    request = _spb_request(SPB_TRUTH, dict(SPB_TRUTH))
    found = smart_start("spb", request)
    assert found.chi2 is not None and found.chi2_given is not None
    assert found.chi2 <= found.chi2_given


def test_held_values_stay() -> None:
    request = dataclasses.replace(_spb_request(SPB_TRUTH, DEFAULT_START), held=frozenset({"A"}))
    found = smart_start("spb", request)
    assert found.values["A"] == 4e4


def test_hall_sign_against_the_carrier_type_is_a_conflict() -> None:
    from seeband_core.smart_start import hall_sign_conflict

    positive = Measurement(T, 1e-7 + 1e-10 * np.arange(T.size))
    assert hall_sign_conflict("n", positive)
    assert not hall_sign_conflict("p", positive)
    assert not hall_sign_conflict(None, positive)
    assert not hall_sign_conflict("n", None)


def test_only_bands_of_one_type_are_asked_about_the_hall_sign() -> None:
    from seeband_core.smart_start import _one_type

    start = {"mass_ratio": 1.0, "band_offset_k": 1000.0, "fermi_energy": -100.0, "m1": 1.0}
    one_band = _seebeck([-80e-6, -100e-6, -120e-6])
    assert _one_type(one_band, one_band.start)
    for configuration, expected in (("vb_vb", True), ("cb_cb", True), ("vb_cb", False)):
        request = FitRequest(
            "dpb_s",
            {},
            start,
            explicit_bands=ExplicitBands(configuration),  # type: ignore[arg-type]
        )
        # A VB and a CB can give S and R_H opposite signs, so that is no conflict.
        assert _one_type(request, start) is expected

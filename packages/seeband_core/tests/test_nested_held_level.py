"""Nested fits with the filling level held: fitted without the grid, which would move the level."""

import dataclasses

import numpy as np
import pytest
from seeband_core.band_models import DpbModel
from seeband_core.kane_parabolic_model import KaneParabolicModel
from seeband_core.model_interface import (
    BandStructure,
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    FitStopped,
    Measurement,
)
from seeband_core.nested_grid import K_PER_EV
from seeband_core.three_band_model import ThreeBandModel

T = np.linspace(300.0, 700.0, 9)
CURVES = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
LEVEL = Bounds(-3 * K_PER_EV, 3 * K_PER_EV)
RATIO = Bounds(0.01, 100.0)
WEIGHT = Bounds(0.1, 10.0)
DPB_BOUNDS = {
    "fermi_energy": LEVEL,
    "mu_300_k": LEVEL,
    "band_offset_k": LEVEL,
    "mass_ratio": RATIO,
    "m1": RATIO,
    "A": Bounds(0.1, 1e7),
    "B": WEIGHT,
}


def _fit_request(model, mode, truth, start, bounds, held, bands, noise=0.0) -> FitRequest:
    """A nested request on curves of `truth` with a relative `noise`, a stated error per quantity,
    two starts and no wall-clock limit."""
    curves = model.calculate(
        CurveRequest(mode, truth, float(T[0]), float(T[-1]), len(T), "acPh", **bands)
    ).curves
    quantities = ["seebeck", "resistivity", *(["hall"] if mode.endswith("_rh") else [])]
    rng = np.random.default_rng(1)
    values = {q: curves[CURVES[q]] * rng.normal(1.0, noise, len(T)) for q in quantities}
    return FitRequest(
        mode,
        {q: Measurement(T, y) for q, y in values.items()},
        start,
        {name: bounds[name] for name in bounds if name in start and name not in held},
        "acPh",
        held=frozenset(held),
        algorithm="fit-engine-v1",
        error_scales={q: 0.02 * float(np.max(np.abs(y))) for q, y in values.items()},
        starts=2,
        seed=1,
        wall_clock_limits=False,
        band_parameters_from="nested",
        **bands,
    )


def _dpb(
    configuration,
    level_ev,
    offset_ev,
    mode="dpb_s_rho",
    held=(),
    slope=None,
    weight=1.0,
    noise=0.0,
):
    """Explicit DPB with E_F(0) held, or μ(300 K) when a slope (which may be 0) is given."""
    level = "fermi_energy" if slope is None else "mu_300_k"
    explicit = (
        ExplicitBands(configuration)
        if slope is None
        else ExplicitBands(
            configuration, uses_chemical_potential=True, band_offset_slope_ev_per_k=slope
        )
    )
    truth = {"m1": 0.5, "mass_ratio": 1.5, "band_offset_k": offset_ev * K_PER_EV}
    truth |= {level: level_ev * K_PER_EV, "A": 2e5, "B": weight, "F": 1.0, "G": 1.0}
    start = truth | {"A": 1e5}
    if "band_offset_k" not in held:
        start["band_offset_k"] *= 1.3
    fixed_mass = () if mode.endswith("_rh") else ("m1",)
    bounds = {k: v for k, v in DPB_BOUNDS.items() if k not in fixed_mass}
    bands = {"explicit_bands": explicit, "band_1_degeneracy": 4.0, "band_2_degeneracy": 12.0}
    model = DpbModel()
    held = {level, *held}
    return model, level, _fit_request(model, mode, truth, start, bounds, held, bands, noise)


def _composition(model, mode, structure, level_ev, offsets_ev, held=()):
    truth = {"fermi_energy": level_ev * K_PER_EV, "b1.mass_me": 0.3, "A": 5e4}
    bounds = {"fermi_energy": LEVEL, "A": Bounds(0.1, 1e7)}
    for band, offset in enumerate(offsets_ev, start=2):
        truth |= {
            f"b{band}.edge_offset_k": offset * K_PER_EV,
            f"b{band}.mass_ratio": 1.5,
            f"b{band}.weight": 1.0,
        }
        bounds |= {
            f"b{band}.edge_offset_k": LEVEL,
            f"b{band}.mass_ratio": RATIO,
            f"b{band}.weight": WEIGHT,
        }
    if structure.shapes:
        truth["kane_gap_ev"] = 0.3
        held = (*held, "kane_gap_ev")
    if mode.endswith("_rh"):
        bounds["b1.mass_me"] = RATIO
    start = truth | {"A": 1e5}
    for name in truth:
        if name.endswith("edge_offset_k") and name not in held:
            start[name] *= 1.3
    request = _fit_request(
        model,
        mode,
        truth,
        start,
        bounds,
        {"fermi_energy", *held},
        {"band_structure": structure},
    )
    return model, "fermi_energy", request


def _tpb(mode="tpb_s_rho", held=("b2.mass_ratio", "b3.mass_ratio")):
    # p-type data with the held level above band 1's edge: the far fit used to change its sign.
    structure = BandStructure(("vb", "vb", "cb"), (4, 12, 4))
    return _composition(ThreeBandModel(), mode, structure, 0.02, (0.05, 0.5), held)


def _tpb_anchor_2(mode="tpb_s_rho"):
    # n-type data with band 1 a valence band: the conduction band 2 is the anchor.
    structure = BandStructure(("vb", "cb", "cb"), (4, 4, 12))
    held = ("b2.mass_ratio", "b3.mass_ratio")
    return _composition(ThreeBandModel(), mode, structure, 0.45, (0.4, 0.5), held)


def _kpb(mode="kpb_s_rho", held=()):
    structure = BandStructure(("cb", "cb"), (4, 12), ("kane", "parabolic"))
    return _composition(KaneParabolicModel(), mode, structure, -0.02, (-0.1,), held)


DPB_STRUCTURE = ("band_offset_k", "mass_ratio", "m1")
TPB_STRUCTURE = ("b2.edge_offset_k", "b2.mass_ratio", "b3.edge_offset_k", "b3.mass_ratio")
CASES = {
    # In the gap; the grid gave 2.31 eV for 0.31.
    "vb_cb in the gap": lambda: _dpb("vb_cb", 0.12, 0.3),
    "vb_cb n-type": lambda: _dpb("vb_cb", 0.31, 0.3),
    "vb_cb n-type, R_H": lambda: _dpb("vb_cb", 0.31, 0.3, "dpb_s_rho_rh"),
    "vb_vb": lambda: _dpb("vb_vb", 0.02, 0.1),
    "vb_vb, R_H": lambda: _dpb("vb_vb", 0.02, 0.1, "dpb_s_rho_rh"),
    "cb_cb": lambda: _dpb("cb_cb", -0.02, -0.1),
    "cb_cb, R_H": lambda: _dpb("cb_cb", -0.02, -0.1, "dpb_s_rho_rh"),
    "vb_cb, offset held": lambda: _dpb("vb_cb", 0.31, 0.3, held=("band_offset_k",)),
    "μ(300 K)": lambda: _dpb("vb_cb", 0.25, 0.3, slope=0.0),
    "μ(300 K), slope": lambda: _dpb("vb_cb", 0.25, 0.3, "dpb_s_rho_rh", slope=-3e-4),
    "noisy, B = 5": lambda: _dpb("vb_cb", 0.31, 0.3, "dpb_s_rho_rh", weight=5.0, noise=0.03),
    "TPB": _tpb,
    "TPB, R_H": lambda: _tpb("tpb_s_rho_rh"),
    "TPB, anchor 2": _tpb_anchor_2,
    "KPB": _kpb,
    "KPB, R_H": lambda: _kpb("kpb_s_rho_rh"),
}
# Every band parameter held: nothing for S to set, so the two-step fit is one fit of all the data.
JOINT_CASES = {
    "DPB": lambda: _dpb("vb_cb", 0.31, 0.3, "dpb_s_rho_rh", held=DPB_STRUCTURE),
    "TPB": lambda: _tpb(held=TPB_STRUCTURE),
    "KPB": lambda: _kpb(held=("b2.edge_offset_k", "b2.mass_ratio")),
}


def _check_level_kept(model, level, request, method, note):
    given = request.start[level]
    updates = []
    result = model.fit(request, updates.append)
    engine = result.diagnostics.engine
    assert result.parameters[level] == given
    assert level in result.held
    assert updates and all(u.parameters[level] == given for u in updates)
    assert all(a.parameters.get(level, given) == given for a in engine.alternatives)
    assert engine.band_parameters_from == method and engine.nested is None
    assert "is held, so the bands were not searched on a grid" in result.message
    assert note in result.message
    curves = model.calculate(
        CurveRequest(
            *(request.fit_mode, result.parameters, float(T[0]), float(T[-1]), len(T), "acPh"),
            band_1_degeneracy=request.band_1_degeneracy,
            band_2_degeneracy=request.band_2_degeneracy,
            explicit_bands=request.explicit_bands,
            band_structure=request.band_structure,
        )
    ).curves
    return result, curves


@pytest.mark.parametrize("case", CASES)
def test_a_held_level_is_never_moved(case):
    model, level, request = CASES[case]()
    result, curves = _check_level_kept(model, level, request, "seebeck", "a two-step fit")
    # The reported χ² is that of the reported parameters: nothing inside used another level.
    residuals = request.measurements["seebeck"].values - curves["seebeck_v_per_k"]
    chi2 = float(np.sum((residuals / request.error_scales["seebeck"]) ** 2))
    assert result.diagnostics.objectives["seebeck"] == pytest.approx(chi2, rel=1e-3, abs=1e-6)


@pytest.mark.parametrize("case", JOINT_CASES)
def test_a_fit_with_the_bands_held_too_says_it_was_one_fit_of_all_the_data(case):
    model, level, request = JOINT_CASES[case]()
    _, curves = _check_level_kept(model, level, request, "joint", "one fit of all the data")
    for quantity, measured in request.measurements.items():
        np.testing.assert_allclose(curves[CURVES[quantity]], measured.values, rtol=1e-4)


@pytest.mark.parametrize("case", ["vb_cb n-type", "TPB", "KPB"])
def test_a_callback_can_stop_the_fit(case):
    model, _, request = CASES[case]()
    seen = []

    def stop(update):
        seen.append(update)
        if len(seen) == 2:
            raise FitStopped

    with pytest.raises(FitStopped):
        model.fit(request, stop)
    assert len(seen) == 2


def test_a_level_that_is_not_held_still_goes_on_the_grid():
    model, level, request = _dpb("vb_cb", 0.31, 0.3)
    bounds = {**request.bounds, level: LEVEL}
    held = frozenset({"mass_ratio"})
    del bounds["mass_ratio"]
    result = model.fit(dataclasses.replace(request, held=held, bounds=bounds))
    assert result.diagnostics.engine.band_parameters_from == "nested"
    assert result.diagnostics.engine.nested is not None

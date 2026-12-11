"""Explicit DPB S + ρ (+ R_H) in two steps, as desktop SeeBand: bands from S, the rest after."""

import dataclasses

import numpy as np
import pytest
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)

T = np.linspace(300.0, 700.0, 9)
VB_CB = ExplicitBands("vb_cb")
TRUTH = {
    "mass_ratio": 2.0,
    "band_offset_k": 3000.0,
    "fermi_energy": -300.0,
    "A": 3e4,
    "B": 1.0,
    "m1": 1.0,
    "F": 1000.0,
    "G": 1.0,
}
BOUNDS = {
    "mass_ratio": Bounds(0.01, 100.0),
    "band_offset_k": Bounds(-35000.0, 35000.0),
    "fermi_energy": Bounds(-38000.0, 38000.0),
    "A": Bounds(0.1, 1e7),
    "B": Bounds(0.1, 10.0),
}
BAND = ("mass_ratio", "band_offset_k", "fermi_energy")


def _data(mode: str) -> dict:
    curves = (
        registry.get("dpb")
        .calculate(
            CurveRequest(
                mode, TRUTH, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
            )
        )
        .curves
    )
    quantities = ("seebeck", "resistivity") + (("hall",) if mode.endswith("rh") else ())
    # ρ 10 % high with a flatter slope than the model gives: S and ρ disagree on the bands.
    found = {q: curves[CURVE_NAMES[q]] for q in quantities}
    found["resistivity"] = found["resistivity"] * (1.1 + 0.2 * (T[0] / T))
    return {q: Measurement(T, v) for q, v in found.items()}


def _request(mode: str = "dpb_s_rho", **changes) -> FitRequest:
    start = TRUTH | {"mass_ratio": 1.5, "band_offset_k": 2500.0, "fermi_energy": -250.0}
    request = FitRequest(
        mode,
        _data(mode),
        start,
        dict(BOUNDS),
        "acPh",
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        starts=2,
        budget_s=60.0,
        held=frozenset({"m1"}) if mode.endswith("rh") else frozenset(),
        band_parameters_from="seebeck",
    )
    return dataclasses.replace(request, **changes)


def test_the_bands_come_from_s_alone_and_the_rest_from_the_other_quantities():
    model = registry.get("dpb")
    result = model.fit(_request())
    alone = model.fit(
        dataclasses.replace(
            _request(),
            fit_mode="dpb_s",
            measurements={"seebeck": _request().measurements["seebeck"]},
            start={n: v for n, v in _request().start.items() if n in (*BAND, "m1")},
            bounds={n: BOUNDS[n] for n in BAND},
            budget_s=24.0,
            band_parameters_from="joint",
        )
    )
    for name in BAND:
        assert result.parameters[name] == pytest.approx(alone.parameters[name], rel=1e-9), name
        assert result.parameter_status[name] == alone.parameter_status[name], name
    engine = result.diagnostics.engine
    assert engine.band_parameters_from == "seebeck"
    assert engine.seebeck_step is not None
    assert engine.seebeck_step.chi2 == pytest.approx(alone.diagnostics.engine.chi2)
    # The second step fitted A and B with the bands held; nothing is reported held but m1's own.
    assert result.held == ()
    assert result.parameter_status["A"] not in ("held", "did_not_move")
    joint = model.fit(_request(band_parameters_from="joint"))
    # The joint fit lets ρ move the bands, so it ends elsewhere with a lower χ².
    assert joint.diagnostics.engine.chi2 < engine.chi2
    assert joint.parameters["band_offset_k"] != pytest.approx(result.parameters["band_offset_k"])


def test_s_rho_r_h_also_holds_only_the_band_parameters():
    result = registry.get("dpb").fit(_request("dpb_s_rho_rh"))
    assert result.status in ("converged", "not_determined"), result.message
    assert result.diagnostics.engine.band_parameters_from == "seebeck"
    assert result.parameter_status["m1"] == "held"


def test_with_every_band_parameter_held_the_fit_is_one_step():
    request = _request(held=frozenset(BAND), start=TRUTH)
    request = dataclasses.replace(
        request, bounds={n: b for n, b in BOUNDS.items() if n not in BAND}
    )
    result = registry.get("dpb").fit(request)
    assert result.diagnostics.engine.band_parameters_from == "joint"


@pytest.mark.parametrize(
    "changes",
    [
        {"algorithm": "verified-sequential-v2"},
        {"fit_mode": "dpb_s", "measurements": {}},
    ],
)
def test_other_dpb_fits_refuse_bands_from_s(changes):
    request = _request(**changes)
    if request.fit_mode == "dpb_s":
        request = dataclasses.replace(
            request,
            measurements={"seebeck": _request().measurements["seebeck"]},
            start={n: v for n, v in request.start.items() if n in (*BAND, "m1")},
            bounds={n: BOUNDS[n] for n in BAND},
        )
    with pytest.raises(ValueError, match="S alone"):
        registry.get("dpb").fit(request)


def test_spb_refuses_bands_from_s():
    request = FitRequest(
        "spb_s_rho",
        {k: v for k, v in _data("dpb_s_rho").items()},
        {"band_mass": -1.0, "fermi_energy": -300.0, "A": 3e4, "F": 1000.0},
        {"fermi_energy": Bounds(-3000.0, 3000.0), "A": Bounds(1.0, 1e7)},
        "acPh",
        algorithm="fit-engine-v1",
        band_parameters_from="seebeck",
    )
    with pytest.raises(ValueError, match="S alone"):
        registry.get("spb").fit(request)

"""The range of a band offset the data allow, from its χ² profile (`EngineFit._profile`)."""

import numpy as np
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)

T = np.linspace(300.0, 600.0, 8)
VB_CB = ExplicitBands("vb_cb")
BOUNDS = {
    "mass_ratio": Bounds(0.01, 100.0),
    "band_offset_k": Bounds(-35000.0, 35000.0),
    "fermi_energy": Bounds(-38000.0, 38000.0),
    "A": Bounds(0.1, 1e7),
    "B": Bounds(0.1, 10.0),
}
QUANTITIES = ("seebeck", "resistivity", "hall")
BASE = {"m1": 1.0, "F": 1000.0, "G": 1.0}


def _fit(
    truth: dict[str, float], mode: str, starts: int = 2, moved: dict[str, float] | None = None
):
    model = registry.get("dpb")
    curves = model.calculate(
        CurveRequest(
            mode, BASE | truth, float(T[0]), float(T[-1]), len(T), "acPh", explicit_bands=VB_CB
        )
    ).curves
    quantities = {"dpb_s_rho": ("seebeck", "resistivity"), "dpb_s_rho_rh": QUANTITIES}[mode]
    data = {q: Measurement(T, curves[CURVE_NAMES[q]]) for q in quantities}
    request = FitRequest(
        mode,
        data,
        BASE | truth | (moved or {}),
        {n: b for n, b in BOUNDS.items() if n in truth},
        "acPh",
        explicit_bands=VB_CB,
        algorithm="fit-engine-v1",
        starts=starts,
        budget_s=120.0,
        relative_errors=dict.fromkeys(quantities, 1e-3),
        held=frozenset({"m1"}) if "hall" in quantities else frozenset(),
    )
    return model.fit(request)


def test_a_band_the_data_hardly_see_gets_the_range_of_offsets_they_allow():
    # A conduction band 1 eV away is invisible below 600 K: any offset far enough fits.
    truth = {
        "mass_ratio": 1.0,
        "band_offset_k": 11600.0,
        "fermi_energy": -200.0,
        "A": 3e4,
        "B": 1.0,
    }
    result = _fit(truth, "dpb_s_rho")
    assert result.parameter_status["band_offset_k"] == "not_determined"
    profile = result.diagnostics.engine.profiles["band_offset_k"]
    assert profile.lower <= result.parameters["band_offset_k"] <= profile.upper
    assert profile.lower <= truth["band_offset_k"] <= profile.upper
    # Moved out of reach, the band changes nothing: the range runs to the offset's bound.
    assert profile.upper == BOUNDS["band_offset_k"].upper
    assert profile.upper_limit == "bound"
    # Closer in, the band would show in the curves: χ² rises past the threshold.
    assert profile.lower_limit == "chi2"
    assert profile.lower > 0
    values = [v for v, _ in profile.points]
    assert values == sorted(values)
    assert all(c - result.diagnostics.engine.chi2 > -1e-6 for _, c in profile.points)
    assert profile.threshold == result.diagnostics.engine.delta_chi2


def test_a_determined_offset_has_no_profile():
    truth = {
        "mass_ratio": 2.0,
        "band_offset_k": 900.0,
        "fermi_energy": -150.0,
        "A": 3e4,
        "B": 1.0,
    }
    result = _fit(truth, "dpb_s_rho_rh", moved={"band_offset_k": 1100.0, "fermi_energy": -120.0})
    assert result.status == "converged", result.message
    assert result.parameter_status["band_offset_k"] not in ("not_determined", "weakly_identified")
    assert result.diagnostics.engine.profiles == {}

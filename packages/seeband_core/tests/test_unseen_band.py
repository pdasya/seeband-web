"""D33 follow-up: a band 2 the data do not see is reported as such, on legacy DPB and the engine.

Legacy DPB errors now come from the engine's documented errors, scaled up by the residuals and
never down, so smooth data no longer shrink every standard error. A band 2 past 15 k_B·T_max on its
empty side of E_F is then probed by moving it further out (physics review, Illia 2026-12-07).
"""

import numpy as np
import pytest
from seeband_core import verified_fit
from seeband_core.band_models import DpbModel
from seeband_core.engine_result import EngineFit
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    FitRequest,
    Identifiability,
    Measurement,
    ParameterIdentifiability,
)
from seeband_core.model_scales import default_start

T = np.linspace(50.0, 600.0, 23)
MODEL = DpbModel()
MODE = MODEL.describe().fit_mode("dpb_s_rho_rh")


def _clean_fit(gap_k: float, fermi_energy_k: float, mass_ratio: float, b: float, m1: float):
    truth = default_start(MODE) | {
        "band_gap": gap_k,
        "fermi_energy": fermi_energy_k,
        "m_eff": mass_ratio,
        "B": b,
        "m1": m1,
    }
    curve = MODEL.calculate(CurveRequest("dpb_s_rho_rh", truth, 50.0, 600.0, len(T), "acPh"))
    data = {q: Measurement(T, curve.curves[CURVE_NAMES[q]]) for q in MODE.quantities}
    request = FitRequest(
        "dpb_s_rho_rh",
        data,
        truth | {"band_gap": gap_k * 0.95},
        {"m_eff": Bounds(0.001, 30.0)},
        scattering="acPh",
    )
    return MODEL.fit(request)


def test_a_far_band_2_on_clean_data_is_not_determined():
    # 11000 K is 18 k_B·T_max above E_F; moving it out changes the curves by about 1e-6. Before,
    # the residual-scaled errors gave the gap ±1e-6 K.
    result = _clean_fit(11000.0, -300.0, 1.0, 1.0, 1.0)
    assert result.status == "converged"
    found = result.diagnostics.identifiability
    for name in ("band_gap", "m_eff"):
        assert result.parameter_status[name] == "not_determined"
        assert "band_unseen" in found.by_parameter[name].reasons
        assert found.by_parameter[name].standard_error is None
    # What the data do see stays determined.
    assert found.by_parameter["fermi_energy"].identification == "identified"


def test_a_heavy_band_past_the_reach_of_a_shallow_fermi_energy_is_seen():
    # 9100 K is 15.2 k_B·T_max, but μ(T) of a light band 1 rises into the gap and a heavy,
    # strongly weighted band 2 changes ρ by about 30 %: the probe keeps the gap determined.
    result = _clean_fit(9100.0, -20.0, 10.0, 10.0, 0.1)
    found = result.diagnostics.identifiability
    assert "band_unseen" not in found.by_parameter["band_gap"].reasons
    assert result.parameter_status["band_gap"] == "estimated"


def _found(*names: str) -> Identifiability:
    return Identifiability(
        names,
        (1.0,) * len(names),
        False,
        "stated_errors_scaled_by_residuals",
        {"seebeck": 1.0},
        True,
        names,
        (),
        {n: ParameterIdentifiability("identified", (), 1.0, 0.01) for n in names},
    )


def test_a_probe_that_cannot_be_evaluated_leaves_band_2_not_assessed():
    values = {"band_gap": 11000.0, "m_eff": 1.0, "fermi_energy": -300.0}

    def whitened(p):
        if p["band_gap"] != values["band_gap"]:
            raise ValueError("no μ(T) root")
        return {"seebeck": np.zeros(5)}

    found = verified_fit._with_unseen_band_2(
        _found("band_gap", "m_eff", "fermi_energy"),
        whitened,
        values,
        ["band_gap", "m_eff", "fermi_energy"],
        {"seebeck": (T[:5], np.ones(5))},
    )
    for name in ("band_gap", "m_eff"):
        assert found.by_parameter[name].identification == "not_assessed"
        assert found.by_parameter[name].reasons == ("band_probe_failed",)
    assert found.by_parameter["fermi_energy"].identification == "identified"


def test_a_band_near_the_fermi_energy_is_not_probed():
    values = {"band_gap": 1500.0, "m_eff": 1.0, "fermi_energy": 750.0}

    def whitened(p):
        raise AssertionError("an intrinsic band 2 is not a candidate")

    before = _found("band_gap", "m_eff")
    after = verified_fit._with_unseen_band_2(
        before, whitened, values, ["band_gap", "m_eff"], {"seebeck": (T, np.ones(len(T)))}
    )
    assert after == before


@pytest.mark.parametrize(
    ("rise", "noise", "unseen"), [(0.5, 1.0, True), (5.0, 3.0, True), (5.0, 1.0, False)]
)
def test_the_engine_probe_compares_with_the_noise_scale(rise, noise, unseen):
    # A noise factor of 3 makes a rise of 5 too small to resolve, as the assessment's scaled
    # errors would.
    def whitened(p):
        return {"seebeck": np.array([np.sqrt(rise) if p["x"] != 0.0 else 0.0])}

    assert EngineFit._unseen(whitened, {"x": 0.0}, "x", 1.0, {"seebeck": noise}) is unseen


def test_a_poorly_fitted_quantity_does_not_hide_a_band_another_quantity_sees():
    # ρ fits badly (factor 10) and S well (factor 1). A rise of 5 in S alone is 5 noise units: seen,
    # where one global χ²/ν over both would call it unseen.
    def whitened(p):
        moved = p["x"] != 0.0
        return {
            "seebeck": np.array([np.sqrt(5.0) if moved else 0.0]),
            "resistivity": np.full(4, 10.0),
        }

    noise = {"seebeck": 1.0, "resistivity": 10.0}
    assert EngineFit._unseen(whitened, {"x": 0.0}, "x", 1.0, noise) is False


def test_a_non_finite_fit_curve_leaves_the_probe_not_assessed():
    def whitened(p):
        return {"seebeck": np.array([np.nan])}

    assert EngineFit._unseen(whitened, {"x": 0.0}, "x", 1.0, {"seebeck": 1.0}) is None


def test_the_legacy_probe_takes_a_shorter_push_when_the_first_fails():
    values = {"band_gap": 11000.0, "m_eff": 1.0, "fermi_energy": -300.0}
    t_max = float(T[4])
    tried = []

    def whitened(p):
        tried.append((p["band_gap"] - values["band_gap"]) / t_max)
        if p["band_gap"] > values["band_gap"] + 50.0 * t_max:
            raise ValueError("no μ(T) root")
        moved = p["band_gap"] != values["band_gap"]
        return {"seebeck": np.full(5, 2.0 if moved else 0.0)}

    found = verified_fit._with_unseen_band_2(
        _found("band_gap", "m_eff"),
        whitened,
        values,
        ["band_gap", "m_eff"],
        {"seebeck": (T[:5], np.ones(5))},
    )
    assert tried[1:] == pytest.approx([100.0, 30.0])
    # A rise of 20 at 30 T_max is seen: nothing changes.
    assert found == _found("band_gap", "m_eff")


def test_an_engine_offset_the_data_do_not_see_has_no_error_in_the_details():
    from seeband_core.engine_result import _with_far_offsets

    after = _with_far_offsets(_found("delta_2", "delta_3", "m1"), ["delta_2"], ["delta_3"])
    assert after.by_parameter["delta_2"].identification == "not_determined"
    assert after.by_parameter["delta_2"].reasons == ("band_unseen",)
    assert after.by_parameter["delta_3"].identification == "not_assessed"
    assert after.by_parameter["delta_3"].reasons == ("band_probe_failed",)
    for name in ("delta_2", "delta_3"):
        assert after.by_parameter[name].standard_error is None
    assert after.by_parameter["m1"].identification == "identified"


def test_the_engine_probe_tries_shorter_pushes_then_says_it_could_not():
    tried = []

    def whitened(p):
        tried.append(p["x"])
        if p["x"] != 0.0:
            raise ValueError("outside the domain")
        return {"seebeck": np.zeros(1)}

    assert EngineFit._unseen(whitened, {"x": 0.0}, "x", 100.0, {"seebeck": 1.0}) is None
    assert tried[1:] == pytest.approx([100.0, 30.0, 15.0])

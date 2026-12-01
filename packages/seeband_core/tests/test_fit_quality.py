import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from seeband_core import band_models, math_module
from seeband_core.fit_quality import Rmse, curve_rmse, rmse
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.model_scales import default_start

GOLDEN = Path(__file__).parent / "fixtures" / "golden"
DPB_TRUE = {"m_eff": 1.2, "band_gap": 900.0, "fermi_energy": -120.0}
# Temperatures that lie between the points of the grid curve_rmse reads from.
TEMPERATURE_K = np.array([103.7, 151.3, 222.9, 307.1, 411.3, 523.9, 641.7, 788.1])


def synthetic_seebeck() -> Measurement:
    """Synthetic data, calculated at the measured temperatures directly from the model."""
    values = math_module.dpb_see_vs_temp(
        TEMPERATURE_K, DPB_TRUE["m_eff"], DPB_TRUE["band_gap"], DPB_TRUE["fermi_energy"], 1.0
    )
    return Measurement(TEMPERATURE_K, values)


def test_seebeck_rmse_is_in_microvolts() -> None:
    result = rmse("seebeck", np.array([1e-6, 3e-6]), np.array([0.0, 0.0]))
    assert result.unit == "uV/K"
    assert result.value == pytest.approx(np.sqrt(5.0))


@pytest.mark.parametrize("quantity", ["resistivity", "hall"])
def test_other_rmse_is_a_percent_of_the_data(quantity: Any) -> None:
    result = rmse(quantity, np.array([1.1, 1.8]), np.array([1.0, 2.0]))
    assert result == Rmse(pytest.approx(10.0), "%")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("model_values", "measured"),
    [(np.array([]), np.array([])), (np.ones(2), np.ones(3))],
)
def test_rmse_needs_matching_values(model_values: np.ndarray, measured: np.ndarray) -> None:
    with pytest.raises(ValueError, match="same number"):
        rmse("seebeck", model_values, measured)


@pytest.mark.filterwarnings("ignore")
def test_curve_rmse_works_for_manual_parameters_between_grid_points() -> None:
    model = registry.get("dpb")
    data = {"seebeck": synthetic_seebeck()}
    exact = curve_rmse(model, "dpb_s", DPB_TRUE, data)["seebeck"]
    assert exact.unit == "uV/K"
    assert exact.value is not None
    assert exact.value < 0.05
    wrong = curve_rmse(model, "dpb_s", DPB_TRUE | {"fermi_energy": -300.0}, data)["seebeck"]
    assert wrong.value is not None
    assert wrong.value > 1


@pytest.mark.parametrize("points", [2, 50, 200])
def test_builtin_rmse_uses_measured_temperatures_without_grid_dependence(points: int) -> None:
    model = registry.get("dpb")
    data = {"seebeck": synthetic_seebeck()}
    result = curve_rmse(model, "dpb_s", DPB_TRUE, data, points=points)
    assert result["seebeck"].value == pytest.approx(0.0, abs=1e-10)


@pytest.mark.filterwarnings("ignore")
def test_builtin_rmse_does_not_interpolate_a_plot_grid(monkeypatch: pytest.MonkeyPatch) -> None:
    model = registry.get("dpb")
    fit_mode = model.describe().fit_mode("dpb_s_rho")
    values = default_start(fit_mode)
    curve = model.calculate(CurveRequest("dpb_s_rho", values, 100, 700, 200, "acPh"))
    data: dict[Any, Measurement] = {
        "seebeck": Measurement(curve.temperature_k, curve.curves["seebeck_v_per_k"]),
        "resistivity": Measurement(curve.temperature_k, curve.curves["resistivity_ohm_m"]),
    }
    calls = []
    calculate = type(model).calculate

    def counted(self: Any, request: CurveRequest) -> Any:
        calls.append(request)
        return calculate(self, request)

    monkeypatch.setattr(type(model), "calculate", counted)
    result = curve_rmse(model, "dpb_s_rho", values, data, "acPh")
    assert calls == []
    assert result["seebeck"] == Rmse(pytest.approx(0.0, abs=1e-9), "uV/K")  # type: ignore[arg-type]
    assert result["resistivity"] == Rmse(pytest.approx(0.0, abs=1e-9), "%")  # type: ignore[arg-type]


def test_zero_hall_has_no_pointwise_percentage_rmse() -> None:
    model = registry.get("dpb")
    mode = model.describe().fit_mode("dpb_s_rho_rh")
    parameters = default_start(mode) | {"m_eff": 1.0, "band_gap": 600.0, "fermi_energy": 300.0}
    data = {"hall": Measurement(np.array([100.0, 200.0, 300.0]), np.zeros(3))}
    assert curve_rmse(model, mode.id, parameters, data, "acPh")["hall"] == Rmse(None, "%")


def test_nonfinite_preview_metric_is_unavailable_without_hiding_density_failures(monkeypatch):
    from seeband_core import verified_fit

    calls = []

    def evaluation(model_id, mode, parameters, temperature, scattering, degen, **kwargs):
        calls.append(kwargs)
        return {"seebeck": np.full(temperature.shape, np.nan)}

    monkeypatch.setattr(verified_fit, "evaluate", evaluation)
    data = {"seebeck": synthetic_seebeck()}
    result = curve_rmse(registry.get("dpb"), "dpb_s", DPB_TRUE, data)
    assert result["seebeck"] == Rmse(None, "uV/K")
    assert calls == [
        {
            "quantities": ("seebeck",),
            "check_finite": False,
            "band_1_degeneracy": 1.0,
            "band_2_degeneracy": 1.0,
            "explicit_bands": None,
        }
    ]

    def failure(*args, **kwargs):
        raise math_module.ChemicalPotentialError(100.0, "density residual exceeds tolerance", 0.1)

    monkeypatch.setattr(verified_fit, "evaluate", failure)
    with pytest.raises(math_module.ChemicalPotentialError, match="density residual"):
        curve_rmse(registry.get("dpb"), "dpb_s", DPB_TRUE, data)


@pytest.mark.filterwarnings("ignore")
def test_curve_rmse_passes_degeneracy_and_points_on() -> None:
    model = registry.get("dpb")
    curve = model.calculate(
        CurveRequest("dpb_s", DPB_TRUE, 100, 700, 50, band_1_degeneracy=2.0, band_2_degeneracy=3.0)
    )
    data = {"seebeck": Measurement(curve.temperature_k, curve.curves["seebeck_v_per_k"])}
    same = curve_rmse(
        model, "dpb_s", DPB_TRUE, data, band_1_degeneracy=2.0, band_2_degeneracy=3.0, points=50
    )
    assert same["seebeck"].value == pytest.approx(0.0, abs=1e-9)
    other = curve_rmse(model, "dpb_s", DPB_TRUE, data, points=50)["seebeck"].value
    assert other is not None
    assert other > 1


def test_percent_rmse_refuses_a_measured_zero_and_seebeck_does_not() -> None:
    with pytest.raises(ValueError, match="other than 0"):
        rmse("hall", np.array([1.0]), np.array([0.0]))
    assert rmse("seebeck", np.array([1e-6]), np.array([0.0])).value == pytest.approx(1.0)


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_rmse_of_values_that_are_not_finite(bad: float) -> None:
    assert rmse("seebeck", np.array([bad]), np.array([1.0])) == Rmse(None, "uV/K")
    with pytest.raises(ValueError, match="finite measured"):
        rmse("seebeck", np.array([1.0]), np.array([bad]))


def test_curve_rmse_refuses_what_it_cannot_compare() -> None:
    model = registry.get("dpb")
    good = synthetic_seebeck()
    with pytest.raises(ValueError, match="at least one"):
        curve_rmse(model, "dpb_s", DPB_TRUE, {})
    with pytest.raises(ValueError, match="no curve for hall"):
        curve_rmse(model, "dpb_s", DPB_TRUE, {"hall": good})
    with pytest.raises(ValueError, match="above 0 K"):
        curve_rmse(
            model, "dpb_s", DPB_TRUE, {"seebeck": Measurement(np.array([0.0, 1.0]), np.ones(2))}
        )


DPB_STAGES = {"acPh": 2, "dis": 2, "acPhDis": 4}


def recorded_args(example: str, mode: str, function: str) -> list[Any]:
    document = json.loads((GOLDEN / f"{example}.json").read_text(encoding="utf-8"))
    calls = (call for run in document["runs"] if run["mode"] == mode for call in run["calls"])
    return next(c for c in calls if c["function"] == function and "error" not in c)["args"]


def model_at_limit(fit_mode_id: str) -> band_models.DpbModel:
    model = band_models.DpbModel()
    description = model.describe()
    modes = tuple(
        dataclasses.replace(mode, threshold=1e-300, max_iterations=2)
        if mode.id == fit_mode_id
        else mode
        for mode in description.fit_modes
    )
    model._description = dataclasses.replace(description, fit_modes=modes)
    return model


def recorded_seebeck(call: dict[str, Any], count: int) -> dict[Any, Measurement]:
    names = ("seebeck", "resistivity", "hall")
    return {
        names[index]: Measurement(
            np.array(call["args"][2 * index]), np.array(call["args"][2 * index + 1])
        )
        for index in range(count)
    }


@pytest.mark.filterwarnings("ignore")
def test_the_recorded_case_of_e_f_at_its_bound_is_flagged() -> None:
    # golden-results.md: SPB S + rho on 01 stops E_F at its lower bound of -3000 K.
    document = json.loads((GOLDEN / "01_Fe2VAl09Si01.json").read_text(encoding="utf-8"))
    run = next(
        r for r in document["runs"] if r["mode"] == "spb_s_rho" and r["scattering"] == "acPh"
    )
    model = registry.get("spb")
    fit_mode = model.describe().fit_mode("spb_s_rho")
    result = model.fit(
        FitRequest(
            "spb_s_rho",
            recorded_seebeck(run["calls"][0], 2),
            default_start(fit_mode),
            scattering="acPh",
        )
    )
    assert "fermi_energy" in result.at_bounds


@pytest.mark.parametrize("mode_id", ["dpb_s", "dpb_s_rho", "dpb_s_rho_rh"])
@pytest.mark.parametrize("mass", [-1.0, 1.0])
@pytest.mark.parametrize("tight_bounds", [False, True])
def test_dpb_effective_branch_boundary_is_reported(monkeypatch, mode_id, mass, tight_bounds):
    model = registry.get("dpb")
    mode = model.describe().fit_mode(mode_id)
    start = default_start(mode) | {"m_eff": mass, "band_gap": 300.0, "fermi_energy": -200.0}
    scattering = None if mode_id == "dpb_s" else "acPh"
    held = frozenset(
        spec.name
        for spec in mode.parameters_for(scattering)
        if spec.role == "fitted" and spec.name != "m_eff"
    )

    def linear_seebeck(t, value, *args, **kwargs):
        return np.full_like(t, value * 1e-6 * kwargs.get("scal_fac", 1.0))

    monkeypatch.setattr(math_module, "dpb_see_vs_temp", linear_seebeck)
    monkeypatch.setattr(math_module, "dpb_see_vs_temp_single_scatter", linear_seebeck)
    temperatures = np.array([100.0, 300.0, 800.0])
    data = {
        q: Measurement(temperatures, np.full(3, -mass * 1e-6 if q == "seebeck" else 1.0))
        for q in mode.quantities
    }
    bounds = Bounds(-3, 3)
    if tight_bounds:
        bounds = Bounds(-3, -0.5) if mass < 0 else Bounds(0.5, 3)
    result = model.fit(
        FitRequest(
            mode_id,
            data,
            start,
            bounds={"m_eff": bounds},
            scattering=scattering,
            held=held,
        )
    )
    assert result.status == "converged", result.message
    assert result.parameters["m_eff"] == pytest.approx(
        0.5 * mass if tight_bounds else 0.0, abs=1e-6
    )
    assert result.at_bounds == ("m_eff",)

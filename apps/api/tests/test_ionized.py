"""Public ionized model paths share one mechanism through curves, residuals and fit."""

import json

import numpy as np
import pytest
from accepted_fit import accepted
from fastapi.testclient import TestClient
from potential import bands, curve_request, fit_mode, start
from seeband_api.app.main import create_app
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest


@pytest.mark.parametrize("model_id", ["spb", "dpb"])
@pytest.mark.parametrize("suffix", ["s", "s_rho", "s_rho_rh"])
@pytest.mark.parametrize("law", ["ionized", "acPhDis"])
def test_fit_and_input_grid_are_consistent(model_id: str, suffix: str, law: str) -> None:
    mode_id = f"{model_id}_{suffix}"
    model = registry.get(model_id)
    mode = fit_mode(model_id, mode_id)
    truth = start(model_id, mode_id)
    # Synthetic inputs: each endpoint is produced by the selected model, not a measurement.
    curve = model.calculate(
        curve_request(
            model_id,
            fit_mode=mode_id,
            parameters=truth,
            scattering=law,
            min_temperature_k=200.0,
            max_temperature_k=500.0,
            points=5,
        )
    )
    columns = {
        "seebeck": "seebeck_v_per_k",
        "resistivity": "resistivity_ohm_m",
        "hall": "hall_m3_per_c",
    }
    measurements = {
        q: {
            "temperature_k": curve.temperature_k.tolist(),
            "values": curve.curves[columns[q]].tolist(),
        }
        for q in mode.quantities
    }
    free = "mu_300_k" if suffix == "s" else "A"
    held = [p.name for p in mode.parameters_for(law) if p.role == "fitted" and p.name != free]
    first = truth | {free: truth[free] * 1.1}
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/fit",
            json=accepted(
                {
                    "model": model_id,
                    "fit_mode": mode_id,
                    "scattering": law,
                    "start": first,
                    "held": held,
                    "measurements": measurements,
                    "min_temperature_k": 200.0,
                    "max_temperature_k": 500.0,
                }
                | bands(model_id)
            ),
        )
        assert response.status_code == 200
        events = [
            json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
        ]
        result = events[-1]["result"]
        assert result["algorithm"] == "fit-engine-v1"
        assert result["status"] == "converged", result
        np.testing.assert_allclose(result["parameters"][free], truth[free], rtol=2e-4)
        residual_response = client.post(
            "/api/calc",
            json={
                "model": model_id,
                "fit_mode": mode_id,
                "scattering": law,
                "parameters": result["parameters"],
                "min_temperature_k": 200.0,
                "max_temperature_k": 500.0,
                "points": 5,
                "measurements": measurements,
            }
            | bands(model_id),
        )
        assert residual_response.status_code == 200
        assert residual_response.json()["known_issues"] == []
        for residual in result["diagnostics"]["residuals"].values():
            assert residual["relative_l2"] < 1e-5


def test_spb_numerical_guess_uses_ionized_scattering() -> None:
    model = registry.get("spb")
    truth = {"band_mass": -1.0, "mu_300_k": -700.0}
    curve = model.calculate(
        CurveRequest(
            fit_mode="spb_s",
            parameters=truth,
            scattering="ionized",
            min_temperature_k=200.0,
            max_temperature_k=500.0,
            points=8,
        )
    )
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/guess",
            json={
                "model": "spb",
                "filling": "chemical_potential",
                "scattering": "ionized",
                "temperature_k": curve.temperature_k.tolist(),
                "seebeck_v_per_k": curve.curves["seebeck_v_per_k"].tolist(),
            },
        )
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "numerical_guess"
    assert result["start_values"]["mu_300_k"] == -700.0
    assert result["rmse_v_per_k"] < 1e-10

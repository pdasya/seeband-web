"""P37 (#283): the single Kane band (SKB) through the API."""

import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_core.kane_model import SkbModel
from seeband_core.model_interface import CurveRequest

TRUE = {"band_mass": 0.22, "fermi_energy": 450.0, "kane_gap_ev": 0.18, "A": 26000.0}
T = np.linspace(100.0, 800.0, 15)
BOUNDS = {
    "band_mass": {"lower": -100, "upper": 100},
    "fermi_energy": {"lower": -3000, "upper": 3000},
    "A": {"lower": 0.1, "upper": 1e7},
}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def calc(**changes: Any) -> dict[str, Any]:
    return {
        "model": "skb",
        "fit_mode": "skb_s_rho_rh",
        "scattering": "acPh",
        "parameters": TRUE,
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "points": 15,
    } | changes


def measured() -> dict[str, Any]:
    found = SkbModel().calculate(CurveRequest("skb_s_rho_rh", TRUE, 100.0, 800.0, 15)).curves
    keys = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}
    keys |= {"hall": "hall_m3_per_c"}
    return {q: {"temperature_k": T.tolist(), "values": found[k].tolist()} for q, k in keys.items()}


def test_skb_is_listed_with_acoustic_phonons_only(client: TestClient) -> None:
    models = {m["id"]: m for m in client.get("/api/models").json()["models"]}
    skb = models["skb"]
    assert [m["id"] for m in skb["fit_modes"]] == ["skb_s", "skb_s_rho", "skb_s_rho_rh"]
    for mode in skb["fit_modes"]:
        assert mode["scattering"] == ["acPh"]
        gap = next(p for p in mode["parameters"] if p["name"] == "kane_gap_ev")
        assert gap["held_by_default"] is True
        assert gap["fit_bounds"] == {"lower": 0.02, "upper": 5.0}
        assert gap["display_unit"] == "eV"
    assert not skb["has_initial_guess"]


def test_the_calculation_is_that_of_the_core(client: TestClient) -> None:
    response = client.post("/api/calc", json=calc())
    assert response.status_code == 200, response.text
    expected = SkbModel().calculate(CurveRequest("skb_s_rho_rh", TRUE, 100.0, 800.0, 15, "acPh"))
    for name, values in expected.curves.items():
        assert response.json()["curves"][name] == values.tolist(), name


def test_rmse_compares_at_the_measured_temperatures(client: TestClient) -> None:
    response = client.post("/api/calc", json=calc(measurements=measured()))
    assert response.status_code == 200, response.text
    for quantity, rmse in response.json()["rmse"].items():
        assert rmse["value"] == pytest.approx(0.0, abs=1e-9), quantity


@pytest.mark.parametrize("scattering", ["dis", "acPhDis", "ionized"])
def test_other_scattering_is_refused(client: TestClient, scattering: str) -> None:
    response = client.post("/api/calc", json=calc(scattering=scattering))
    assert response.status_code == 422, response.text
    fit = client.post(
        "/api/fit",
        json={
            "model": "skb",
            "fit_mode": "skb_s_rho_rh",
            "scattering": scattering,
            "start": TRUE,
            "bounds": BOUNDS,
            "held": ["kane_gap_ev"],
            "measurements": measured(),
            "min_temperature_k": 100.0,
            "max_temperature_k": 800.0,
            "algorithm": "fit-engine-v1",
        },
    )
    assert fit.status_code == 422, fit.text


def test_the_band_diagram_draws_the_kane_band(client: TestClient) -> None:
    response = client.post(
        "/api/band-diagram",
        json={"model": "skb", "fit_mode": "skb_s_rho_rh", "parameters": TRUE},
    )
    assert response.status_code == 200, response.text
    assert set(response.json()["curves"]) == {"band_1_energy_k", "fermi_energy_k"}


def test_a_fit_needs_the_engine(client: TestClient) -> None:
    body = {
        "model": "skb",
        "fit_mode": "skb_s_rho_rh",
        "scattering": "acPh",
        "start": TRUE | {"band_mass": 0.35, "fermi_energy": 250.0},
        "bounds": BOUNDS,
        "held": ["kane_gap_ev"],
        "measurements": measured(),
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
    }
    refused = client.post("/api/fit", json=body | {"algorithm": "verified-sequential-v2"})
    assert refused.status_code == 422, refused.text
    response = client.post("/api/fit", json=body | {"algorithm": "fit-engine-v1"})
    assert response.status_code == 200, response.text
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    assert any(event["type"] == "iteration" for event in events)
    assert events[-1]["type"] == "done", events[-1]
    result = events[-1]["result"]
    assert result["status"] == "converged", result
    assert result["algorithm"] == "fit-engine-v1"
    assert result["parameter_status"]["kane_gap_ev"] == "held"
    assert result["parameters"]["kane_gap_ev"] == TRUE["kane_gap_ev"]
    for name in ("band_mass", "fermi_energy", "A"):
        assert result["parameters"][name] == pytest.approx(TRUE[name], rel=1e-6), name


def test_a_free_gap_needs_bounds(client: TestClient) -> None:
    body = {
        "model": "skb",
        "fit_mode": "skb_s_rho_rh",
        "scattering": "acPh",
        "start": TRUE,
        "bounds": BOUNDS,
        "measurements": measured(),
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "algorithm": "fit-engine-v1",
    }
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422, response.text
    assert "kane_gap_ev" in response.text

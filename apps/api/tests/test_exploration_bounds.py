"""The wide exploration preset (#261) reaches the metadata, a calculation and a fit unchanged."""

from collections.abc import Iterator
from typing import Any

import pytest
from accepted_fit import accepted
from fastapi.testclient import TestClient
from potential import bands, fit_mode, start
from running_server import read_events
from seeband_api.app.main import create_app
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.demo_dataset import load_demo_dataset

# A band gap of 3 eV, in the K of requests: outside the historical ±0.26 eV, inside the preset.
GAP_3_EV_K = 3.0 / BOLTZMANN_EV_PER_K
DEMO = load_demo_dataset().measurements


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _parameter(models: dict[str, Any], model: str, mode: str, name: str) -> dict[str, Any]:
    fit_mode = next(
        m for d in models["models"] if d["id"] == model for m in d["fit_modes"] if m["id"] == mode
    )
    found: dict[str, Any] = next(p for p in fit_mode["parameters"] if p["name"] == name)
    return found


def _measurements(mode: str) -> dict[str, Any]:
    quantities = fit_mode(mode[:3], mode).quantities
    return {
        q: {
            "temperature_k": DEMO[q].temperature_k.tolist(),
            "values": DEMO[q].values.tolist(),
        }
        for q in quantities
    }


def _done(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200, response.text
    last = list(read_events(iter(response.text.splitlines())))[-1]
    assert last["type"] == "done", last
    result: dict[str, Any] = last["result"]
    return result


def test_a_3_ev_gap_lies_inside_the_public_preset(client: TestClient) -> None:
    models = client.get("/api/models").json()
    gap = _parameter(models, "dpb", "dpb_s", "band_gap")

    assert gap["fit_bounds"] == {"lower": -12000, "upper": 12000}
    assert gap["exploration_bounds"]["lower"] < GAP_3_EV_K < gap["exploration_bounds"]["upper"]
    assert gap["exploration_by_branch"] is False
    mass = _parameter(models, "spb", "spb_s", "band_mass")
    assert mass["role"] == "fixed"
    assert mass["exploration_bounds"] == {"lower": 0.005, "upper": 100}
    assert mass["exploration_by_branch"] is True


def test_a_3_ev_gap_reaches_the_calculation(client: TestClient) -> None:
    body = {
        "model": "dpb",
        **bands("dpb"),
        "fit_mode": "dpb_s",
        "scattering": "acPh",
        "parameters": start("dpb", "dpb_s") | {"band_offset_k": GAP_3_EV_K},
        "min_temperature_k": 100.0,
        "max_temperature_k": 500.0,
        "points": 5,
    }

    response = client.post("/api/calc", json=body)

    assert response.status_code == 200, response.text


def test_a_3_ev_gap_and_its_preset_bounds_reach_the_fit_as_sent(client: TestClient) -> None:
    gap = next(
        p for p in fit_mode("dpb", "dpb_s").parameters if p.name == "band_offset_k"
    ).exploration_bounds
    assert gap is not None
    bounds = {"band_offset_k": {"lower": gap.lower, "upper": gap.upper}}
    body = accepted(
        {
            "model": "dpb",
            **bands("dpb"),
            "fit_mode": "dpb_s",
            "scattering": "dis",
            "start": start("dpb", "dpb_s") | {"band_offset_k": GAP_3_EV_K},
            "held": ["mu_300_k", "mass_ratio"],
            "bounds": bounds,
            "min_temperature_k": float(DEMO["seebeck"].temperature_k.min()),
            "max_temperature_k": float(DEMO["seebeck"].temperature_k.max()),
            "measurements": _measurements("dpb_s"),
        }
    )

    result = _done(client, body)

    assert result["accepted"]["bounds"] == bounds


def test_spb_amplitude_bounds_are_the_researchers(client: TestClient) -> None:
    bounds = {
        "mu_300_k": {"lower": -3000.0, "upper": 3000.0},
        "A": {"lower": 1e-6, "upper": 1e10},
    }
    body = {
        "model": "spb",
        "fit_mode": "spb_s_rho",
        "scattering": "acPh",
        "start": start("spb", "spb_s_rho"),
        "bounds": bounds,
        "min_temperature_k": float(DEMO["seebeck"].temperature_k.min()),
        "max_temperature_k": float(DEMO["seebeck"].temperature_k.max()),
        "measurements": _measurements("spb_s_rho"),
    }

    assert _done(client, body)["accepted"]["bounds"] == bounds


@pytest.mark.parametrize("name", ["A", "F"])
def test_a_negative_spb_amplitude_bound_is_refused(client: TestClient, name: str) -> None:
    scattering = "acPh" if name == "A" else "dis"
    body = accepted(
        {
            "model": "spb",
            "fit_mode": "spb_s_rho",
            "scattering": scattering,
            "start": start("spb", "spb_s_rho"),
            "bounds": {name: {"lower": -1.0, "upper": 1e7}},
            "min_temperature_k": 100.0,
            "max_temperature_k": 300.0,
            "measurements": _measurements("spb_s_rho"),
        }
    )

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert [d["code"] for d in response.json()["details"]] == ["negative_bound"]


def test_a_negative_dpb_amplitude_bound_is_refused(client: TestClient) -> None:
    body = accepted(
        {
            "model": "dpb",
            **bands("dpb"),
            "fit_mode": "dpb_s_rho",
            "scattering": "acPh",
            "start": start("dpb", "dpb_s_rho"),
            "bounds": {"A": {"lower": -1.0, "upper": 1e6}},
            "min_temperature_k": 100.0,
            "max_temperature_k": 300.0,
            "measurements": _measurements("dpb_s_rho"),
        }
    )

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert [d["code"] for d in response.json()["details"]] == ["negative_bound"]

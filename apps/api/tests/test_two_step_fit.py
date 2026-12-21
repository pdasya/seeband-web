"""`band_parameters_from`: S + ρ with the bands from S alone, as desktop SeeBand."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app

REQUEST = {
    "model": "dpb",
    "parameterization": "explicit_fermi_v1",
    "band_configuration": "vb_cb",
    "band_1_degeneracy": 1.0,
    "band_2_degeneracy": 1.0,
    "fit_mode": "dpb_s_rho",
    "scattering": "acPh",
    "min_temperature_k": 300.0,
    "max_temperature_k": 700.0,
}
TRUE = {"mass_ratio": 2.0, "band_offset_k": 3000.0, "fermi_energy": -300.0, "A": 3e4, "B": 1.0}
CALC_ONLY = {"F": 1000.0, "G": 1.0, "m1": 1.0, "C": 1.0, "D": 1.0}
BOUNDS = {
    "mass_ratio": {"lower": 0.01, "upper": 100.0},
    "band_offset_k": {"lower": -35000.0, "upper": 35000.0},
    "fermi_energy": {"lower": -38000.0, "upper": 38000.0},
    "A": {"lower": 0.1, "upper": 1e7},
    "B": {"lower": 0.1, "upper": 10.0},
}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _body(client: TestClient) -> dict:
    curves = client.post(
        "/api/calc",
        json=REQUEST | {"parameters": TRUE | CALC_ONLY, "points": 9, "kind": "measured"},
    )
    assert curves.status_code == 200, curves.text
    found = curves.json()
    t = found["temperature_k"]
    return REQUEST | {
        "measurements": {
            "seebeck": {"temperature_k": t, "values": found["curves"]["seebeck_v_per_k"]},
            "resistivity": {"temperature_k": t, "values": found["curves"]["resistivity_ohm_m"]},
        },
        "algorithm": "fit-engine-v1",
        "start": TRUE | {"mass_ratio": 1.5, "band_offset_k": 2500.0} | CALC_ONLY,
        "bounds": BOUNDS,
        "starts": 2,
        "budget_s": 60.0,
        "band_parameters_from": "seebeck",
    }


def test_a_two_step_fit_says_so_and_streams_the_s_step_first(client: TestClient) -> None:
    response = client.post("/api/fit", json=_body(client))
    assert response.status_code == 200, response.text
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    iterations = [e for e in events if e["type"] == "iteration"]
    assert iterations[0]["start"].startswith("S:")
    assert iterations[0]["stage"] == "quick"
    # Every update carries every parameter, so the ρ curve can be drawn during the S step too.
    assert {"A", "B"} <= set(iterations[0]["parameters"])
    engine = events[-1]["result"]["diagnostics"]["engine"]
    assert engine["band_parameters_from"] == "seebeck"
    assert engine["seebeck_step"]["chi2"] >= 0


def test_bands_from_s_is_refused_outside_explicit_dpb_s_rho(client: TestClient) -> None:
    body = _body(client) | {"algorithm": "verified-sequential-v2"}
    for name in ("starts", "budget_s"):
        body.pop(name)
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422, response.text


def test_spb_s_rho_takes_e_f_from_s(client: TestClient) -> None:
    spb = {
        "model": "spb",
        "fit_mode": "spb_s_rho",
        "scattering": "acPh",
        "min_temperature_k": 300.0,
        "max_temperature_k": 700.0,
    }
    truth = {"band_mass": -1.0, "fermi_energy": -800.0, "A": 3e4, "C": 1.0, "F": 1000.0}
    curves = client.post(
        "/api/calc", json=spb | {"parameters": truth, "points": 9, "kind": "measured"}
    )
    assert curves.status_code == 200, curves.text
    found = curves.json()
    t = found["temperature_k"]
    rho = [v * 1.2 for v in found["curves"]["resistivity_ohm_m"]]
    body = spb | {
        "measurements": {
            "seebeck": {"temperature_k": t, "values": found["curves"]["seebeck_v_per_k"]},
            "resistivity": {"temperature_k": t, "values": rho},
        },
        "algorithm": "fit-engine-v1",
        "start": truth | {"fermi_energy": -500.0},
        "bounds": {
            "fermi_energy": {"lower": -38000.0, "upper": -1.0},
            "A": {"lower": 100.0, "upper": 1e7},
        },
        "starts": 2,
        "budget_s": 30.0,
        "band_parameters_from": "seebeck",
    }
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200, response.text
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    result = events[-1]["result"]
    assert result["diagnostics"]["engine"]["band_parameters_from"] == "seebeck"
    assert result["diagnostics"]["engine"]["conditional_on"] == ["fermi_energy"]
    assert result["parameters"]["fermi_energy"] == pytest.approx(-800.0, abs=0.01)
    assert result["parameters"]["A"] == pytest.approx(3e4 / 1.2, rel=1e-4)


def test_bands_from_s_is_refused_for_s_only(client: TestClient) -> None:
    body = _body(client) | {"fit_mode": "dpb_s"}
    body["measurements"].pop("resistivity")
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422, response.text

"""`band_parameters_from` `nested`: explicit DPB with band 2 placed from the neural net."""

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
# Band 2 0.2 eV above band 1.
TRUE = {"mass_ratio": 2.0, "band_offset_k": 2320.9, "fermi_energy": -300.0, "A": 3e4, "B": 1.0}
CALC_ONLY = {"F": 1000.0, "G": 1.0, "m1": 1.0, "C": 1.0, "D": 1.0}
BOUNDS = {
    "band_offset_k": {"lower": -34813.0, "upper": 34813.0},
    "fermi_energy": {"lower": -34813.0, "upper": 34813.0},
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
        "start": TRUE | {"band_offset_k": 1000.0, "fermi_energy": -100.0} | CALC_ONLY,
        "bounds": BOUNDS,
        "held": ["mass_ratio"],
        "band_parameters_from": "nested",
    }


def test_a_nested_fit_streams_one_event_per_band_2_layout(client: TestClient) -> None:
    response = client.post("/api/fit", json=_body(client))
    assert response.status_code == 200, response.text
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    iterations = [e for e in events if e["type"] == "iteration"]
    assert len(iterations) >= 2
    # The far fit, then the net's layouts numbered from 1, then any refined minima.
    assert all(e.get("stage") is None for e in iterations)
    assert iterations[0]["start"].startswith("far ")
    assert any(e["start"].startswith("candidate 1 ") for e in iterations)
    result = events[-1]["result"]
    assert result["diagnostics"]["termination"].startswith("neural net: ")
    assert result["diagnostics"]["engine"]["nested"]["search"] == "net"
    assert result["parameters"]["band_offset_k"] == pytest.approx(TRUE["band_offset_k"], rel=1e-3)


@pytest.mark.parametrize(
    "changes",
    [{"algorithm": "verified-sequential-v2"}, {"model": "spb", "fit_mode": "spb_s_rho"}],
)
def test_a_nested_fit_is_refused_outside_explicit_dpb(client: TestClient, changes: dict) -> None:
    body = _body(client) | changes
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422, response.text

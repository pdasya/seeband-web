"""Explicit DPB filled by μ(300 K), with a held temperature slope of the band offset."""

import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app

K_PER_EV = 11604.518
SLOPE_EV_PER_K = 3.0e-4
PARAMETERS = {
    "m1": 1.0,
    "mass_ratio": 1.5,
    "band_offset_k": 0.1 * K_PER_EV,
    "mu_300_k": -0.02 * K_PER_EV,
    "A": 1.0e5,
    "B": 1.0,
    "F": 1000.0,
    "G": 1.0,
    "C": 1.0,
    "D": 1.0,
}
BANDS: dict[str, Any] = {
    "model": "dpb",
    "parameterization": "explicit_potential_v1",
    "band_configuration": "vb_vb",
    "band_1_degeneracy": 4.0,
    "band_2_degeneracy": 12.0,
}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _calc(t_k: tuple[float, float] = (300.0, 700.0), **changes: Any) -> dict[str, Any]:
    return {
        **BANDS,
        "fit_mode": "dpb_s_rho",
        "scattering": "acPh",
        "parameters": PARAMETERS,
        "min_temperature_k": t_k[0],
        "max_temperature_k": t_k[1],
        "points": 5,
        **changes,
    }


def _seebeck(client: TestClient, body: dict[str, Any]) -> np.ndarray:
    response = client.post("/api/calc", json=body)
    assert response.status_code == 200, response.text
    return np.array(response.json()["curves"]["seebeck_v_per_k"], dtype=float)


def test_the_models_name_the_filling_by_the_potential_at_300_k(client: TestClient) -> None:
    response = client.get("/api/models?parameterization=explicit_potential_v1")
    dpb = next(m for m in response.json()["models"] if m["id"] == "dpb")
    for mode in dpb["fit_modes"]:
        names = {p["name"] for p in mode["parameters"]}
        assert "mu_300_k" in names and "fermi_energy" not in names


def test_a_slope_is_no_shift_at_300_k_and_a_shift_of_the_offset_elsewhere(
    client: TestClient,
) -> None:
    flat = _seebeck(client, _calc())
    slope = _seebeck(client, _calc(band_offset_slope_ev_per_k=SLOPE_EV_PER_K))
    assert slope[0] == pytest.approx(flat[0], rel=1e-9)
    assert abs(slope[-1] / flat[-1] - 1) > 0.01
    # Curves asked for again after another slope are those of the first time.
    assert np.array_equal(_seebeck(client, _calc()), flat)


def test_a_fixed_density_takes_a_slope_too(client: TestClient) -> None:
    parameters = {k: v for k, v in PARAMETERS.items() if k != "mu_300_k"}
    body = _calc(
        parameterization="explicit_density_v1",
        net_electron_density_per_m3=-1.0e26,
        parameters=parameters,
    )
    flat = _seebeck(client, body)
    slope = _seebeck(client, body | {"band_offset_slope_ev_per_k": SLOPE_EV_PER_K})
    assert slope[0] == pytest.approx(flat[0], rel=1e-9)
    assert abs(slope[-1] / flat[-1] - 1) > 0.01


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"parameterization": "explicit_fermi_v1"}, "needs the chemical potential at 300 K"),
        ({"parameterization": "legacy_fermi", "band_configuration": None}, "require explicit DPB"),
        ({"band_offset_slope_ev_per_k": 0.3}, "The band offset slope must be finite"),
        ({"band_offset_slope_ev_per_k": True}, "valid number"),
        ({"net_electron_density_per_m3": -1.0e26}, "Only density DPB takes a fixed density"),
    ],
    ids=["e_f_at_0_k", "legacy", "in_mev", "not_a_number", "two_fillings"],
)
def test_a_slope_that_has_no_meaning_is_refused(
    client: TestClient, changes: dict[str, Any], reason: str
) -> None:
    body = _calc(**{"band_offset_slope_ev_per_k": SLOPE_EV_PER_K} | changes)
    response = client.post("/api/calc", json=body)
    assert response.status_code == 422
    assert reason in response.text


def test_a_potential_that_leaves_no_carriers_says_so(client: TestClient) -> None:
    body = _calc(parameters=PARAMETERS | {"mu_300_k": 30.0 * K_PER_EV})
    response = client.post("/api/calc", json=body)
    assert response.status_code == 422
    assert response.json()["details"][0]["code"] == "chemical_potential_unoccupied_bands"


def test_the_band_diagram_and_the_doping_sweep_take_the_slope(client: TestClient) -> None:
    diagram = {**BANDS, "fit_mode": "dpb_s_rho", "parameters": PARAMETERS}
    flat = client.post("/api/band-diagram", json=diagram)
    slope = client.post(
        "/api/band-diagram", json=diagram | {"band_offset_slope_ev_per_k": SLOPE_EV_PER_K}
    )
    # Drawn at 300 K, where the slope adds nothing.
    assert flat.status_code == slope.status_code == 200
    assert flat.json()["curves"] == slope.json()["curves"]

    def sweep(t: float, alpha: float) -> list[float | None]:
        body = {k: v for k, v in _calc().items() if not k.endswith("temperature_k")}
        body |= {"temperature_k": t, "points": 12, "band_offset_slope_ev_per_k": alpha}
        response = client.post("/api/doping-sweep", json=body)
        assert response.status_code == 200, response.text
        curve: list[float | None] = response.json()["curves"]["seebeck_v_per_k"]
        return curve

    assert sweep(600.0, 0.0) != sweep(600.0, SLOPE_EV_PER_K)


def _fit(client: TestClient, slope: float) -> dict[str, Any]:
    curves = client.post(
        "/api/calc", json=_calc((200.0, 700.0), points=11, band_offset_slope_ev_per_k=slope)
    ).json()
    fitted = {"mass_ratio": [0.1, 10.0], "band_offset_k": [-0.5, 0.5], "mu_300_k": [-0.5, 0.5]}
    fitted = {n: [v * (1 if n == "mass_ratio" else K_PER_EV) for v in b] for n, b in fitted.items()}
    fitted |= {"A": [1.0e3, 1.0e7]}
    return {
        **{k: v for k, v in _calc().items() if k not in ("parameters", "points")},
        "min_temperature_k": 200.0,
        "band_offset_slope_ev_per_k": slope,
        "measurements": {
            q: {"temperature_k": curves["temperature_k"], "values": curves["curves"][name]}
            for q, name in (("seebeck", "seebeck_v_per_k"), ("resistivity", "resistivity_ohm_m"))
        },
        "start": PARAMETERS | {"band_offset_k": 0.08 * K_PER_EV},
        "bounds": {n: {"lower": lo, "upper": hi} for n, (lo, hi) in fitted.items()},
        "held": ["B"],
        "algorithm": "fit-engine-v1",
        "starts": 0,
        "seed": 1,
    }


def test_a_fit_recovers_the_offset_at_300_k_with_the_slope_held(client: TestClient) -> None:
    response = client.post("/api/fit", json=_fit(client, SLOPE_EV_PER_K))
    assert response.status_code == 200, response.text
    data = [line[6:] for line in response.text.splitlines() if line.startswith("data: ")]
    result = json.loads(data[-1])["result"]
    assert result["accepted"]["band_offset_slope_ev_per_k"] == SLOPE_EV_PER_K
    found = result["parameters"]
    assert found["band_offset_k"] == pytest.approx(PARAMETERS["band_offset_k"], rel=0.01)
    assert found["mu_300_k"] == pytest.approx(PARAMETERS["mu_300_k"], rel=0.02)


def test_only_the_engine_fits_the_potential_at_300_k(client: TestClient) -> None:
    body = _fit(client, 0.0)
    body = {k: v for k, v in body.items() if k not in ("starts", "seed")}
    body["algorithm"] = "verified-sequential-v2"
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422
    assert response.json()["details"][0]["code"] == "unsupported_algorithm"


def test_start_values_come_with_the_potential_at_300_k(client: TestClient) -> None:
    body = {k: v for k, v in _fit(client, SLOPE_EV_PER_K).items()}
    response = client.post("/api/start", json=body)
    assert response.status_code == 200, response.text
    assert set(response.json()["values"]) == set(PARAMETERS)

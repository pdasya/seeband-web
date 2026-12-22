"""#284: one Kane band and one parabolic band (`kpb`) through `band_composition_v1`."""

import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_core.kane_parabolic_model import UNCONFIRMED_WEIGHT, KaneParabolicModel
from seeband_core.model_interface import BandStructure, CurveRequest

BANDS = [
    {"type": "vb", "valleys": 1, "shape": "kane"},
    {"type": "vb", "valleys": 4, "shape": "parabolic"},
]
STRUCTURE = BandStructure(("vb", "vb"), (1, 4), ("kane", "parabolic"))
TRUE = {
    "fermi_energy": -1200.0,
    "b2.edge_offset_k": -1500.0,
    "b1.mass_me": 0.25,
    "b2.mass_ratio": 4.0,
    "b2.weight": 0.8,
    "kane_gap_ev": 0.3,
    "A": 5e4,
}
T = np.linspace(100.0, 800.0, 15)


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def calc(**changes: Any) -> dict[str, Any]:
    return {
        "model": "kpb",
        "parameterization": "band_composition_v1",
        "bands": BANDS,
        "fit_mode": "kpb_s_rho_rh",
        "scattering": "acPh",
        "parameters": TRUE,
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "points": 15,
    } | changes


def measured() -> dict[str, Any]:
    found = (
        KaneParabolicModel()
        .calculate(
            CurveRequest("kpb_s_rho_rh", TRUE, 100.0, 800.0, 15, "acPh", band_structure=STRUCTURE)
        )
        .curves
    )
    keys = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}
    keys |= {"hall": "hall_m3_per_c"}
    return {q: {"temperature_k": T.tolist(), "values": found[k].tolist()} for q, k in keys.items()}


def test_kane_parabolic_is_listed_only_for_band_composition(client: TestClient) -> None:
    default = client.get("/api/models").json()["models"]
    assert "kpb" not in {m["id"] for m in default}
    listed = client.get("/api/models", params={"parameterization": "band_composition_v1"})
    kpb = next(m for m in listed.json()["models"] if m["id"] == "kpb")
    assert [m["id"] for m in kpb["fit_modes"]] == ["kpb_s", "kpb_s_rho", "kpb_s_rho_rh"]
    for mode in kpb["fit_modes"]:
        expected = ["acPh"] if mode["id"] == "kpb_s" else ["acPh", "acPhGB"]
        assert mode["scattering"] in ([], expected)


def test_the_calculation_is_that_of_the_core(client: TestClient) -> None:
    response = client.post("/api/calc", json=calc())
    assert response.status_code == 200, response.text
    expected = KaneParabolicModel().calculate(
        CurveRequest("kpb_s_rho_rh", TRUE, 100.0, 800.0, 15, "acPh", band_structure=STRUCTURE)
    )
    for name, values in expected.curves.items():
        assert response.json()["curves"][name] == values.tolist(), name
    assert UNCONFIRMED_WEIGHT in response.json()["known_issues"]


def test_the_band_diagram_draws_both_bands(client: TestClient) -> None:
    body = {k: v for k, v in calc().items() if k in ("model", "parameterization", "bands")}
    response = client.post(
        "/api/band-diagram", json=body | {"fit_mode": "kpb_s_rho_rh", "parameters": TRUE}
    )
    assert response.status_code == 200, response.text
    assert set(response.json()["curves"]) == {
        "band_1_energy_k",
        "band_2_energy_k",
        "fermi_energy_k",
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"bands": [{"type": "vb", "valleys": 1}, {"type": "vb", "valleys": 4}]},
        {"bands": [{**BANDS[0]}, {**BANDS[1], "shape": "kane"}]},
        {"bands": BANDS[:1]},
        {"bands": [*BANDS, {"type": "cb", "valleys": 1}]},
        {"scattering": "dis"},
        {"scattering": "acPhDis"},
        {"bands": [{**BANDS[0], "shape": "round"}, BANDS[1]]},
    ],
)
def test_kane_parabolic_needs_one_kane_band_one_parabolic_band_and_acoustic_phonons(
    client: TestClient, changes: dict[str, Any]
) -> None:
    response = client.post("/api/calc", json=calc(**changes))
    assert response.status_code == 422, response.text


def test_three_bands_refuse_a_kane_band(client: TestClient) -> None:
    response = client.post(
        "/api/calc",
        json={
            "model": "tpb",
            "parameterization": "band_composition_v1",
            "bands": [
                {"type": "vb", "valleys": 1, "shape": "kane"},
                {"type": "cb", "valleys": 1},
                {"type": "vb", "valleys": 1},
            ],
            "fit_mode": "tpb_s",
            "scattering": "acPh",
            "parameters": {
                "fermi_energy": -200.0,
                "b2.edge_offset_k": 600.0,
                "b3.edge_offset_k": -400.0,
                "b1.mass_me": 1.0,
                "b2.mass_ratio": 1.0,
                "b3.mass_ratio": 1.0,
            },
            "min_temperature_k": 100.0,
            "max_temperature_k": 800.0,
        },
    )
    assert response.status_code == 422, response.text


FIT_BOUNDS = {
    "fermi_energy": {"lower": -3000.0, "upper": 3000.0},
    "b2.edge_offset_k": {"lower": -3000.0, "upper": 3000.0},
    "b1.mass_me": {"lower": 0.05, "upper": 5.0},
    "b2.mass_ratio": {"lower": 0.1, "upper": 20.0},
    "b2.weight": {"lower": 0.1, "upper": 10.0},
    "A": {"lower": 1e3, "upper": 1e6},
}


def fit(**changes: Any) -> dict[str, Any]:
    start = TRUE | {
        "fermi_energy": -900.0,
        "b2.edge_offset_k": -1200.0,
        "b1.mass_me": 0.4,
        "b2.mass_ratio": 2.5,
        "b2.weight": 1.0,
        "A": 4e4,
    }
    return {
        "model": "kpb",
        "parameterization": "band_composition_v1",
        "bands": BANDS,
        "fit_mode": "kpb_s_rho_rh",
        "scattering": "acPh",
        "start": start,
        "bounds": FIT_BOUNDS,
        "held": ["kane_gap_ev"],
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "measurements": measured(),
        "algorithm": "fit-engine-v1",
        "starts": 0,
        "relative_errors": {"seebeck": 1e-3, "resistivity": 1e-3, "hall": 1e-3},
    } | changes


def test_a_fit_runs_the_engine_and_recovers_the_parameters(client: TestClient) -> None:
    response = client.post("/api/fit", json=fit())
    assert response.status_code == 200, response.text
    lines = [line for line in response.text.splitlines() if line.startswith("data: ")]
    last = json.loads(lines[-1].removeprefix("data: "))
    assert last["type"] == "done", last
    result = last["result"]
    assert result["status"] == "converged"
    assert result["algorithm"] == "fit-engine-v1"
    for name in FIT_BOUNDS:
        assert result["parameters"][name] == pytest.approx(TRUE[name], rel=1e-4), name
    assert result["parameter_status"]["kane_gap_ev"] == "held"


def test_a_fit_with_grain_boundaries_ends_with_a_result(client: TestClient) -> None:
    boundary = {"gb_ratio": 1.0, "gb_barrier_k": 500.0}
    boundary_bounds = {
        "gb_ratio": {"lower": 0.01, "upper": 100.0},
        "gb_barrier_k": {"lower": 0.0, "upper": 3000.0},
    }
    base = fit()
    response = client.post(
        "/api/fit",
        json=fit(
            scattering="acPhGB",
            start=base["start"] | boundary,
            bounds=FIT_BOUNDS | boundary_bounds,
        ),
    )
    assert response.status_code == 200, response.text
    lines = [line for line in response.text.splitlines() if line.startswith("data: ")]
    last = json.loads(lines[-1].removeprefix("data: "))
    assert last["type"] == "done", last
    assert set(boundary) <= set(last["result"]["parameters"])


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"algorithm": "verified-sequential-v2"}, "unsupported_algorithm"),
        ({"bounds": FIT_BOUNDS | {"A": {"lower": 0.0, "upper": 1e6}}}, "nonpositive_bound"),
        (
            {
                "held": [],
                "bounds": FIT_BOUNDS | {"kane_gap_ev": {"lower": 0.0, "upper": 5.0}},
            },
            "nonpositive_bound",
        ),
    ],
)
def test_invalid_fits_are_refused_before_they_run(
    client: TestClient, changes: dict[str, Any], code: str
) -> None:
    response = client.post("/api/fit", json=fit(**changes))
    assert response.status_code == 422, response.text
    assert code in {detail["code"] for detail in response.json()["details"]}

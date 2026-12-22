"""P36 (#282): three parabolic bands through `band_composition_v1` in the API."""

import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_core.model_interface import BandStructure, CurveRequest
from seeband_core.three_band_model import ThreeBandModel

BANDS = [{"type": "vb", "valleys": 2}, {"type": "cb", "valleys": 6}, {"type": "vb", "valleys": 3}]
STRUCTURE = BandStructure(("vb", "cb", "vb"), (2, 6, 3))
TRUE = {
    "fermi_energy": -200.0,
    "b2.edge_offset_k": 600.0,
    "b3.edge_offset_k": -400.0,
    "b1.mass_me": 1.2,
    "b2.mass_ratio": 0.7,
    "b3.mass_ratio": 1.5,
    "b2.weight": 1.0,
    "b3.weight": 1.0,
    "A": 5e4,
    "F": 200.0,
    "b1.crossover_ratio": 0.0,
    "b2.crossover_ratio": 0.1,
    "b3.crossover_ratio": 1.0,
}
T = np.linspace(100.0, 800.0, 15)


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def calc(**changes: Any) -> dict[str, Any]:
    return {
        "model": "tpb",
        "parameterization": "band_composition_v1",
        "bands": BANDS,
        "fit_mode": "tpb_s_rho_rh",
        "scattering": "acPh",
        "parameters": TRUE,
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "points": 15,
    } | changes


def measured(fit_mode: str = "tpb_s_rho_rh") -> dict[str, Any]:
    found = (
        ThreeBandModel()
        .calculate(CurveRequest(fit_mode, TRUE, 100.0, 800.0, 15, "acPh", band_structure=STRUCTURE))
        .curves
    )
    keys = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}
    keys |= {"hall": "hall_m3_per_c"}
    return {
        q: {"temperature_k": T.tolist(), "values": found[k].tolist()}
        for q, k in keys.items()
        if k in found
    }


def test_three_bands_are_listed_only_for_band_composition(client: TestClient) -> None:
    default = client.get("/api/models").json()["models"]
    assert "tpb" not in {m["id"] for m in default}
    listed = client.get("/api/models", params={"parameterization": "band_composition_v1"})
    # Kane + parabolic (#284) is a band composition too: test_kane_parabolic_api.py.
    assert [m["id"] for m in listed.json()["models"]] == ["tpb", "kpb"]
    modes = listed.json()["models"][0]["fit_modes"]
    assert [m["id"] for m in modes] == ["tpb_s", "tpb_s_rho", "tpb_s_rho_rh"]
    # Grain boundaries go with resistivity only.
    base = ["acPh", "dis", "acPhDis", "ionized"]
    assert modes[0]["scattering"] == base
    assert all(m["scattering"] == [*base, "acPhGB", "disGB", "acPhDisGB"] for m in modes[1:])
    assert listed.headers["ETag"] != client.get("/api/models").headers["ETag"]


def test_the_calculation_is_that_of_the_core(client: TestClient) -> None:
    response = client.post("/api/calc", json=calc())
    assert response.status_code == 200, response.text
    expected = ThreeBandModel().calculate(
        CurveRequest("tpb_s_rho_rh", TRUE, 100.0, 800.0, 15, "acPh", band_structure=STRUCTURE)
    )
    for name, values in expected.curves.items():
        assert response.json()["curves"][name] == values.tolist(), name


def test_rmse_compares_at_the_measured_temperatures(client: TestClient) -> None:
    response = client.post("/api/calc", json=calc(measurements=measured()))
    assert response.status_code == 200, response.text
    for quantity, rmse in response.json()["rmse"].items():
        assert rmse["value"] == pytest.approx(0.0, abs=1e-9), quantity


def test_the_band_diagram_draws_three_bands(client: TestClient) -> None:
    body = {k: v for k, v in calc().items() if k in ("model", "parameterization", "bands")}
    response = client.post(
        "/api/band-diagram", json=body | {"fit_mode": "tpb_s_rho_rh", "parameters": TRUE}
    )
    assert response.status_code == 200, response.text
    assert set(response.json()["curves"]) == {
        "band_1_energy_k",
        "band_2_energy_k",
        "band_3_energy_k",
        "fermi_energy_k",
    }


def test_ionized_is_calculated_with_the_owner_weight_bounds(client: TestClient) -> None:
    response = client.post("/api/calc", json=calc(scattering="ionized"))
    assert response.status_code == 200, response.text
    models = client.get("/api/models", params={"parameterization": "band_composition_v1"})
    tpb = next(m for m in models.json()["models"] if m["id"] == "tpb")
    for mode in tpb["fit_modes"]:
        assert "ionized" in mode["scattering"]
        overrides = {p["name"]: p for p in mode["parameter_overrides"].get("ionized", [])}
        if mode["id"] == "tpb_s":
            # S-only holds the weights as they are; ionized changes only their text.
            base = {p["name"]: p for p in mode["parameters"]}
            for name, spec in overrides.items():
                assert spec == base[name] | {"meaning": spec["meaning"]}
        else:
            # The project owner's 0.1–10 (2026-12-09), as for the other scattering laws.
            assert overrides["b2.weight"]["fit_bounds"] == {"lower": 0.1, "upper": 10}
            assert overrides["b3.weight"]["fit_bounds"] == {"lower": 0.1, "upper": 10}


@pytest.mark.parametrize(
    "changes",
    [
        {"parameterization": "legacy_fermi"},
        {"bands": None},
        {"bands": BANDS[:2]},
        {"bands": [*BANDS, BANDS[0]]},
        {"bands": [{"type": "vb", "valleys": 0}, *BANDS[1:]]},
        {"bands": [{"type": "xb", "valleys": 1}, *BANDS[1:]]},
        {"band_configuration": "vb_cb"},
    ],
)
def test_three_bands_need_three_band_inputs(client: TestClient, changes: dict[str, Any]) -> None:
    response = client.post("/api/calc", json=calc(**changes))
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_bands_belong_to_three_bands_only(client: TestClient) -> None:
    response = client.post(
        "/api/calc",
        json={
            "model": "spb",
            "fit_mode": "spb_s",
            "parameters": {"band_mass": 1.0, "fermi_energy": 100.0},
            "min_temperature_k": 100.0,
            "max_temperature_k": 500.0,
            "bands": BANDS,
        },
    )
    assert response.status_code == 422
    response = client.post(
        "/api/calc",
        json={
            "model": "spb",
            "parameterization": "band_composition_v1",
            "fit_mode": "spb_s",
            "parameters": {"band_mass": 1.0, "fermi_energy": 100.0},
            "min_temperature_k": 100.0,
            "max_temperature_k": 500.0,
            "bands": BANDS,
        },
    )
    assert response.status_code == 422


FIT_BOUNDS = {
    "fermi_energy": {"lower": -1000.0, "upper": 1000.0},
    "b2.edge_offset_k": {"lower": -3000.0, "upper": 3000.0},
    "b3.edge_offset_k": {"lower": -3000.0, "upper": 3000.0},
    "b1.mass_me": {"lower": 0.1, "upper": 10.0},
    "b2.mass_ratio": {"lower": 0.05, "upper": 20.0},
    "b3.mass_ratio": {"lower": 0.05, "upper": 20.0},
    "A": {"lower": 1e3, "upper": 1e6},
}


def fit(**changes: Any) -> dict[str, Any]:
    start = TRUE | {"fermi_energy": -150.0, "b2.edge_offset_k": 500.0, "b1.mass_me": 1.0}
    return {
        "model": "tpb",
        "parameterization": "band_composition_v1",
        "bands": BANDS,
        "fit_mode": "tpb_s_rho_rh",
        "scattering": "acPh",
        "start": start,
        "bounds": FIT_BOUNDS,
        "held": ["b2.weight", "b3.weight"],
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "measurements": measured(),
        "algorithm": "fit-engine-v1",
        # One start and precise errors: these tests are of the contract, not of the multistart.
        "starts": 0,
        "relative_errors": {"seebeck": 1e-3, "resistivity": 1e-3, "hall": 1e-3},
    } | changes


def events(response: Any) -> list[dict[str, Any]]:
    return [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]


def test_a_fit_runs_the_engine_and_reports_its_algorithm(client: TestClient) -> None:
    response = client.post("/api/fit", json=fit())
    assert response.status_code == 200, response.text
    last = events(response)[-1]
    assert last["type"] == "done", last
    result = last["result"]
    assert result["status"] == "converged"
    assert result["algorithm"] == "fit-engine-v1"
    for name in FIT_BOUNDS:
        assert result["parameters"][name] == pytest.approx(TRUE[name], rel=1e-8, abs=1e-6), name
        assert result["parameter_errors"][name] > 0
    assert result["parameter_status"]["b2.weight"] == "held"
    accepted = result["accepted"]
    assert set(accepted["bounds"]) == set(FIT_BOUNDS)
    assert accepted["error_model"] == "relative"
    assert accepted["errors"] == {"seebeck": 1e-3, "resistivity": 1e-3, "hall": 1e-3}
    assert (accepted["budget_s"], accepted["starts"], accepted["seed"]) == (150.0, 0, 1)
    engine = result["diagnostics"]["engine"]
    assert engine["dof"] > 0 and engine["chi2"] < 1e-9
    assert set(engine["adequacy"]) == {"seebeck", "resistivity", "hall"}
    assert engine["alternatives"] == []


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"algorithm": "verified-sequential-v2"}, "unsupported_algorithm"),
        ({"algorithm": "joint-least-squares-v1"}, "unsupported_algorithm"),
        ({"budget_s": 500.0}, "less_than_equal"),
        ({"starts": -1}, "greater_than_equal"),
        ({"measured_points": {"seebeck": 0}}, "greater_than_equal"),
        ({"bounds": FIT_BOUNDS | {"b2.mass_ratio": {"lower": -1.0, "upper": 20.0}}}, None),
        ({"bounds": {k: v for k, v in FIT_BOUNDS.items() if k != "A"}}, "missing_bounds"),
        ({"bounds": FIT_BOUNDS | {"A": {"lower": 0.0, "upper": 1e6}}}, "nonpositive_bound"),
    ],
)
def test_invalid_fits_are_refused_before_they_run(
    client: TestClient, changes: dict[str, Any], code: str | None
) -> None:
    response = client.post("/api/fit", json=fit(**changes))
    assert response.status_code == 422, response.text
    codes = {detail["code"] for detail in response.json()["details"]}
    assert (code or "negative_bound") in codes


def test_a_negative_edge_bound_is_allowed(client: TestClient) -> None:
    # An edge offset is signed: only magnitudes need nonnegative bounds.
    body = fit(bounds=FIT_BOUNDS, held=["b2.weight", "b3.weight", "b1.mass_me", "A"])
    body["bounds"] = {k: v for k, v in FIT_BOUNDS.items() if k not in ("b1.mass_me", "A")}
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200, response.text


def _spb_engine_fit() -> dict[str, Any]:
    return {
        "model": "spb",
        "fit_mode": "spb_s",
        "start": {"band_mass": 1.0, "fermi_energy": 100.0},
        "bounds": {"fermi_energy": {"lower": -3000.0, "upper": 3000.0}},
        "held": [],
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "measurements": {"seebeck": measured()["seebeck"]},
        "algorithm": "fit-engine-v1",
        "starts": 2,
        "budget_s": 30.0,
    }


def test_spb_fits_on_the_engine_and_records_its_options(client: TestClient) -> None:
    response = client.post("/api/fit", json=_spb_engine_fit())
    assert response.status_code == 200, response.text
    result = events(response)[-1]["result"]
    assert result["algorithm"] == "fit-engine-v1"
    assert result["accepted"]["error_model"] == "relative"
    assert result["accepted"]["starts"] == 2 and result["accepted"]["budget_s"] == 30.0
    assert result["diagnostics"]["engine"]["starts_requested"] == 3


def test_legacy_dpb_refuses_the_engine(client: TestClient) -> None:
    body = _spb_engine_fit() | {
        "model": "dpb",
        "fit_mode": "dpb_s",
        "start": {"m_eff": 1.0, "band_gap": 1000.0, "fermi_energy": -100.0},
        "held": ["m_eff", "band_gap"],
        "band_1_degeneracy": 1.0,
        "band_2_degeneracy": 1.0,
    }
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422
    assert "unsupported_algorithm" in {d["code"] for d in response.json()["details"]}


def test_absolute_error_scales_are_recorded_with_the_fit(client: TestClient) -> None:
    scales = {"seebeck": 1e-6, "resistivity": 1e-8, "hall": 1e-9}
    body = fit(error_scales=scales)
    del body["relative_errors"]
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200, response.text
    result = events(response)[-1]["result"]
    assert result["accepted"]["error_model"] == "absolute"
    assert result["accepted"]["error_scales"] == scales
    objectives = result["diagnostics"]["objectives"]
    assert set(objectives) == {"joint", "seebeck", "resistivity", "hall"}


def test_absolute_errors_need_every_quantity_and_exclude_relative_ones(client: TestClient) -> None:
    body = fit(error_scales={"hall": 1e-9})
    del body["relative_errors"]
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422
    assert "missing_error_scale" in {d["code"] for d in response.json()["details"]}
    response = client.post(
        "/api/fit", json=fit(error_scales={"seebeck": 1e-6, "resistivity": 1e-8, "hall": 1e-9})
    )
    assert response.status_code == 422
    assert "error_model_conflict" in {d["code"] for d in response.json()["details"]}


def test_a_short_budget_returns_the_best_point_reached(client: TestClient) -> None:
    # Far shorter than one start takes, so that a faster model cannot finish every start in time.
    response = client.post("/api/fit", json=fit(starts=8, budget_s=0.01))
    assert response.status_code == 200, response.text
    result = events(response)[-1]["result"]
    assert result["status"] == "budget_reached"
    assert result["diagnostics"]["engine"]["starts_not_reached"] > 0


@pytest.mark.parametrize("scales", [{"hall": 0.0}, {"hall": -1.0}])
def test_errors_must_be_positive(client: TestClient, scales: dict[str, float]) -> None:
    response = client.post("/api/fit", json=fit(relative_errors=scales))
    assert response.status_code == 422


def test_errors_belong_to_the_mode_and_the_engine(client: TestClient) -> None:
    body = fit(fit_mode="tpb_s_rho", relative_errors={"hall": 0.1})
    body["measurements"] = {k: v for k, v in body["measurements"].items() if k != "hall"}
    body["bounds"] = {k: v for k, v in FIT_BOUNDS.items() if k != "b1.mass_me"}
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422
    assert ["body", "relative_errors", "hall"] in [
        d["location"] for d in response.json()["details"]
    ]
    response = client.post(
        "/api/fit",
        json={
            "model": "spb",
            "fit_mode": "spb_s",
            "start": {"band_mass": 1.0, "fermi_energy": 100.0},
            "bounds": {"fermi_energy": {"lower": -3000.0, "upper": 3000.0}},
            "min_temperature_k": 100.0,
            "max_temperature_k": 800.0,
            "measurements": {"seebeck": measured()["seebeck"]},
            "error_scales": {"seebeck": 1e-6},
        },
    )
    assert response.status_code == 422
    assert "error_scales_not_in_algorithm" in {d["code"] for d in response.json()["details"]}


def test_interpolated_data_count_as_their_measured_points(client: TestClient) -> None:
    response = client.post("/api/fit", json=fit(measured_points={"seebeck": 5, "resistivity": 5}))
    assert response.status_code == 200, response.text
    engine = events(response)[-1]["result"]["diagnostics"]["engine"]
    assert engine["adequacy"]["seebeck"]["points"] == 5
    assert engine["adequacy"]["hall"]["points"] == len(measured()["hall"]["values"])


def test_an_engine_fit_streams_its_iterations_before_the_result(client: TestClient) -> None:
    response = client.post("/api/fit", json=fit())
    assert response.status_code == 200, response.text
    stream = events(response)
    iterations = [e for e in stream if e["type"] == "iteration"]
    assert stream[-1]["type"] == "done" and iterations
    assert all(e["stage"] in ("quick", "all", "final") for e in iterations)
    assert all(e["chi2"] >= 0 and e["elapsed_s"] >= 0 for e in iterations)
    assert set(iterations[-1]["parameters"]) == set(stream[-1]["result"]["parameters"])
    numbers = [e["iteration"] for e in iterations]
    assert numbers == sorted(set(numbers))


def test_a_verified_fit_counts_interpolated_data_as_their_measured_points(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/fit",
        json={
            "model": "spb",
            "fit_mode": "spb_s",
            "start": {"band_mass": 1.0, "fermi_energy": 100.0},
            "bounds": {"fermi_energy": {"lower": -3000.0, "upper": 3000.0}},
            "min_temperature_k": 100.0,
            "max_temperature_k": 800.0,
            "measurements": {"seebeck": measured()["seebeck"]},
            "measured_points": {"seebeck": 5},
        },
    )
    assert response.status_code == 200, response.text
    result = events(response)[-1]["result"]
    assert result["algorithm"] == "verified-sequential-v2"
    stated = result["diagnostics"]["stated_errors"]
    assert stated["points_counted"] == {"seebeck": 5}
    # spb_s fits E_F only.
    assert stated["dof"] == 5 - 1


def test_measured_points_of_a_quantity_the_mode_does_not_use_are_refused(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/fit",
        json={
            "model": "spb",
            "fit_mode": "spb_s",
            "start": {"band_mass": 1.0, "fermi_energy": 100.0},
            "min_temperature_k": 100.0,
            "max_temperature_k": 800.0,
            "measurements": {"seebeck": measured()["seebeck"]},
            "measured_points": {"seebeck": 5, "hall": 3},
        },
    )
    assert response.status_code == 422
    assert ["body", "measured_points", "hall"] in [
        d["location"] for d in response.json()["details"]
    ]

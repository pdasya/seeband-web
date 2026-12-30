from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from potential import start
from seeband_api.app.main import create_app
from seeband_api.domains.parse.schemas import ParseResponse
from seeband_core.demo_dataset import demo_table_text, load_demo_dataset

DATASET = load_demo_dataset()


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def demo(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/demo")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def test_it_has_the_shape_and_values_of_a_parsed_file(
    client: TestClient, demo: dict[str, Any]
) -> None:
    parsed = client.post("/api/parse", json={"text": demo_table_text(DATASET)})

    assert parsed.status_code == 200
    assert parsed.json() == {name: demo[name] for name in parsed.json()}
    assert set(ParseResponse.model_fields) - set(demo) == set()


def test_it_is_labelled_synthetic(demo: dict[str, Any]) -> None:
    assert demo["synthetic"] is True
    assert demo["message_key"] == "demo_dataset.synthetic"
    assert demo["known_issues"] == []


def test_it_says_what_generated_it(demo: dict[str, Any]) -> None:
    assert (demo["model"], demo["fit_mode"], demo["scattering"]) == ("dpb", "dpb_s_rho_rh", "acPh")
    assert demo["true_parameters"] == DATASET.true_parameters
    assert demo["noise"] == DATASET.noise


def test_it_holds_the_stored_data_exactly(demo: dict[str, Any]) -> None:
    assert demo["errors"] == []
    assert demo["warnings"] == []
    assert demo["row_count"] == 31
    assert set(demo["measurements"]) == set(DATASET.measurements)
    for quantity, measurement in DATASET.measurements.items():
        sent = demo["measurements"][quantity]
        assert np.array_equal(sent["temperature_k"], measurement.temperature_k)
        assert np.array_equal(sent["values"], measurement.values)


def test_migrated_true_parameters_give_a_curve_near_the_data(
    client: TestClient, demo: dict[str, Any]
) -> None:
    """As the README says, and through what a client has: the responses of the API."""
    valleys = {"band_1_degeneracy": 1, "band_2_degeneracy": 1}
    migrated = client.post(
        "/api/dpb/migrate",
        json={"parameters": demo["true_parameters"], "m1": demo["true_parameters"]["m1"]} | valleys,
    )
    assert migrated.status_code == 200, migrated.text
    point = migrated.json()
    temperature_k = demo["measurements"]["seebeck"]["temperature_k"]

    answer = client.post(
        "/api/calc",
        json={
            "model": demo["model"],
            "parameterization": "explicit_potential_v1",
            "band_configuration": point["band_configuration"],
            "fit_mode": demo["fit_mode"],
            "scattering": demo["scattering"],
            "parameters": start("dpb", demo["fit_mode"])
            | point["parameters"]
            | {"mu_300_k": point["mu_300_k"]},
            "min_temperature_k": min(temperature_k),
            "max_temperature_k": max(temperature_k),
            "measurements": {
                quantity: {key: item[key] for key in ("temperature_k", "values")}
                for quantity, item in demo["measurements"].items()
            },
        }
        | valleys,
    )

    assert answer.status_code == 200, answer.text
    rmse = answer.json()["rmse"]
    assert set(rmse) == {"seebeck", "resistivity", "hall"}
    # The data's noise on S is 1 µV/K, which comes to about 1,2 % of S over the demo's points.
    # That of ρ and R_H is 0.5 % each.
    assert all(quantity["unit"] == "%" for quantity in rmse.values())
    assert rmse["seebeck"]["value"] < 2.0
    assert rmse["resistivity"]["value"] < 1.0
    assert rmse["hall"]["value"] < 1.0


def test_its_example_in_the_contract_is_the_real_response(demo: dict[str, Any]) -> None:
    contract = create_app().openapi()
    media = contract["paths"]["/api/demo"]["get"]["responses"]["200"]["content"]["application/json"]

    assert media["examples"]["demo"]["value"] == demo

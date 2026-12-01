"""`POST /api/fit/stability` (P23, #180): profiles and fit-range stability on request."""

from collections.abc import Iterator
from typing import Any

import pytest
from accepted_fit import accepted
from fastapi.testclient import TestClient
from running_server import read_events
from seeband_api.fit_stability import time_budget_s
from seeband_api.main import create_app
from seeband_core.demo_dataset import load_demo_dataset
from seeband_core.model_catalog import registry
from seeband_core.model_interface import FitRequest
from seeband_core.model_scales import default_start

DEMO = load_demo_dataset().measurements


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _body(**changes: Any) -> dict[str, Any]:
    mode = registry.get("dpb").describe().fit_mode("dpb_s")
    return accepted(
        {
            "model": "dpb",
            "fit_mode": "dpb_s",
            "start": default_start(mode),
            "min_temperature_k": float(DEMO["seebeck"].temperature_k.min()),
            "max_temperature_k": float(DEMO["seebeck"].temperature_k.max()),
            "measurements": {
                "seebeck": {
                    "temperature_k": DEMO["seebeck"].temperature_k.tolist(),
                    "values": DEMO["seebeck"].values.tolist(),
                }
            },
        }
        | changes
    )


def _fitted_values() -> dict[str, float]:
    mode = registry.get("dpb").describe().fit_mode("dpb_s")
    result = registry.get("dpb").fit(
        FitRequest("dpb_s", {"seebeck": DEMO["seebeck"]}, default_start(mode))
    )
    assert result.status == "converged"
    return {name: float(value) for name, value in result.parameters.items()}


def test_a_converged_fit_gets_sub_range_refits_and_a_done_event(client: TestClient) -> None:
    values = _fitted_values()
    response = client.post("/api/fit/stability", json=_body(values=values))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = list(read_events(iter(response.text.splitlines())))
    assert events[0] == {"type": "started"}
    progress = [event for event in events if event["type"] == "progress"]
    assert progress[0]["step"] == "centre"
    assert [event["step"] for event in progress].count("sub_range") == 2
    last = events[-1]
    assert last["type"] == "done", last
    result = last["result"]
    assert result["centre_status"] == "converged"
    assert result["complete"] is True
    assert result["profile_threshold"] == 3.84
    assert [sub["name"] for sub in result["sub_ranges"]] == ["lower", "upper"]
    # The synthetic demo S data come from the model itself, so no parameter depends on the range.
    assert result["range_dependent"] == []
    for sub in result["sub_ranges"]:
        assert sub["status"] == "converged"
        assert {c["finding"] for c in sub["by_parameter"].values()} == {"consistent"}


def test_values_with_an_unknown_name_are_refused(client: TestClient) -> None:
    values = _fitted_values() | {"nope": 1.0}
    response = client.post("/api/fit/stability", json=_body(values=values))
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_fit"
    locations = [detail["location"] for detail in response.json()["details"]]
    assert ["body", "values", "nope"] in locations


def test_the_legacy_method_is_refused(client: TestClient) -> None:
    values = _fitted_values()
    response = client.post(
        "/api/fit/stability", json=_body(values=values, algorithm="legacy-sequential-v1")
    )
    assert response.status_code == 422
    assert ["body", "algorithm"] in [detail["location"] for detail in response.json()["details"]]


def test_the_budget_leaves_a_margin_before_the_fit_time_limit() -> None:
    assert time_budget_s(180.0) == pytest.approx(153.0)
    assert time_budget_s(20.0) == pytest.approx(15.0)
    assert time_budget_s(3.0) == 0.0

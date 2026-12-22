"""`POST /api/start`: start values from the data for the fit request it is sent."""

import asyncio
from collections.abc import Iterator
from typing import Any

import fit_functions
import numpy as np
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_api.domains.fit import service as fit_service
from seeband_api.domains.fit.runner import FitRunner
from seeband_api.domains.fit.schemas import StartRequest
from seeband_api.shared.errors import ApiError
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest

T = [float(t) for t in np.linspace(300.0, 700.0, 9)]


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _body(seebeck: list[float], start: dict[str, float], **changes: object) -> dict[str, object]:
    return {
        "model": "spb",
        "fit_mode": "spb_s",
        "scattering": "acPh",
        "algorithm": "fit-engine-v1",
        "start": start,
        "bounds": {"fermi_energy": {"lower": -3000.0, "upper": 3000.0}},
        "min_temperature_k": 300.0,
        "max_temperature_k": 700.0,
        "measurements": {"seebeck": {"temperature_k": T, "values": seebeck}},
    } | changes


def _seebeck(band_mass: float, fermi_energy: float) -> list[float]:
    curves = (
        registry.get("spb")
        .calculate(
            CurveRequest(
                "spb_s",
                {"band_mass": band_mass, "fermi_energy": fermi_energy},
                300.0,
                700.0,
                len(T),
                "acPh",
            )
        )
        .curves
    )
    return [float(v) for v in curves["seebeck_v_per_k"]]


def test_p_type_data_turn_the_default_n_type_start(client: TestClient) -> None:
    response = client.post(
        "/api/start",
        json=_body(_seebeck(-1.01, -400.0), {"band_mass": 1.01, "fermi_energy": 100.0}),
    )
    assert response.status_code == 200
    answer = response.json()
    assert answer["carrier_type"] == "p"
    assert answer["carrier_type_from_s"] is True
    assert answer["values"]["band_mass"] < 0
    assert answer["values"]["fermi_energy"] == pytest.approx(-400.0, rel=0.05)
    assert answer["source"] == "prefit"


def test_only_points_in_the_fit_range_count(client: TestClient) -> None:
    # The two hottest points say p-type, but they lie outside the range.
    seebeck = _seebeck(1.01, 400.0)
    seebeck[-2:] = [abs(v) for v in seebeck[-2:]]
    response = client.post(
        "/api/start",
        json=_body(seebeck, {"band_mass": -1.01, "fermi_energy": -100.0}, max_temperature_k=550.0),
    )
    assert response.status_code == 200
    assert response.json()["carrier_type"] == "n"


def test_a_request_the_fit_refuses_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/start", json=_body(_seebeck(1.01, 400.0), {"band_mass": 1.01}, fit_mode="nope")
    )
    assert response.status_code == 422


def test_a_hall_sign_against_s_is_reported_and_left_as_it_is(client: TestClient) -> None:
    hall = {"temperature_k": T, "values": [1e-7 + 1e-9 * i for i in range(len(T))]}
    body = _body(_seebeck(1.01, 400.0), {"band_mass": 1.01, "fermi_energy": 100.0})
    answer = client.post("/api/start", json=body | {"hall_check": hall}).json()
    assert answer["carrier_type"] == "n"
    assert answer["hall_sign_conflict"] is True
    flipped = {"temperature_k": T, "values": [-v for v in hall["values"]]}
    answer = client.post("/api/start", json=body | {"hall_check": flipped}).json()
    assert answer["hall_sign_conflict"] is False


def test_hall_check_holds_no_more_points_than_a_measurement(client: TestClient) -> None:
    limit = client.app.state.settings.max_points  # type: ignore[attr-defined]
    temperature = [300.0 + 400.0 * i / limit for i in range(limit + 1)]
    hall = {"temperature_k": temperature, "values": [1e-7] * len(temperature)}
    body = _body(_seebeck(1.01, 400.0), {"band_mass": 1.01}) | {"hall_check": hall}
    response = client.post("/api/start", json=body)
    assert response.status_code == 422
    assert response.json()["details"][0]["code"] == "too_many_points"
    assert response.json()["details"][0]["location"] == ["body", "hall_check"]


def test_a_start_counts_as_a_fit_of_its_client_without_waiting_for_its_fits(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = client.app.state.fit_runner  # type: ignore[attr-defined]
    submitted: list[dict[str, object]] = []
    submit = runner.submit

    def recorded(*args: object, **options: Any) -> object:
        submitted.append(options)
        return submit(*args, **options)

    monkeypatch.setattr(runner, "submit", recorded)
    response = client.post(
        "/api/start",
        json=_body(_seebeck(1.01, 400.0), {"band_mass": 1.01, "fermi_energy": 100.0}),
    )

    assert response.status_code == 200, response.text
    assert [(o["client"], o["takes_turn"]) for o in submitted] == [("testclient", False)]


def test_a_start_whose_client_has_gone_ends_its_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fit_service, "run_start", fit_functions.hang_with_arguments)
    runner = FitRunner(1, 0, 30.0, max_per_client=1)
    body = StartRequest.model_validate(
        _body(_seebeck(1.01, 400.0), {"band_mass": 1.01, "fermi_energy": 100.0})
    )

    async def gone() -> bool:
        return True

    async def main() -> None:
        with pytest.raises(ApiError) as raised:
            await asyncio.wait_for(fit_service.find_start(body, runner, 2000, "x", gone), 10.0)
        assert raised.value.code == "start_abandoned"
        assert not runner._running
        assert not runner._by_client

    asyncio.run(main())

"""`POST /api/calc/batch` answers each kind exactly as `POST /api/calc` does, from one job."""

import json
import logging
import time
from collections.abc import Iterator
from typing import Any

import numpy as np
import pool_functions
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_api.app.settings import Settings
from seeband_api.domains.calc import service, worker
from seeband_api.domains.calc.schemas import (
    MAX_BATCH_KINDS,
    MAX_POINTS,
    CalcBatchRequest,
    CalcBatchResponse,
)
from seeband_api.domains.calc.worker import CalcOutcome, KindOutOfTime, calculate_each
from seeband_api.shared.calc_pool import CalcPool
from seeband_api.shared.request_limits import RequestLimitsMiddleware
from seeband_core.model_catalog import registry
from seeband_core.model_interface import ALL_CURVE_KINDS, CurveRequest

# Every band setup the API takes, with the bands the web app sends for it.
_COMPOSITION = {"parameterization": "band_composition_v1"}
SETUPS: dict[str, tuple[str, dict[str, Any]]] = {
    "spb": ("spb", {}),
    "skb": ("skb", {}),
    "dpb": (
        "dpb",
        {"parameterization": "explicit_potential_v1", "band_configuration": "vb_cb"},
    ),
    "dpb_explicit_density": (
        "dpb",
        {
            "parameterization": "explicit_density_v1",
            "band_configuration": "vb_cb",
            "net_electron_density_per_m3": -1.0e26,
        },
    ),
    "dpb_explicit_slope": (
        "dpb",
        {
            "parameterization": "explicit_potential_v1",
            "band_configuration": "vb_cb",
            "band_offset_slope_ev_per_k": -3.0e-4,
        },
    ),
    "tpb": (
        "tpb",
        _COMPOSITION
        | {
            "bands": [
                {"type": "vb", "valleys": 1},
                {"type": "cb", "valleys": 1},
                {"type": "vb", "valleys": 1},
            ]
        },
    ),
    "kpb": (
        "kpb",
        _COMPOSITION
        | {
            "bands": [
                {"type": "vb", "valleys": 1, "shape": "kane"},
                {"type": "vb", "valleys": 1, "shape": "parabolic"},
            ]
        },
    ),
}
_MEASUREMENTS = {
    "seebeck": {"temperature_k": [100.0, 300.0, 500.0], "values": [2.0e-4, 9.0e-5, 2.0e-5]},
    "resistivity": {"temperature_k": [100.0, 300.0, 500.0], "values": [4.0e-5, 6.0e-5, 4.0e-5]},
    "hall": {"temperature_k": [100.0, 300.0, 500.0], "values": [-1.0e-8, -2.0e-8, -1.0e-8]},
}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def models(client: TestClient) -> dict[str, dict[str, Any]]:
    """Each setup's description, as `GET /api/models` gives it for its parameterization."""
    found = {}
    for setup, (model, inputs) in SETUPS.items():
        parameterization = inputs.get("parameterization", "legacy_fermi")
        response = client.get(
            "/api/models",
            params={"parameterization": parameterization, "filling": "chemical_potential"},
        )
        found[setup] = next(m for m in response.json()["models"] if m["id"] == model)
    return found


def _cases() -> list[tuple[str, str, str | None]]:
    """Every setup with its richest and its S-only mode, and DPB's other scattering laws, whose
    mobility fails for ionized impurities."""
    cases: list[tuple[str, str, str | None]] = []
    for setup, (model, _) in SETUPS.items():
        cases += [(setup, f"{model}_s", None), (setup, f"{model}_s_rho_rh", "acPh")]
    cases += [("dpb", "dpb_s_rho", scattering) for scattering in ("dis", "acPhDis", "ionized")]
    cases += [("spb", "spb_s_rho_rh", "ionized")]
    return cases


def _inputs(
    models: dict[str, dict[str, Any]], setup: str, fit_mode_id: str, scattering: str | None
) -> dict[str, Any]:
    model, inputs = SETUPS[setup]
    fit_mode = next(mode for mode in models[setup]["fit_modes"] if mode["id"] == fit_mode_id)
    # A mode with scattering laws needs one, also with S alone.
    if scattering is None and fit_mode.get("scattering"):
        scattering = fit_mode["scattering"][0]
    parameters = {spec["name"]: spec["core_range"]["default"] for spec in fit_mode["parameters"]}
    for spec in (fit_mode.get("parameter_overrides") or {}).get(scattering, []):
        parameters[spec["name"]] = spec["core_range"]["default"]
    return {
        "model": model,
        **inputs,
        "fit_mode": fit_mode_id,
        "scattering": scattering,
        "parameters": parameters,
        "min_temperature_k": 1.0,
        "max_temperature_k": 800.0,
        "points": 24,
        # As the web app sends them; band compositions take a valley count instead.
        **({} if "bands" in inputs else {"band_1_degeneracy": 1.0, "band_2_degeneracy": 1.0}),
    }


def _exact(value: Any) -> str:
    # The text of the JSON, so that -0.0 and 0.0 stay apart, as every other last bit does.
    return json.dumps(value, sort_keys=True)


def _same_as_single(
    client: TestClient, inputs: dict[str, Any], kinds: list[str]
) -> list[dict[str, Any]]:
    batch = client.post("/api/calc/batch", json=inputs | {"kinds": kinds})
    assert batch.status_code == 200, batch.text
    items = batch.json()["results"]
    assert [item["kind"] for item in items] == kinds
    for index, item in enumerate(items):
        single = client.post("/api/calc", json=inputs | {"kind": item["kind"]})
        assert item["status"] == single.status_code
        if single.status_code == 200:
            assert "error" not in item
            assert _exact(item["result"]) == _exact(single.json())
        else:
            assert "result" not in item
            # The detail names the kind where it is in each request, and an error with all its
            # details has no count of those left out, given as null in an item.
            expected = single.json()
            for detail in expected["details"]:
                if detail["location"] == ["body", "kind"]:
                    detail["location"] = ["body", "kinds", index]
            error = {name: value for name, value in item["error"].items() if value is not None}
            assert _exact(error) == _exact(expected)
    return items


@pytest.mark.parametrize(("setup", "fit_mode_id", "scattering"), _cases())
def test_every_kind_is_that_of_its_own_request(
    client: TestClient,
    models: dict[str, dict[str, Any]],
    setup: str,
    fit_mode_id: str,
    scattering: str | None,
) -> None:
    items = _same_as_single(
        client, _inputs(models, setup, fit_mode_id, scattering), list(ALL_CURVE_KINDS)
    )

    # Each case has curves to compare, not only refusals.
    assert sum(item["status"] == 200 for item in items) >= 2


def test_a_wide_grid_is_that_of_its_own_request(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh") | {"points": 400}

    _same_as_single(client, inputs, list(ALL_CURVE_KINDS))


def test_measured_kind_keeps_its_rmse_and_other_kinds_are_refused(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh") | {"measurements": _MEASUREMENTS}

    items = _same_as_single(client, inputs, ["thermal_conductivity", "measured", "power_factor"])

    assert [item["status"] for item in items] == [422, 200, 422]
    assert set(items[1]["result"]["rmse"]) == {"seebeck", "resistivity", "hall"}
    assert items[1]["result"]["measured_points"]
    assert items[0]["error"]["details"][0]["code"] == "measurements_need_measured_kind"


def test_order_of_kinds_changes_no_value(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "tpb", "tpb_s_rho_rh", "acPh")
    kinds = ["hall_mobility", "power_factor", "thermal_conductivity", "measured"]

    forward = client.post("/api/calc/batch", json=inputs | {"kinds": kinds}).json()["results"]
    backward = client.post("/api/calc/batch", json=inputs | {"kinds": kinds[::-1]}).json()

    assert _exact(forward) == _exact(backward["results"][::-1])


def test_a_failed_calculation_leaves_the_other_kinds(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "spb", "spb_s_rho_rh", "ionized")

    items = _same_as_single(client, inputs, ["hall_mobility", "power_factor"])

    assert items[0]["status"] == 422
    assert items[0]["error"]["code"] == "calculation_failed"
    assert items[1]["status"] == 200


def test_a_whole_request_error_refuses_the_batch_as_it_would_each_kind(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "dpb", "dpb_s_rho", "acPh")
    inputs["parameters"] = {**inputs["parameters"], "unknown": 1.0}

    batch = client.post("/api/calc/batch", json=inputs | {"kinds": ["measured", "power_factor"]})
    single = client.post("/api/calc", json=inputs | {"kind": "power_factor"})

    assert batch.status_code == single.status_code == 422
    assert batch.json() == single.json()


def test_a_batch_refuses_a_fermi_energy(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "spb", "spb_s", "acPh")
    inputs["parameters"] = {"band_mass": 1.0, "fermi_energy": 100.0}

    answer = client.post("/api/calc/batch", json=inputs | {"kinds": ["measured"]})

    assert answer.status_code == 422
    assert [item["code"] for item in answer.json()["details"]] == ["fermi_energy_input"]


@pytest.mark.parametrize(
    "kinds",
    [[], ["measured", "measured"], ["measured", "spin"], list(ALL_CURVE_KINDS) * 2],
)
def test_kinds_must_be_known_distinct_and_at_most_each_once(
    client: TestClient, models: dict[str, dict[str, Any]], kinds: list[str]
) -> None:
    inputs = _inputs(models, "spb", "spb_s", None)

    response = client.post("/api/calc/batch", json=inputs | {"kinds": kinds})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_every_kind_fits_in_one_batch() -> None:
    assert MAX_BATCH_KINDS == len(ALL_CURVE_KINDS)


def test_a_batch_is_one_job_of_its_client(
    client: TestClient, models: dict[str, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs: list[str] = []
    run_for_within = CalcPool.run_for_within

    async def counted(self: CalcPool, client_key: str, *args: Any, **kwargs: Any) -> Any:
        jobs.append(client_key)
        return await run_for_within(self, client_key, *args, **kwargs)

    monkeypatch.setattr(CalcPool, "run_for_within", counted)
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")

    response = client.post("/api/calc/batch", json=inputs | {"kinds": list(ALL_CURVE_KINDS)})

    assert response.status_code == 200
    assert len(jobs) == 1


def test_kinds_all_refused_need_no_job(
    client: TestClient, models: dict[str, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs: list[str] = []
    run_for_within = CalcPool.run_for_within

    async def counted(self: CalcPool, client_key: str, *args: Any, **kwargs: Any) -> Any:
        jobs.append(client_key)
        return await run_for_within(self, client_key, *args, **kwargs)

    monkeypatch.setattr(CalcPool, "run_for_within", counted)
    inputs = _inputs(models, "spb", "spb_s", None)

    response = client.post("/api/calc/batch", json=inputs | {"kinds": ["hall_mobility"]})

    assert response.status_code == 200
    assert response.json()["results"][0]["error"]["code"] == "curve_unavailable"
    assert jobs == []


def test_examples_in_the_contract_are_what_the_api_answers(client: TestClient) -> None:
    """The mock serves these, so they should be what the API would answer, to the digits shown."""
    request = CalcBatchRequest.model_config["json_schema_extra"]["examples"][0]  # type: ignore[index]
    example = CalcBatchResponse.model_config["json_schema_extra"]["examples"][0]  # type: ignore[index]

    answer = client.post("/api/calc/batch", json=request)

    assert answer.status_code == 200
    items = answer.json()["results"]
    expected = example["results"]
    assert [(item["kind"], item["status"]) for item in items] == [
        (item["kind"], item["status"]) for item in expected
    ]
    measured, unavailable = items
    for name, values in expected[0]["result"]["curves"].items():
        assert np.allclose(measured["result"]["curves"][name], values, rtol=1e-3, atol=0.0)
    assert {k: v for k, v in unavailable["error"].items() if v is not None} == expected[1]["error"]


def test_a_batch_is_limited_as_one_calculation() -> None:
    settings = Settings()
    app = create_app(settings)
    limits = next(entry for entry in app.user_middleware if entry.cls is RequestLimitsMiddleware)

    assert "/api/calc/batch" in limits.kwargs["per_client_paths"]
    assert limits.kwargs["max_body_bytes_by_path"]["/api/calc/batch"] == settings.json_body_bytes


def test_a_repeated_kind_is_named_where_it_repeats(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "spb", "spb_s", None)

    response = client.post(
        "/api/calc/batch", json=inputs | {"kinds": ["measured", "power_factor", "measured"]}
    )

    assert response.status_code == 422
    assert response.json()["details"] == [
        {
            "location": ["body", "kinds", 2],
            "code": "duplicate_kind",
            "message": "Kind measured is asked for more than once",
        }
    ]


async def _in_process(
    _: CalcPool, __: str, ___: Any, timeout_s: float, function: Any, *args: Any, **kwargs: Any
) -> Any:
    """Runs a job in the test's process, where a patch of the worker's module holds."""
    return function(*args, **kwargs)


def test_a_kind_that_crashes_answers_as_its_own_request_and_leaves_the_others(
    client: TestClient,
    models: dict[str, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    calculate = worker.calculate

    def crash_on_power_factor(model_id: str, request: CurveRequest, *args: Any) -> CalcOutcome:
        if request.kind == "power_factor":
            raise RuntimeError("private 1.2345e-4")
        return calculate(model_id, request, *args)

    monkeypatch.setattr(CalcPool, "run_for_within", _in_process)
    monkeypatch.setattr(worker, "calculate", crash_on_power_factor)
    monkeypatch.setattr(service, "calculate", crash_on_power_factor)
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")
    kinds = ["measured", "power_factor", "thermal_conductivity"]

    with caplog.at_level(logging.INFO, logger="seeband_api"):
        batch = client.post("/api/calc/batch", json=inputs | {"kinds": kinds})
    single = client.post("/api/calc", json=inputs | {"kind": "power_factor"})

    items = batch.json()["results"]
    assert batch.status_code == 200
    assert [item["status"] for item in items] == [200, single.status_code, 200]
    assert single.status_code == 500
    error = {name: value for name, value in items[1]["error"].items() if value is not None}
    assert (
        error
        == single.json()
        == {
            "code": "internal_error",
            "message": "Internal server error",
            "details": [],
        }
    )
    failures = [r for r in caplog.records if r.getMessage() == "calc_batch_kinds_failed"]
    assert [r.__dict__["fields"] for r in failures] == [
        {"calculation_failed": [], "internal_error": ["RuntimeError"], "calculation_timeout": 0}
    ]
    assert "1.2345e-4" not in caplog.text


def test_failed_kinds_of_a_batch_are_logged_in_one_line(
    client: TestClient, models: dict[str, dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    inputs = _inputs(models, "spb", "spb_s_rho_rh", "ionized")

    with caplog.at_level(logging.INFO, logger="seeband_api"):
        response = client.post("/api/calc/batch", json=inputs | {"kinds": list(ALL_CURVE_KINDS)})

    failed = [
        item
        for item in response.json()["results"]
        if item.get("error", {}).get("code") == "calculation_failed"
    ]
    assert len(failed) >= 2
    events = [record.getMessage() for record in caplog.records]
    assert "calculation_failed" not in events
    (line,) = [r for r in caplog.records if r.getMessage() == "calc_batch_kinds_failed"]
    assert len(line.__dict__["fields"]["calculation_failed"]) == len(failed)


def test_kinds_not_started_in_time_answer_504_and_the_finished_ones_stay(
    models: dict[str, dict[str, Any]],
) -> None:
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")
    body = CalcBatchRequest.model_validate(inputs | {"kinds": ["measured", "power_factor"]})
    model = registry.get("dpb")
    requests = [
        CurveRequest(
            fit_mode=body.fit_mode,
            parameters=body.parameters,
            min_temperature_k=body.min_temperature_k,
            max_temperature_k=body.max_temperature_k,
            points=body.points or model.describe().default_curve_points,
            scattering=body.scattering,
            kind=kind,
            explicit_bands=body.explicit_settings(),
        )
        for kind in body.kinds
    ]

    answers = calculate_each("dpb", requests, {}, body.rmse_points, budget_s=0.0)

    assert isinstance(answers[0], CalcOutcome)
    assert isinstance(answers[1], KindOutOfTime)


def test_a_kind_out_of_time_answers_as_a_timed_out_request(
    client: TestClient, models: dict[str, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(CalcPool, "run_for_within", _in_process)
    monkeypatch.setattr(CalcPool, "timeout_s", property(lambda _: 0.0))
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")

    response = client.post(
        "/api/calc/batch", json=inputs | {"kinds": ["measured", "power_factor", "hall_mobility"]}
    )

    items = response.json()["results"]
    assert response.status_code == 200
    assert [item["status"] for item in items] == [200, 504, 504]
    assert {name: value for name, value in items[2]["error"].items() if value is not None} == {
        "code": "calculation_timeout",
        "message": "The calculation took too long",
        "details": [],
    }


@pytest.mark.parametrize(("kinds", "run_times"), [(["measured"], 1), (list(ALL_CURVE_KINDS), 2)])
def test_a_batch_runs_at_most_twice_as_long_as_one_request(
    client: TestClient,
    models: dict[str, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    kinds: list[str],
    run_times: int,
) -> None:
    times: list[float] = []
    run_for_within = CalcPool.run_for_within

    async def timed(
        self: CalcPool, client_key: str, gone: Any, timeout_s: float, *args: Any
    ) -> Any:
        times.append(timeout_s)
        return await run_for_within(self, client_key, gone, timeout_s, *args)

    monkeypatch.setattr(CalcPool, "run_for_within", timed)
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")

    response = client.post("/api/calc/batch", json=inputs | {"kinds": kinds})

    assert response.status_code == 200
    assert times == [Settings().calc_timeout_s * run_times]


def test_every_kind_at_the_most_points_is_that_of_its_own_request(
    client: TestClient, models: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh") | {"points": MAX_POINTS}

    items = _same_as_single(client, inputs, list(ALL_CURVE_KINDS))

    assert len(items) == MAX_BATCH_KINDS
    assert all(
        len(item["result"]["temperature_k"]) == MAX_POINTS
        for item in items
        if item["status"] == 200
    )


def _hold_pool(test_client: TestClient, pool: CalcPool, client_key: str, seconds: float) -> Any:
    held = test_client.portal.start_task_soon(  # type: ignore[union-attr]
        lambda: pool.run_for(client_key, None, pool_functions.sleep_seconds, seconds)
    )
    deadline = time.monotonic() + 10
    while pool._per_client.get(client_key, 0) == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    return held


def test_a_batch_over_its_clients_count_answers_429(models: dict[str, dict[str, Any]]) -> None:
    settings = Settings(calc_workers=1, calc_max_per_client=1)
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")
    with TestClient(create_app(settings)) as test_client:
        pool: CalcPool = test_client.app.state.calc_pool  # type: ignore[attr-defined]
        held = _hold_pool(test_client, pool, "testclient", 1.0)

        response = test_client.post("/api/calc/batch", json=inputs | {"kinds": ["measured"]})

        held.result()
    assert response.status_code == 429
    assert response.json()["code"] == "client_calc_limit"
    assert int(response.headers["Retry-After"]) >= 1


def test_a_batch_finding_the_pool_full_answers_503(models: dict[str, dict[str, Any]]) -> None:
    settings = Settings(calc_workers=1, calc_max_waiting=1)
    inputs = _inputs(models, "dpb", "dpb_s_rho_rh", "acPh")
    with TestClient(create_app(settings)) as test_client:
        pool: CalcPool = test_client.app.state.calc_pool  # type: ignore[attr-defined]
        running = _hold_pool(test_client, pool, "a", 1.0)
        waiting = _hold_pool(test_client, pool, "b", 0.1)

        response = test_client.post("/api/calc/batch", json=inputs | {"kinds": ["measured"]})

        running.result()
        waiting.result()
    assert response.status_code == 503
    assert response.json()["code"] == "calculation_busy"
    assert int(response.headers["Retry-After"]) >= 1

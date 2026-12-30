import asyncio
import json
import logging
import math
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
import seeband_core
from accepted_fit import accepted
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from potential import VALENCE_AND_CONDUCTION, bands, description, fit_mode, start
from running_server import read_events
from seeband_api.app.main import create_app
from seeband_api.app.settings import Settings
from seeband_api.domains.fit.schemas import (
    LONGEST_ENGINE_FIT_S,
    STREAM_EXAMPLES,
    FitApiRequest,
    FitResponse,
)
from seeband_api.domains.fit.service import _check_bounds, _to_response, last_event
from seeband_api.shared.errors import ErrorResponse
from seeband_core.demo_dataset import load_demo_dataset
from seeband_core.grain_boundary import has_grain_boundary
from seeband_core.model_catalog import registry
from seeband_core.model_interface import Bounds, FitRequest, FitResult, Measurement

MODES = [
    (model_id, mode.id, scattering)
    # test_three_band_api.py, test_kane_api.py and test_kane_parabolic_api.py cover the others.
    for model_id in ("spb", "dpb")
    for mode in description(model_id).fit_modes
    if not mode.disabled
    for scattering in mode.scattering or (None,)
    # Grain boundaries are tested in the core.
    if not has_grain_boundary(scattering)
]
# The API passes a fit through to the core; the core's own tests fit every combination. So the
# identity is checked for every SPB combination, and for each DPB mode once: two with the
# cheaper "dis", and the demo's own dpb_s_rho_rh with acPh. A DPB fit takes up to a minute.
RESULT_CASES = [
    mode
    for mode in MODES
    if mode[0] != "dpb"
    or mode
    in {("dpb", "dpb_s", "dis"), ("dpb", "dpb_s_rho", "dis"), ("dpb", "dpb_s_rho_rh", "acPh")}
]
DEMO = load_demo_dataset().measurements
DEMO_INPUT = {
    quantity: {
        "temperature_k": measurement.temperature_k.tolist(),
        "values": measurement.values.tolist(),
    }
    for quantity, measurement in DEMO.items()
}
LOW_K = float(DEMO["seebeck"].temperature_k.min())
HIGH_K = float(DEMO["seebeck"].temperature_k.max())


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _mode(model_id: str, fit_mode_id: str) -> Any:
    return fit_mode(model_id, fit_mode_id)


def _body(model_id: str = "dpb", fit_mode_id: str = "dpb_s", **changes: Any) -> dict[str, Any]:
    """A body with the description's bounds and N1 = N2 = 1 accepted, unless `changes` name them,
    and one start, which is enough for a request to reach the fit and come back."""
    return accepted(_raw_body(model_id, fit_mode_id, **{"starts": 1} | changes))


def _raw_body(model_id: str = "dpb", fit_mode_id: str = "dpb_s", **changes: Any) -> dict[str, Any]:
    mode = _mode(model_id, fit_mode_id)
    scattering = changes.get("scattering")
    body = {
        "model": model_id,
        "fit_mode": fit_mode_id,
        # A known law's add-on parameters, such as grain boundaries'; an unknown one is refused.
        "start": start(
            model_id, fit_mode_id, scattering if scattering in mode.scattering else None
        ),
        "min_temperature_k": LOW_K,
        "max_temperature_k": HIGH_K,
        "measurements": {quantity: DEMO_INPUT[quantity] for quantity in mode.quantities},
    }
    return body | bands(model_id) | changes


def _core_fit(model_id: str, fit_mode_id: str, **fields: Any) -> Any:
    mode = _mode(model_id, fit_mode_id)
    scattering = fields.get("scattering")
    held = fields.get("held", frozenset())
    bounds = {
        spec.name: spec.fit_bounds
        for spec in mode.parameters_for(scattering)
        if spec.role == "fitted" and spec.fit_bounds is not None and spec.name not in held
    }
    defaults = {
        "measurements": {quantity: DEMO[quantity] for quantity in mode.quantities},
        "algorithm": "fit-engine-v1",
        "start": start(model_id, fit_mode_id, scattering),
        "starts": 1,
        "explicit_bands": VALENCE_AND_CONDUCTION if model_id == "dpb" else None,
    }
    return registry.get(model_id).fit(
        FitRequest(
            fit_mode_id,
            **defaults | fields | {"bounds": bounds | fields.get("bounds", {})},
        )
    )


def _events(client: TestClient, body: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return list(read_events(iter(response.text.splitlines())))


def _result(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    last = _events(client, body)[-1]
    assert last["type"] == "done", last
    result: dict[str, Any] = last["result"]
    return result


def _details(response: Any) -> list[tuple[list[str | int], str]]:
    return [(detail["location"], detail["code"]) for detail in response.json()["details"]]


def test_fit_result_identifies_the_core_version(client: TestClient) -> None:
    result = _result(client, _body("spb", "spb_s"))

    assert result["core_version"] == seeband_core.__version__


@pytest.mark.parametrize(("model_id", "fit_mode_id", "scattering"), RESULT_CASES)
def test_result_equals_the_core(
    client: TestClient, model_id: str, fit_mode_id: str, scattering: str | None
) -> None:
    first = start(model_id, fit_mode_id, scattering)
    if fit_mode_id == "spb_s_rho_rh":
        # The demo's R_H is above 0, holes, and an electron start is refused.
        first |= {"band_mass": -1.0, "mu_300_k": 100.0}
    expected = _core_fit(model_id, fit_mode_id, scattering=scattering, start=first)
    events = _events(client, _body(model_id, fit_mode_id, scattering=scattering, start=first))
    assert events[-1]["type"] == "done", events[-1]
    body = events[-1]["result"]

    assert body["parameters"] == expected.parameters
    assert body["status"] == expected.status
    assert body.get("iterations") == expected.iterations
    assert body["parameter_errors"] == expected.parameter_errors
    assert body["at_bounds"] == list(expected.at_bounds)
    assert body["known_issues"] == list(expected.known_issues)
    assert body["parameter_status"] == dict(expected.parameter_status)
    assert set(body["parameter_status"]) == set(body["parameters"])
    assert body["uncertainty"] == "not_assessed"

    assert events[0] == {"type": "started"}
    # Which iterations are sent depends on the time they take.
    assert len(events) > 2
    for event in events[1:-1]:
        assert event["type"] == "iteration"
        assert event["parameters"].keys() == expected.parameters.keys()


def test_refused_model_uses_the_format_of_this_route(client: TestClient) -> None:
    response = client.post("/api/fit", json=_body("spb", "spb_s", model="nope"))

    assert response.json()["code"] == "invalid_fit"
    assert response.json()["message"] == "Invalid fit"
    assert _details(response) == [(["body", "model"], "unknown_model")]


def test_custom_bounds_reach_the_fit(client: TestClient) -> None:
    # The default start of the band gap is 1000 K, and the fit leaves it without these bounds.
    bounds = Bounds(990.0, 1010.0)
    free = _core_fit("dpb", "dpb_s")
    expected = _core_fit("dpb", "dpb_s", bounds={"band_offset_k": bounds})
    assert free.parameters["band_offset_k"] != expected.parameters["band_offset_k"]

    body = _result(client, _body(bounds={"band_offset_k": {"lower": 990.0, "upper": 1010.0}}))

    assert body["status"] == "converged"
    assert body["parameters"] == expected.parameters
    assert 990.0 <= body["parameters"]["band_offset_k"] <= 1010.0


def test_start_outside_the_bounds_is_a_failed_fit(client: TestClient) -> None:
    body = _result(client, _body(bounds={"band_offset_k": {"lower": 1.0, "upper": 2.0}}))

    assert body["status"] == "failed"
    assert "bound" in body["message"].lower()
    assert body["parameters"] == start("dpb", "dpb_s")


def test_a_zero_start_mass_is_a_failed_fit(client: TestClient) -> None:
    zero = {"band_mass": 0.0, "mu_300_k": 100.0}
    result = _result(client, _body("spb", "spb_s", start=zero))

    assert result["status"] == "failed"
    assert result["message"]
    assert result["parameters"] == zero


@pytest.mark.parametrize("model_id", ["spb", "dpb"])
def test_a_fermi_energy_is_refused_and_the_answer_names_the_conversion(
    client: TestClient, model_id: str
) -> None:
    fit_mode_id = f"{model_id}_s"
    body = _body(model_id, fit_mode_id)
    body["start"]["fermi_energy"] = body["start"].pop("mu_300_k")

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_fit"
    assert _details(response) == [(["body", "start", "fermi_energy"], "fermi_energy_input")]
    assert "/api/fermi-energy/convert" in response.json()["details"][0]["message"]


def test_degeneracies_reach_the_fit(client: TestClient) -> None:
    expected = _core_fit(
        "dpb", "dpb_s_rho", scattering="acPh", band_1_degeneracy=2.0, band_2_degeneracy=3.0
    )

    body = _result(
        client,
        _body("dpb", "dpb_s_rho", scattering="acPh", band_1_degeneracy=2.0, band_2_degeneracy=3.0),
    )

    assert body["parameters"] == expected.parameters
    assert body["algorithm"] == "fit-engine-v1"
    assert "dpb_loop_degeneracy" not in body["known_issues"]


def test_extrapolated_data_is_flagged(client: TestClient) -> None:
    plain = _result(client, _body())
    flagged = _result(client, _body(extrapolated=True))

    assert "interpolation_extrapolates" not in plain["known_issues"]
    assert "interpolation_extrapolates" in flagged["known_issues"]


def test_only_points_in_the_fit_range_enter_the_fit(client: TestClient) -> None:
    temperature_k = DEMO["seebeck"].temperature_k
    low, high = float(temperature_k[5]), float(temperature_k[25])
    inside = (temperature_k >= low) & (temperature_k <= high)
    expected = _core_fit(
        "dpb",
        "dpb_s",
        measurements={
            "seebeck": Measurement(temperature_k[inside], DEMO["seebeck"].values[inside])
        },
    )

    body = _result(client, _body(min_temperature_k=low, max_temperature_k=high))

    assert body["parameters"] == expected.parameters


def test_spb_hall_mode_validates_measurements_instead_of_refusing_mode(client: TestClient) -> None:
    response = client.post(
        "/api/fit", json=_body("spb", "spb_s_rho_rh", scattering="acPh") | {"measurements": {}}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_fit"
    assert {tuple(location) for location, _ in _details(response)} == {
        ("body", "measurements", quantity) for quantity in ("seebeck", "resistivity", "hall")
    }


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"fit_mode": "nope"}, [(["body", "fit_mode"], "unknown_fit_mode")]),
        ({"scattering": "nope"}, [(["body", "scattering"], "unknown_scattering")]),
        (
            {"start": {"mass_ratio": 1.0, "band_offset_k": 1.0, "m1": 1.0}},
            [(["body", "start", "mu_300_k"], "missing_parameter")],
        ),
        (
            {"start": start("dpb", "dpb_s") | {"nope": 1.0}},
            [(["body", "start", "nope"], "unknown_parameter")],
        ),
        (
            {"bounds": {"nope": {"lower": 0.0, "upper": 1.0}}},
            [(["body", "bounds", "nope"], "parameter_not_fitted")],
        ),
        ({"measurements": {}}, [(["body", "measurements", "seebeck"], "missing_measurement")]),
        (
            {"measurements": DEMO_INPUT},
            [
                (["body", "measurements", "resistivity"], "quantity_not_in_mode"),
                (["body", "measurements", "hall"], "quantity_not_in_mode"),
            ],
        ),
        (
            {"min_temperature_k": 1.0, "max_temperature_k": 2.0},
            [(["body", "measurements", "seebeck"], "no_points_in_range")],
        ),
    ],
)
def test_invalid_fits_name_the_problem(
    client: TestClient, changes: dict[str, Any], expected: list[tuple[list[str | int], str]]
) -> None:
    response = client.post("/api/fit", json=_body(**changes))

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_fit"
    assert _details(response) == expected


def test_grain_boundaries_fit_on_the_engine_only(client: TestClient) -> None:
    # The staged algorithm's stages hold no grain-boundary parameter.
    body = _raw_body("spb", "spb_s_rho", scattering="acPhGB", algorithm="verified-sequential-v2")
    response = client.post("/api/fit", json=body)
    assert response.status_code == 422
    assert ("algorithm", "unsupported_algorithm") in [
        (d["location"][-1], d["code"]) for d in response.json()["details"]
    ]


def test_bounds_a_description_fixes_are_refused() -> None:
    # Every bound is editable since #261, so a description with one fixed stands in for one.
    mode = _mode("spb", "spb_s_rho")
    fixed = replace(
        mode,
        parameters=tuple(
            replace(p, bounds_editable=False) if p.name == "A" else p for p in mode.parameters
        ),
    )
    body = FitApiRequest.model_validate(
        _body("spb", "spb_s_rho", scattering="acPh", bounds={"A": {"lower": 1.0, "upper": 2.0}})
    )

    details = _check_bounds(body, fixed)

    assert [(d.location, d.code) for d in details] == [
        (["body", "bounds", "A"], "bounds_not_editable")
    ]


def test_bounds_of_a_parameter_of_another_scattering_type_are_refused(client: TestClient) -> None:
    response = client.post(
        "/api/fit",
        json=_body(
            "dpb", "dpb_s_rho", scattering="acPh", bounds={"F": {"lower": 1.0, "upper": 2.0}}
        ),
    )

    assert _details(response) == [(["body", "bounds", "F"], "parameter_not_fitted")]


def test_held_parameters_reach_the_fit_and_come_back_as_sent(client: TestClient) -> None:
    sent = start("dpb", "dpb_s_rho")
    expected = _core_fit(
        "dpb", "dpb_s_rho", scattering="acPh", held=frozenset({"band_offset_k", "A"})
    )

    body = _result(
        client, _body("dpb", "dpb_s_rho", scattering="acPh", held=["band_offset_k", "A"])
    )

    assert body["parameters"] == expected.parameters
    assert body["parameters"]["band_offset_k"] == sent["band_offset_k"]
    assert body["parameters"]["A"] == sent["A"]
    assert body["held"] == ["A", "band_offset_k"]
    assert "band_offset_k" not in body["parameter_errors"]


def test_a_fit_with_nothing_held_says_so(client: TestClient) -> None:
    assert _result(client, _body())["held"] == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        # SPB S does not fit the mass, and F belongs to dis.
        (
            {"model": "spb", "fit_mode": "spb_s", "start": start("spb", "spb_s")}
            | {"held": ["band_mass"]},
            [(["body", "held", "band_mass"], "parameter_not_fitted")],
        ),
        (
            {"fit_mode": "dpb_s_rho", "scattering": "acPh", "held": ["F"]}
            | {"start": start("dpb", "dpb_s_rho")},
            [(["body", "held", "F"], "parameter_not_fitted")],
        ),
        (
            {"held": ["mass_ratio", "band_offset_k", "mu_300_k"]},
            [(["body", "held"], "nothing_to_fit")],
        ),
    ],
)
def test_holding_what_the_fit_does_not_find_or_everything_is_refused(
    client: TestClient, changes: dict[str, Any], expected: list[tuple[list[str | int], str]]
) -> None:
    body = _body(changes.pop("model", "dpb"), changes.pop("fit_mode", "dpb_s"), **changes)
    mode = _mode(body["model"], body["fit_mode"])
    body["measurements"] = {quantity: DEMO_INPUT[quantity] for quantity in mode.quantities}

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert _details(response) == expected


@pytest.mark.parametrize(
    ("model_id", "fit_mode_id", "scattering"),
    [("spb", "spb_s", None), ("spb", "spb_s_rho", "acPh"), ("dpb", "dpb_s_rho_rh", "dis")],
)
def test_a_fit_without_accepted_bounds_is_refused(
    client: TestClient, model_id: str, fit_mode_id: str, scattering: str | None
) -> None:
    body = _raw_body(model_id, fit_mode_id, scattering=scattering) | {
        "band_1_degeneracy": 1.0,
        "band_2_degeneracy": 1.0,
    }
    if model_id == "spb":
        del body["band_1_degeneracy"], body["band_2_degeneracy"]
    fitted = [
        spec.name
        for spec in _mode(model_id, fit_mode_id).parameters_for(scattering)
        if spec.role == "fitted"
    ]

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert sorted(_details(response)) == sorted(
        (["body", "bounds", name], "missing_bounds") for name in fitted
    )


def test_a_fit_with_one_bound_left_out_names_it(client: TestClient) -> None:
    body = _body()
    del body["bounds"]["mu_300_k"]

    assert _details(client.post("/api/fit", json=body)) == [
        (["body", "bounds", "mu_300_k"], "missing_bounds")
    ]


def test_a_held_parameter_needs_no_bounds(client: TestClient) -> None:
    body = _body(held=["band_offset_k"])

    assert "band_offset_k" not in body["bounds"]
    assert _result(client, body)["accepted"]["bounds"].keys() == {"mass_ratio", "mu_300_k"}


@pytest.mark.parametrize("missing", ["band_1_degeneracy", "band_2_degeneracy"])
def test_a_dpb_fit_without_accepted_valley_multiplicities_is_refused(
    client: TestClient, missing: str
) -> None:
    body = _body()
    del body[missing]

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert missing in response.json()["details"][0]["message"]


def test_bounds_the_desktop_fixes_may_be_sent_as_they_stand(client: TestClient) -> None:
    fixed = _mode("spb", "spb_s_rho").parameters_for("acPh")
    bound = next(spec.fit_bounds for spec in fixed if spec.name == "A")
    assert bound is not None
    body = _body(
        "spb",
        "spb_s_rho",
        scattering="acPh",
        bounds={"A": {"lower": bound.lower, "upper": bound.upper}},
    )

    assert _result(client, body)["accepted"]["bounds"]["A"] == {
        "lower": bound.lower,
        "upper": bound.upper,
    }


def test_the_result_records_the_accepted_bounds_and_multiplicities(client: TestClient) -> None:
    body = _body(
        "dpb",
        "dpb_s_rho",
        scattering="acPh",
        band_1_degeneracy=2.0,
        band_2_degeneracy=3.0,
        bounds={"band_offset_k": {"lower": 500.0, "upper": 1500.0}},
    )

    accepted_now = _result(client, body)["accepted"]

    assert accepted_now["bounds"] == body["bounds"]
    assert accepted_now["band_1_degeneracy"] == 2.0
    assert accepted_now["band_2_degeneracy"] == 3.0


def test_a_mode_without_valley_multiplicities_records_none(client: TestClient) -> None:
    accepted_now = _result(client, _body("spb", "spb_s"))["accepted"]

    assert accepted_now["bounds"].keys() == {"mu_300_k"}
    assert "band_1_degeneracy" not in accepted_now
    assert "band_2_degeneracy" not in accepted_now


def test_degeneracy_is_refused_on_a_mode_without_one(client: TestClient) -> None:
    response = client.post("/api/fit", json=_body("spb", "spb_s", band_2_degeneracy=2.0))

    assert _details(response) == [(["body", "band_2_degeneracy"], "degeneracy_not_in_mode")]


@pytest.mark.parametrize(
    "changes",
    [
        {"bounds": {"mass_ratio": {"lower": 2.0, "upper": 1.0}}},
        {"bounds": {"mass_ratio": {"lower": 1.0, "upper": 1.0}}},
        {"bounds": {"mass_ratio": {"lower": True, "upper": 2.0}}},
        {"start": {"mass_ratio": "1.5"}},
        {"min_temperature_k": 500.0, "max_temperature_k": 100.0},
        {"min_temperature_k": 0.0},
        {"min_temperature_k": 100.0, "max_temperature_k": 100.0},
        {"extrapolated": "yes"},
        {"band_1_degeneracy": 0.0},
        {"measurements": {"seebeck": {"temperature_k": [1.0], "values": []}}},
        {"measurements": {"nope": {"temperature_k": [1.0], "values": [1.0]}}},
    ],
)
def test_invalid_requests_are_refused(client: TestClient, changes: dict[str, Any]) -> None:
    response = client.post("/api/fit", json=_body(**changes))

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_full_queue_answers_429_with_a_retry_hint() -> None:
    settings = Settings(fit_max_running=1, fit_max_waiting=0)
    with TestClient(create_app(settings)) as client:
        # This fills the only place, without timing a fit against the request below.
        client.app.state.fit_runner._admitted = 1

        response = client.post("/api/fit", json=_body())

        client.app.state.fit_runner._admitted = 0

    assert response.status_code == 429
    assert response.json()["code"] == "fit_queue_full"
    assert response.headers["retry-after"] == "5"
    assert response.headers["content-type"] == "application/json"


def test_contract_declares_the_retry_hint() -> None:
    contract = create_app().openapi()
    answer = contract["paths"]["/api/fit"]["post"]["responses"]["429"]

    assert "Retry-After" in answer["headers"]


def test_contract_has_a_stream_for_the_200_and_json_for_errors() -> None:
    responses = create_app().openapi()["paths"]["/api/fit"]["post"]["responses"]

    assert list(responses["200"]["content"]) == ["text/event-stream"]
    assert list(responses["429"]["content"]) == ["application/json"]
    assert list(responses["default"]["content"]) == ["application/json"]


@pytest.mark.parametrize("name", sorted(STREAM_EXAMPLES))
def test_stream_examples_fit_the_schema_of_the_events(name: str) -> None:
    contract = create_app().openapi()
    media = contract["paths"]["/api/fit"]["post"]["responses"]["200"]["content"][
        "text/event-stream"
    ]
    schema = media["itemSchema"]["properties"]["data"]["contentSchema"]
    validator = Draft202012Validator({**schema, "components": contract["components"]})

    events = list(read_events(iter(media["examples"][name]["value"].splitlines())))

    assert events[0] == {"type": "started"}
    assert events[-1]["type"] in ("done", "error")
    for event in events:
        validator.validate(event)
    if events[-1]["type"] == "error":
        assert events[-1]["error"]["code"] == name
        ErrorResponse.model_validate(events[-1]["error"])


def test_stopping_the_app_closes_the_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = []
    with TestClient(create_app()) as client:
        monkeypatch.setattr(client.app.state.fit_runner, "close", lambda: closed.append(True))

    assert closed == [True]


def test_value_that_is_not_finite_comes_back_as_null() -> None:
    result = FitResult({"mass_ratio": math.nan, "band_offset_k": 5.0}, "converged")

    assert _to_response(result).parameters == {"mass_ratio": None, "band_offset_k": 5.0}


@pytest.mark.parametrize("mass", ["m1", "b1.mass_me"])
def test_a_result_with_the_band_1_mass_gives_its_dos_mass_of_all_valleys(mass: str) -> None:
    result = FitResult({mass: 0.5, "mu_300_k": 0.1}, "converged")

    # Eight valleys: 8^(2/3) = 4.
    assert _to_response(result, None, 8.0).derived == {"dos_mass_1_me": pytest.approx(2.0)}
    assert _to_response(result).derived == {}
    assert _to_response(FitResult({"band_offset_k": 5.0}, "converged"), None, 8.0).derived == {}


def test_unexpected_failure_of_a_task_is_an_event_without_its_text(
    capsys: pytest.CaptureFixture[str],
) -> None:
    create_app()

    async def fails() -> FitResult:
        raise RuntimeError("SECRET-VALUE")

    async def main() -> Any:
        task = asyncio.create_task(fails())
        await asyncio.wait([task])
        return last_event(task)

    event = asyncio.run(main())

    assert event.type == "error"
    assert event.error.code == "internal_error"
    assert "SECRET-VALUE" not in event.model_dump_json()
    captured = capsys.readouterr()
    assert "RuntimeError" in captured.err
    assert "SECRET-VALUE" not in captured.err


def test_settings_reach_the_runner() -> None:
    settings = Settings(fit_max_running=3, fit_max_waiting=7, fit_timeout_s=9.0)
    with TestClient(create_app(settings)) as client:
        runner = client.app.state.fit_runner

    assert (runner._semaphore._value, runner._max_admitted, runner._timeout_s) == (3, 10, 9.0)


def test_the_default_fit_timeout_outlasts_the_engine_at_its_largest_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SEEBAND_API_FIT_TIMEOUT_S", raising=False)

    assert Settings().fit_timeout_s >= LONGEST_ENGINE_FIT_S


def test_a_fit_timeout_below_the_engine_allowance_is_warned_of_at_start() -> None:
    below = LONGEST_ENGINE_FIT_S - 1
    records: list[logging.LogRecord] = []

    class Recorder(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    apps = [
        create_app(Settings(fit_timeout_s=below)),
        create_app(Settings(fit_timeout_s=LONGEST_ENGINE_FIT_S)),
    ]
    recorder = Recorder()
    logging.getLogger("seeband_api").addHandler(recorder)
    try:
        for app in apps:
            with TestClient(app):
                pass
    finally:
        logging.getLogger("seeband_api").removeHandler(recorder)

    warned = [r for r in records if r.getMessage() == "fit_timeout_below_engine_allowance"]
    assert len(warned) == 1


def test_process_past_the_time_limit_ends_the_stream_with_an_error() -> None:
    settings = Settings(fit_timeout_s=0.001)
    with TestClient(create_app(settings)) as client:
        events = _events(client, _body())

    assert events == [
        {"type": "started"},
        {
            "type": "error",
            "error": {"code": "fit_timeout", "message": "The fit took too long", "details": []},
        },
    ]


def test_examples_in_the_contract_fit_their_schemas() -> None:
    request = FitApiRequest.model_config["json_schema_extra"]["examples"][0]  # type: ignore[index]
    response = FitResponse.model_config["json_schema_extra"]["examples"][0]  # type: ignore[index]

    FitApiRequest.model_validate(request)
    FitResponse.model_validate(response)
    assert set(request["start"]) == set(start("dpb", "dpb_s"))


def test_example_request_is_a_fit_the_api_accepts(client: TestClient) -> None:
    request = FitApiRequest.model_config["json_schema_extra"]["examples"][0]  # type: ignore[index]

    assert set(_result(client, request)["parameters"]) == set(request["start"])


def test_algorithm_defaults_to_the_engine_and_rejects_unknown() -> None:
    body = _body("spb", "spb_s")
    assert FitApiRequest.model_validate(body).algorithm == "fit-engine-v1"
    for algorithm in ("legacy-sequential-v1", "unknown"):
        with pytest.raises(ValueError):
            FitApiRequest.model_validate(body | {"algorithm": algorithm})


def test_algorithm_reaches_core_request() -> None:
    from seeband_api.domains.fit.service import to_core_request

    _, request = to_core_request(
        FitApiRequest.model_validate(_body("spb", "spb_s", algorithm="fit-engine-v1")),
        10000,
    )
    assert request.algorithm == "fit-engine-v1"


def test_verified_metadata_survives_the_done_event() -> None:
    from seeband_core.model_interface import FitDiagnostics, ResidualDiagnostics

    diagnostics = FitDiagnostics(
        termination="cycle",
        stage_consistent=False,
        objectives={"seebeck": 0.25},
        optimality={"seebeck": 0.1},
        evaluations=12,
        recoveries=1,
        residuals={"seebeck": ResidualDiagnostics(0.5, None, "V/K")},
        unidentified=("mass_ratio",),
    )
    result = FitResult({}, "stalled", algorithm="verified-sequential-v2", diagnostics=diagnostics)

    async def main() -> Any:
        async def completed() -> FitResult:
            return result

        task = asyncio.create_task(completed())
        await task
        return last_event(task)

    event = asyncio.run(main())
    payload = json.loads(event.model_dump_json())
    assert payload["type"] == "done"
    assert payload["result"]["algorithm"] == "verified-sequential-v2"
    assert payload["result"]["status"] == "stalled"
    assert payload["result"]["diagnostics"]["residuals"]["seebeck"] == {
        "rmse": 0.5,
        "relative_l2": None,
        "unit": "V/K",
    }
    assert payload["result"]["diagnostics"]["uncertainty"] == "not_assessed"
    assert payload["result"]["diagnostics"]["residual_adequacy"] == "not_assessed"


def test_unknown_algorithm_is_refused_before_the_stream(client: TestClient) -> None:
    response = client.post("/api/fit", json=_body("spb", "spb_s", algorithm="unknown"))
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/json")


def test_stream_reports_the_algorithm(client: TestClient) -> None:
    result = _result(client, _body("spb", "spb_s"))
    assert result["algorithm"] == "fit-engine-v1"
    assert result["diagnostics"]["uncertainty"] == "not_assessed"


def test_a_fit_error_event_gives_at_most_50_details() -> None:
    from seeband_api.shared.errors import ApiError, ErrorDetail

    details = [ErrorDetail(location=["body", index], code="x", message="x") for index in range(60)]

    async def failing() -> Any:
        raise ApiError(422, "invalid_fit", "Invalid", details)

    async def last() -> Any:
        task = asyncio.ensure_future(failing())
        await asyncio.wait([task])
        return last_event(task)

    event = asyncio.run(last())

    assert len(event.error.details) == 50
    assert event.error.details_omitted == 10
    assert '"details_omitted":10' in event.model_dump_json(exclude_none=True)

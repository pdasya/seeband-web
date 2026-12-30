"""The chemical potential at 300 K, `mu_300_k`, in place of E_F, and the conversion of E_F to it."""

import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_core.model_catalog import registry
from seeband_core.model_interface import BandStructure, CurveRequest, ExplicitBands
from seeband_core.model_scales import BOLTZMANN_EV_PER_K

LIMIT_K = 2 / BOLTZMANN_EV_PER_K
GRID = {"min_temperature_k": 100.0, "max_temperature_k": 800.0, "points": 15}
SPB = {
    "model": "spb",
    "fit_mode": "spb_s_rho",
    "scattering": "acPh",
    "parameters": {"band_mass": 1.2, "fermi_energy": 420.0, "A": 30000.0, "F": 1000.0},
}
SKB = {
    "model": "skb",
    "fit_mode": "skb_s_rho",
    "scattering": "acPh",
    "parameters": {"band_mass": -0.4, "fermi_energy": -700.0, "kane_gap_ev": 0.2, "A": 20000.0},
}
DPB = {
    "model": "dpb",
    "parameterization": "explicit_fermi_v1",
    "band_configuration": "vb_cb",
    "band_1_degeneracy": 2.0,
    "band_2_degeneracy": 3.0,
    "fit_mode": "dpb_s_rho",
    "scattering": "acPh",
    "parameters": {
        "mass_ratio": 1.8,
        "band_offset_k": 1500.0,
        "fermi_energy": -250.0,
        "m1": 1.2,
        "A": 30000.0,
        "B": 1.4,
        "F": 1000.0,
        "G": 1.0,
    },
}


def _bands(*bands: tuple[str, str]) -> list[dict[str, Any]]:
    return [{"type": kind, "valleys": 2, "shape": shape} for kind, shape in bands]


TPB = {
    "model": "tpb",
    "parameterization": "band_composition_v1",
    "bands": _bands(("vb", "parabolic"), ("vb", "parabolic"), ("cb", "parabolic")),
    "fit_mode": "tpb_s_rho",
    "scattering": "acPh",
}
KPB = {
    "model": "kpb",
    "parameterization": "band_composition_v1",
    "bands": _bands(("vb", "kane"), ("cb", "parabolic")),
    "fit_mode": "kpb_s_rho",
    "scattering": "acPh",
}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _models(client: TestClient, **query: str) -> dict[str, Any]:
    models = client.get("/api/models", params=query).json()["models"]
    return {model["id"]: model for model in models}


def _default_point(client: TestClient, body: dict[str, Any], fermi_energy: float) -> dict[str, Any]:
    """`body` with the mode's default parameters, the edges apart and this E_F."""
    model = _models(client, parameterization="band_composition_v1")[body["model"]]
    mode = next(mode for mode in model["fit_modes"] if mode["id"] == body["fit_mode"])
    values = {spec["name"]: spec["value_range"]["default"] for spec in mode["parameters"]}
    edges = {"b2.edge_offset_k": 900.0, "b3.edge_offset_k": 2500.0}
    values |= {name: value for name, value in edges.items() if name in values}
    return body | {"parameters": values | {"fermi_energy": fermi_energy}}


def _point(client: TestClient, name: str) -> dict[str, Any]:
    if name in ("tpb", "kpb"):
        return _default_point(client, TPB if name == "tpb" else KPB, -350.0)
    return {"spb": SPB, "skb": SKB, "dpb": DPB}[name]


def _convert(client: TestClient, body: dict[str, Any], **extra: Any) -> dict[str, Any]:
    sent = {name: value for name, value in body.items() if name != "scattering"}
    response = client.post("/api/fermi-energy/convert", json=sent | extra)
    assert response.status_code == 200, response.text
    return response.json()


def _by_potential(body: dict[str, Any], mu_300_k: float) -> dict[str, Any]:
    values = {name: v for name, v in body["parameters"].items() if name != "fermi_energy"}
    changed = body | {"parameters": values | {"mu_300_k": mu_300_k}}
    if body["model"] == "dpb":
        changed["parameterization"] = "explicit_potential_v1"
    return changed


def _curves(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/api/calc", json=body | GRID)
    assert response.status_code == 200, response.text
    return response.json()["curves"]


def _curves_by_fermi_energy(point: dict[str, Any]) -> dict[str, Any]:
    """The core's curves of a point filled by E_F at 0 K, which the API does not calculate."""
    configuration, bands = point.get("band_configuration"), point.get("bands")
    request = CurveRequest(
        point["fit_mode"],
        point["parameters"],
        GRID["min_temperature_k"],
        GRID["max_temperature_k"],
        int(GRID["points"]),
        point["scattering"],
        band_1_degeneracy=point.get("band_1_degeneracy", 1.0),
        band_2_degeneracy=point.get("band_2_degeneracy", 1.0),
        explicit_bands=ExplicitBands(configuration) if configuration else None,
        band_structure=BandStructure(
            *(tuple(band[key] for band in bands) for key in ("type", "valleys", "shape"))
        )
        if bands
        else None,
    )
    curves = registry.get(point["model"]).calculate(request).curves
    return {name: values.tolist() for name, values in curves.items()}


MODELS = ("spb", "skb", "dpb", "kpb", "tpb")


@pytest.mark.parametrize("name", MODELS)
def test_a_converted_point_keeps_its_curves(client: TestClient, name: str) -> None:
    point = _point(client, name)
    converted = _by_potential(point, _convert(client, point)["mu_300_k"])

    before, after = _curves_by_fermi_energy(point), _curves(client, converted)

    assert before.keys() == after.keys()
    for curve, values in before.items():
        np.testing.assert_allclose(after[curve], values, rtol=1e-8, atol=0, err_msg=curve)


@pytest.mark.parametrize("name", ["dpb", "kpb", "tpb"])
def test_a_compensated_point_keeps_its_curves(client: TestClient, name: str) -> None:
    point = _point(client, name)
    point = point | {"parameters": point["parameters"] | {"fermi_energy": 300.0}}
    converted = _by_potential(point, _convert(client, point)["mu_300_k"])

    before, after = _curves_by_fermi_energy(point), _curves(client, converted)

    for curve, values in before.items():
        # S of a compensated sample can pass through 0, so its error is absolute, in V/K.
        atol = 1e-12 if curve == "seebeck_v_per_k" else 0
        np.testing.assert_allclose(after[curve], values, rtol=1e-8, atol=atol, err_msg=curve)


@pytest.mark.parametrize("name", MODELS)
def test_the_diagram_and_the_sweep_take_the_converted_point(client: TestClient, name: str) -> None:
    point = _point(client, name)
    mu = _convert(client, point)["mu_300_k"]
    converted = _by_potential(point, mu)
    unscattered = {key: value for key, value in converted.items() if key != "scattering"}

    diagram = client.post("/api/band-diagram", json=unscattered)
    sweep = client.post("/api/doping-sweep", json=converted | {"temperature_k": 300.0})

    assert diagram.status_code == 200, diagram.text
    assert set(diagram.json()["curves"]["mu_300_k"]) == {mu}
    assert sweep.status_code == 200, sweep.text


@pytest.mark.parametrize("path", ["/api/calc", "/api/doping-sweep", "/api/band-diagram"])
@pytest.mark.parametrize("name", MODELS)
@pytest.mark.parametrize("extra", [{}, {"mu_300_k": 100.0}])
def test_a_fermi_energy_is_refused(
    client: TestClient, name: str, path: str, extra: dict[str, float]
) -> None:
    point = _point(client, name)
    if path == "/api/calc":
        point = point | GRID
    elif path == "/api/doping-sweep":
        point = point | {"temperature_k": 300.0}
    else:
        point = {key: value for key, value in point.items() if key != "scattering"}

    response = client.post(path, json=point | {"parameters": point["parameters"] | extra})

    assert response.status_code == 422
    (detail,) = response.json()["details"]
    assert (detail["code"], detail["location"]) == (
        "fermi_energy_input",
        ["body", "parameters", "fermi_energy"],
    )


def test_a_conversion_takes_one_filling(client: TestClient) -> None:
    both = {key: value for key, value in SPB.items() if key != "scattering"}
    both["parameters"] = SPB["parameters"] | {"mu_300_k": 100.0}

    response = client.post("/api/fermi-energy/convert", json=both)

    assert response.status_code == 422
    assert response.json()["details"][0]["code"] == "two_fillings"


def test_the_descriptions_name_the_filling_asked_for(client: TestClient) -> None:
    for parameterization in ("explicit_potential_v1", "band_composition_v1"):
        usual = _models(client, parameterization=parameterization)
        other = _models(client, parameterization=parameterization, filling="chemical_potential")
        assert usual.keys() == other.keys()
        for model_id in other.keys() - {"dpb"}:
            for mode in other[model_id]["fit_modes"]:
                specs = {spec["name"]: spec for spec in mode["parameters"]}
                assert "fermi_energy" not in specs
                assert specs["mu_300_k"]["fit_bounds"] == {"lower": -LIMIT_K, "upper": LIMIT_K}
            assert "fermi_energy" in json.dumps(usual[model_id])
        assert usual.get("dpb") == other.get("dpb")


def _fit_body(client: TestClient, name: str) -> dict[str, Any]:
    """A fit of μ and A to the point's own curves, from 150 K beside its μ."""
    point = _point(client, name)
    mu = _convert(client, point)["mu_300_k"]
    curves = _curves_by_fermi_energy(point)
    start = _by_potential(point, mu + 150.0)
    free = {"mu_300_k", "A"}
    parameterization = start.get("parameterization", "legacy_fermi")
    models = _models(client, parameterization=parameterization, filling="chemical_potential")
    mode = next(m for m in models[name]["fit_modes"] if m["id"] == point["fit_mode"])
    held = [
        spec["name"]
        for spec in mode["parameters"]
        if spec["role"] == "fitted"
        and spec["name"] not in free
        and (not spec["scattering"] or "acPh" in spec["scattering"])
    ]
    keys = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}
    body = {key: value for key, value in start.items() if key != "parameters"}
    return body | {
        "start": start["parameters"],
        "bounds": {
            "mu_300_k": {"lower": -LIMIT_K, "upper": LIMIT_K},
            "A": {"lower": 1.0, "upper": 1e7},
        },
        "held": held,
        "min_temperature_k": 100.0,
        "max_temperature_k": 800.0,
        "algorithm": "fit-engine-v1",
        "starts": 0,
        "measurements": {
            quantity: {"temperature_k": np.linspace(100.0, 800.0, 15).tolist(), "values": curves[k]}
            for quantity, k in keys.items()
        },
    }


@pytest.mark.parametrize("name", MODELS)
def test_a_fit_finds_the_potential_and_reports_the_level_at_0_k(
    client: TestClient, name: str
) -> None:
    body = _fit_body(client, name)

    response = client.post("/api/fit", json=body)

    assert response.status_code == 200, response.text
    result = json.loads(response.text.strip().split("\n\n")[-1].removeprefix("data: "))["result"]
    point = _point(client, name)
    assert result["parameters"]["mu_300_k"] == pytest.approx(
        _convert(client, point)["mu_300_k"], abs=0.1
    )
    assert result["derived_mu_0_k"] == pytest.approx(point["parameters"]["fermi_energy"], abs=0.1)


def test_a_fit_and_a_start_refuse_a_fermi_energy(client: TestClient) -> None:
    body = _fit_body(client, "spb")
    both = body | {"start": body["start"] | {"fermi_energy": 100.0}}
    for path in ("/api/fit", "/api/start"):
        detail = client.post(path, json=both).json()["details"][0]
        assert detail["code"] == "fermi_energy_input"
        assert detail["location"] == ["body", "start", "fermi_energy"]


def test_only_the_engine_fits_the_potential(client: TestClient) -> None:
    body = _fit_body(client, "spb") | {"algorithm": "verified-sequential-v2"}
    del body["starts"]

    response = client.post("/api/fit", json=body)

    assert response.status_code == 422
    assert [d["code"] for d in response.json()["details"]] == ["unsupported_algorithm"]


def test_a_start_keeps_the_filling_of_the_request(client: TestClient) -> None:
    response = client.post("/api/start", json=_fit_body(client, "spb"))

    assert response.status_code == 200, response.text
    assert "mu_300_k" in response.json()["values"]
    assert "fermi_energy" not in response.json()["values"]


def test_the_spb_estimate_gives_the_filling_asked_for(client: TestClient) -> None:
    data = {
        "model": "spb",
        "temperature_k": np.linspace(100.0, 800.0, 15).tolist(),
        "seebeck_v_per_k": _curves_by_fermi_energy(SPB)["seebeck_v_per_k"],
        "filling": "chemical_potential",
    }

    found = client.post("/api/guess", json=data).json()["start_values"]

    assert found["mu_300_k"] == pytest.approx(_convert(client, SPB)["mu_300_k"], abs=2)
    assert "fermi_energy" not in found
    assert client.post("/api/guess", json=data | {"model": "dpb"}).status_code == 422


@pytest.mark.parametrize("name", ["spb", "skb"])
def test_bounds_and_error_of_one_band_convert(client: TestClient, name: str) -> None:
    point = _point(client, name)
    sign = 1 if name == "spb" else -1
    level = point["parameters"]["fermi_energy"]
    held = {"held": ["kane_gap_ev"] if name == "skb" else []}

    def mu(energy: float) -> float:
        shifted = point | {"parameters": point["parameters"] | {"fermi_energy": energy}}
        return _convert(client, shifted)["mu_300_k"]

    ends = sorted((sign * 100.0, sign * 1000.0))
    found = _convert(client, point, bounds={"lower": ends[0], "upper": ends[1]}, **held)
    assert found["bounds"] == {"lower": mu(ends[0]), "upper": mu(ends[1])}
    slope = (mu(level + 1) - mu(level - 1)) / 2
    assert found["mu_300_k_per_fermi_energy"] == pytest.approx(slope, rel=1e-4)

    # The end that leaves the band empty opens to the default range.
    open_end = _convert(client, point, bounds={"lower": -1000.0, "upper": 1000.0}, **held)
    lower, upper = sorted((-sign * LIMIT_K, mu(sign * 1000.0)))
    assert open_end["bounds"] == {"lower": lower, "upper": upper}

    empty = sorted((-sign * 100.0, -sign * 1000.0))
    assert "bounds" not in _convert(
        client, point, bounds={"lower": empty[0], "upper": empty[1]}, **held
    )


@pytest.mark.parametrize("name", ["skb", "dpb", "kpb", "tpb"])
def test_only_the_value_converts_where_other_parameters_move_it(
    client: TestClient, name: str
) -> None:
    found = _convert(client, _point(client, name), bounds={"lower": -900.0, "upper": 900.0})
    assert found.keys() == {"mu_300_k"}


@pytest.mark.parametrize("name", ["spb", "skb"])
def test_a_band_without_carriers_has_nothing_to_convert(client: TestClient, name: str) -> None:
    point = _point(client, name)
    level = -point["parameters"]["fermi_energy"]
    sent = point | {"parameters": point["parameters"] | {"fermi_energy": level}}
    del sent["scattering"]

    response = client.post("/api/fermi-energy/convert", json=sent)

    assert response.status_code == 422
    assert response.json()["code"] == "no_chemical_potential"


@pytest.mark.parametrize("energy", [1e100, 1e308])
def test_a_value_past_any_band_is_refused(client: TestClient, energy: float) -> None:
    sent = {key: value for key, value in DPB.items() if key != "scattering"}
    sent["parameters"] = DPB["parameters"] | {"band_offset_k": energy}

    response = client.post("/api/fermi-energy/convert", json=sent)

    assert (response.status_code, response.json()["code"]) == (422, "no_chemical_potential")


def test_a_bound_past_any_band_keeps_the_value(client: TestClient) -> None:
    found = _convert(client, SPB, bounds={"lower": -1e308, "upper": 1e308})
    assert found.keys() == {"mu_300_k", "mu_300_k_per_fermi_energy"}


def test_a_carrier_type_that_conflicts_is_named(client: TestClient) -> None:
    sent = {key: value for key, value in DPB.items() if key != "scattering"}
    response = client.post("/api/fermi-energy/convert", json=sent | {"carrier_type": "n"})
    assert response.json()["details"][0]["code"] == "fermi_energy_carrier_mismatch"


def test_an_unknown_held_parameter_is_refused(client: TestClient) -> None:
    sent = {key: value for key, value in SKB.items() if key != "scattering"}
    response = client.post("/api/fermi-energy/convert", json=sent | {"held": ["kane_gap"]})
    assert response.status_code == 422
    assert response.json()["details"][0]["location"] == ["body", "held", "kane_gap"]


def test_a_conversion_takes_a_point_filled_by_the_fermi_energy(client: TestClient) -> None:
    potential = _by_potential(SPB, 100.0)
    historical = {
        "model": "dpb",
        "fit_mode": "dpb_s",
        "parameters": {"m_eff": 1.0, "band_gap": 500.0, "fermi_energy": -100.0},
    }
    for sent in (potential, historical):
        body = {key: value for key, value in sent.items() if key != "scattering"}
        response = client.post("/api/fermi-energy/convert", json=body)
        assert response.status_code == 422, response.text
        assert response.json()["details"][0]["code"] == "not_a_fermi_energy_point"

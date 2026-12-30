"""Public contract for density-parametrized DPB and conversion of historical points."""

from collections.abc import Iterator

import numpy as np
import pytest
from fastapi.testclient import TestClient
from log_records import recorded_logs
from running_server import read_events
from seeband_api.app.main import create_app
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest, ExplicitBands


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def test_public_explicit_registry_and_fit(client):
    url = "/api/models?parameterization=explicit_density_v1"
    response = client.get(url)
    legacy = client.get("/api/models")
    assert legacy.headers["etag"] != response.headers["etag"]
    dpb = next(d for d in response.json()["models"] if d["id"] == "dpb")
    assert not dpb["has_initial_guess"]
    mode = next(m for m in dpb["fit_modes"] if m["id"] == "dpb_s")
    assert {p["name"] for p in mode["parameters"]} == {"m1", "mass_ratio", "band_offset_k"}
    body = dict(
        model="dpb",
        fit_mode="dpb_s",
        parameterization="explicit_density_v1",
        band_configuration="cb_cb",
        net_electron_density_per_m3=2e25,
        band_1_degeneracy=2,
        band_2_degeneracy=3,
    )
    p = dict(m1=1.2, mass_ratio=1.7, band_offset_k=140)
    grid = dict(min_temperature_k=180, max_temperature_k=510)
    curve_request = body | grid | dict(parameters=p, points=4)
    curve = client.post("/api/calc", json=curve_request)
    assert curve.status_code == 200, curve.text
    measured = curve.json()
    assert max(measured["curves"]["seebeck_v_per_k"]) < 0
    data = {
        "seebeck": dict(
            temperature_k=measured["temperature_k"], values=measured["curves"]["seebeck_v_per_k"]
        )
    }
    rmse = client.post("/api/calc", json=curve_request | dict(measurements=data))
    assert rmse.status_code == 200, rmse.text
    assert rmse.json()["rmse"]["seebeck"]["value"] == pytest.approx(0)
    fit = (
        body | grid | dict(start=p | {"band_offset_k": 145}, measurements=data, held=["mass_ratio"])
    )
    assert client.post("/api/fit", json=fit).status_code == 422
    result = client.post(
        "/api/fit", json=fit | {"bounds": {"band_offset_k": {"lower": 100, "upper": 200}}}
    )
    assert result.status_code == 200, result.text
    event = list(read_events(iter(result.text.splitlines())))[-1]
    assert event["type"] == "done"
    assert event["result"]["status"] == "converged"
    assert event["result"]["parameters"]["band_offset_k"] == pytest.approx(140, rel=1e-5)
    for change in (
        {"band_configuration": "vb_vb"},
        {"net_electron_density_per_m3": 0},
        {"model": "spb"},
        {"parameterization": "legacy_fermi"},
        {"parameters": p | {"fermi_energy": 0}},
    ):
        assert client.post("/api/calc", json=curve_request | change).status_code == 422
    assert (
        client.post(
            "/api/guess", json=body | dict(temperature_k=[300], seebeck_v_per_k=[1e-4])
        ).status_code
        == 422
    )


def test_migration_preserves_fitted_mixed_crossovers(client):
    point = {"m_eff": 1.8, "band_gap": 600, "fermi_energy": 200, "C": 0.51, "D": 1.75}
    result = client.post(
        "/api/dpb/migrate",
        json=dict(parameters=point, m1=1.2, band_1_degeneracy=2, band_2_degeneracy=3),
    )
    assert result.status_code == 200
    assert {k: result.json()["parameters"][k] for k in ("C", "D")} == {"C": 0.51, "D": 1.75}


def test_migrated_point_and_intrinsic_diagram(client):
    request = dict(
        parameters={"m_eff": 1.8, "band_gap": 600, "fermi_energy": 200},
        m1=1.2,
        band_1_degeneracy=2,
        band_2_degeneracy=3,
    )
    conversion = client.post("/api/dpb/migrate", json=request)
    assert conversion.status_code == 200, conversion.text
    point = conversion.json()
    assert point["net_electron_density_per_m3"] == 0
    assert point["band_configuration"] == "vb_cb"
    body = point | dict(model="dpb", fit_mode="dpb_s", band_1_degeneracy=2, band_2_degeneracy=3)
    diagram = client.post("/api/band-diagram", json=body)
    assert diagram.status_code == 200, diagram.text
    content = diagram.json()
    assert len(content["wavevector_nm_inv"]) == len(content["curves"]["band_1_energy_k"])
    assert set(content["curves"]["fermi_energy_lower_k"]) == {0}
    assert set(content["curves"]["fermi_energy_upper_k"]) == {600}
    np.testing.assert_allclose(max(content["curves"]["band_1_energy_k"]), 0, atol=1e-12)
    assert (
        client.post(
            "/api/dpb/migrate", json=request | {"parameters": request["parameters"] | {"m_eff": 0}}
        ).status_code
        == 422
    )


@pytest.mark.parametrize("m_eff, energy", [(1.8, -200), (1.8, 900), (-1.8, 100)])
def test_a_migrated_point_filled_by_its_potential_keeps_its_curves(client, m_eff, energy):
    counts = dict(band_1_degeneracy=2, band_2_degeneracy=3)
    legacy = {"m_eff": m_eff, "band_gap": 600, "fermi_energy": energy}
    answer = client.post("/api/dpb/migrate", json=dict(parameters=legacy, m1=1.2, **counts))
    assert answer.status_code == 200, answer.text
    point = answer.json()
    curves = client.post(
        "/api/calc",
        json=dict(
            model="dpb",
            fit_mode="dpb_s",
            scattering="acPh",
            parameterization="explicit_potential_v1",
            band_configuration=point["band_configuration"],
            parameters=point["parameters"] | dict(mu_300_k=point["mu_300_k"]),
            min_temperature_k=100,
            max_temperature_k=800,
            points=8,
            **counts,
        ),
    )
    assert curves.status_code == 200, curves.text
    by_fermi_energy = registry.get("dpb").calculate(
        CurveRequest(
            "dpb_s",
            point["parameters"] | dict(fermi_energy=energy),
            100,
            800,
            8,
            "acPh",
            explicit_bands=ExplicitBands(point["band_configuration"]),
            **counts,
        )
    )
    np.testing.assert_allclose(
        curves.json()["curves"]["seebeck_v_per_k"],
        by_fermi_energy.curves["seebeck_v_per_k"],
        rtol=1e-9,
        atol=1e-12,
    )


def test_the_potential_is_fitted_and_density_follows_the_trial(client):
    response = client.get("/api/models?parameterization=explicit_potential_v1")
    assert response.status_code == 200, response.text
    dpb = next(m for m in response.json()["models"] if m["id"] == "dpb")
    for mode in dpb["fit_modes"]:
        energy = next(p for p in mode["parameters"] if p["name"] == "mu_300_k")
        assert energy["role"] == "fitted"

    body = dict(
        model="dpb",
        fit_mode="dpb_s",
        scattering="acPh",
        parameterization="explicit_potential_v1",
        band_configuration="cb_cb",
        band_1_degeneracy=2,
        band_2_degeneracy=3,
    )
    p = dict(m1=1.2, mass_ratio=1.7, band_offset_k=140, mu_300_k=85)
    grid = dict(min_temperature_k=180, max_temperature_k=510)
    request = body | grid | dict(parameters=p, points=5)
    calculated = client.post("/api/calc", json=request)
    assert calculated.status_code == 200, calculated.text
    observed = calculated.json()
    data = {
        "seebeck": dict(
            temperature_k=observed["temperature_k"], values=observed["curves"]["seebeck_v_per_k"]
        )
    }
    result = client.post(
        "/api/fit",
        json=body
        | grid
        | dict(
            start=p | {"mu_300_k": 95},
            measurements=data,
            held=["mass_ratio", "band_offset_k"],
            bounds={"mu_300_k": {"lower": 50, "upper": 120}},
        ),
    )
    assert result.status_code == 200, result.text
    fit = list(read_events(iter(result.text.splitlines())))[-1]
    assert fit["type"] == "done", fit
    assert fit["result"]["status"] == "converged"
    assert fit["result"]["parameters"]["mu_300_k"] == pytest.approx(85, rel=1e-5)

    for change in [
        {"net_electron_density_per_m3": 1e24},
        {"carrier_type": "p"},
    ]:
        assert client.post("/api/calc", json=request | change).status_code == 422


@pytest.mark.parametrize(
    "configuration,carrier,mu",
    [
        ("vb_vb", "p", 1000),
        ("vb_vb", "p", 1100),
        ("cb_cb", "n", 0),
        ("cb_cb", "n", -100),
        ("vb_cb", None, -100),
        ("vb_cb", None, 1100),
    ],
)
def test_the_diagram_draws_a_potential_outside_the_bands(client, configuration, carrier, mu):
    body = dict(
        model="dpb",
        fit_mode="dpb_s",
        parameterization="explicit_potential_v1",
        band_configuration=configuration,
        carrier_type=carrier,
        band_1_degeneracy=1,
        band_2_degeneracy=1,
        parameters=dict(m1=1, mass_ratio=1, band_offset_k=1000, mu_300_k=mu),
    )
    response = client.post("/api/band-diagram", json=body)
    assert response.status_code == 200, response.text
    curves = response.json()["curves"]
    assert set(curves["mu_300_k"]) == {mu}
    assert curves["band_1_energy_k"][50] == 0
    assert curves["band_2_energy_k"][50] == 1000
    assert all(np.isfinite(values).all() for values in curves.values())


@pytest.mark.parametrize("path,field", [("/api/calc", "parameters"), ("/api/fit", "start")])
@pytest.mark.parametrize("carrier,mu", [("n", -100), ("p", 1100)])
def test_a_potential_that_contradicts_the_carrier_type_is_refused(client, path, field, carrier, mu):
    body = dict(
        model="dpb",
        fit_mode="dpb_s",
        parameterization="explicit_potential_v1",
        band_configuration="vb_cb",
        carrier_type=carrier,
        band_1_degeneracy=1,
        band_2_degeneracy=1,
        min_temperature_k=100,
        max_temperature_k=500,
        measurements={"seebeck": {"temperature_k": [100, 300, 500], "values": [0, 0, 0]}},
    )
    body[field] = dict(m1=1, mass_ratio=1, band_offset_k=1000, mu_300_k=mu)
    response = client.post(path, json=body)
    assert response.status_code == 422, response.text
    codes = [d["code"] for d in response.json()["details"]]
    assert codes == ["chemical_potential_carrier_mismatch"]


@pytest.mark.parametrize("path,field", [("/api/calc", "parameters"), ("/api/fit", "start")])
@pytest.mark.parametrize(
    "configuration,ef", [("vb_vb", -100), ("vb_vb", 1100), ("cb_cb", -100), ("vb_cb", 500)]
)
def test_a_fermi_energy_is_refused_wherever_it_lies(client, path, field, configuration, ef):
    body = dict(
        model="dpb",
        fit_mode="dpb_s",
        parameterization="explicit_fermi_v1",
        band_configuration=configuration,
        band_1_degeneracy=1,
        band_2_degeneracy=1,
        min_temperature_k=100,
        max_temperature_k=500,
        measurements={"seebeck": {"temperature_k": [100, 300, 500], "values": [0, 0, 0]}},
    )
    body[field] = dict(m1=1, mass_ratio=1, band_offset_k=1000, fermi_energy=ef)
    response = client.post(path, json=body)
    assert response.status_code == 422, response.text
    assert [d["code"] for d in response.json()["details"]] == ["fermi_energy_input"]


@pytest.mark.parametrize(
    "change",
    [
        {"carrier_type": "n"},
        {"net_electron_density_per_m3": 1e24},
        {"band_1_degeneracy": 0},
        {"band_2_degeneracy": 1.5},
        {"parameters": dict(m1=0, mass_ratio=1, band_offset_k=1000, mu_300_k=1100)},
        {"parameters": dict(m1=1, mass_ratio=-1, band_offset_k=1000, mu_300_k=1100)},
        {"parameters": dict(m1=1, mass_ratio=1, band_offset_k=1000)},
        {"parameters": dict(m1=1, mass_ratio=1, band_offset_k=1000, mu_300_k="NaN")},
    ],
)
def test_the_diagram_keeps_structural_input_validation(client, change):
    body = dict(
        model="dpb",
        fit_mode="dpb_s",
        parameterization="explicit_potential_v1",
        band_configuration="vb_vb",
        carrier_type="p",
        band_1_degeneracy=1,
        band_2_degeneracy=1,
        parameters=dict(m1=1, mass_ratio=1, band_offset_k=1000, mu_300_k=1100),
    )
    assert client.post("/api/band-diagram", json=body | change).status_code == 422


@pytest.mark.parametrize("single_valley_mass,reference_count", [(0.5, 1), (2, 8)])
def test_migrated_hall_curves_follow_confirmed_mass_convention(
    client, single_valley_mass, reference_count
):
    # At equal valley counts the pre-#252 convention used their ratio alone, as for (1, 1).
    # A saved all-valley mass of 2 at N=8 therefore maps to 0.5; a single-valley 2 stays 2.
    shape = dict(m_eff=2, band_gap=600, fermi_energy=-200, m1=2, A=100000, B=0.7, F=100000, G=0.7)
    counts = dict(band_1_degeneracy=8, band_2_degeneracy=8)
    point = client.post(
        "/api/dpb/migrate", json=dict(parameters=shape, m1=single_valley_mass, **counts)
    )
    assert point.status_code == 200, point.text
    grid = dict(
        model="dpb",
        fit_mode="dpb_s_rho_rh",
        scattering="acPh",
        min_temperature_k=100,
        max_temperature_k=500,
        points=3,
    )
    historic = registry.get("dpb").calculate(
        CurveRequest(
            "dpb_s_rho_rh",
            shape,
            100,
            500,
            3,
            "acPh",
            band_1_degeneracy=reference_count,
            band_2_degeneracy=reference_count,
        )
    )
    migrated = client.post("/api/calc", json=grid | point.json() | counts)
    assert migrated.status_code == 200, migrated.text
    for curve in ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c"):
        np.testing.assert_allclose(
            migrated.json()["curves"][curve], historic.curves[curve], rtol=1e-6, atol=0
        )


def test_a_point_with_no_explicit_density_answers_a_fixed_message(client):
    request = dict(
        parameters={"m_eff": 1.8, "band_gap": 600, "fermi_energy": 1e308},
        m1=1.2,
        band_1_degeneracy=1,
        band_2_degeneracy=1,
    )
    with recorded_logs() as records:
        response = client.post("/api/dpb/migrate", json=request)

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_legacy_bands",
        "message": "These bands have no explicit density to convert to",
        "details": [],
    }
    failures = [r for r in records if r.getMessage() == "calculation_failed"]
    assert len(failures) == 1
    assert "1e+308" not in str(vars(failures[0]))


def test_a_temperature_with_no_carriers_costs_only_its_own_points(client):
    body = dict(
        model="dpb",
        fit_mode="dpb_s_rho_rh",
        scattering="acPh",
        parameterization="explicit_potential_v1",
        band_configuration="vb_cb",
        band_1_degeneracy=1,
        band_2_degeneracy=1,
        min_temperature_k=100,
        max_temperature_k=500,
        points=3,
        parameters=dict(
            m1=1, mass_ratio=1, band_offset_k=250000, mu_300_k=125000, A=40000, B=1, F=4000, G=1
        ),
    )
    response = client.post("/api/calc", json=body)
    assert response.status_code == 200, response.text
    answer = response.json()
    for quantity in ("resistivity_ohm_m", "hall_m3_per_c"):
        values = answer["curves"][quantity]
        assert values[0] is None
        assert None not in values[1:]
    assert {issue["code"] for issue in answer["issues"]} == {"no_carriers"}

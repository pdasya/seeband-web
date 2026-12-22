"""`POST /api/band-diagram`, with physical wavevector and signed masses."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from log_records import recorded_logs
from seeband_api.app.main import create_app
from seeband_core.diagram_window import MIN_MARGIN_K
from seeband_core.model_catalog import registry
from seeband_core.model_scales import default_start

# ħ²k²/(2mₑk_B) at k = 1 nm⁻¹, in K.
CURVATURE_K = 442.130064495
MARGIN_K = MIN_MARGIN_K


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _mode(model: str, fit_mode: str) -> Any:
    return registry.get(model).describe().fit_mode(fit_mode)


def _body(model: str, fit_mode: str, **parameters: float) -> dict[str, Any]:
    return {
        "model": model,
        "fit_mode": fit_mode,
        "parameters": {**default_start(_mode(model, fit_mode)), **parameters},
    }


def test_spb_has_its_band_and_the_fermi_energy(client: TestClient) -> None:
    response = client.post(
        "/api/band-diagram", json=_body("spb", "spb_s", band_mass=1.01, fermi_energy=100.0)
    )

    assert response.status_code == 200
    body = response.json()
    k = body["wavevector_nm_inv"]
    assert len(k) == 101
    assert k[50] == 0.0
    assert k[0] == -k[-1]
    assert list(body["curves"]) == ["band_1_energy_k", "fermi_energy_k"]
    assert body["known_issues"] == []
    # S alone does not set the mass's size, so the curvature takes |m| = mₑ, with its sign.
    assert body["reference_mass_assumed"] is True
    assert body["curves"]["band_1_energy_k"][75] == pytest.approx(
        CURVATURE_K * k[75] ** 2, rel=1e-8
    )
    # The levels, 0 and 100 K, are closer than 0.1 eV, so that is the margin either side, and a
    # band of 1 mₑ rises by it at the end of the k axis.
    assert body["energy_window_k"] == pytest.approx([-MARGIN_K, 100.0 + MARGIN_K])
    assert body["curves"]["band_1_energy_k"][-1] == pytest.approx(MARGIN_K)
    assert body["curves"]["fermi_energy_k"] == [100.0] * len(k)


def test_dpb_has_both_bands_and_the_fermi_energy(client: TestClient) -> None:
    response = client.post(
        "/api/band-diagram",
        json=_body("dpb", "dpb_s_rho", m_eff=1.25, band_gap=500.0, fermi_energy=-50.0),
    )

    assert response.status_code == 200
    result = response.json()
    curves = result["curves"]
    assert result["reference_mass_assumed"] is True
    assert list(curves) == ["band_1_energy_k", "band_2_energy_k", "fermi_energy_k"]
    # Band 2 opens up from E_g and band 1 down from 0, as the masses have those signs.
    assert min(curves["band_2_energy_k"]) == 500.0
    assert max(curves["band_1_energy_k"]) == 0.0
    rise = CURVATURE_K * result["wavevector_nm_inv"][25] ** 2
    assert curves["band_1_energy_k"][25] == pytest.approx(-rise, rel=1e-8)
    assert curves["band_2_energy_k"][25] == pytest.approx(500.0 + rise / 1.25)


@pytest.mark.parametrize("m1", [16.0, -16.0])
def test_dpb_hall_diagram_uses_single_valley_masses(client: TestClient, m1: float) -> None:
    body = _body("dpb", "dpb_s_rho_rh", m1=m1, m_eff=2.0, band_gap=500.0)
    body |= {"band_1_degeneracy": 8.0, "band_2_degeneracy": 1.0}
    result = client.post("/api/band-diagram", json=body).json()
    other = client.post("/api/band-diagram", json=body | {"band_2_degeneracy": 8.0}).json()

    assert result["reference_mass_assumed"] is False
    assert result["curves"] == other["curves"]
    rise = CURVATURE_K * result["wavevector_nm_inv"][75] ** 2
    assert result["curves"]["band_1_energy_k"][75] == pytest.approx(-rise / 4)
    assert result["curves"]["band_2_energy_k"][75] == pytest.approx(500.0 + rise / 8)


def test_a_mass_of_0_gives_null_and_leaves_the_rest(client: TestClient) -> None:
    response = client.post("/api/band-diagram", json=_body("dpb", "dpb_s", m_eff=0.0))

    assert response.status_code == 200
    curves = response.json()["curves"]
    assert set(curves["band_2_energy_k"]) == {None}
    assert None not in curves["band_1_energy_k"]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"model": "nope"}, "unknown_model"),
        ({"fit_mode": "nope"}, "unknown_fit_mode"),
        ({"parameters": {}}, "missing_parameter"),
    ],
)
def test_what_is_wrong_is_named(client: TestClient, change: dict[str, Any], code: str) -> None:
    response = client.post("/api/band-diagram", json=_body("dpb", "dpb_s") | change)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_band_diagram"
    assert code in {detail["code"] for detail in body["details"]}


@pytest.mark.parametrize(("band_1", "band_2"), [(1e-308, 1e308), (1e308, 1e-308)])
def test_the_diagram_does_not_require_a_finite_degeneracy_ratio(
    client: TestClient, band_1: float, band_2: float
) -> None:
    body = _body("dpb", "dpb_s") | {"band_1_degeneracy": band_1, "band_2_degeneracy": band_2}

    response = client.post("/api/band-diagram", json=body)

    assert response.status_code == 200
    assert response.json() == client.post("/api/band-diagram", json=_body("dpb", "dpb_s")).json()


def test_a_mode_with_no_degeneracy_refuses_one(client: TestClient) -> None:
    body = _body("spb", "spb_s") | {"band_2_degeneracy": 2.0}

    assert client.post("/api/band-diagram", json=body).status_code == 422


def test_spb_hall_mode_serves_its_band_diagram(client: TestClient) -> None:
    response = client.post("/api/band-diagram", json=_body("spb", "spb_s_rho_rh"))

    assert response.status_code == 200
    assert "band_1_energy_k" in response.json()["curves"]


def test_a_diagram_the_core_cannot_draw_answers_a_fixed_message(client: TestClient) -> None:
    models = client.get("/api/models?parameterization=explicit_fermi_v1").json()["models"]
    dpb = next(model for model in models if model["id"] == "dpb")
    mode = next(mode for mode in dpb["fit_modes"] if mode["id"] == "dpb_s")
    parameters = {p["name"]: p["core_range"]["default"] for p in mode["parameters"]}
    body = {
        "model": "dpb",
        "parameterization": "explicit_fermi_v1",
        "band_configuration": "vb_cb",
        "fit_mode": "dpb_s",
        "parameters": parameters | {"fermi_energy": 1e308},
        "band_1_degeneracy": 1,
        "band_2_degeneracy": 1,
    }
    with recorded_logs() as records:
        response = client.post("/api/band-diagram", json=body)

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_band_diagram",
        "message": "The core cannot draw these bands",
        "details": [],
    }
    failures = [r for r in records if r.getMessage() == "calculation_failed"]
    assert len(failures) == 1
    assert "1e+308" not in str(vars(failures[0]))

"""`POST /api/doping-sweep`: S, σ and n_H against the doping at one temperature."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_scales import default_start


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def _body(fit_mode: str, **changes: Any) -> dict[str, Any]:
    mode = explicit_dpb_description(chemical_potential=True).fit_mode(fit_mode)
    parameters = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": 2.0,
        "band_offset_k": 2500.0,
        "mu_300_k": -100.0,
    }
    return {
        "model": "dpb",
        "fit_mode": fit_mode,
        "scattering": "acPh",
        "parameterization": "explicit_potential_v1",
        "band_configuration": "vb_cb",
        "carrier_type": "p",
        "band_1_degeneracy": 1,
        "band_2_degeneracy": 1,
        "parameters": parameters,
        "temperature_k": 300.0,
        "points": 31,
    } | changes


def test_a_hall_mode_gives_s_sigma_n_h_the_spb_curve_and_the_data_point(
    client: TestClient,
) -> None:
    body = _body(
        "dpb_s_rho_rh",
        measurements={
            "seebeck": {"temperature_k": [200.0, 400.0], "values": [1e-4, 2e-4]},
            "resistivity": {"temperature_k": [300.0], "values": [1e-5]},
            "hall": {"temperature_k": [250.0, 350.0], "values": [1e-7, 1e-7]},
        },
    )
    response = client.post("/api/doping-sweep", json=body)

    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["temperature_k"] == 300.0
    curves = answer["curves"]
    assert set(curves) == {
        "net_electron_density_per_m3",
        "seebeck_v_per_k",
        "electrical_conductivity_s_per_m",
        "hall_concentration_per_cm3",
    }
    # One grid for all; repeats of the intrinsic state inside the gap are left out.
    assert len({len(values) for values in curves.values()}) == 1
    assert 10 < len(curves["net_electron_density_per_m3"]) <= 31
    # The swept n − p runs upwards, from holes (S > 0) to electrons (S < 0).
    densities = curves["net_electron_density_per_m3"]
    assert densities == sorted(densities)
    seebeck = [s for s in curves["seebeck_v_per_k"] if s is not None]
    assert seebeck[0] > 0 > seebeck[-1]
    assert set(answer["spb"]) >= {"spb_seebeck_v_per_k", "spb_hall_concentration_per_cm3"}
    # A p-type sample: the SPB curve is of band 1, the valence band.
    assert answer["spb_band"] == 1
    # The data at 300 K: S interpolated, ρ measured there, n_H = 1/(e R_H) in cm⁻³.
    point = answer["point"]
    assert point["seebeck_v_per_k"] == pytest.approx(1.5e-4)
    assert point["electrical_conductivity_s_per_m"] == pytest.approx(1e5)
    assert point["hall_concentration_per_cm3"] == pytest.approx(1 / (1.602176634e-19 * 1e-7) * 1e-6)


def test_modes_without_r_h_or_rho_leave_their_curves_out(client: TestClient) -> None:
    rho = client.post("/api/doping-sweep", json=_body("dpb_s_rho")).json()
    assert "hall_concentration_per_cm3" not in rho["curves"]
    assert "electrical_conductivity_s_per_m" in rho["curves"]
    assert rho["point"] is None
    seebeck = client.post("/api/doping-sweep", json=_body("dpb_s")).json()
    assert set(seebeck["curves"]) == {"net_electron_density_per_m3", "seebeck_v_per_k"}


@pytest.mark.parametrize(
    "change",
    [{"temperature_k": 0.0}, {"temperature_k": 6000.0}, {"points": 5}, {"scattering": "nope"}],
)
def test_bad_requests_are_refused(client: TestClient, change: dict[str, Any]) -> None:
    response = client.post("/api/doping-sweep", json=_body("dpb_s_rho", **change))
    assert response.status_code == 422


def test_a_model_other_than_dpb_is_swept_along_the_zero_kelvin_level(client: TestClient) -> None:
    body = {
        "model": "spb",
        "fit_mode": "spb_s",
        "scattering": "acPh",
        "parameters": {"band_mass": -1.0, "mu_300_k": -100.0},
        "temperature_k": 300.0,
        "points": 31,
    }
    response = client.post("/api/doping-sweep", json=body)

    assert response.status_code == 200, response.text
    curves = response.json()["curves"]
    assert set(curves) == {"fermi_energy_k", "seebeck_v_per_k"}
    levels = curves["fermi_energy_k"]
    assert levels == sorted(levels) and levels[-1] < 0
    # Deeper in the valence band S falls.
    assert curves["seebeck_v_per_k"] == sorted(curves["seebeck_v_per_k"])

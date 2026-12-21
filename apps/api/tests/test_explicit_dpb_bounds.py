"""D34, D36: explicit DPB E_F reaches band 2 anywhere in the ±3 eV offset range.

C and D span 1e-3-1e3.
"""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from seeband_api.app.main import create_app
from seeband_core.constants import BOLTZMANN_EV_PER_K

TRUE = {
    "mass_ratio": 1.3,
    "band_offset_k": 12000.0,
    "fermi_energy": 12050.0,
    "A": 2e5,
    "B": 0.5,
}
# The calculator asks for every parameter of the mode family; these do not
# enter S or rho in dpb_s_rho.
CALC_ONLY = {"F": 1000.0, "G": 1.0, "m1": 1.0, "C": 1.0, "D": 1.0}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def parameters(client: TestClient, parameterization: str | None, mode_id: str) -> dict[str, Any]:
    query = {"parameterization": parameterization} if parameterization else {}
    models = client.get("/api/models", params=query).json()["models"]
    dpb = next(m for m in models if m["id"] == "dpb")
    mode = next(m for m in dpb["fit_modes"] if m["id"] == mode_id)
    return {p["name"]: p for p in mode["parameters"]}


def bounds(parameter: dict[str, Any]) -> tuple[float, float]:
    return parameter["fit_bounds"]["lower"], parameter["fit_bounds"]["upper"]


@pytest.mark.parametrize("mode_id", ["dpb_s", "dpb_s_rho", "dpb_s_rho_rh"])
def test_explicit_fermi_energy_reaches_band_2_across_the_offset_range(
    client: TestClient, mode_id: str
) -> None:
    # Both span ±3 eV (D36), so E_F reaches band 2 anywhere in the offset range.
    found = parameters(client, "explicit_fermi_v1", mode_id)
    offset = bounds(found["band_offset_k"])
    assert bounds(found["fermi_energy"]) == offset
    assert offset[1] * BOLTZMANN_EV_PER_K == pytest.approx(3.0)


@pytest.mark.parametrize("mode_id", ["dpb_s_rho", "dpb_s_rho_rh"])
def test_explicit_c_and_d_may_pick_one_mechanism_and_legacy_keeps_the_desktop(
    client: TestClient, mode_id: str
) -> None:
    explicit = parameters(client, "explicit_fermi_v1", mode_id)
    legacy = parameters(client, None, mode_id)
    for name in ("C", "D"):
        assert bounds(explicit[name]) == (1e-3, 1e3)
        assert bounds(legacy[name]) == (0.5, 2)


def test_an_n_type_wide_gap_fit_reaches_its_conduction_band(client: TestClient) -> None:
    """With the desktop's ±3000 K, E_F could not reach a CB 12000 K above the VB edge."""
    request = {
        "model": "dpb",
        "parameterization": "explicit_fermi_v1",
        "band_configuration": "vb_cb",
        "band_1_degeneracy": 1.0,
        "band_2_degeneracy": 1.0,
        "fit_mode": "dpb_s_rho",
        "scattering": "acPh",
        "min_temperature_k": 200.0,
        "max_temperature_k": 700.0,
    }
    curves = client.post(
        "/api/calc",
        json=request | {"parameters": TRUE | CALC_ONLY, "points": 12, "kind": "measured"},
    )
    assert curves.status_code == 200, curves.text
    found = curves.json()
    t = found["temperature_k"]
    measurements = {
        "seebeck": {"temperature_k": t, "values": found["curves"]["seebeck_v_per_k"]},
        "resistivity": {"temperature_k": t, "values": found["curves"]["resistivity_ohm_m"]},
    }
    described = parameters(client, "explicit_fermi_v1", "dpb_s_rho")
    fitted = ("mass_ratio", "band_offset_k", "fermi_energy", "A", "B")
    body = request | {
        "measurements": measurements,
        "algorithm": "fit-engine-v1",
        "start": {
            "mass_ratio": 1.0,
            "band_offset_k": 11000.0,
            "fermi_energy": 11100.0,
            "A": 1e5,
            "B": 1.0,
        }
        | CALC_ONLY,
        "bounds": {
            name: {"lower": bounds(described[name])[0], "upper": bounds(described[name])[1]}
            for name in fitted
        },
        "starts": 2,
        "budget_s": 60.0,
    }
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200, response.text
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    result = events[-1]["result"]
    assert result["parameters"]["fermi_energy"] > 3000
    # The valence band adds only a few minority holes here, so the depth of E_F
    # in band 2 is what the data fix. The absolute offset barely enters, and
    # A, B and the mass ratio trade off through band 2's conductivity A·B/M.
    # The band-1 unseen check reports the absolute energies not determined;
    # none of those parameters may come back estimated.
    fitted_depth = result["parameters"]["fermi_energy"] - result["parameters"]["band_offset_k"]
    true_depth = TRUE["fermi_energy"] - TRUE["band_offset_k"]
    assert fitted_depth == pytest.approx(true_depth, abs=1.0)
    assert "fermi_energy" not in (result.get("at_bounds") or [])
    status = result["parameter_status"]
    for name in ("mass_ratio", "band_offset_k", "A", "B"):
        assert status[name] != "estimated", (name, status[name])
    assert status["band_offset_k"] == "not_determined"
    assert status["fermi_energy"] == "not_determined"


# Not strict: on some CI machines the search reaches the true basin, so the outcome depends on
# rounding; the known limit stands wherever it does not.
@pytest.mark.xfail(
    strict=False,
    reason="Known limit (D34 reviews): the wide E_F box lets the engine settle in a deep "
    "band-overlap basin; how deep E_F may lie is material-specific, so no limit is built in",
)
def test_a_mixed_scattering_fit_keeps_fermi_energy_out_of_deep_band_overlap(client):
    # Noise-free p-type data with band 1 purely disordered and band 2 purely acoustic. The engine
    # settles at E_F 34900 K inside band 1 with a 35000 K band overlap (physics review of D34),
    # though the true point, E_F 400 K inside band 1, lies inside the bounds.
    truth = {"mass_ratio": 2.0, "band_offset_k": -500.0, "fermi_energy": -400.0, "A": 2e5}
    truth |= {"B": 0.5, "C": 1e3, "D": 1e-3, "F": 1000.0, "G": 1.0, "m1": 1.0}
    request = {
        "model": "dpb",
        "parameterization": "explicit_fermi_v1",
        "band_configuration": "vb_cb",
        "carrier_type": "p",
        "band_1_degeneracy": 1.0,
        "band_2_degeneracy": 1.0,
        "fit_mode": "dpb_s_rho",
        "scattering": "acPhDis",
        "min_temperature_k": 100.0,
        "max_temperature_k": 900.0,
    }
    curves = client.post(
        "/api/calc", json=request | {"parameters": truth, "points": 17, "kind": "measured"}
    )
    assert curves.status_code == 200, curves.text
    found = curves.json()
    t = found["temperature_k"]
    described = parameters(client, "explicit_fermi_v1", "dpb_s_rho")
    fitted = ("mass_ratio", "band_offset_k", "fermi_energy", "A", "B", "C", "D")
    start = truth | {"mass_ratio": 1.5, "band_offset_k": -400.0, "fermi_energy": -300.0}
    start |= {"A": 1e5, "B": 1.0, "C": 1.0, "D": 1.0}
    body = request | {
        "measurements": {
            "seebeck": {"temperature_k": t, "values": found["curves"]["seebeck_v_per_k"]},
            "resistivity": {"temperature_k": t, "values": found["curves"]["resistivity_ohm_m"]},
        },
        "algorithm": "fit-engine-v1",
        "start": start,
        "bounds": {
            name: {"lower": bounds(described[name])[0], "upper": bounds(described[name])[1]}
            for name in fitted
        },
        "starts": 12,
        "budget_s": 60.0,
    }
    response = client.post("/api/fit", json=body)
    assert response.status_code == 200, response.text
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    fit = events[-1]["result"]["parameters"]
    fermi, offset = fit["fermi_energy"], fit["band_offset_k"]
    # Band 1 is a VB at 0, band 2 a CB at the offset.
    assert -fermi <= 3000.0 + 1e-6
    assert fermi - offset <= 3000.0 + 1e-6

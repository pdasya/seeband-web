"""One band filled by μ at 300 K (`band_filling`), for SPB and SKB.

- E_F(0) from μ(300 K) equals adaptive quadrature and the two textbook limits.
- Both fillings of one band give one set of curves, for either carrier type and every curve kind.
- A fit in μ(300 K) reaches the minimum of the fit in E_F(0), inside its bounds, and never moves a
  held μ(300 K).
"""

import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.constants import physical_constants
from scipy.integrate import quad
from seeband_core import band_filling, partial_calculation
from seeband_core.derived_curves import MOBILITY_SCATTERING
from seeband_core.doping_sweep import doping_sweep
from seeband_core.initial_guess import single_band_guess
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    BandDiagramRequest,
    Bounds,
    CurveRequest,
    FitRequest,
    Measurement,
)
from seeband_core.smart_start import smart_start

EV_IN_K = 1 / physical_constants["Boltzmann constant in eV/K"][0]


class Stopped(Exception):
    pass


CURVES = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
MOBILITIES = ("hall_mobility", "weighted_mobility")
T = np.linspace(100.0, 700.0, 13)


def _parameters(model_id: str, fermi_energy: float, sign: float = 1.0) -> dict[str, float]:
    values = {"band_mass": 0.8 * sign, "fermi_energy": sign * fermi_energy, "A": 2e4}
    return values | (
        {"kane_gap_ev": 0.2}
        if model_id == "skb"
        else {"C": 0.5, "F": 1.0, "gb_ratio": 0.1, "gb_barrier_k": 300.0}
    )


def _by_potential(parameters: dict[str, float]) -> dict[str, float]:
    values = dict(parameters)
    fermi = values.pop("fermi_energy")
    values["mu_300_k"] = band_filling.potential_at_fermi_energy(
        fermi, values["band_mass"], values.get("kane_gap_ev")
    )
    return values


def _measured(model_id: str, parameters: dict[str, float]) -> dict:
    curves = registry.get(model_id).calculate(
        CurveRequest(f"{model_id}_s_rho_rh", parameters, T[0], T[-1], T.size, "acPh")
    )
    noise = np.random.default_rng(3).standard_normal((3, T.size))
    return {
        q: Measurement(curves.temperature_k, curves.curves[name] * (1 + 0.01 * noise[i]))
        for i, (q, name) in enumerate(CURVES.items())
    }


def _request(model_id: str, start: dict[str, float], data: dict, **changes) -> FitRequest:
    mode_id = changes.pop("fit_mode", f"{model_id}_s_rho_rh")
    mode = registry.get(model_id).describe().fit_mode(mode_id)
    names = {spec.name for spec in mode.parameters} | {"mu_300_k"}
    held = {"kane_gap_ev"} if model_id == "skb" else set()
    return replace(
        FitRequest(
            fit_mode=mode_id,
            measurements={q: data[q] for q in mode.quantities},
            start={name: value for name, value in start.items() if name in names},
            scattering="acPh",
            held=frozenset(held),
            algorithm="fit-engine-v1",
            seed=1,
        ),
        **changes,
    )


@pytest.mark.parametrize("gap_ev", [None, 0.05, 0.3])
@pytest.mark.parametrize("mu_ev", [-0.4, -0.05, 0.0, 0.05, 0.4])
def test_fermi_energy_equals_quadrature(gap_ev, mu_ev):
    eta = mu_ev * EV_IN_K / 300
    eps = 0.0 if gap_ev is None else 300 / (gap_ev * EV_IN_K)

    def integrand(x):
        return 0.25 / math.cosh((x - eta) / 2) ** 2 * (x * (1 + eps * x)) ** 1.5

    points = [p for p in (eta - 10, eta, eta + 10) if p > 0]
    density = quad(integrand, 0, max(eta, 0) + 80, points=points or None, epsabs=0, epsrel=1e-12)[0]
    fermi = band_filling.fermi_energy_at_potential(mu_ev * EV_IN_K, 1.0, gap_ev)
    reduced = fermi / 300
    assert reduced * (1 + eps * reduced) == pytest.approx(density ** (2 / 3), rel=1e-9)


def test_limits_of_a_parabolic_band():
    # Degenerate: the Sommerfeld expansion μ = E_F[1 − (π²/12)(k_BT/E_F)²] to order (T/E_F)⁴.
    mu = band_filling.potential_at_fermi_energy(20_000.0, 1.0)
    assert mu == pytest.approx(20_000 * (1 - math.pi**2 / 12 * (300 / 20_000) ** 2), rel=1e-6)
    # Nondegenerate: F_{1/2}(η) → Γ(3/2)e^η.
    fermi = band_filling.fermi_energy_at_potential(-6000.0, 1.0)
    assert fermi == pytest.approx(
        300 * (1.5 * math.gamma(1.5) * math.exp(-20)) ** (2 / 3), rel=1e-8
    )


@pytest.mark.parametrize("sign", [-1.0, 1.0])
@pytest.mark.parametrize("gap_ev", [None, 0.01, 0.3, 1e9])
def test_the_conversion_is_its_own_inverse_over_the_default_range(sign, gap_ev):
    for mu in np.linspace(-2, 2, 17) * EV_IN_K:
        fermi = band_filling.fermi_energy_at_potential(mu, sign, gap_ev)
        assert sign * fermi > 0
        back = band_filling.potential_at_fermi_energy(fermi, sign, gap_ev)
        assert back == pytest.approx(mu, rel=1e-10, abs=1e-9)
        # The valence band is the conduction band with every energy turned over.
        assert band_filling.fermi_energy_at_potential(-mu, -sign, gap_ev) == -fermi


@pytest.mark.parametrize("model_id", ["spb", "skb"])
@pytest.mark.parametrize("sign", [-1.0, 1.0])
@pytest.mark.parametrize("fermi_energy", [0.5, 300.0, 5000.0])
@pytest.mark.parametrize("window_k", [(20.0, 1000.0), (400.0, 900.0)])
def test_both_fillings_give_the_same_curves(model_id, sign, fermi_energy, window_k):
    model = registry.get(model_id)
    by_fermi = _parameters(model_id, fermi_energy, sign)
    by_potential = _by_potential(by_fermi)
    mode = model.describe().fit_mode(f"{model_id}_s_rho_rh")
    for scattering in mode.scattering:
        for kind in mode.curve_kinds:
            request = CurveRequest(mode.id, by_fermi, *window_k, 9, scattering, kind)
            if kind in MOBILITIES and scattering not in MOBILITY_SCATTERING:
                continue
            expected = model.calculate(request)
            found = model.calculate(replace(request, parameters=by_potential))
            partial, issues = partial_calculation.partial_curve(
                model, replace(request, parameters=by_potential)
            )
            assert not issues
            assert found.curves.keys() == expected.curves.keys() == partial.curves.keys()
            for name, values in expected.curves.items():
                np.testing.assert_allclose(found.curves[name], values, rtol=1e-8, err_msg=name)
                np.testing.assert_allclose(partial.curves[name], values, rtol=1e-8, err_msg=name)


@pytest.mark.parametrize("model_id", ["spb", "skb"])
def test_both_fillings_give_the_same_rmse(model_id):
    model = registry.get(model_id)
    by_fermi = _parameters(model_id, 300.0)
    data = _measured(model_id, by_fermi)
    request = CurveRequest(f"{model_id}_s_rho_rh", by_fermi, T[0], T[-1], T.size, "acPh")
    expected, _ = partial_calculation.partial_rmse(model, request, data, T.size)
    found, issues = partial_calculation.partial_rmse(
        model, replace(request, parameters=_by_potential(by_fermi)), data, T.size
    )
    assert not issues
    for quantity, rmse in expected.items():
        assert found[quantity].value == pytest.approx(rmse.value, rel=1e-8)


@pytest.mark.parametrize("model_id", ["spb", "skb"])
@pytest.mark.parametrize("mu_ev", [-0.3, 0.0, 0.3])
def test_the_potential_curve_passes_through_the_given_value(model_id, mu_ev):
    parameters = _parameters(model_id, 0.0) | {"mu_300_k": mu_ev * EV_IN_K}
    del parameters["fermi_energy"]
    curve = registry.get(model_id).calculate(
        CurveRequest(
            f"{model_id}_s_rho_rh", parameters, 300.0, 600.0, 2, "acPh", "chemical_potential"
        )
    )
    assert curve.curves["chemical_potential_k"][0] == pytest.approx(mu_ev * EV_IN_K, abs=1e-6)


@pytest.mark.parametrize("model_id", ["spb", "skb"])
def test_a_request_names_one_filling(model_id):
    model = registry.get(model_id)
    both = _parameters(model_id, 300.0) | {"mu_300_k": 100.0}
    with pytest.raises(ValueError, match="either"):
        model.calculate(CurveRequest(f"{model_id}_s_rho", both, 100, 700, 5, "acPh"))
    data = _measured(model_id, _parameters(model_id, 300.0))
    with pytest.raises(ValueError, match="either"):
        model.fit(_request(model_id, both, data))
    without_mass = _by_potential(_parameters(model_id, 300.0))
    del without_mass["band_mass"]
    with pytest.raises(ValueError, match="Missing"):
        model.calculate(CurveRequest(f"{model_id}_s_rho", without_mass, 100, 700, 5, "acPh"))


@pytest.mark.parametrize("model_id", ["spb", "skb"])
def test_the_default_description_keeps_the_fermi_energy(model_id):
    description = registry.get(model_id).describe()
    potential = band_filling.potential_description(description)
    for mode, other in zip(description.fit_modes, potential.fit_modes, strict=True):
        names = [spec.name for spec in mode.parameters]
        assert "fermi_energy" in names and "mu_300_k" not in names
        assert [spec.name for spec in other.parameters] == [
            "mu_300_k" if name == "fermi_energy" else name for name in names
        ]
        spec = next(spec for spec in other.parameters if spec.name == "mu_300_k")
        limit = 2 * EV_IN_K
        assert (spec.fit_bounds.lower, spec.fit_bounds.upper) == pytest.approx((-limit, limit))


@pytest.mark.parametrize("model_id", ["spb", "skb"])
def test_the_band_diagram_and_the_doping_sweep_take_the_potential(model_id):
    model = registry.get(model_id)
    by_fermi = _parameters(model_id, 400.0, -1.0)
    by_potential = _by_potential(by_fermi)
    diagram = model.band_diagram(BandDiagramRequest(f"{model_id}_s_rho_rh", by_potential))
    assert set(diagram.curves["mu_300_k"]) == {by_potential["mu_300_k"]}
    assert "fermi_energy_k" not in diagram.curves
    request = CurveRequest(f"{model_id}_s_rho_rh", by_fermi, 300.0, 300.0, 1, "acPh")
    expected = doping_sweep(model, request, 300.0, 12)
    found = doping_sweep(model, replace(request, parameters=by_potential), 300.0, 12)
    assert found.keys() == expected.keys()
    for name, values in expected.items():
        np.testing.assert_allclose(found[name], values, rtol=1e-8, err_msg=name)


@pytest.mark.parametrize("model_id", ["spb", "skb"])
@pytest.mark.parametrize("sign", [-1.0, 1.0])
@pytest.mark.parametrize("band_parameters_from", ["joint", "seebeck"])
@pytest.mark.parametrize("fermi_energy", [30.0, 1500.0])
def test_a_fit_reaches_the_same_minimum(model_id, sign, band_parameters_from, fermi_energy):
    model = registry.get(model_id)
    truth = _parameters(model_id, fermi_energy, sign)
    data = _measured(model_id, truth)
    start = truth | {"fermi_energy": 300.0 * sign, "A": 3e4}
    options = {"band_parameters_from": band_parameters_from}
    by_fermi = model.fit(_request(model_id, start, data, **options))
    by_potential = model.fit(_request(model_id, _by_potential(start), data, **options))
    assert by_fermi.status == by_potential.status == "converged"
    assert "fermi_energy" not in by_potential.parameters
    assert by_potential.parameter_status["mu_300_k"] == "estimated"
    converted = band_filling.with_fermi_energy(model_id, by_potential.parameters)
    for name in ("fermi_energy", "band_mass", "A"):
        assert converted[name] == pytest.approx(by_fermi.parameters[name], rel=1e-4)


@pytest.mark.parametrize("model_id", ["spb", "skb"])
def test_a_fit_keeps_its_bounds_and_a_held_potential(model_id):
    model = registry.get(model_id)
    truth = _parameters(model_id, 300.0)
    data = _measured(model_id, truth)
    start = _by_potential(truth) | {"mu_300_k": -500.0}
    # The minimum, near μ(300 K) = 0, lies above these bounds: the answer is their upper end.
    bounds = {"mu_300_k": Bounds(-1000.0, -200.0)}
    bounded = model.fit(_request(model_id, start, data, bounds=bounds))
    assert bounded.parameters["mu_300_k"] == pytest.approx(-200.0, abs=1e-3)
    assert bounded.parameters["mu_300_k"] <= -200.0
    assert "mu_300_k" in bounded.at_bounds
    held = _request(model_id, start, data)
    result = model.fit(replace(held, held=held.held | {"mu_300_k"}))
    assert result.parameters["mu_300_k"] == -500.0
    assert result.parameter_status["mu_300_k"] == "held"


@pytest.mark.parametrize("model_id", ["spb", "skb"])
@pytest.mark.parametrize("mu_ev", [-2.0, 2.0])
def test_a_fit_starts_from_the_ends_of_the_default_range(model_id, mu_ev):
    truth = _by_potential(_parameters(model_id, 300.0))
    data = _measured(model_id, truth)
    limit = math.copysign(band_filling.POTENTIAL_LIMIT_K, mu_ev)
    result = registry.get(model_id).fit(
        _request(model_id, truth | {"mu_300_k": limit}, data, fit_mode=f"{model_id}_s")
    )
    assert result.status == "converged"
    assert result.parameters["mu_300_k"] == pytest.approx(truth["mu_300_k"], abs=30)


def test_stop_ends_a_fit_in_the_potential():
    truth = _by_potential(_parameters("spb", 300.0))
    request = _request("spb", truth | {"mu_300_k": 900.0}, _measured("spb", truth))

    def stop(_update):
        raise Stopped

    with pytest.raises(Stopped):
        registry.get("spb").fit(request, stop)


def test_the_legacy_and_verified_algorithms_refuse_the_potential():
    truth = _by_potential(_parameters("spb", 300.0))
    request = _request("spb", truth, _measured("spb", truth), algorithm="verified-sequential-v2")
    with pytest.raises(ValueError, match="fit-engine-v1"):
        registry.get("spb").fit(request)


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("fermi_energy", [1.0, 300.0, 5000.0])
@pytest.mark.parametrize("scattering", [None, "ionized"])
def test_the_estimate_finds_the_potential(sign, fermi_energy, scattering):
    mode = "spb_s"
    parameters = {"band_mass": float(sign), "fermi_energy": sign * fermi_energy}
    curve = registry.get("spb").calculate(
        CurveRequest(mode, parameters, 150.0, 650.0, 20, scattering)
    )
    estimate = single_band_guess(
        "spb",
        curve.temperature_k,
        curve.curves["seebeck_v_per_k"],
        scattering,
        chemical_potential=True,
    )
    expected = band_filling.potential_at_fermi_energy(sign * fermi_energy, sign)
    assert set(estimate.start_values) == {"band_mass", "mu_300_k"}
    assert estimate["band_mass"] == sign
    assert estimate["mu_300_k"] == pytest.approx(expected, abs=1.0)


@pytest.mark.parametrize("model_id", ["spb", "skb"])
def test_a_mirrored_start_stays_in_its_bounds(model_id):
    truth = _by_potential(_parameters(model_id, 300.0, -1.0))
    start = truth | {"band_mass": 0.8, "mu_300_k": 2000.0}
    request = _request(
        model_id,
        start,
        _measured(model_id, truth),
        fit_mode=f"{model_id}_s_rho",
        bounds={"mu_300_k": Bounds(-500.0, 6000.0)},
    )
    found = smart_start(model_id, request)
    assert found.values["band_mass"] < 0
    assert -500 <= found.values["mu_300_k"] <= 6000
    assert registry.get(model_id).fit(replace(request, start=found.values)).status == "converged"


def test_an_estimate_at_the_end_of_its_range_says_so():
    limit = band_filling.POTENTIAL_LIMIT_K
    curve = registry.get("spb").calculate(
        CurveRequest("spb_s", {"band_mass": 1.0, "mu_300_k": limit}, 300.0, 800.0, 20)
    )
    estimate = single_band_guess(
        "spb", curve.temperature_k, curve.curves["seebeck_v_per_k"], chemical_potential=True
    )
    assert "estimate_at_bound" in estimate.warnings


def test_a_start_of_the_other_type_is_mirrored():
    truth = _by_potential(_parameters("spb", 100.0, -1.0))
    data = _measured("spb", truth)
    start = truth | {"band_mass": 1.0, "mu_300_k": -400.0}
    found = smart_start("spb", _request("spb", start, data, fit_mode="spb_s_rho"))
    assert found.carrier_type == "p"
    assert found.values["band_mass"] < 0
    assert found.values["mu_300_k"] == pytest.approx(truth["mu_300_k"], abs=60)


def test_every_model_searches_the_same_two_ev_around_band_1():
    limit = 2 / physical_constants["Boltzmann constant in eV/K"][0]
    descriptions = [
        *(
            band_filling.potential_description(registry.get(model_id).describe())
            for model_id in sorted(band_filling.FILLED_BY_NAME)
        ),
        explicit_dpb_description(chemical_potential=True),
    ]
    for description in descriptions:
        for mode in description.fit_modes:
            level = next(p for p in mode.parameters if p.name == "mu_300_k")
            assert level.fit_bounds is not None
            found = (level.fit_bounds.lower, level.fit_bounds.upper)
            assert found == pytest.approx((-limit, limit), rel=1e-6), mode.id
            assert (level.value_range.minimum, level.value_range.maximum) == found

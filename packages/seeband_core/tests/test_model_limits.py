"""Regressions for the degenerate regimes found by the model-limits study (N1–N5)."""

from pathlib import Path

import numpy as np
import pytest
from seeband_core.band_models import DpbModel
from seeband_core.explicit_transport import explicit_curves
from seeband_core.fit_module import LEGACY_MASS_RATIO_FLOOR
from seeband_core.model_catalog import registry
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.model_scales import default_start
from seeband_core.partial_calculation import partial_curve
from seeband_core.transport import ionized_transport

AMPLITUDES = {"A": 4e4, "B": 1.0, "C": 1.0, "D": 1.0, "F": 1000.0, "G": 1.0}
LEGACY = {"m1": 1.0, **AMPLITUDES}
NEUTRAL = ExplicitBands("vb_cb", carrier_type="n")


def _curve(parameters, low, high, points, explicit=None, scattering="acPh"):
    request = CurveRequest(
        "dpb_s_rho_rh", parameters, low, high, points, scattering, explicit_bands=explicit
    )
    with np.errstate(all="ignore"):
        return partial_curve(DpbModel(), request)


@pytest.mark.parametrize(
    "mass_ratio, offset_k, density, temperature",
    [
        (1.0, 0.0, 1e22, 0.05),
        (1.0, 0.0, 1e22, 0.2),
        (3.0, -3000.0, 1e21, 0.5),
        (3.0, -3000.0, 1e22, 0.2),
    ],
)
def test_degenerate_density_solves_at_millikelvin_fermi_depth(
    mass_ratio, offset_k, density, temperature
):
    # E_F lies only 1-2 K into the band. A fixed 1e-11 K root tolerance was a 1e-11 relative
    # density error here, above the 1e-12 certification.
    p = {"m1": 1.0, "mass_ratio": mass_ratio, "band_offset_k": offset_k, "A": 4e4, "B": 1.0}
    settings = ExplicitBands("cb_cb", density)
    t = np.array([temperature])
    carriers = explicit_curves(settings, "dpb_s", p, t, None, 1, 1, "carrier_concentration_by_band")
    total = sum(values[0] for values in carriers.values()) * 1e6
    assert total == pytest.approx(density, rel=1e-12)


def test_near_symmetric_bands_scale_linearly_with_the_mass_mismatch():
    t = np.array([50.0, 300.0])
    slopes = []
    for delta in (1e-9, 1e-6):
        p = {"m1": 1.0, "mass_ratio": 1.0 + delta, "band_offset_k": 1000.0, "fermi_energy": 500.0}
        curves = explicit_curves(NEUTRAL, "dpb_s_rho_rh", p | AMPLITUDES, t, "acPh", 1, 1)
        slopes.append(curves["seebeck_v_per_k"] / delta)
    np.testing.assert_allclose(slopes[0], slopes[1], rtol=1e-5)


def _measurements(parameters, explicit=None):
    t = np.linspace(100.0, 700.0, 13)
    curve, _ = _curve(parameters, 100.0, 700.0, 13, explicit)
    names = {"seebeck": "seebeck_v_per_k", "resistivity": "resistivity_ohm_m"}
    names["hall"] = "hall_m3_per_c"
    return {q: Measurement(t, curve.curves[name]) for q, name in names.items()}


def test_legacy_fit_of_compensated_data_stops_instead_of_failing():
    symmetric = {"m_eff": 1.0, "band_gap": 1000.0, "fermi_energy": 500.0}
    data = _measurements(LEGACY | symmetric)
    start = LEGACY | {"m_eff": 1.1, "band_gap": 900.0, "fermi_energy": 300.0}
    with np.errstate(all="ignore"):
        result = DpbModel().fit(FitRequest("dpb_s_rho_rh", data, start, scattering="acPh"))
    # Compensated S and R_H are 0 throughout the gap, so the gap and E_F lie on an exact plateau of
    # S and R_H that only ρ could resolve, and the ρ stage does not fit them. Its move of B breaks
    # the compensation, and the S stage may then leave the plateau. Which way it goes depends on
    # rounding: starts 1e-10 apart end on the plateau, in a corner with every band parameter at a
    # bound (ρ missed by 99 %), stalled or at the iteration limit (2026-12-08 survey). Every branch
    # must stop with finite values and the mass floor, and say what it is. Before D33 the S stage
    # removed band 2 (m_eff -> 0), where R_H is not finite, and the fit failed.
    assert result.status in ("converged", "stalled", "iteration_limit")
    assert result.diagnostics is not None
    assert result.diagnostics.termination in (
        "conditional_stage_optima",
        "derivative_search_stall",
        "cycle_or_stall",
        "stages_conflict",
        "evaluation_budget",
        "sweep_budget",
    )
    assert all(np.isfinite(value) for value in result.parameters.values())
    fermi, gap = result.parameters["fermi_energy"], result.parameters["band_gap"]
    on_plateau = result.parameters["m_eff"] > 0 and gap > 0 and 0.0 <= fermi <= gap
    if on_plateau:
        # The data do not place E_F, and the result says so, whatever stopped the fit.
        assert "fermi_energy_in_gap" in result.known_issues
    if result.status == "converged" and on_plateau:
        assert result.parameter_status["fermi_energy"] in ("not_determined", "at_bound")
    elif result.status == "converged":
        # Off the plateau, the stages hold one another at bounds, and the result says so.
        assert {"band_gap", "fermi_energy"} & set(result.at_bounds)
        assert result.diagnostics.bound_limited
    assert abs(result.parameters["m_eff"]) >= LEGACY_MASS_RATIO_FLOOR


@pytest.mark.extended
def test_explicit_fit_of_compensated_data_from_an_asymmetric_start_does_not_fail():
    symmetric = {"m1": 1.0, "mass_ratio": 1.0, "band_offset_k": 1000.0, "fermi_energy": 500.0}
    data = _measurements(symmetric | AMPLITUDES, NEUTRAL)
    bounds = {
        "A": Bounds(1e2, 1e7),
        "B": Bounds(0.1, 10),
        "band_offset_k": Bounds(-3000, 3000),
        "fermi_energy": Bounds(-3000, 3000),
        "m1": Bounds(0.05, 10),
        "mass_ratio": Bounds(0.01, 100),
    }
    start = symmetric | AMPLITUDES | {"mass_ratio": 1.1, "band_offset_k": 900.0}
    with np.errstate(all="ignore"):
        result = DpbModel().fit(
            FitRequest(
                "dpb_s_rho_rh",
                data,
                start | {"fermi_energy": 300.0},
                bounds=bounds,
                scattering="acPh",
                explicit_bands=NEUTRAL,
            )
        )
    assert result.status != "failed"


@pytest.mark.parametrize("explicit", [False, True])
def test_wide_gap_at_low_temperature_reports_no_carriers_and_keeps_seebeck(explicit):
    gap = 3000.0
    if explicit:
        p = {"m1": 1.0, "mass_ratio": 2.0, "band_offset_k": gap, "fermi_energy": gap / 2}
        curve, issues = _curve(p | AMPLITUDES, 2.0, 4.0, 2, NEUTRAL)
    else:
        p = LEGACY | {"m_eff": 2.0, "band_gap": gap, "fermi_energy": gap / 2}
        curve, issues = _curve(p, 2.0, 4.0, 2)
    # E_g/2T = 750 at 2 K: n and p underflow binary64. S is a ratio and stays defined.
    assert np.isfinite(curve.curves["seebeck_v_per_k"]).all()
    codes = {(issue.quantity, issue.code, issue.temperature_k) for issue in issues}
    assert codes == {
        ("resistivity_ohm_m", "no_carriers", (2.0,)),
        ("hall_m3_per_c", "no_carriers", (2.0,)),
    }


def test_zero_amplitude_keeps_a_non_finite_resistivity_not_no_carriers():
    p = LEGACY | {"m_eff": 2.0, "band_gap": 500.0, "fermi_energy": -100.0, "A": 0.0}
    _, issues = _curve(p, 100.0, 300.0, 2)
    assert {issue.code for issue in issues} == {"non_finite_result"}


def test_ionized_seebeck_does_not_depend_on_a_zero_amplitude():
    t = np.array([100.0, 300.0])
    p = {"m_eff": 2.0, "band_gap": 500.0, "fermi_energy": -100.0, "B": 1.0, "m1": 1.0}
    with np.errstate(all="ignore"):
        zero = ionized_transport(t, p | {"A": 0.0}, "dpb_s_rho")
        unit = ionized_transport(t, p | {"A": 1.0}, "dpb_s_rho")
    np.testing.assert_array_equal(zero["seebeck"], unit["seebeck"])
    # kappa_e/(sigma T) stays undefined without conduction, as for the other laws.
    assert np.isnan(zero["lorenz_number"]).all()


def test_an_uncertified_derivative_at_a_stage_start_stalls_instead_of_failing(monkeypatch):
    # Near exactly compensated bands roundoff can defeat every stencil at the stage start, and
    # whether it does depends on the machine's last bits. Force it, so the outcome is the same
    # everywhere: a stall that keeps the valid start, not a failed fit.
    from seeband_core import verified_fit

    def uncertified(*args, **kwargs):
        raise verified_fit.DerivativeValidationError("No validated admissible derivative stencil")

    monkeypatch.setattr(verified_fit, "_validated_jacobian", uncertified)
    symmetric = {"m1": 1.0, "mass_ratio": 1.0, "band_offset_k": 1000.0, "fermi_energy": 500.0}
    data = _measurements(symmetric | AMPLITUDES, NEUTRAL)
    start = symmetric | AMPLITUDES | {"mass_ratio": 1.1, "band_offset_k": 900.0}
    with np.errstate(all="ignore"):
        result = DpbModel().fit(
            FitRequest(
                "dpb_s_rho_rh",
                data,
                start | {"fermi_energy": 300.0},
                bounds={
                    "A": Bounds(1e2, 1e7),
                    "B": Bounds(0.1, 10),
                    "band_offset_k": Bounds(-3000, 3000),
                    "fermi_energy": Bounds(-3000, 3000),
                    "m1": Bounds(0.05, 10),
                    "mass_ratio": Bounds(0.01, 100),
                },
                scattering="acPh",
                explicit_bands=NEUTRAL,
            )
        )
    assert result.status == "stalled"
    assert result.diagnostics.termination == "derivative_search_stall"
    assert not result.diagnostics.stage_consistent
    assert result.diagnostics.optimality == {}
    for name in ("m1", "mass_ratio", "band_offset_k", "fermi_energy"):
        assert result.parameters[name] == (start | {"fermi_energy": 300.0})[name]


def test_a_legacy_fit_whose_stages_undo_each_other_is_not_converged():
    # Fe2VAl with S, ρ and R_H from the default start: the R_H stage's mass drives S and ρ off
    # their fit, and the last sweep ends far worse under the documented errors than an earlier one,
    # with every stage at its conditional optimum. Before, this read as converged.
    folder = Path(__file__).parent / "fixtures" / "examples"
    data = {}
    for q, suffix in (("seebeck", "see"), ("resistivity", "rho"), ("hall", "hall")):
        table = np.loadtxt(folder / f"01_Fe2VAl09Si01_{suffix}.txt")
        data[q] = Measurement(table[:, 0], table[:, 1])
    mode = registry.get("dpb").describe().fit_mode("dpb_s_rho_rh")
    with np.errstate(all="ignore"):
        # E_F within ±3000 K, the default bound when the conflict was found: with the wider
        # ±0.3 eV of #362 this start reaches a fit of S and ρ instead.
        result = DpbModel().fit(
            FitRequest(
                "dpb_s_rho_rh",
                data,
                default_start(mode),
                {"fermi_energy": Bounds(-3000.0, 3000.0)},
                scattering="acPh",
            )
        )
    assert result.status == "stalled"
    assert result.diagnostics is not None
    assert result.diagnostics.termination == "stages_conflict"
    assert not result.diagnostics.stage_consistent


def test_a_verified_fit_reports_its_chi2_under_the_documented_errors():
    from seeband_core.verified_fit import _stated_error_chi2

    t = np.array([100.0, 200.0, 300.0])
    data = {
        "seebeck": (t, np.array([100e-6, 200e-6, 300e-6])),
        "hall": (t, np.zeros(3)),
    }
    curves = {"seebeck": np.array([105e-6, 200e-6, 300e-6]), "hall": np.full(3, 1e-9)}
    found = _stated_error_chi2(curves, data, 1)
    assert found is not None
    # σ from the data: 5 % of 100 µV/K, with the 1 µV/K floor in quadrature, so 5 µV/K off is
    # about 1σ. An R_H measured as 0 everywhere has no error scale and is left out.
    sigma = np.hypot(0.05 * 100e-6, max(0.05 * 0.01 * 300e-6, 1e-6))
    assert found.chi2 == pytest.approx((5e-6 / sigma) ** 2)
    assert set(found.chi2_by_quantity) == {"seebeck"}
    assert found.left_out == ("hall",)
    assert found.dof == 2
    assert found.reduced_chi2 == pytest.approx(found.chi2 / 2)
    assert found.errors == {"seebeck": 0.05}
    assert _stated_error_chi2({"seebeck": np.array([np.nan, 0, 0])}, data, 1) is None


def test_interpolated_data_count_as_their_measured_points_in_the_stated_chi2():
    from seeband_core.verified_fit import _stated_error_chi2

    # 12 interpolated points from 3 measured ones: each residual weighs 3/12, and the quantity
    # counts as 3 points, as in the engine. χ²/dof is then not inflated by interpolating.
    t = np.linspace(100.0, 400.0, 12)
    data = {"seebeck": (t, np.full(12, 100e-6)), "resistivity": (t, np.full(12, 1e-5))}
    curves = {"seebeck": np.full(12, 105e-6), "resistivity": np.full(12, 1e-5)}
    every = _stated_error_chi2(curves, data, 2)
    counted = _stated_error_chi2(curves, data, 2, {"seebeck": 3, "resistivity": 3})
    assert every is not None and counted is not None
    assert counted.points_counted == {"seebeck": 3, "resistivity": 3}
    assert counted.dof == 4
    assert counted.chi2 == pytest.approx(every.chi2 * 3 / 12)
    # More measured points than sent count as the points sent.
    assert _stated_error_chi2(curves, data, 2, {"seebeck": 50}).points_counted["seebeck"] == 12


def test_a_verified_fit_counts_its_chi2_on_its_final_curves_less_held_parameters():
    mode = registry.get("dpb").describe().fit_mode("dpb_s_rho")
    truth = default_start(mode) | {"m_eff": 1.5, "band_gap": 1500.0, "A": 5e4}
    made = partial_curve(DpbModel(), CurveRequest("dpb_s_rho", truth, 100, 400, 16, "acPh"))[0]
    t = made.temperature_k
    # A 3 % misfit on alternate points keeps χ² away from 0.
    wobble = 1 + 0.03 * (-1.0) ** np.arange(len(t))
    data = {
        "seebeck": Measurement(t, made.curves["seebeck_v_per_k"] * wobble),
        "resistivity": Measurement(t, made.curves["resistivity_ohm_m"] / wobble),
    }
    measured = {"seebeck": 8, "resistivity": 8}
    with np.errstate(all="ignore"):
        result = DpbModel().fit(
            FitRequest(
                "dpb_s_rho",
                data,
                default_start(mode),
                scattering="acPh",
                held=frozenset({"B"}),
                measured_points=measured,
            )
        )
    assert result.diagnostics is not None
    stated = result.diagnostics.stated_errors
    assert stated is not None
    # m_eff, band_gap, fermi_energy and A are fitted; B is held.
    assert stated.dof == 16 - 4
    final = partial_curve(
        DpbModel(), CurveRequest("dpb_s_rho", result.parameters, 100, 400, 16, "acPh")
    )[0].curves
    from seeband_core.verified_fit import _stated_error_chi2

    again = _stated_error_chi2(
        {"seebeck": final["seebeck_v_per_k"], "resistivity": final["resistivity_ohm_m"]},
        {q: (m.temperature_k, m.values) for q, m in data.items()},
        4,
        measured,
    )
    assert again is not None
    assert stated.chi2 > 1
    assert stated.chi2 == pytest.approx(again.chi2, rel=1e-6)


def test_interpolated_data_do_not_shrink_a_verified_fits_standard_errors():
    # The same curve sent as 32 points, once as 32 measured and once as 8 measured points
    # interpolated: counted as 8, each standard error grows by about sqrt(32/8) = 2.
    mode = registry.get("dpb").describe().fit_mode("dpb_s_rho")
    truth = default_start(mode) | {"m_eff": 1.5, "band_gap": 1500.0, "A": 5e4}
    made = partial_curve(DpbModel(), CurveRequest("dpb_s_rho", truth, 100, 400, 32, "acPh"))[0]
    t = made.temperature_k
    wobble = 1 + 0.03 * (-1.0) ** np.arange(len(t))
    data = {
        "seebeck": Measurement(t, made.curves["seebeck_v_per_k"] * wobble),
        "resistivity": Measurement(t, made.curves["resistivity_ohm_m"] / wobble),
    }
    errors = []
    for measured in (None, {"seebeck": 8, "resistivity": 8}):
        with np.errstate(all="ignore"):
            result = DpbModel().fit(
                FitRequest(
                    "dpb_s_rho",
                    data,
                    default_start(mode),
                    scattering="acPh",
                    held=frozenset({"B"}),
                    measured_points=measured,
                )
            )
        assert result.status == "converged"
        found = result.diagnostics.identifiability
        errors.append(found.by_parameter["A"].standard_error)
    assert errors[0] is not None and errors[1] is not None
    assert errors[1] == pytest.approx(2 * errors[0], rel=0.25)

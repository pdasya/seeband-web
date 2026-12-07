"""P16 (#107): the DPB zero-mass singularity, in the legacy and explicit parameterizations.

Legacy DPB has one signed ratio R = m₂/|m₁|; its sign selects the type of band 2, and R = 0 selects
none. Explicit DPB fixes the band types and fits the positive magnitude M = |R|. Neither crosses
zero, and both flag a ratio below `COLLAPSED_M_EFF` with the same issue.
"""

import pytest
from seeband_core.fit_module import LEGACY_MASS_RATIO_FLOOR
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.known_issues import COLLAPSED_M_EFF, collapsed_mass_ratio
from seeband_core.math_module import NoFiniteChemicalPotentialError
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    Measurement,
)
from seeband_core.model_scales import default_start

MODEL = registry.get("dpb")
ALGORITHMS = ("verified-sequential-v2",)
# #107's reproduction: gap 600 K, E_F = -150 K, band 2 a valence band of the same mass.
LEGACY = {"m_eff": -1.0, "band_gap": 600.0, "fermi_energy": -150.0}
CONFIGURATIONS = [("vb_vb", -2e25), ("vb_cb", 2e25), ("cb_cb", 2e25)]


def legacy_seebeck(parameters: dict[str, float]) -> dict[str, Measurement]:
    mode = MODEL.describe().fit_mode("dpb_s")
    curve = MODEL.calculate(CurveRequest("dpb_s", default_start(mode) | parameters, 100, 500, 9))
    return {"seebeck": Measurement(curve.temperature_k, curve.curves["seebeck_v_per_k"])}


@pytest.mark.parametrize("kind", ["seebeck", "chemical_potential", "electrical_conductivity"])
def test_a_zero_legacy_ratio_is_refused_as_outside_the_model(kind):
    start = default_start(MODEL.describe().fit_mode("dpb_s_rho")) | LEGACY | {"m_eff": 0.0}
    with pytest.raises(NoFiniteChemicalPotentialError) as error:
        MODEL.calculate(CurveRequest("dpb_s_rho", start, 100, 500, 3, "acPh", kind=kind))
    assert error.value.code == "chemical_potential_zero_mass"


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_a_start_on_the_wrong_branch_stops_at_zero_and_says_so(algorithm):
    # Bounds of -3 to 3 straddle the singularity. The fit keeps the sign of its start, so from
    # +0.002 on valence-band data it can never cross to the true R = -1: it ends at an end of its
    # branch, the physical floor |R| = 0.001 (D33) or the upper bound, and must report that bound.
    data = legacy_seebeck(LEGACY)
    request = FitRequest(
        "dpb_s",
        data,
        default_start(MODEL.describe().fit_mode("dpb_s")) | LEGACY | {"m_eff": 0.002},
        {"m_eff": Bounds(-3.0, 3.0)},
        algorithm=algorithm,
    )
    result = MODEL.fit(request)
    m_eff = result.parameters["m_eff"]
    assert m_eff == pytest.approx(LEGACY_MASS_RATIO_FLOOR, rel=1e-6) or m_eff == pytest.approx(3.0)
    assert result.parameter_status["m_eff"] == "at_bound"


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_a_start_below_the_branch_floor_keeps_its_branch_from_there(algorithm):
    # The floor never refuses a start inside the user's bounds: it moves to the start instead.
    data = legacy_seebeck(LEGACY)
    request = FitRequest(
        "dpb_s",
        data,
        default_start(MODEL.describe().fit_mode("dpb_s")) | LEGACY | {"m_eff": 1e-4},
        {"m_eff": Bounds(-3.0, 3.0)},
        algorithm=algorithm,
    )
    result = MODEL.fit(request)
    assert result.status != "failed"
    assert result.parameters["m_eff"] == pytest.approx(1e-4, rel=1e-6)
    assert result.parameter_status["m_eff"] == "at_bound"


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_bounds_of_the_users_below_the_floor_stay_and_a_collapse_is_reported(algorithm):
    # A lower bound the user puts on the branch is not replaced by the floor, so band 2 can still
    # collapse, and the known issue says so.
    data = legacy_seebeck(LEGACY)
    request = FitRequest(
        "dpb_s",
        data,
        default_start(MODEL.describe().fit_mode("dpb_s")) | LEGACY | {"m_eff": 1e-4},
        {"m_eff": Bounds(1e-12, 3.0)},
        algorithm=algorithm,
    )
    result = MODEL.fit(request)
    assert 0 < result.parameters["m_eff"] < COLLAPSED_M_EFF
    assert "collapsed_m_eff" in result.known_issues


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_a_start_on_the_right_branch_recovers_the_ratio_near_the_singularity(algorithm):
    data = legacy_seebeck(LEGACY)
    request = FitRequest(
        "dpb_s",
        data,
        default_start(MODEL.describe().fit_mode("dpb_s")) | LEGACY | {"m_eff": -0.002},
        {"m_eff": Bounds(-3.0, 3.0)},
        algorithm=algorithm,
    )
    result = MODEL.fit(request)
    assert result.parameters["m_eff"] == pytest.approx(-1.0, rel=1e-9)
    assert "collapsed_m_eff" not in result.known_issues


@pytest.mark.parametrize("configuration,density", CONFIGURATIONS)
@pytest.mark.parametrize("ratio,flagged", [(1e-7, True), (COLLAPSED_M_EFF, False), (1.7, False)])
def test_explicit_curves_flag_a_vanishing_ratio_as_legacy_does(
    configuration, density, ratio, flagged
):
    mode = explicit_dpb_description().fit_mode("dpb_s_rho")
    start = default_start(mode) | {"m1": 1.2, "mass_ratio": ratio, "band_offset_k": 140.0}
    bands = ExplicitBands(configuration, density)
    for kind in ("seebeck", "thermal_conductivity", "lorenz_number"):
        curve = MODEL.calculate(
            CurveRequest("dpb_s_rho", start, 180, 510, 3, "acPh", kind=kind, explicit_bands=bands)
        )
        assert ("collapsed_m_eff" in curve.known_issues) is flagged, kind
    # The legacy flag reads the same single-valley ratio, M = |R|, whatever the sign of R.
    for sign in (-1, 1):
        assert collapsed_mass_ratio({"m_eff": sign * ratio}) is flagged
    assert collapsed_mass_ratio({"mass_ratio": ratio}, bands) is flagged


def test_explicit_fit_that_shrinks_band_two_is_flagged():
    # Data with a negligible second band: the fit runs M down towards its zero lower bound.
    mode = explicit_dpb_description().fit_mode("dpb_s")
    target = default_start(mode) | {"m1": 1.2, "mass_ratio": 1e-7, "band_offset_k": 140.0}
    bands = ExplicitBands("vb_vb", -2e25)
    curve = MODEL.calculate(CurveRequest("dpb_s", target, 180, 510, 6, explicit_bands=bands))
    data = {
        q: Measurement(curve.temperature_k, curve.curves[CURVE_NAMES[q]]) for q in mode.quantities
    }
    fitted = {p.name for p in mode.parameters_for(None) if p.role == "fitted"}
    result = MODEL.fit(
        FitRequest(
            "dpb_s",
            data,
            target | {"mass_ratio": 0.5},
            {"mass_ratio": Bounds(0.0, 100.0)},
            held=frozenset(fitted - {"mass_ratio"}),
            explicit_bands=bands,
        )
    )
    assert 0 < result.parameters["mass_ratio"] < COLLAPSED_M_EFF
    assert "collapsed_m_eff" in result.known_issues


def test_explicit_in_gap_flag_reaches_lorenz_and_thermal_conductivity():
    # These curves are assembled from others; each must still read the explicit band settings.
    mode = explicit_dpb_description(fermi_energy=True).fit_mode("dpb_s_rho")
    start = default_start(mode) | {
        "m1": 1.0,
        "mass_ratio": 1.0,
        "band_offset_k": 1500.0,
        "fermi_energy": 700.0,
    }
    bands = ExplicitBands("vb_cb")
    for kind in ("seebeck", "thermal_conductivity", "lorenz_number"):
        curve = MODEL.calculate(
            CurveRequest("dpb_s_rho", start, 200, 500, 3, "acPh", kind=kind, explicit_bands=bands)
        )
        assert "fermi_energy_in_gap" in curve.known_issues, kind


@pytest.mark.parametrize(
    "parameters,bands,issue",
    [
        ({"mass_ratio": 1e-7}, ExplicitBands("vb_vb", -2e25), "collapsed_m_eff"),
        (
            {"band_offset_k": 1500.0, "fermi_energy": 700.0},
            ExplicitBands("vb_cb"),
            "fermi_energy_in_gap",
        ),
    ],
)
def test_explicit_issues_survive_a_pointwise_retry(monkeypatch, parameters, bands, issue):
    # When the vector curve fails, the retry rebuilds the issues; it must read the explicit bands.
    from seeband_core import partial_calculation

    mode = explicit_dpb_description(bands.uses_fermi_energy).fit_mode("dpb_s")
    start = default_start(mode) | {"m1": 1.0, "mass_ratio": 1.0, "band_offset_k": 140.0}
    request = CurveRequest("dpb_s", start | parameters, 200, 500, 3, explicit_bands=bands)
    real = partial_calculation._attempt

    def vector_fails(model, single):
        if single.points > 1:
            return None, ArithmeticError("vector path failed")
        return real(model, single)

    monkeypatch.setattr(partial_calculation, "_attempt", vector_fails)
    curve, _ = partial_calculation.partial_curve(MODEL, request)
    assert issue in curve.known_issues

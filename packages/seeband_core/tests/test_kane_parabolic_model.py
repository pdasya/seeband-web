"""#284: one Kane band and one parabolic band, with a constant relative weight B as in DPB."""

import dataclasses

import numpy as np
import pytest
from seeband_core import kane_band
from seeband_core.band_composition import (
    BandComposition,
    ParabolicBand,
    UnsupportedCompositionError,
    chemical_potentials,
    composition_curves,
)
from seeband_core.kane_model import GAP_BELOW_BIPOLAR_LIMIT, GAP_FITTED_BELOW_BIPOLAR_LIMIT
from seeband_core.kane_parabolic_model import (
    PARABOLIC_PARTNER,
    UNCONFIRMED_WEIGHT,
    KaneParabolicModel,
    _EngineFit,
    composition_from,
)
from seeband_core.model_interface import BandStructure, CurveRequest, FitRequest, Measurement
from seeband_core.model_registry import _check
from seeband_core.three_band_model import composition_from as three_band_composition

MODEL = KaneParabolicModel()
KEYS = ("seebeck_v_per_k", "resistivity_ohm_m", "hall_m3_per_c")
T = np.linspace(50.0, 800.0, 30)


def _two_bands(gap_ev: float, kane_first: bool) -> BandComposition:
    b1 = ParabolicBand("b1", "vb", 2, kane_gap_ev=gap_ev if kane_first else 0.0)
    b2 = ParabolicBand(
        "b2",
        "cb",
        1,
        edge_offset_k=2500.0,
        mass_ratio=0.7,
        relative_weight=1.3,
        kane_gap_ev=0.0 if kane_first else gap_ev,
    )
    return BandComposition((b1, b2), -300.0, 0.8)


def test_the_description_passes_the_registry_checks_and_offers_acoustic_phonons_only():
    description = MODEL.describe()
    _check(description)
    assert [m.id for m in description.fit_modes] == ["kpb_s", "kpb_s_rho", "kpb_s_rho_rh"]
    roles = {m.id: {p.name: p.role for p in m.parameters} for m in description.fit_modes}
    for mode in description.fit_modes:
        expected = ("acPh",) if mode.id == "kpb_s" else ("acPh", "acPhGB")
        assert mode.scattering in ((), expected), mode.id
    assert roles["kpb_s"]["b2.weight"] == "fixed"
    assert roles["kpb_s_rho"]["b2.weight"] == "fitted"
    assert roles["kpb_s_rho"]["b1.mass_me"] == "fixed"
    assert roles["kpb_s_rho_rh"]["b1.mass_me"] == "fitted"
    weight = next(p for p in description.fit_mode("kpb_s_rho").parameters if p.name == "b2.weight")
    assert (weight.fit_bounds.lower, weight.fit_bounds.upper) == (0.1, 10)
    gap = next(p for p in description.fit_mode("kpb_s").parameters if p.name == "kane_gap_ev")
    assert gap.held_by_default


@pytest.mark.parametrize("kane_first", [True, False])
@pytest.mark.parametrize("mode", ["s", "s_rho", "s_rho_hall"])
def test_an_infinite_kane_gap_gives_the_parabolic_composition(kane_first, mode):
    parabolic = composition_curves(_two_bands(0.0, kane_first), T, "acPh", mode, 4e4)
    infinite = composition_curves(_two_bands(1e9, kane_first), T, "acPh", mode, 4e4)
    finite = composition_curves(_two_bands(0.2, kane_first), T, "acPh", mode, 4e4)
    for key in parabolic:
        np.testing.assert_allclose(infinite[key], parabolic[key], rtol=1e-7, err_msg=key)
    # A finite gap is not a parabolic band: the test above can fail.
    assert np.max(np.abs(finite["seebeck_v_per_k"] - parabolic["seebeck_v_per_k"])) > 1e-6


@pytest.mark.parametrize("band_type, sign", [("cb", 1.0), ("vb", -1.0)])
def test_one_kane_band_in_the_composition_is_the_single_kane_band(band_type, sign):
    composition = BandComposition(
        (ParabolicBand("b1", band_type, 1, kane_gap_ev=0.25),), sign * 600.0, 0.4
    )
    found = composition_curves(composition, T, "acPh", "s_rho_hall", 3e4)
    single = kane_band.curves(
        T,
        {"band_mass": sign * 0.4, "fermi_energy": sign * 600.0, "kane_gap_ev": 0.25, "A": 3e4},
    )
    for key in KEYS:
        np.testing.assert_allclose(found[key], single[key], rtol=1e-10, err_msg=key)


def test_the_fast_chemical_potential_agrees_with_the_exact_solve():
    composition = _two_bands(0.2, kane_first=True)
    fast = chemical_potentials(composition, T, fast=True)
    exact = chemical_potentials(composition, T)
    np.testing.assert_allclose(fast.mu_k, exact.mu_k, atol=1e-8)


def test_a_kane_band_takes_acoustic_phonons_only_and_one_kane_band_at_most():
    composition = _two_bands(0.2, kane_first=True)
    with pytest.raises(UnsupportedCompositionError):
        composition_curves(composition, T, "dis", "s_rho", 4e4)
    with pytest.raises(ValueError):
        BandComposition(
            (
                ParabolicBand("b1", "vb", 1, kane_gap_ev=0.2),
                ParabolicBand("b2", "cb", 1, edge_offset_k=500.0, kane_gap_ev=0.3),
            ),
            -100.0,
            0.5,
        )


def test_the_band_structure_needs_one_kane_and_one_parabolic_band():
    values = {
        "fermi_energy": -300.0,
        "b2.edge_offset_k": 800.0,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 2.0,
        "kane_gap_ev": 0.3,
        "A": 4e4,
    }
    for structure in (
        None,
        BandStructure(("vb", "cb"), (1, 1)),
        BandStructure(("vb", "cb"), (1, 1), ("kane", "kane")),
        BandStructure(("vb",), (1,), ("kane",)),
    ):
        with pytest.raises(ValueError):
            composition_from(structure, values)
    found = composition_from(BandStructure(("vb", "cb"), (1, 2), ("parabolic", "kane")), values)
    assert [band.kane for band in found.bands] == [False, True]
    with pytest.raises(ValueError, match="parabolic only"):
        three_band_composition(
            BandStructure(("vb", "cb", "vb"), (1, 1, 1), ("kane", "parabolic", "parabolic")),
            values | {"b3.edge_offset_k": -200.0, "b3.mass_ratio": 1.0},
        )


def test_every_result_says_the_weight_is_unconfirmed():
    request = CurveRequest(
        "kpb_s_rho",
        {
            "fermi_energy": -600.0,
            "b2.edge_offset_k": -900.0,
            "b1.mass_me": 0.25,
            "b2.mass_ratio": 4.0,
            "b2.weight": 0.8,
            "kane_gap_ev": 0.3,
            "A": 5e4,
        },
        100.0,
        800.0,
        15,
        "acPh",
        "measured",
        band_structure=BandStructure(("vb", "vb"), (1, 4), ("kane", "parabolic")),
    )
    result = MODEL.calculate(request)
    assert UNCONFIRMED_WEIGHT in result.known_issues
    assert GAP_BELOW_BIPOLAR_LIMIT in result.known_issues  # 0.3 eV < 6 k_B·800 K = 0.41 eV
    assert np.isfinite(result.curves["resistivity_ohm_m"]).all()
    wide = dataclasses.replace(request, parameters=request.parameters | {"kane_gap_ev": 1.0})
    assert GAP_BELOW_BIPOLAR_LIMIT not in MODEL.calculate(wide).known_issues
    # A partner of the other type carries the carriers across a gap, so the caution says so.
    mixed = dataclasses.replace(
        request, band_structure=BandStructure(("vb", "cb"), (1, 4), ("kane", "parabolic"))
    )
    mixed = dataclasses.replace(mixed, parameters=mixed.parameters | {"b2.edge_offset_k": 3500.0})
    issues = MODEL.calculate(mixed).known_issues
    assert PARABOLIC_PARTNER in issues
    assert GAP_BELOW_BIPOLAR_LIMIT not in issues
    # A partner far from the Kane band leaves the band across the Kane gap out, as one type does.
    far = dataclasses.replace(mixed, parameters=mixed.parameters | {"b2.edge_offset_k": 20000.0})
    issues = MODEL.calculate(far).known_issues
    assert GAP_BELOW_BIPOLAR_LIMIT in issues
    assert PARABOLIC_PARTNER not in issues


def test_a_kane_conduction_band_with_a_parabolic_valence_band_reports_bipolar_heat():
    """#312: KPB returns κ_bip = Σwᵢ(Sᵢ − S)²σT; with a CB + VB pair across a 0.3 eV gap, the
    minority holes make κ_bip grow faster than κ_e as T rises."""
    request = CurveRequest(
        "kpb_s_rho",
        {
            "fermi_energy": 1200.0,
            "b2.edge_offset_k": -3500.0,
            "b1.mass_me": 0.25,
            "b2.mass_ratio": 4.0,
            "b2.weight": 1.0,
            "kane_gap_ev": 0.3,
            "A": 5e4,
        },
        300.0,
        700.0,
        5,
        "acPh",
        "lorenz_number",
        band_structure=BandStructure(("cb", "vb"), (4, 4), ("kane", "parabolic")),
    )
    kappa = MODEL.calculate(dataclasses.replace(request, kind="thermal_conductivity")).curves
    bipolar = kappa["thermal_conductivity_bipolar_w_per_m_k"]
    electronic = kappa["thermal_conductivity_w_per_m_k"]
    assert "lorenz_number_bipolar_w_ohm_per_k2" not in MODEL.calculate(request).curves
    assert np.all(bipolar > 0)
    assert np.all(np.diff(bipolar / electronic) > 0)


def test_the_joint_fit_recovers_a_kane_valence_band_and_a_heavy_one():
    structure = BandStructure(("vb", "vb"), (1, 4), ("kane", "parabolic"))
    truth = {
        "fermi_energy": -1200.0,
        "b2.edge_offset_k": -1500.0,
        "b1.mass_me": 0.25,
        "b2.mass_ratio": 4.0,
        "b2.weight": 0.8,
        "kane_gap_ev": 0.3,
        "A": 5e4,
    }
    temperatures = np.linspace(100.0, 800.0, 20)
    values = MODEL.measured_values(
        "kpb_s_rho_rh", truth, temperatures, "acPh", structure, ("seebeck", "resistivity", "hall")
    )
    fit_mode = MODEL.describe().fit_mode("kpb_s_rho_rh")
    bounds = {
        s.name: s.fit_bounds
        for s in fit_mode.parameters
        if s.role == "fitted" and s.name != "kane_gap_ev"
    }
    start = truth | {
        "fermi_energy": -900.0,
        "b2.edge_offset_k": -1200.0,
        "b1.mass_me": 0.4,
        "b2.mass_ratio": 2.5,
        "b2.weight": 1.0,
        "A": 4e4,
    }
    result = MODEL.fit(
        FitRequest(
            "kpb_s_rho_rh",
            {q: Measurement(temperatures, v) for q, v in values.items()},
            start,
            bounds=bounds,
            scattering="acPh",
            held=frozenset({"kane_gap_ev"}),
            algorithm="fit-engine-v1",
            band_structure=structure,
            starts=0,
            budget_s=120.0,
        )
    )
    assert result.status == "converged", result.message
    for name in bounds:
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-4), name
    assert result.parameter_status["kane_gap_ev"] == "held"


@pytest.mark.parametrize("gap_ev", [0.3, 0.0])
def test_a_wide_gap_intrinsic_composition_takes_the_fast_solve(gap_ev, monkeypatch):
    # n and p both underflow at 10 K across a 20000 K gap; the fast solve must still certify its
    # root (in logs) rather than fall back to the slow one at every temperature.
    composition = BandComposition(
        (
            ParabolicBand("b1", "vb", 1, kane_gap_ev=gap_ev),
            ParabolicBand("b2", "cb", 1, edge_offset_k=20000.0, mass_ratio=1.5),
        ),
        10000.0,
        0.3,
    )
    temperatures = np.linspace(10.0, 600.0, 200)
    exact = chemical_potentials(composition, temperatures)
    from seeband_core import band_composition

    def no_fallback(self):
        raise AssertionError("the fast solve fell back")

    monkeypatch.setattr(band_composition._ChargeBalance, "solve", no_fallback)
    fast = chemical_potentials(composition, temperatures, fast=True)
    np.testing.assert_allclose(fast.mu_k, exact.mu_k, atol=1e-8)


def _kpb_request(structure, truth, start, temperatures):
    mode = "kpb_s_rho_rh"
    values = MODEL.measured_values(
        mode, truth, temperatures, "acPh", structure, ("seebeck", "resistivity", "hall")
    )
    fit_mode = MODEL.describe().fit_mode(mode)
    bounds = {s.name: s.fit_bounds for s in fit_mode.parameters if s.role == "fitted"}
    return FitRequest(
        mode,
        {q: Measurement(temperatures, v) for q, v in values.items()},
        start,
        bounds=bounds,
        scattering="acPh",
        held=frozenset({"kane_gap_ev"}),
        algorithm="fit-engine-v1",
        band_structure=structure,
        starts=0,
        budget_s=120.0,
        relative_errors={q: 1e-3 for q in values},
    )


def test_each_band_alone_holds_what_the_curves_cannot_see_without_the_other():
    structure = BandStructure(("cb", "vb"), (4, 4), ("kane", "parabolic"))
    start = {
        "fermi_energy": 300.0,
        "b2.edge_offset_k": 1500.0,
        "b1.mass_me": 0.5,
        "b2.mass_ratio": 3.0,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 1e5,
    }
    temperatures = np.linspace(300.0, 600.0, 10)
    request = _kpb_request(structure, start, start, temperatures)
    free = [n for n in request.bounds if n not in request.held]
    data = {q: (m.temperature_k, m.values) for q, m in request.measurements.items()}
    fit = _EngineFit(
        request,
        MODEL.describe().fit_mode(request.fit_mode),
        "acPh",
        dict(start),
        free,
        request.bounds,
        data,
    )
    alone_1, alone_2 = fit.subsets()
    assert (alone_1.label, alone_2.label) == ("band 1 alone", "band 2 alone")
    # Band 1 alone (the Kane CB, SKB): the VB 30·T_max below E_F, held with its mass and weight.
    assert alone_1.start["fermi_energy"] - alone_1.start["b2.edge_offset_k"] == pytest.approx(
        30 * 600.0
    )
    assert not {"b2.edge_offset_k", "b2.mass_ratio", "b2.weight"} & set(alone_1.free)
    # Band 2 alone (the parabolic VB, SPB): the Kane CB, the zero, 30·T_max above E_F; band 1's
    # mass and A held.
    assert alone_2.start["fermi_energy"] == pytest.approx(-30 * 600.0)
    assert not {"fermi_energy", "b1.mass_me", "A"} & set(alone_2.free)
    assert {"b2.edge_offset_k", "b2.mass_ratio", "b2.weight"} <= set(alone_2.free)


def test_one_kane_band_comes_back_through_its_subset_without_the_parabolic_band():
    # Only the Kane CB (band 2) carries anything, the parabolic VB 15000 K below. From a start in
    # band overlap, the fit without subsets stops at its iteration limit (checked by returning no
    # subsets); band 2 alone starts it where the data are.
    structure = BandStructure(("vb", "cb"), (4, 4), ("parabolic", "kane"))
    truth = {
        "fermi_energy": 16000.0,
        "b2.edge_offset_k": 15400.0,
        "b1.mass_me": 1.0,
        "b2.mass_ratio": 0.3,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 1.5e5,
    }
    start = truth | {
        "fermi_energy": 200.0,
        "b2.edge_offset_k": 500.0,
        "b2.mass_ratio": 1.0,
        "A": 1e5,
    }
    result = MODEL.fit(_kpb_request(structure, truth, start, np.linspace(300.0, 600.0, 10)))
    assert result.diagnostics is not None and result.diagnostics.engine is not None
    assert result.diagnostics.engine.chi2 < 1e-10
    # Only band 2's mass m₁·m₂/m₁ and filling are measured.
    p = result.parameters
    assert p["b1.mass_me"] * p["b2.mass_ratio"] == pytest.approx(0.3, rel=1e-4)
    assert p["fermi_energy"] - p["b2.edge_offset_k"] == pytest.approx(600.0, rel=1e-4)


def test_a_fitted_gap_with_a_partner_of_the_other_type_keeps_both_cautions():
    structure = BandStructure(("cb", "vb"), (4, 4), ("kane", "parabolic"))
    start = {
        "fermi_energy": 300.0,
        "b2.edge_offset_k": -3500.0,
        "b1.mass_me": 0.5,
        "b2.mass_ratio": 3.0,
        "b2.weight": 1.0,
        "kane_gap_ev": 0.3,
        "A": 1e5,
    }
    request = _kpb_request(structure, start, start, np.linspace(300.0, 800.0, 6))
    data = {q: (m.temperature_k, m.values) for q, m in request.measurements.items()}
    fit_mode = MODEL.describe().fit_mode(request.fit_mode)

    def issues(free):
        fit = _EngineFit(request, fit_mode, "acPh", dict(start), free, request.bounds, data)
        return fit.issues(start)

    held = issues([n for n in request.bounds if n != "kane_gap_ev"])
    assert PARABOLIC_PARTNER in held
    assert not {GAP_BELOW_BIPOLAR_LIMIT, GAP_FITTED_BELOW_BIPOLAR_LIMIT} & set(held)
    fitted = issues(list(request.bounds))
    assert {PARABOLIC_PARTNER, GAP_FITTED_BELOW_BIPOLAR_LIMIT} <= set(fitted)
    assert GAP_BELOW_BIPOLAR_LIMIT not in fitted

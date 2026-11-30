"""P32 (#262): the SPB/DPB transport and fit audit matrix as a maintained regression check.

The independent reference and the declared inputs are in `scripts/audit_matrix.py`, which also
writes the versioned results to `fixtures/physics/p32.json`. Every registered model, mode and
mechanism is checked against it, so a new registry entry joins the matrix without editing here.
"""

import json
import math
import runpy
import warnings
from pathlib import Path

import numpy as np
import pytest
from scipy import constants
from seeband_core.model_catalog import registry
from seeband_core.model_interface import CurveRequest

ROOT = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(ROOT / "scripts" / "audit_matrix.py"))
CASES = AUDIT["CASES"]
ENTRIES = AUDIT["registry_entries"]()
KB_OVER_E = constants.Boltzmann / constants.elementary_charge
SEEBECK, RHO, HALL = (AUDIT["QUANTITY_CURVES"][q] for q in ("seebeck", "resistivity", "hall"))
LAMBDA = AUDIT["LAMBDA"]


def _case(case_id):
    return next(case for case in CASES if case.id == case_id)


def _curve(model, mode, mechanism, parameters, low, high, points, kind="measured", n1=1, n2=1):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return registry.get(model).calculate(
            CurveRequest(mode, parameters, low, high, points, mechanism, kind, n1, n2)
        )


def _forward_ids():
    for model, mode, mechanism in ENTRIES:
        for case in AUDIT["forward_cases"](model):
            yield pytest.param(model, mode, mechanism, case, id=f"{mode}-{mechanism}-{case.id}")


def test_matrix_covers_every_registry_entry_and_mechanism():
    # 2 models x 3 modes x {acPh, dis, ionized} are the 18 of #262; acPhDis joins them.
    assert len(ENTRIES) == 24
    for mechanism in ("acPh", "dis", "ionized", "acPhDis"):
        assert sum(entry[2] == mechanism for entry in ENTRIES) == 6
    assert set(LAMBDA) >= {entry[2] for entry in ENTRIES}


def test_cases_cover_the_declared_regimes():
    spb = [c for c in CASES if c.model == "spb"]
    dpb = [c for c in CASES if c.model == "dpb"]
    # Electron and hole branches of one band.
    assert {math.copysign(1, c.bands["band_mass"]) for c in spb} == {-1.0, 1.0}
    # Band 2 as a conduction band and as a second valence band.
    assert {math.copysign(1, c.bands["m_eff"]) for c in dpb} == {-1.0, 1.0}
    conduction = [c for c in dpb if c.bands["m_eff"] > 0]
    # A gap and an overlap.
    assert any(c.bands["band_gap"] > 0 for c in conduction)
    assert any(c.bands["band_gap"] < 0 for c in conduction)
    # Two valence bands with band 2 below and above band 1.
    valence = [c for c in dpb if c.bands["m_eff"] < 0]
    assert {math.copysign(1, c.bands["band_gap"]) for c in valence} == {-1.0, 1.0}
    # Exact and near compensation: E_F in the gap of VB+CB.
    intrinsic = [c for c in conduction if 0 < c.bands["fermi_energy"] < c.bands["band_gap"]]
    assert any(c.bands["m_eff"] == 1 for c in intrinsic)
    assert any(c.bands["m_eff"] != 1 for c in intrinsic)
    # Unequal masses and valley multiplicities.
    assert any(abs(c.bands["m_eff"]) != 1 for c in dpb)
    assert any(c.bands["m1"] != 1 for c in dpb)
    assert any(c.n1 != 1 and c.n2 != c.n1 for c in dpb)


@pytest.mark.parametrize(("model", "mode", "mechanism", "case"), list(_forward_ids()))
def test_public_curve_matches_independent_reference(model, mode, mechanism, case):
    row = AUDIT["forward_row"](model, mode, mechanism, case)
    assert row["outcome"] == "agrees", row
    if "resistivity" in row["errors"]:
        assert row["errors"]["resistivity"]["positive"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_chemical_potential_matches_independent_charge_balance(case):
    mode = f"{case.model}_s_rho"
    p = AUDIT["mode_parameters"](mode, case.model, case)
    t = AUDIT["temperatures"]()
    expected = AUDIT["reference_curves"](case.model, mode, "acPh", p, t, case.n1, case.n2)["mu"]
    low, high, points = AUDIT["TEMPERATURES_K"]
    actual = _curve(
        case.model, mode, "acPh", p, low, high, points, "chemical_potential", case.n1, case.n2
    ).curves["chemical_potential_k"]
    np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=1e-8)


@pytest.mark.parametrize("case", [c for c in CASES if c.model == "dpb"], ids=lambda c: c.id)
def test_carrier_densities_match_independent_band_integrals(case):
    reference = AUDIT["reference_curves"]
    fermi = AUDIT["fermi"]
    p = AUDIT["mode_parameters"]("dpb_s_rho_rh", "dpb", case)
    t = AUDIT["temperatures"]()
    mu = reference("dpb", "dpb_s_rho_rh", "acPh", p, t, case.n1, case.n2)["mu"]
    low, high, points = AUDIT["TEMPERATURES_K"]
    curves = _curve(
        "dpb", "dpb_s_rho_rh", "acPh", p, low, high, points,
        "carrier_concentration_by_band", case.n1, case.n2,
    ).curves  # fmt: skip
    s2 = math.copysign(1, p["m_eff"])
    # Signed as electrons minus holes: a valence band's carriers count negative.
    for name, sign, valleys, mass, eta in (
        ("carrier_concentration_band_1_per_cm3", -1, case.n1, p["m1"], -mu / t),
        (
            "carrier_concentration_band_2_per_cm3",
            s2,
            case.n2,
            p["m1"] * abs(p["m_eff"]),
            s2 * (mu - p["band_gap"]) / t,
        ),
    ):
        scale = (2 * mass * constants.m_e * constants.Boltzmann * t) ** 1.5 / (
            2 * math.pi**2 * constants.hbar**3
        )
        expected = sign * valleys * scale * np.array([fermi(0.5, float(x)) for x in eta]) * 1e-6
        np.testing.assert_allclose(curves[name], expected, rtol=1e-9)


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
def test_sign_and_scale_of_seebeck_and_hall(mechanism):
    low, high, points = AUDIT["TEMPERATURES_K"]
    kb = KB_OVER_E
    lam = LAMBDA[mechanism]
    for case_id, sign in (("spb_hole", 1), ("spb_electron_dilute", -1), ("dpb_gap_hole", 1)):
        case = _case(case_id)
        mode = f"{case.model}_s_rho_rh"
        p = AUDIT["mode_parameters"](mode, case.model, case)
        curves = _curve(case.model, mode, mechanism, p, low, high, points).curves
        # The low-T end is extrinsic; carriers of the doped band set both signs.
        assert np.sign(curves[SEEBECK][0]) == sign
        assert np.sign(curves[HALL][0]) == sign
        assert np.all(curves[RHO] > 0)
        # Scale: S of one band lies between the degenerate and nondegenerate leading terms, which
        # bound it from below and above only asymptotically; its value is checked exactly against
        # the reference. Here it must stay on the k/e scale of a few hundred uV/K.
        assert np.all(np.abs(curves[SEEBECK]) < kb * (lam + 2 + 10))
    # Electron-doped VB+CB.
    case = _case("dpb_gap_electron")
    p = AUDIT["mode_parameters"]("dpb_s_rho_rh", "dpb", case)
    curves = _curve("dpb", "dpb_s_rho_rh", mechanism, p, low, high, points).curves
    assert curves[SEEBECK][0] < 0 and curves[HALL][0] < 0


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
def test_exact_compensation_gives_zero_seebeck_and_hall(mechanism):
    case = _case("dpb_compensated")
    p = AUDIT["mode_parameters"]("dpb_s_rho_rh", "dpb", case)
    low, high, points = AUDIT["TEMPERATURES_K"]
    curves = _curve("dpb", "dpb_s_rho_rh", mechanism, p, low, high, points).curves
    # Absolute, not relative, tolerances: the exact values are 0.
    np.testing.assert_allclose(curves[SEEBECK], 0.0, atol=1e-15)
    np.testing.assert_allclose(curves[HALL], 0.0, atol=1e-21)
    assert np.all(curves[RHO] > 0)


# --- Physical limits of each scattering law through the public curves --------------------------


@pytest.mark.parametrize(
    ("mechanism", "rho_power"), [("acPh", 1.0), ("dis", 0.0), ("ionized", 0.0)]
)
@pytest.mark.parametrize("mass", [-1.0, 1.0])
def test_degenerate_limit_of_each_law(mechanism, rho_power, mass):
    # E_F / T >= 100: S = -s pi^2 (lambda + 1) k T / (3 e E_F), rho ∝ T^(lambda+1-p-lambda-1).
    fermi_energy = 30000.0 * mass
    p = {"band_mass": mass, "fermi_energy": fermi_energy, "A": 3e4, "C": 1.0, "F": 150.0}
    # T <= 200 K keeps x >= 150: the ionized correction 3 pi^2 / (4 x^2) is then 3e-4.
    curve = _curve("spb", "spb_s_rho", mechanism, p, 50.0, 200.0, 6)
    t = curve.temperature_k
    lam = LAMBDA[mechanism]
    expected = -np.sign(mass) * math.pi**2 * (lam + 1) * KB_OVER_E * t / (3 * abs(fermi_energy))
    np.testing.assert_allclose(curve.curves[SEEBECK], expected, rtol=1e-3)
    rho = curve.curves[RHO]
    np.testing.assert_allclose(rho / rho[0], (t / t[0]) ** rho_power, rtol=1e-3)


def test_degenerate_limit_of_mixed_scattering():
    # sigma = A T / (300 C + T) F_0 with F_0 -> E_F / T, so rho ∝ 300 C + T.
    p = {"band_mass": -1.0, "fermi_energy": -30000.0, "A": 3e4, "C": 1.2, "F": 150.0}
    curve = _curve("spb", "spb_s_rho", "acPhDis", p, 50.0, 300.0, 6)
    t = curve.temperature_k
    rho = curve.curves[RHO]
    np.testing.assert_allclose(rho / rho[0], (360.0 + t) / (360.0 + t[0]), rtol=1e-3)


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
@pytest.mark.parametrize("mass", [-1.0, 0.6])
def test_nondegenerate_limit_of_each_law(mechanism, mass):
    # E_F = 0.01 K at 600-1000 K: eta ~ -16, Boltzmann statistics to ~1e-7.
    lam = LAMBDA[mechanism]
    p = {"band_mass": mass, "fermi_energy": 0.01 * np.sign(mass), "A": 3e4, "C": 1.0, "F": 150.0}
    curve = _curve("spb", "spb_s_rho_rh", mechanism, p, 600.0, 1000.0, 5)
    mu = _curve("spb", "spb_s_rho_rh", mechanism, p, 600.0, 1000.0, 5, "chemical_potential")
    t = curve.temperature_k
    eta = np.sign(mass) * mu.curves["chemical_potential_k"] / t
    assert np.all(eta < -14)
    s = -np.sign(mass) * KB_OVER_E * (lam + 2 - eta)
    np.testing.assert_allclose(curve.curves[SEEBECK], s, rtol=1e-6)
    # r_H = R_H n e, n the conserved T = 0 density: Gamma(2l + 3/2) Gamma(5/2) / Gamma(l + 2)^2.
    density = (
        (2 * abs(mass) * constants.m_e * constants.Boltzmann) ** 1.5
        / (2 * math.pi**2 * constants.hbar**3)
        * (2 / 3)
        * 0.01**1.5
    )
    r_h = math.gamma(2 * lam + 1.5) * math.gamma(2.5) / math.gamma(lam + 2) ** 2
    hall = curve.curves[HALL] * density * constants.elementary_charge
    np.testing.assert_allclose(hall, -np.sign(mass) * r_h, rtol=1e-6)


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
def test_degenerate_hall_factor_is_one(mechanism):
    fermi_energy, mass = -30000.0, -1.3
    p = {"band_mass": mass, "fermi_energy": fermi_energy, "A": 3e4, "C": 1.0, "F": 150.0}
    curve = _curve("spb", "spb_s_rho_rh", mechanism, p, 50.0, 300.0, 4)
    density = (2 * abs(mass) * constants.m_e * constants.Boltzmann * abs(fermi_energy)) ** 1.5 / (
        3 * math.pi**2 * constants.hbar**3
    )
    np.testing.assert_allclose(
        curve.curves[HALL] * density * constants.elementary_charge, 1.0, rtol=1e-3
    )


# --- Parallel channels and agreement across modes ----------------------------------------------


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
@pytest.mark.parametrize("case", [c for c in CASES if c.model == "dpb"], ids=lambda c: c.id)
def test_band_contributions_sum_to_the_total(mechanism, case):
    p = AUDIT["mode_parameters"]("dpb_s_rho", "dpb", case)
    low, high, points = AUDIT["TEMPERATURES_K"]
    args = ("dpb", "dpb_s_rho", mechanism, p, low, high, points)
    total = _curve(*args, "measured", case.n1, case.n2).curves
    seebeck = _curve(*args, "seebeck_by_band", case.n1, case.n2).curves
    sigma = _curve(*args, "electrical_conductivity_by_band", case.n1, case.n2).curves
    s = seebeck["seebeck_band_1_v_per_k"] + seebeck["seebeck_band_2_v_per_k"]
    scale = np.max(np.abs(total[SEEBECK]))
    np.testing.assert_allclose(s, total[SEEBECK], rtol=1e-12, atol=1e-12 * scale + 1e-18)
    conductance = (
        sigma["electrical_conductivity_band_1_s_per_m"]
        + sigma["electrical_conductivity_band_2_s_per_m"]
    )
    np.testing.assert_allclose(1 / conductance, total[RHO], rtol=1e-12)


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
def test_dpb_with_an_empty_second_band_reduces_to_spb(mechanism):
    m1 = 0.8
    common = {"A": 3e4, "B": 1.0, "C": 1.2, "D": 0.7, "F": 150.0, "G": 1.0}
    dpb = common | {"m_eff": 1.0, "band_gap": 5e4, "fermi_energy": -400.0, "m1": m1}
    spb = common | {"band_mass": -m1, "fermi_energy": -400.0}
    two = _curve("dpb", "dpb_s_rho_rh", mechanism, dpb, 50.0, 1000.0, 8).curves
    one = _curve("spb", "spb_s_rho_rh", mechanism, spb, 50.0, 1000.0, 8).curves
    for name in (SEEBECK, RHO, HALL):
        np.testing.assert_allclose(two[name], one[name], rtol=1e-9)


@pytest.mark.parametrize("mechanism", ["acPh", "dis", "acPhDis", "ionized"])
@pytest.mark.parametrize("model", ["spb", "dpb"])
def test_shared_curves_agree_across_modes(model, mechanism):
    """S-only modes have an implicit band-2 weight of 1; with B = G = 1 and C = D they match."""
    case = next(c for c in CASES if c.model == model and c.n1 == 1)
    low, high, points = AUDIT["TEMPERATURES_K"]
    curves = {}
    for suffix in ("s", "s_rho", "s_rho_rh"):
        mode = f"{model}_{suffix}"
        p = AUDIT["mode_parameters"](mode, model, case)
        p |= {k: 1.0 for k in ("B", "G") if k in p} | ({"D": p["C"]} if "D" in p else {})
        curves[suffix] = _curve(model, mode, mechanism, p, low, high, points).curves
    scale = np.max(np.abs(curves["s"][SEEBECK]))
    for suffix in ("s_rho", "s_rho_rh"):
        np.testing.assert_allclose(
            curves[suffix][SEEBECK], curves["s"][SEEBECK], rtol=0, atol=1e-14 * scale
        )
    np.testing.assert_allclose(curves["s_rho_rh"][RHO], curves["s_rho"][RHO], rtol=1e-14)


# --- A change of mass or mechanism must show ---------------------------------------------------


@pytest.mark.parametrize(("model", "mode", "mechanism"), ENTRIES, ids="-".join)
def test_every_fitted_parameter_changes_a_fitted_quantity(model, mode, mechanism):
    description = registry.get(model).describe().fit_mode(mode)
    case = next(c for c in CASES if c.model == model)
    p = AUDIT["mode_parameters"](mode, model, case)
    low, high, points = AUDIT["TEMPERATURES_K"]
    names = [AUDIT["QUANTITY_CURVES"][q] for q in description.quantities]
    base = _curve(model, mode, mechanism, p, low, high, points).curves
    for spec in description.parameters_for(mechanism):
        if spec.role != "fitted":
            continue
        moved = _curve(model, mode, mechanism, p | {spec.name: p[spec.name] * 1.01}, low, high,
                       points).curves  # fmt: skip
        change = max(
            float(np.max(np.abs(moved[n] - base[n]) / np.max(np.abs(base[n])))) for n in names
        )
        assert change > 1e-6, (spec.name, change)


@pytest.mark.parametrize("model", ["spb", "dpb"])
def test_mechanism_changes_show_where_the_formulas_differ(model):
    case = next(c for c in CASES if c.model == model)
    low, high, points = AUDIT["TEMPERATURES_K"]

    def curves(mode, mechanism):
        p = AUDIT["mode_parameters"](mode, model, case)
        return _curve(model, mode, mechanism, p, low, high, points).curves

    def differ(a, b, name):
        return float(np.max(np.abs(a[name] - b[name]) / np.max(np.abs(a[name])))) > 1e-3

    s_only = f"{model}_s"
    # In S-only modes S depends on lambda alone: acPh, dis and acPhDis share lambda = 0.
    acph = curves(s_only, "acPh")
    for mechanism in ("dis", "acPhDis"):
        np.testing.assert_array_equal(curves(s_only, mechanism)[SEEBECK], acph[SEEBECK])
    assert differ(acph, curves(s_only, "ionized"), SEEBECK)
    # With rho every pair of laws differs in rho.
    with_rho = {m: curves(f"{model}_s_rho", m) for m in ("acPh", "dis", "acPhDis", "ionized")}
    laws = list(with_rho)
    for i, a in enumerate(laws):
        for b in laws[i + 1 :]:
            assert differ(with_rho[a], with_rho[b], RHO), (a, b)


def test_spb_mass_enters_as_documented():
    low, high, points = AUDIT["TEMPERATURES_K"]
    p = {"band_mass": -1.3, "fermi_energy": -400.0, "A": 3e4, "C": 1.0, "F": 150.0}
    heavy = p | {"band_mass": -2.6}
    for mode in ("spb_s", "spb_s_rho"):
        # The size of the mass cancels from S and rho (mu depends on the sign only); not silently,
        # this is the documented SPB contract.
        a = _curve("spb", mode, "acPh", p, low, high, points).curves
        b = _curve("spb", mode, "acPh", heavy, low, high, points).curves
        for name in a:
            np.testing.assert_allclose(a[name], b[name], rtol=1e-13)
    a = _curve("spb", "spb_s_rho_rh", "acPh", p, low, high, points).curves
    b = _curve("spb", "spb_s_rho_rh", "acPh", heavy, low, high, points).curves
    np.testing.assert_allclose(b[HALL] / a[HALL], 2.0**-1.5, rtol=1e-12)
    # The sign selects the band type and flips S.
    flipped = {"band_mass": 1.3, "fermi_energy": 400.0, "A": 3e4, "C": 1.0, "F": 150.0}
    c = _curve("spb", "spb_s", "acPh", flipped, low, high, points).curves
    a = _curve("spb", "spb_s", "acPh", p, low, high, points).curves
    np.testing.assert_allclose(c[SEEBECK], -a[SEEBECK], rtol=1e-13)


# --- Domains and fits ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", AUDIT["DOMAIN_CASES"], ids=lambda case: case.id)
def test_domain_outcome_is_classified(case):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # A = 0 divides by zero on purpose.
        result = AUDIT["classify"](case)
    assert result["outcome"] == case.expected, result
    assert set(case.codes) <= set(result["codes"]), result
    if case.expected == "not_representable":
        # A null absolute quantity never takes S with it.
        assert result["seebeck_finite"]


@pytest.mark.parametrize(("model", "mode", "mechanism"), ENTRIES, ids="-".join)
def test_one_parameter_conditional_fit_recovers_truth(model, mode, mechanism):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = AUDIT["conditional_fit"](model, mode, mechanism)
    assert result["start"] != result["truth"]
    assert result["status"] == "converged", result
    assert result["relative_error"] < 1e-8, result
    assert not result["at_bounds"]


def test_recorded_results_match_this_matrix():
    """The archived file is regenerated with the matrix; it must describe the same inputs."""
    recorded = json.loads((ROOT / "tests/fixtures/physics/p32.json").read_text())
    assert recorded["units"] == AUDIT["UNITS"]
    low, high, points = AUDIT["TEMPERATURES_K"]
    assert recorded["temperature_grid_k"] == {"min": low, "max": high, "points": points}
    assert [c["id"] for c in recorded["cases"]] == [c.id for c in CASES]
    assert {(r["model"], r["mode"], r["mechanism"]) for r in recorded["forward"]} == set(ENTRIES)
    assert all(r["outcome"] == "agrees" for r in recorded["forward"])
    assert [d["id"] for d in recorded["domain"]] == [c.id for c in AUDIT["DOMAIN_CASES"]]
    assert all(d["outcome"] == d["expected"] for d in recorded["domain"])
    assert all(f["status"] == "converged" for f in recorded["conditional_fits"])
    assert "Not claimed" in recorded["joint_recovery"]["decision"]

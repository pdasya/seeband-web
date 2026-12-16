"""The wide exploration preset (P31, #261): numerical allowances, not bounds for a sample."""

import numpy as np
import pytest
from seeband_core import math_module
from seeband_core.constants import BOLTZMANN_EV_PER_K
from seeband_core.initial_guess import single_band_guess
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import Bounds, CurveRequest, FitMode, ParameterSpec
from seeband_core.model_scales import core_range
from seeband_core.transport import band_transport


def _ev(bounds: Bounds | None) -> tuple[float, float]:
    assert bounds is not None
    return (bounds.lower * BOLTZMANN_EV_PER_K, bounds.upper * BOLTZMANN_EV_PER_K)


def _modes() -> list[FitMode]:
    return [
        mode
        for description in (
            # Band compositions (three bands, Kane + parabolic) have no exploration preset yet;
            # their bounds come from #282's TDD.
            *(d for d in registry.descriptions() if d.id not in ("tpb", "kpb")),
            explicit_dpb_description(),
            explicit_dpb_description(True),
        )
        for mode in description.fit_modes
    ]


def _specs() -> list[ParameterSpec]:
    return [
        spec
        for mode in _modes()
        for spec in (
            *mode.parameters,
            *(p for _, overrides in mode.parameter_overrides for p in overrides),
        )
    ]


def _spec(model: str, mode: str, name: str) -> ParameterSpec:
    return next(
        p for p in registry.get(model).describe().fit_mode(mode).parameters if p.name == name
    )


def test_the_legacy_gap_bound_is_about_an_electronvolt() -> None:
    # D33: ±12000 K instead of the desktop's quarter electronvolt, so PbTe-size gaps fit.
    assert _ev(_spec("dpb", "dpb_s", "band_gap").fit_bounds) == pytest.approx(
        (-1.03408, 1.03408), abs=5e-6
    )


def test_energies_span_five_and_eight_electronvolts() -> None:
    for spec in _specs():
        if spec.name in ("band_gap", "band_offset_k"):
            assert _ev(spec.exploration_bounds) == pytest.approx((-5.0, 5.0), rel=1e-12)
        if spec.name == "fermi_energy":
            assert _ev(spec.exploration_bounds) == pytest.approx((-8.0, 8.0), rel=1e-12)


def test_masses_amplitudes_and_weights_take_the_issue_ranges() -> None:
    expected = {
        "band_mass": (0.005, 100),
        "m1": (0.005, 100),
        "m_eff": (0.001, 1000),
        "mass_ratio": (0.001, 1000),
        # D33: the physical amplitude envelope, the same as the default bounds.
        "A": (0.1, 1e7),
        "F": (3e-4, 1e5),
        "B": (1e-4, 1e4),
        "G": (1e-4, 1e4),
    }
    for spec in _specs():
        if spec.exploration_bounds is not None and spec.name in expected:
            bounds = spec.exploration_bounds
            assert (bounds.lower, bounds.upper) == pytest.approx(expected[spec.name])


def test_only_signed_masses_are_bounded_by_branch() -> None:
    for spec in _specs():
        assert spec.exploration_by_branch == (
            spec.exploration_bounds is not None and spec.name in ("band_mass", "m_eff")
        )


def test_the_preset_is_offered_where_a_researcher_may_set_bounds() -> None:
    for spec in _specs():
        if spec.role == "fitted":
            # Scattering add-ons (C, D, grain-boundary G and E_b) keep their own physical bounds.
            add_on = spec.name in ("C", "D", "gb_ratio", "gb_barrier_k")
            offered = spec.bounds_editable and not add_on
            assert (spec.exploration_bounds is not None) == offered, spec.name
        else:
            # Only the fixed SPB mass, whose typed value may then reach 100 mₑ of either sign.
            assert (spec.exploration_bounds is not None) == (spec.name == "band_mass"), spec.name


def test_spb_amplitudes_take_a_researchers_bounds() -> None:
    for mode in ("spb_s_rho", "spb_s_rho_rh"):
        for name in ("A", "F"):
            assert _spec("spb", mode, name).bounds_editable


def test_the_preset_leaves_the_historical_defaults_and_control_ranges() -> None:
    # Default bounds are the desktop's, D33's or D35's; the control ranges, which the guesses read,
    # are the desktop's.
    assert _spec("dpb", "dpb_s", "band_gap").fit_bounds == Bounds(-12000, 12000)
    assert _spec("spb", "spb_s_rho_rh", "band_mass").fit_bounds == Bounds(-100, 100)
    assert _spec("dpb", "dpb_s_rho_rh", "m1").fit_bounds == Bounds(0.01, 100)
    for model, mode, name in (
        ("spb", "spb_s", "fermi_energy"),
        ("dpb", "dpb_s", "band_gap"),
        ("dpb", "dpb_s", "fermi_energy"),
    ):
        limits = core_range(_spec(model, mode, name))
        assert (limits.minimum, limits.maximum) == (-3000, 3000)


def test_the_spb_guess_keeps_samples_below_133_k() -> None:
    # The 8 eV ceiling is not the guess's maximum E_F, and no row is dropped at low T.
    t = np.linspace(20.0, 300.0, 15)
    s = math_module.spb_see_vs_temp(t, -400.0, -1.0)

    result = single_band_guess("spb", t, s)

    assert result.warnings == []
    assert result["fermi_energy"] == pytest.approx(-400.0, abs=1)


@pytest.mark.parametrize("reduced", [1e3, 1e4, 1e5, 3e5])
def test_degenerate_spb_seebeck_holds_its_sommerfeld_limit_across_the_preset(
    reduced: float,
) -> None:
    # E_F = 8 eV at T = E_F / η: acoustic phonons give |S| = (π²/3)(k_B/e)/η_μ, η_μ = μ/k_B T.
    fermi_k = 8 / BOLTZMANN_EV_PER_K
    t = np.array([fermi_k / reduced])
    eta_mu = reduced * (1 - np.pi**2 / (12 * reduced**2))

    s = abs(float(math_module.spb_see_vs_temp(t, fermi_k, 1.0)[0]))

    assert s == pytest.approx((np.pi**2 / 3) * BOLTZMANN_EV_PER_K / eta_mu, rel=1e-11)


@pytest.mark.parametrize("fermi_ev", [-0.05, -1.0])
@pytest.mark.parametrize("window_k", [(2.0, 20.0), (300.0, 1500.0)])
def test_a_band_5_ev_away_leaves_the_single_band_seebeck(
    fermi_ev: float, window_k: tuple[float, float]
) -> None:
    # A 5 eV gap empties band 2 at every temperature of the preset, so DPB S is SPB's.
    model = registry.get("dpb")
    single = registry.get("spb")
    fermi_k = fermi_ev / BOLTZMANN_EV_PER_K
    common = dict(min_temperature_k=window_k[0], max_temperature_k=window_k[1], points=5)
    dpb = model.calculate(
        CurveRequest(
            "dpb_s",
            {"m_eff": 1.0, "band_gap": 5 / BOLTZMANN_EV_PER_K, "fermi_energy": fermi_k},
            **common,
        )
    )
    spb = single.calculate(
        CurveRequest("spb_s", {"band_mass": -1.0, "fermi_energy": fermi_k}, **common)
    )

    np.testing.assert_allclose(
        dpb.curves["seebeck_v_per_k"], spb.curves["seebeck_v_per_k"], rtol=1e-12, atol=0
    )


@pytest.mark.parametrize("scattering_lambda", [0.0, 2.0])
@pytest.mark.parametrize("reduced", [1e5, 3e5])
def test_band_quadrature_keeps_its_degenerate_limits(
    scattering_lambda: float, reduced: float
) -> None:
    # The transport quadrature itself, which two-band curves use: S = (π²/3)(k_B/e)(λ+1)/η and
    # L = (π²/3)(k_B/e)². Both corrections are O(η⁻²), about 3·10⁻¹⁰ at η = 10⁵.
    _, seebeck, lorenz, _ = band_transport(
        np.array([10.0]), np.array([reduced]), 1.0, scattering_lambda
    )

    k = BOLTZMANN_EV_PER_K
    assert abs(seebeck[0]) == pytest.approx(
        (np.pi**2 / 3) * k * (scattering_lambda + 1) / reduced, rel=2e-9
    )
    assert lorenz[0] == pytest.approx((np.pi**2 / 3) * k**2, rel=2e-9)

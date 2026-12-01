"""Known errors of the ported calculations, which stay until the Physics fixes stage.

Users must see these, not receive doubtful numbers as if they were sound. To remove a flag once its
error is fixed, delete its entry here, with its row in docs/known-issues.md and its i18n text. Text
a user sees comes from `message_key`, through i18n.
"""

from collections.abc import Mapping

from seeband_core.model_interface import CurveKind, ExplicitBands, FitMode, KnownIssue

_DPB_FIT_CURVES: tuple[CurveKind, ...] = (
    "measured",
    "seebeck",
    "seebeck_by_band",
    "electrical_conductivity",
    "electrical_conductivity_by_band",
    "thermal_conductivity",
    "lorenz_number",
)
_ALL_CURVES: tuple[CurveKind, ...] = (
    *_DPB_FIT_CURVES,
    "chemical_potential",
    "carrier_concentration_by_band",
)
_SPB_MODES = ("spb_s", "spb_s_rho", "spb_s_rho_rh")
_DPB_MODES = ("dpb_s", "dpb_s_rho", "dpb_s_rho_rh")
_DPB_LOOP = ("dpb_s_rho", "dpb_s_rho_rh")
# Heuristic warning for a small mass ratio, not a physical mass floor or proof of band removal.
COLLAPSED_M_EFF = 1e-5

KNOWN_ISSUES: tuple[KnownIssue, ...] = (
    KnownIssue(
        id="dpb_loop_degeneracy",
        severity="caution",
        fixed_by="#85",
        fit_modes=_DPB_LOOP,
        affects_fit=True,
        condition="degeneracy_not_one",
        explanation="The legacy-sequential-v1 iterative fit returns m_eff times N at nonunit "
        "degeneracy, which can leave its bounds (D12). Verified fitting uses public R.",
    ),
    KnownIssue(
        id="collapsed_m_eff",
        severity="unreliable",
        fixed_by="#107",
        fit_modes=_DPB_MODES,
        curve_kinds=_ALL_CURVES,
        affects_fit=True,
        condition="collapsed_m_eff",
        explanation="A small mass ratio can make band parameters poorly determined and sensitive "
        "to numerical details (D19); channel contributions and identifiability require assessment.",
    ),
    KnownIssue(
        id="fermi_energy_in_gap",
        severity="caution",
        fixed_by="#107",
        fit_modes=_DPB_MODES,
        curve_kinds=_ALL_CURVES,
        affects_fit=True,
        condition="fermi_energy_in_gap",
        explanation="For a positive DPB gap between a valence and a conduction band, including "
        "its edges, the conserved density is zero at every in-gap Fermi energy. Transport cannot "
        "distinguish those Fermi energies at fixed other parameters.",
    ),
    KnownIssue(
        id="no_chemical_potential",
        severity="unreliable",
        fixed_by="#106",
        fit_modes=_SPB_MODES,
        curve_kinds=(
            "measured",
            "chemical_potential",
            "electrical_conductivity",
            "thermal_conductivity",
            "lorenz_number",
        ),
        affects_fit=True,
        condition="fermi_energy_outside_band",
        explanation="The zero-temperature carrier constraint has no finite-temperature root. "
        "P8 reports this domain explicitly; the legacy flag does not imply a curve is returned.",
    ),
    KnownIssue(
        id="hall_dis_no_reference",
        severity="caution",
        fixed_by="#71",
        fit_modes=("dpb_s_rho_rh",),
        scattering=("dis",),
        affects_fit=True,
        explanation="This fit fails on the desktop (D1). It runs here with other bounds of G, so "
        "there is no desktop result to compare with",
    ),
    KnownIssue(
        id="dpb_ionized_acoustic_weight",
        severity="caution",
        fixed_by="#247",
        fit_modes=_DPB_MODES,
        scattering=("ionized",),
        curve_kinds=_DPB_FIT_CURVES,
        affects_fit=True,
        explanation="Signed-mass DPB weighs band 2 by B/|r| = B N/R, the acoustic-phonon mass law. "
        "B's default fit bounds are 0.9-1.1, and S-only fixes B at 1. Equal Coulomb scattering in "
        "both bands gives N R, so B = R^2: widen B's bounds or use explicit DPB to reach it.",
    ),
    KnownIssue(
        id="interpolation_extrapolates",
        severity="unreliable",
        fixed_by="#86",
        fit_modes=(*_SPB_MODES, *_DPB_MODES),
        condition="interpolation_extrapolated",
        explanation="Interpolation made up points beyond the data, and they enter the fit",
    ),
)


def issues_for_mode(fit_mode_id: str) -> tuple[KnownIssue, ...]:
    return tuple(issue for issue in KNOWN_ISSUES if fit_mode_id in issue.fit_modes)


def fermi_energy_in_gap(
    parameters: Mapping[str, float], explicit_bands: ExplicitBands | None = None
) -> bool:
    """DPB has the same zero carrier target throughout a positive valence–conduction gap."""
    if explicit_bands is None:
        mixed = parameters.get("m_eff", 0.0) > 0
        gap = parameters.get("band_gap", 0.0)
    else:
        mixed = explicit_bands.band_configuration == "vb_cb" and explicit_bands.uses_fermi_energy
        gap = parameters.get("band_offset_k", 0.0)
    energy = parameters.get("fermi_energy", float("nan"))
    return mixed and gap > 0 and 0 <= energy <= gap


def collapsed_mass_ratio(
    parameters: Mapping[str, float], explicit_bands: ExplicitBands | None = None
) -> bool:
    """The band-2 mass is small next to band 1: |R| in legacy DPB, M = |R| in explicit DPB.

    Both name the same single-valley ratio |m₂|/|m₁| (Conventions, legacy mapping), so one
    threshold serves both. It is a caution, not a mass floor: no value is changed or refused.
    """
    name = "m_eff" if explicit_bands is None else "mass_ratio"
    return abs(parameters.get(name, 1.0)) < COLLAPSED_M_EFF


def _condition_holds(
    issue: KnownIssue,
    parameters: Mapping[str, float],
    degeneracy_ratio: float,
    extrapolated: bool,
    explicit_bands: ExplicitBands | None,
) -> bool:
    if issue.condition == "degeneracy_not_one":
        return degeneracy_ratio != 1
    if issue.condition == "collapsed_m_eff":
        return collapsed_mass_ratio(parameters, explicit_bands)
    if issue.condition == "fermi_energy_in_gap":
        return fermi_energy_in_gap(parameters, explicit_bands)
    if issue.condition == "fermi_energy_outside_band":
        return parameters.get("band_mass", 1.0) * parameters.get("fermi_energy", 1.0) <= 0
    if issue.condition == "interpolation_extrapolated":
        return extrapolated
    return True


def active_issue_ids(
    fit_mode: FitMode,
    scattering: str | None,
    parameters: Mapping[str, float],
    degeneracy_ratio: float,
    kind: CurveKind | None = None,
    extrapolated: bool = False,
    explicit_bands: ExplicitBands | None = None,
) -> tuple[str, ...]:
    """Return the issues that apply to one result: a fit, or with `kind`, one kind of curve.

    A disabled mode shows on every result. An issue with data as its cause shows on any result.
    """
    active = []
    for issue in fit_mode.known_issues:
        if issue.scattering and scattering not in issue.scattering:
            continue
        if issue.severity == "disabled" or issue.condition == "interpolation_extrapolated":
            in_scope = True
        else:
            in_scope = kind in issue.curve_kinds if kind is not None else issue.affects_fit
        if in_scope and _condition_holds(
            issue, parameters, degeneracy_ratio, extrapolated, explicit_bands
        ):
            active.append(issue.id)
    return tuple(active)


def band_diagram_issue_ids(fit_mode: FitMode) -> tuple[str, ...]:
    """Return issues specific to the band diagram. None remain since P17 (#108) corrected its
    formula; this stays so that a later diagram-only issue reaches the diagram's response."""
    return tuple(issue.id for issue in fit_mode.known_issues if issue.affects_band_diagram)


def disabled_issue_ids(fit_mode: FitMode) -> tuple[str, ...]:
    """Return what a failed fit still reports: nothing about its numbers, only the mode's state."""
    return tuple(issue.id for issue in fit_mode.known_issues if issue.severity == "disabled")

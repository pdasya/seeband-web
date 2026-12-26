"""How a fit found each parameter, from the signals the fit already has; the first rule wins.

- `held`: the request held it. `fixed`: the mode does not fit it.
- `not_assessed`: the fit failed or ended before its stage; or the stage had no more points than
  parameters; or a legacy stage error is not finite (scipy could not estimate a covariance).
- `at_bound`: it ended at a bound, which may be what set it.
- `not_determined`: the data do not depend on it (a legacy stage error of exactly 0, an
  unidentified verified parameter, or the identifiability assessment found a rank-deficient
  direction or a relative error above 100 %), or it is a Fermi energy in a gap: for DPB
  0 <= E_F <= E_g with m_eff > 0, for three bands one that fills none, edges included. The 0 K
  populations vanish throughout, so transport cannot distinguish these energies.
- `not_assessed` for any other parameter of a fit that did not converge.
- `did_not_move`: within `DID_NOT_MOVE_TOLERANCE`, relative, of its start.
- `weakly_identified`: relative error above 10 %, above half its bound width, or |correlation|
  above 0.99.
- `estimated`: none of the above, which does not mean the value is right (#182).
"""

from collections.abc import Collection, Mapping

from seeband_core.grain_boundary import GB_BARRIER, GB_RATIO
from seeband_core.known_issues import fermi_energy_in_gap
from seeband_core.model_interface import (
    FitMode,
    FitStatus,
    ParameterSpec,
    ParameterStatus,
    Quantity,
)

# A value closer than this to its start, relative to the larger of |start| and 1, did not move.
DID_NOT_MOVE_TOLERANCE = 1e-9


def parameter_statuses(
    fit_mode: FitMode,
    scattering: str | None,
    start: Mapping[str, float],
    parameters: Mapping[str, float],
    *,
    status: FitStatus,
    held: Collection[str],
    at_bounds: Collection[str],
    undetermined: Collection[str],
    reached: Collection[str] | None,
    points: Mapping[Quantity, int],
    unassessed: Collection[str] = (),
    weak: Collection[str] = (),
    fermi_energy_in_gap_of_bands: bool = False,
) -> dict[str, ParameterStatus]:
    """The status of each parameter in `parameters`. `reached` None means every fitted one."""
    law_specs = fit_mode.parameters_for(scattering)
    active = {spec.name for spec in law_specs}
    unassessed = set(unassessed) | _without_spare_points(fit_mode, law_specs, held, points)
    in_gap = fermi_energy_in_gap_of_bands or (
        fit_mode.id.startswith("dpb_") and fermi_energy_in_gap(parameters)
    )
    statuses: dict[str, ParameterStatus] = {}
    specs = {spec.name: spec for spec in fit_mode.parameters}
    specs.update((spec.name, spec) for spec in law_specs)
    for spec in specs.values():
        name = spec.name
        if name not in parameters:
            continue
        if name in held:
            statuses[name] = "held"
        elif spec.role != "fitted" or name not in active:
            statuses[name] = "fixed"
        elif status == "failed" or (reached is not None and name not in reached):
            statuses[name] = "not_assessed"
        elif name in at_bounds:
            statuses[name] = "at_bound"
        elif name in unassessed:
            statuses[name] = "not_assessed"
        else:
            statuses[name] = _assessed_status(
                name, parameters[name], start.get(name), status, undetermined, in_gap, weak
            )
    return statuses


def _assessed_status(
    name: str,
    value: float,
    start: float | None,
    status: FitStatus,
    undetermined: Collection[str],
    in_gap: bool,
    weak: Collection[str],
) -> ParameterStatus:
    """The status of a fitted parameter that its stage could assess."""
    if name in undetermined or (name == "fermi_energy" and in_gap):
        return "not_determined"
    if status != "converged":
        return "not_assessed"
    if _did_not_move(value, start):
        return "did_not_move"
    if name in weak:
        return "weakly_identified"
    return "estimated"


def _without_spare_points(
    fit_mode: FitMode,
    law_specs: Collection[ParameterSpec],
    held: Collection[str],
    points: Mapping[Quantity, int],
) -> set[str]:
    """The parameters of each stage with no more points than parameters it fits.

    Such a stage can pass through every point, so its values fit exactly whatever they are worth,
    and nothing in it can tell how well the data determine them.
    """
    found: set[str] = set()
    if not fit_mode.stages:
        # A joint fit (three bands) has no stages: all its points fit all its free parameters.
        free = [spec.name for spec in law_specs if spec.role == "fitted" and spec.name not in held]
        if free and sum(points.values()) <= len(free):
            found.update(free)
        return found
    active = {spec.name for spec in law_specs}
    for stage in fit_mode.stages:
        # The stages are the staged algorithm's, which has no grain boundaries; they act on ρ.
        boundary = (GB_RATIO, GB_BARRIER) if stage.quantity == "resistivity" else ()
        names = (*stage.parameters, *boundary)
        free = [name for name in names if name in active and name not in held]
        if free and points.get(stage.quantity, 0) <= len(free):
            found.update(free)
    return found


def _did_not_move(value: float, start: float | None) -> bool:
    if start is None:
        return False
    return abs(value - start) <= DID_NOT_MOVE_TOLERANCE * max(abs(start), 1.0)

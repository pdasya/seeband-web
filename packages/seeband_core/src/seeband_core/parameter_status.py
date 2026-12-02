"""How a fit found each parameter (R7), from the signals the fit already has.

A fit that ends normally still says nothing about whether the data determine a parameter. These
statuses say what the fit can tell, and no more:

- `held`: the request held it at its start value.
- `fixed`: the fit mode does not fit it, or it belongs to another scattering type.
- `not_assessed`: the fit failed, or ended before the stage that fits it, as a stopped Hall fit
  never reaches m1.
- `at_bound`: it ended at a bound, which may be what set it.
- `not_assessed` also when the fit cannot tell: its stage had no more points than parameters to
  fit (for a joint fit without stages, all its points against all its free parameters), or a
  legacy stage error is not finite, which scipy gives when it cannot estimate a covariance at
  all. The values may then fit the data exactly.
- `not_determined`: the data do not depend on it. Either the solver saw no effect of it on its
  data (a legacy stage error of exactly 0, from a Jacobian column of zeros, or an unidentified
  parameter of the verified method), or it is the DPB Fermi energy in a positive gap,
  0 <= E_F <= E_g with m_eff > 0. The carrier populations at 0 K vanish throughout that interval,
  so with the other parameters fixed, transport cannot distinguish these energies. The same holds
  for three bands of both types whose 0 K Fermi energy fills none of them, edges included, which
  the caller passes as `fermi_energy_in_gap_of_bands`. A converged fit
  also says `not_determined` where its local identifiability assessment (P23,
  `seeband_core.identifiability`) found a rank-deficient direction or a relative standard error
  above 100 %.
- `not_assessed` again for any other parameter of a fit that did not converge: one stopped, at its
  iteration limit or stalled has values that did not settle.
- `did_not_move`: it ended within `DID_NOT_MOVE_TOLERANCE`, relative, of its start.
- `weakly_identified`: the identifiability assessment found a relative standard error above 10 %,
  one above half the width of its bounds, or |correlation| above 0.99 with another parameter.
- `estimated`: none of the above. This does not mean that the data determine it well, or that it
  is right; its uncertainty is not assessed (#182).

The first that applies, in this order, is the status.
"""

from collections.abc import Collection, Mapping

from seeband_core.known_issues import fermi_energy_in_gap
from seeband_core.model_interface import FitMode, FitStatus, ParameterStatus, Quantity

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
    """The status of each parameter in `parameters`. `reached` None means every fitted one.

    `points` is the number of points of each quantity the fit used, and `unassessed` names
    parameters whose stage could not say, such as a legacy error that is not finite. `weak` names
    parameters the identifiability assessment found weakly identified.
    """
    active = {spec.name for spec in fit_mode.parameters_for(scattering)}
    unassessed = set(unassessed) | _without_spare_points(fit_mode, active, held, points)
    in_gap = fermi_energy_in_gap_of_bands or (
        fit_mode.id.startswith("dpb_") and fermi_energy_in_gap(parameters)
    )
    statuses: dict[str, ParameterStatus] = {}
    specs = {spec.name: spec for spec in fit_mode.parameters}
    specs.update((spec.name, spec) for spec in fit_mode.parameters_for(scattering))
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
        elif name in undetermined or (name == "fermi_energy" and in_gap):
            statuses[name] = "not_determined"
        elif status != "converged":
            statuses[name] = "not_assessed"
        elif _did_not_move(parameters[name], start.get(name)):
            statuses[name] = "did_not_move"
        elif name in weak:
            statuses[name] = "weakly_identified"
        else:
            statuses[name] = "estimated"
    return statuses


def _without_spare_points(
    fit_mode: FitMode,
    active: Collection[str],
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
        free = [
            spec.name
            for spec in fit_mode.parameters
            if spec.role == "fitted" and spec.name in active and spec.name not in held
        ]
        if free and sum(points.values()) <= len(free):
            found.update(free)
        return found
    for stage in fit_mode.stages:
        free = [name for name in stage.parameters if name in active and name not in held]
        if free and points.get(stage.quantity, 0) <= len(free):
            found.update(free)
    return found


def _did_not_move(value: float, start: float | None) -> bool:
    if start is None:
        return False
    return abs(value - start) <= DID_NOT_MOVE_TOLERANCE * max(abs(start), 1.0)

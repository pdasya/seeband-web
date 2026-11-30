"""Fit bodies with the bounds and valley multiplicities a researcher would accept as shown."""

from typing import Any

from seeband_core.model_catalog import registry


def accepted(body: dict[str, Any]) -> dict[str, Any]:
    """Adds the description's bounds and N1 = N2 = 1 that `body` leaves out, as a client
    that showed them and had them accepted sends them. Explicit DPB bodies choose their own."""
    if "band_configuration" in body:
        return body
    try:
        mode = registry.get(body["model"]).describe().fit_mode(body["fit_mode"])
    except KeyError:
        # A body the API refuses for its model or mode has nothing to accept.
        return body
    filled = dict(body)
    if mode.degeneracy is not None:
        filled.setdefault("band_1_degeneracy", 1.0)
        filled.setdefault("band_2_degeneracy", 1.0)
    try:
        specs = mode.parameters_for(body.get("scattering"))
    except ValueError:
        return filled
    held = set(body.get("held", []))
    bounds = dict(body.get("bounds", {}))
    for spec in specs:
        if (
            spec.role == "fitted"
            and spec.fit_bounds is not None
            and spec.name not in held
            and spec.name not in bounds
        ):
            bounds[spec.name] = {"lower": spec.fit_bounds.lower, "upper": spec.fit_bounds.upper}
    return filled | {"bounds": bounds}

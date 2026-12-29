"""A model's fit with its promise checked: held values stay, fitted ones end inside their bounds.

Every fit of the site goes through here, whatever model or search ran, so a search that leaves the
user's bounds fails visibly instead of giving an answer the user has ruled out."""

import dataclasses
import logging
from collections.abc import Mapping

from seeband_core.model_interface import (
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    Model,
)

logger = logging.getLogger(__name__)

OUTSIDE_BOUNDS = (
    "The fit ended outside the bounds or changed a held value, so its values are not shown"
)
# A bound reached through a logarithm or a change of parameters is met within rounding.
ROUNDING = 1e-9


def broken_limits(request: FitRequest, parameters: Mapping[str, float]) -> list[str]:
    """The held parameters whose value is not the start's and the fitted ones outside their
    bounds."""
    broken = [n for n in request.held if n in parameters and parameters[n] != request.start[n]]
    for name, limits in request.bounds.items():
        if name in request.held or name not in parameters:
            continue
        rounding = ROUNDING * max(abs(limits.lower), abs(limits.upper))
        # Written so that a value that is not a number is outside.
        if not limits.lower - rounding <= parameters[name] <= limits.upper + rounding:
            broken.append(name)
    return sorted(broken)


def fit_within_bounds(
    model: Model, request: FitRequest, on_iteration: IterationCallback | None = None
) -> FitResult:
    """`model.fit`, failed with the start values where its result breaks the request's limits.

    A search may try a layout outside them on its way (a band far out of sight). Its update then
    keeps the last values inside them, and no χ², which would belong to other values."""
    inside = dict(request.start)

    def forward(update: IterationUpdate) -> None:
        nonlocal inside
        assert on_iteration is not None
        if broken_limits(request, update.parameters):
            update = dataclasses.replace(update, parameters=inside, chi2=None)
        else:
            inside = dict(update.parameters)
        on_iteration(update)

    result = model.fit(request, None if on_iteration is None else forward)
    broken = broken_limits(request, result.parameters)
    if not broken:
        return result
    if result.status != "failed":
        # Names only: a value could tell of the measurements.
        logger.error("A %s fit broke the limits of %s", request.fit_mode, ", ".join(broken))
    return dataclasses.replace(
        result,
        parameters=dict(request.start),
        status="failed",
        message=result.message if result.status == "failed" else OUTSIDE_BOUNDS,
        parameter_errors={},
        at_bounds=(),
        parameter_status={
            name: status if status in ("fixed", "held") else "not_assessed"
            for name, status in result.parameter_status.items()
        },
        diagnostics=None,
        net_electron_density_per_m3=None,
        derived_mu_300_k=None,
    )

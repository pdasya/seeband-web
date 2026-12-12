"""Writes the Guide's "Parameters by fit mode" table from the model descriptions the app uses.

`python -m seeband_api.export_parameter_table <file>` writes JSON for the public site, which has
no API at build time. A test checks that the file in the repository is current, so the Guide
cannot drift from what the Fit screen shows.

Each row is a parameter of a model, and each cell its state in one fit mode, as the Fit screen
works it out (`visibleParameters` in the app): `fit` if the mode may fit it, `manual` if the mode
sets it and the user enters it, `hidden` if the mode does not show it. Where the state depends on
the scattering, a cell lists each state with its mechanisms.
"""

import argparse
import json
from pathlib import Path
from typing import Any, Literal

from seeband_api.models import FitModeResponse, ParameterResponse, models_response
from seeband_api.request_checks import Parameterization

State = Literal["fit", "manual", "hidden"]

# The models the Fit screen offers, each in the parameterization it uses. A test checks that every
# model of the registry is here.
MODELS: tuple[tuple[str, Parameterization], ...] = (
    ("spb", "explicit_fermi_v1"),
    ("dpb", "explicit_fermi_v1"),
    ("tpb", "band_composition_v1"),
    ("skb", "explicit_fermi_v1"),
    ("kpb", "band_composition_v1"),
)


def _visible(mode: FitModeResponse, scattering: str) -> dict[str, ParameterResponse]:
    """The parameters the Fit screen shows for this scattering, overrides last."""
    overrides = (mode.parameter_overrides or {}).get(scattering, [])
    merged = {parameter.name: parameter for parameter in [*mode.parameters, *overrides]}
    return {
        name: parameter
        for name, parameter in merged.items()
        if not parameter.scattering or scattering in parameter.scattering
    }


def _state(mode: FitModeResponse, scattering: str, name: str) -> State:
    parameter = _visible(mode, scattering).get(name)
    if parameter is None:
        return "hidden"
    return "fit" if parameter.role == "fitted" else "manual"


def _cell(mode: FitModeResponse, name: str) -> list[dict[str, Any]]:
    """One state for every scattering, or each state with the mechanisms it holds for."""
    by_state: dict[State, list[str]] = {}
    for scattering in mode.scattering:
        by_state.setdefault(_state(mode, scattering, name), []).append(scattering)
    if len(by_state) == 1:
        return [{"state": next(iter(by_state)), "scattering": None}]
    return [{"state": state, "scattering": names} for state, names in by_state.items()]


def parameter_table() -> list[dict[str, Any]]:
    table = []
    for model_id, parameterization in MODELS:
        model = next(m for m in models_response(parameterization).models if m.id == model_id)
        modes = [mode for mode in model.fit_modes if not mode.disabled]
        names: list[str] = []
        for mode in modes:
            for scattering in mode.scattering:
                names += [name for name in _visible(mode, scattering) if name not in names]
        table.append(
            {
                "model": model_id,
                "modes": [mode.id for mode in modes],
                "rows": [
                    {"name": name, "cells": [_cell(mode, name) for mode in modes]} for name in names
                ],
            }
        )
    return table


def render_parameter_table() -> str:
    return json.dumps(parameter_table(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    arguments.output.write_text(render_parameter_table(), encoding="utf-8")


if __name__ == "__main__":
    main()

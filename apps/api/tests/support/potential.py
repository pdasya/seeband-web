"""The models as the API takes them: every filling is the chemical potential at 300 K."""

from typing import Any

from seeband_core.band_filling import potential_description
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_mode_description
from seeband_core.model_interface import CurveRequest, ExplicitBands, FitMode, ModelDescription
from seeband_core.model_scales import default_start

VALENCE_AND_CONDUCTION = ExplicitBands("vb_cb", uses_chemical_potential=True)


def description(model_id: str) -> ModelDescription:
    if model_id == "dpb":
        return explicit_mode_description(VALENCE_AND_CONDUCTION)
    return potential_description(registry.get(model_id).describe())


def fit_mode(model_id: str, fit_mode_id: str) -> FitMode:
    return description(model_id).fit_mode(fit_mode_id)


def start(model_id: str, fit_mode_id: str, scattering: str | None = None) -> dict[str, float]:
    return default_start(fit_mode(model_id, fit_mode_id), scattering)


def bands(model_id: str) -> dict[str, Any]:
    """The fields of a request that name the bands: DPB's types and valley counts."""
    if model_id != "dpb":
        return {}
    return {
        "parameterization": "explicit_potential_v1",
        "band_configuration": "vb_cb",
        "band_1_degeneracy": 1.0,
        "band_2_degeneracy": 1.0,
    }


def curve_request(model_id: str, *args: Any, **fields: Any) -> CurveRequest:
    """The core's request for the same bands."""
    explicit = VALENCE_AND_CONDUCTION if model_id == "dpb" else None
    return CurveRequest(*args, **{"explicit_bands": explicit} | fields)

"""Request and response models of `POST /api/dpb/migrate`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from seeband_core.model_interface import BandConfiguration

from seeband_api.shared.request_checks import ParameterValues, PositiveFloat


class LegacyDpbPoint(BaseModel):
    parameters: ParameterValues
    m1: PositiveFloat
    band_1_degeneracy: PositiveFloat
    band_2_degeneracy: PositiveFloat


class ConvertedDpbPoint(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "parameterization": "explicit_density_v1",
                    "band_configuration": "vb_cb",
                    "net_electron_density_per_m3": 0.0,
                    "parameters": {"mass_ratio": 1.8, "band_offset_k": 600.0, "m1": 1.2},
                    "mu_300_k": 152.23066229502982,
                }
            ]
        }
    )

    parameterization: Literal["explicit_density_v1"] = "explicit_density_v1"
    band_configuration: BandConfiguration
    net_electron_density_per_m3: float
    parameters: dict[str, float]
    mu_300_k: float = Field(
        description="The chemical potential at 300 K of the same bands and density, in K from "
        "band 1's edge: the filling of `explicit_potential_v1`."
    )

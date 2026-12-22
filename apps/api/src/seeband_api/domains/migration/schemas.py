"""Request and response models of `POST /api/dpb/migrate`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict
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
                }
            ]
        }
    )

    parameterization: Literal["explicit_density_v1"] = "explicit_density_v1"
    band_configuration: BandConfiguration
    net_electron_density_per_m3: float
    parameters: dict[str, float]

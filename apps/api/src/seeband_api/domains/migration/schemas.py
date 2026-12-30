"""Request and response models of `POST /api/dpb/migrate` and `POST /api/fermi-energy/convert`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from seeband_core.model_interface import BandConfiguration

from seeband_api.shared.request_checks import (
    MAX_PARAMETERS,
    BandInputs,
    BoundsInput,
    ParameterValues,
    PositiveFloat,
)
from seeband_api.shared.schemas import BoundsResponse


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


class FermiEnergyPoint(BandInputs):
    """A point filled by `fermi_energy`, E_F at 0 K, of SPB, SKB, explicit DPB
    (`explicit_fermi_v1`), TPB or Kane + parabolic bands, with every parameter of the
    mode in core units, as in a curve.

    `bounds` holds the fit bounds of E_F, to convert with it, and `held` the names of the parameters
    that keep their value in the fit."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model": "spb",
                    "fit_mode": "spb_s",
                    "parameters": {"band_mass": 1.01, "fermi_energy": 420.0},
                    "bounds": {"lower": 100.0, "upper": 1000.0},
                }
            ]
        }
    )

    requires_carriers = False
    takes_fermi_energy = True

    fit_mode: str
    parameters: ParameterValues
    band_1_degeneracy: PositiveFloat = 1.0
    band_2_degeneracy: PositiveFloat = 1.0
    bounds: BoundsInput | None = None
    held: list[str] = Field(default_factory=list, max_length=MAX_PARAMETERS)


class ConvertedFermiEnergy(BaseModel):
    """The filling `mu_300_k` that gives the same bands the same carriers, and so the same curves.

    `bounds` and `mu_300_k_per_fermi_energy` come only where μ(300 K) depends on E_F alone: for SPB,
    and for SKB with `kane_gap_ev` in `held`. They hold for the sign of the mass in the point
    only: convert again if it changes. The factor is of first order in the error."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "mu_300_k": 195.95,
                    "mu_300_k_per_fermi_energy": 1.528,
                    "bounds": {"lower": -564.46, "upper": 914.58},
                }
            ]
        }
    )

    mu_300_k: float = Field(
        description="The chemical potential at 300 K, in K from the edge of the band, or of "
        "band 1. Keep every digit: with E_F in a gap (n = p) a rounded value is a real doping, "
        "which can change the sign of S at low temperature."
    )
    mu_300_k_per_fermi_energy: float | None = Field(
        default=None,
        description="The standard error of `mu_300_k` over that of E_F, dimensionless.",
    )
    bounds: BoundsResponse | None = Field(
        default=None,
        description="The bounds of `mu_300_k` that allow the band the same fillings. A bound of "
        "E_F that leaves the band empty becomes the end of the default range, 2 eV. Left out also "
        "where every E_F in the bounds sent leaves it empty, or one is too large to convert.",
    )

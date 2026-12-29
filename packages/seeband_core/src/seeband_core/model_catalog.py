"""Register the built-in models. Import `registry` from here in anything that runs models.

Worker processes import this too, so they hold the same models however they were started.
"""

from collections.abc import Mapping

from seeband_core.band_composition import BandComposition
from seeband_core.band_models import DpbModel, SpbModel
from seeband_core.composition_model import CompositionModel
from seeband_core.kane_model import SkbModel
from seeband_core.kane_parabolic_model import KaneParabolicModel
from seeband_core.model_interface import BandStructure
from seeband_core.model_registry import registry
from seeband_core.three_band_model import ThreeBandModel

registry.register(SpbModel())
registry.register(DpbModel())
# Listed by `GET /api/models` only for `parameterization=band_composition_v1` (#282).
registry.register(ThreeBandModel())
# The single Kane band: acoustic phonons, fit-engine-v1 only.
registry.register(SkbModel())
registry.register(KaneParabolicModel())


def composition_of(
    fit_mode_id: str, structure: BandStructure | None, parameters: Mapping[str, float]
) -> BandComposition:
    """The bands of a KPB or TPB fit mode at `parameters`."""
    model = registry.get(fit_mode_id.partition("_")[0])
    if not isinstance(model, CompositionModel):
        raise ValueError(f"Fit mode {fit_mode_id} has no band composition")
    return model.composition(structure, parameters)


__all__ = ["composition_of", "registry"]

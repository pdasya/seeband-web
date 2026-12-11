"""Register the built-in models. Import `registry` from here in anything that runs models.

Worker processes import this too, so they hold the same models however they were started.
"""

from seeband_core.band_models import DpbModel, SpbModel
from seeband_core.kane_model import SkbModel
from seeband_core.kane_parabolic_model import KaneParabolicModel
from seeband_core.model_registry import registry
from seeband_core.three_band_model import ThreeBandModel

registry.register(SpbModel())
registry.register(DpbModel())
# Listed by `GET /api/models` only for `parameterization=band_composition_v1` (#282).
registry.register(ThreeBandModel())
# The single Kane band (P37, #283): acoustic phonons, fit-engine-v1 only.
registry.register(SkbModel())
registry.register(KaneParabolicModel())

__all__ = ["registry"]

"""The scattering parameters' texts change by law, and nothing else changes with them."""

from dataclasses import replace

import pytest
from seeband_core import parameter_meanings
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import FitMode, ModelDescription, ParameterSpec

_DESCRIPTIONS: dict[str, ModelDescription] = {
    model_id: registry.get(model_id).describe() for model_id in ("spb", "dpb", "tpb", "skb", "kpb")
} | {
    "dpb_explicit": explicit_dpb_description(False),
    "dpb_explicit_ef": explicit_dpb_description(True),
}
_MODES = [
    pytest.param(key, mode, id=f"{key}-{mode.id}")
    for key, description in _DESCRIPTIONS.items()
    for mode in description.fit_modes
]
_TABLE = {"spb": "spb", "dpb": "dpb", "dpb_explicit": "dpb", "dpb_explicit_ef": "dpb", "tpb": "tpb"}
_SCATTERING = ("A", "F", "B", "G", "C", "D")


def _blank(mode: FitMode, table: str) -> FitMode:
    """The mode with the texts of its scattering parameters left empty."""
    names = {name for name, _ in parameter_meanings.TABLES[table]}

    def blank(spec: ParameterSpec) -> ParameterSpec:
        return replace(spec, meaning="") if spec.name in names else spec

    return replace(
        mode,
        parameters=tuple(blank(spec) for spec in mode.parameters),
        parameter_overrides=tuple(
            (law, tuple(blank(spec) for spec in specs)) for law, specs in mode.parameter_overrides
        ),
    )


def _laws(mode: FitMode) -> tuple[str | None, ...]:
    return (None, *mode.scattering)


@pytest.mark.parametrize(("key", "mode"), _MODES)
def test_texts_change_meanings_only(key: str, mode: FitMode) -> None:
    if key not in _TABLE:
        pytest.skip("Kane models carry one law and plain texts")
    blank = _blank(mode, _TABLE[key])
    names = {name for name, _ in parameter_meanings.TABLES[_TABLE[key]]}
    rebuilt = parameter_meanings.with_meanings(blank, _TABLE[key])
    for law in _laws(mode):
        served = mode.parameters_for(law)
        # Same parameters, in the same order, with the same numbers, units and roles.
        assert [
            replace(spec, meaning="") if spec.name in names else spec for spec in served
        ] == list(blank.parameters_for(law))
        # Applying the texts again gives what is served.
        assert rebuilt.parameters_for(law) == served


@pytest.mark.parametrize(("key", "mode"), _MODES)
def test_texts_follow_the_law(key: str, mode: FitMode) -> None:
    for law in _laws(mode):
        for spec in mode.parameters_for(law):
            meaning = spec.meaning.lower()
            if spec.name in _SCATTERING or ".weight" in spec.name or "crossover" in spec.name:
                assert "tau_" not in meaning and "normalization" not in meaning
            if spec.name == "A":
                # "At 300 K" belongs to the ionized coefficient alone; acoustic A is constant.
                assert ("at 300 k" in meaning) == (law == "ionized")
                if law in ("acPhDis", "acPhDisGB"):
                    assert "without disorder" in meaning
            if spec.name == "F":
                assert spec.unit == "S/(m K)"
                assert "per kelvin" in meaning
            if spec.name == "B" and law == "acPhDis":
                assert "(T + 300 K·C)/(T + 300 K·D)" in spec.meaning


@pytest.mark.parametrize("key", ["skb", "kpb"])
def test_kane_models_offer_acoustic_phonons_alone(key: str) -> None:
    for mode in _DESCRIPTIONS[key].fit_modes:
        assert set(mode.scattering) <= {"acPh", "acPhGB"}
        amplitude = [spec for spec in mode.parameters if spec.name == "A"]
        for spec in amplitude:
            assert "3A·J₀" in spec.meaning

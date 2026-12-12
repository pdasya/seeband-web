from pathlib import Path

from seeband_api.export_parameter_table import MODELS, parameter_table, render_parameter_table
from seeband_core.model_catalog import registry

TABLE = Path(__file__).parents[3] / "apps/site/src/data/parameters-by-mode.json"


def test_the_guides_table_is_current() -> None:
    """Run `python -m seeband_api.export_parameter_table apps/site/src/data/parameters-by-mode.json`
    after a change of the model descriptions."""
    assert TABLE.read_text(encoding="utf-8") == render_parameter_table()


def test_states_follow_the_fit_screen() -> None:
    table = {model["model"]: model for model in parameter_table()}
    rows = {row["name"]: row["cells"] for row in table["dpb"]["rows"]}

    # m1 is set by S and S + ρ, and fitted with R_H.
    assert rows["m1"] == [
        [{"state": "manual", "scattering": None}],
        [{"state": "manual", "scattering": None}],
        [{"state": "fit", "scattering": None}],
    ]
    # Ionized S shows the structural B to enter; other mechanisms hide it in S.
    assert {"state": "manual", "scattering": ["ionized"]} in rows["B"][0]
    assert table["spb"]["modes"] == ["spb_s", "spb_s_rho", "spb_s_rho_rh"]


def test_every_model_of_the_registry_is_in_the_table() -> None:
    """A new model must not be left out of the Guide."""
    assert {d.id for d in registry.descriptions()} == {model for model, _ in MODELS}

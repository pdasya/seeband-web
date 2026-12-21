"""One μ(T) solve for each curve whose parts share it: κ, the power factor and the mobilities."""

import numpy as np
import pytest
from seeband_core import band_composition as bc
from seeband_core import explicit_transport as et
from seeband_core import math_module as mm
from seeband_core.model_catalog import registry
from seeband_core.model_descriptions import explicit_dpb_description
from seeband_core.model_interface import BandStructure, CurveRequest, ExplicitBands
from seeband_core.model_scales import default_start
from seeband_core.partial_calculation import partial_curve

VB_CB = ExplicitBands("vb_cb", carrier_type="p")
TPB = BandStructure(("vb", "cb", "vb"), (1, 1, 1))
KPB = BandStructure(("vb", "vb"), (1, 1), ("kane", "parabolic"))
# Each model with the band inputs it takes, and its kinds whose parts share one μ(T).
SETUPS = {
    "dpb-legacy": ("dpb", None, None, ("thermal_conductivity", "power_factor")),
    "dpb-explicit": (
        "dpb",
        VB_CB,
        None,
        ("thermal_conductivity", "power_factor", "hall_mobility", "weighted_mobility"),
    ),
    "tpb": ("tpb", None, TPB, ("power_factor", "hall_mobility", "weighted_mobility")),
    "kpb": ("kpb", None, KPB, ("power_factor", "hall_mobility", "weighted_mobility")),
}
CASES = [(setup, kind) for setup, (*_, kinds) in SETUPS.items() for kind in kinds]


def _request(setup: str, kind: str) -> tuple[object, CurveRequest]:
    model_id, explicit, structure, _ = SETUPS[setup]
    model = registry.get(model_id)
    mode_id = f"{model_id}_s_rho_rh"
    describe = explicit_dpb_description(True) if explicit is not None else model.describe()
    parameters = default_start(describe.fit_mode(mode_id))
    request = CurveRequest(
        mode_id,
        parameters,
        100.0,
        700.0,
        9,
        "acPh",
        kind,  # type: ignore[arg-type]
        explicit_bands=explicit,
        band_structure=structure,
    )
    return model, request


@pytest.fixture
def solves(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each μ(T) solve, legacy, explicit or composition, as it starts."""
    calls: list[str] = []

    def counting(owner: object, name: str, label: str) -> None:
        original = getattr(owner, name)

        def counted(*args: object, **kwargs: object) -> object:
            calls.append(label)
            return original(*args, **kwargs)

        monkeypatch.setattr(owner, name, counted)

    counting(mm, "_solve_chemical_potential", "legacy")
    counting(et, "_solve_potentials", "explicit")
    counting(bc.ChargeBalance, "solve", "composition")
    return calls


@pytest.mark.parametrize(("setup", "kind"), CASES)
def test_a_curve_solves_its_chemical_potential_once(
    setup: str, kind: str, solves: list[str]
) -> None:
    model, request = _request(setup, kind)
    model.calculate(request)  # type: ignore[attr-defined]
    assert len(solves) == 1, solves


@pytest.mark.parametrize(("setup", "kind"), CASES)
def test_a_partial_curve_solves_its_chemical_potential_once(
    setup: str, kind: str, solves: list[str]
) -> None:
    model, request = _request(setup, kind)
    _, issues = partial_curve(model, request)  # type: ignore[arg-type]
    assert issues == ()
    assert len(solves) == 1, solves


def test_each_calculation_solves_again(solves: list[str]) -> None:
    # Nothing is kept between calculations, even of the same curve.
    model, request = _request("tpb", "power_factor")
    first = partial_curve(model, request)[0]  # type: ignore[arg-type]
    second = partial_curve(model, request)[0]  # type: ignore[arg-type]
    assert len(solves) == 2
    for name, values in first.curves.items():
        assert values.tobytes() == second.curves[name].tobytes()


def test_kept_potentials_are_copies_and_keys_tell_zeros_apart(solves: list[str]) -> None:
    model, request = _request("tpb", "measured")
    composition = model.composition(request.band_structure, request.parameters)  # type: ignore[attr-defined]
    t = np.linspace(100.0, 700.0, 5)
    with bc.reuse_composition_potentials():
        first = bc._scoped_chemical_potentials(composition, t)
        first.mu_k[:] = 0.0
        second = bc._scoped_chemical_potentials(composition, t)
        assert len(solves) == 1
        assert second.mu_k.tobytes() == bc.chemical_potentials(composition, t).mu_k.tobytes()
        bc._scoped_chemical_potentials(composition, t[:-1])
        assert len(solves) == 3
    assert bc._exact(0.0) != bc._exact(-0.0)
    assert bc._exact(1.5) != bc._exact(np.float32(1.5))

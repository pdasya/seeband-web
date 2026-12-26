"""flow_c → strict structure step (strict DPB plan, stage 4): what reaches the net, determinism,
ρ never mattering, and a window replayed from its manifest."""

from dataclasses import asdict

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("zuko")

from neural_start.features import TARGETS  # noqa: E402
from neural_start.nets import StartNet  # noqa: E402
from neural_start.strict_bridge import (  # noqa: E402
    BridgeRefusal,
    candidates_for,
    load_checkpoint,
    manifest,
    net_conditions,
)
from neural_start.train import TrainConfig  # noqa: E402
from seeband_core.explicit_transport import explicit_curves  # noqa: E402
from seeband_core.model_interface import ExplicitBands, Measurement  # noqa: E402
from seeband_core.strict_refine import SearchSettings, refine_structure  # noqa: E402
from seeband_core.structure_view import build_structure_view  # noqa: E402

ALPHA = 2.0e-4
TRUTH = {"band_offset_k": 1200.0, "mass_ratio": 2.0, "mu_300_k": -150.0, "m1": 1.3, "B": 1.0}
START = {"band_offset_k": 900.0, "mass_ratio": 1.0, "mu_300_k": -100.0, "m1": 1.0, "B": 1.0}
T = np.linspace(100.0, 600.0, 11)


def _bands(status: str = "unknown", alpha: float = ALPHA) -> ExplicitBands:
    return ExplicitBands(
        "vb_cb",
        uses_chemical_potential=True,
        band_offset_slope_ev_per_k=alpha,
        band_offset_slope_status=status,
        band_offset_slope_source="synthetic truth" if status == "from_source" else None,
    )


def _data(settings: ExplicitBands) -> dict[str, Measurement]:
    c = explicit_curves(settings, "dpb_s_rho_rh", TRUTH | {"A": 30.0}, T, "acPh", 1.0, 1.0)
    return {
        "seebeck": Measurement(T, c["seebeck_v_per_k"]),
        "hall": Measurement(T, c["hall_m3_per_c"]),
        "resistivity": Measurement(T, c["resistivity_ohm_m"]),
    }


def _checkpoint(tmp_path, alpha_condition: bool = True, variant: str = "flow_c"):
    torch.manual_seed(0)
    net = StartNet(variant, alpha_condition=alpha_condition)
    config = TrainConfig(variant=variant, alpha_condition=alpha_condition)
    mean = np.array([0.3, 0.2, 0.0, 0.0, 0.0, 0.0])[: len(TARGETS)]
    std = np.array([0.1, 0.2, 0.5, 0.2, 0.2, 0.2])[: len(TARGETS)]
    path = tmp_path / f"{variant}_{alpha_condition}"
    path.mkdir()
    state = {"state": net.state_dict(), "config": asdict(config), "mean": mean, "std": std}
    torch.save(state, path / "net.pt")
    return path


def _view(settings, data=None, **kwargs):
    return build_structure_view(data or _data(settings), settings, "acPh", START, **kwargs)


SCENARIOS = {
    "known α": ("from_source", frozenset(), False),
    "hidden α": ("unknown", frozenset(), False),
    "held B": ("from_source", frozenset({"B"}), False),
    "from current fields": ("from_source", frozenset(), True),
}


def _rho_variants(data):
    rho = data["resistivity"]
    return {
        "as measured": data,
        "removed": {q: v for q, v in data.items() if q != "resistivity"},
        "scaled": data | {"resistivity": Measurement(rho.temperature_k, rho.values * 1e3)},
        "other T": data | {"resistivity": Measurement(rho.temperature_k[:3] + 7.0, rho.values[:3])},
    }


def _record(view, cands, result):
    """Everything the plan asks to compare: input, candidates before the bounds, starts after
    them (placed, start Q, repeats), ends, branches, ranges and statuses."""
    return (
        view.fingerprint(),
        [(c.label, sorted(c.values.items())) for c in cands],
        [
            (a.source, a.start_q, a.placed, a.duplicate_of, a.refined, a.end_q, a.status)
            for a in result.attempts
        ],
        result.route,
        result.q,
        dict(result.values),
        [(b.role, b.q, sorted(b.values.items()), b.status) for b in result.branches],
        sorted((k, r.intervals, r.complete) for k, r in result.ranges.items()),
        sorted(result.statuses.items()),
        result.complete,
        result.stopped_by,
    )


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_rho_never_reaches_the_candidates_or_the_result(tmp_path, scenario) -> None:
    status, held, from_current = SCENARIOS[scenario]
    cp = load_checkpoint(_checkpoint(tmp_path))
    settings = _bands(status)
    search = SearchSettings(refine=2, evaluations=6000, b_starts=False, from_current=from_current)
    outs = []
    for data in _rho_variants(_data(settings)).values():
        view = _view(settings, data, held=held, start_uses_rho=from_current)
        cands = candidates_for(view, checkpoint=cp, seed=3, k=6)
        result = refine_structure(view, cands, search, profiles=scenario == "held B")
        outs.append(_record(view, cands, result))
    assert all(o == outs[0] for o in outs[1:])
    if from_current:
        assert outs[0][3] == "from_current"


def test_same_seed_same_candidates_other_seed_others(tmp_path) -> None:
    cp = load_checkpoint(_checkpoint(tmp_path))
    view = _view(_bands("from_source"))
    a = candidates_for(view, checkpoint=cp, seed=5, k=8)
    b = candidates_for(view, checkpoint=cp, seed=5, k=8)
    c = candidates_for(view, checkpoint=cp, seed=6, k=8)
    assert [x.values for x in a] == [x.values for x in b]
    assert [x.values for x in a] != [x.values for x in c]
    assert [x.label for x in a] == [f"flow_c#{i}" for i in range(len(a))]
    first = a[0]
    assert first.checkpoint == cp.digest and first.seed == 5 and not first.uses_rho
    assert first.units["band_offset_k"] == "K" and first.filling == "mu_300_k"


def test_alpha_reaches_the_net_only_when_known(tmp_path) -> None:
    cp = load_checkpoint(_checkpoint(tmp_path))
    data = _data(_bands())
    hidden = _view(_bands("unknown"), data)
    known = _view(_bands("from_source"), data)
    assert net_conditions(hidden, cp)["alpha"] is None
    assert net_conditions(known, cp)["alpha"] == ALPHA
    h = candidates_for(hidden, checkpoint=cp, seed=1, k=4)
    k = candidates_for(known, checkpoint=cp, seed=1, k=4)
    assert [x.values for x in h] != [x.values for x in k]
    # A hidden true slope gives the same candidates as no slope at all: it never reaches the net.
    none = _view(_bands("unknown", 0.0), data)
    assert [x.values for x in h] == [
        x.values for x in candidates_for(none, checkpoint=cp, seed=1, k=4)
    ]
    old = load_checkpoint(_checkpoint(tmp_path, alpha_condition=False))
    note = candidates_for(known, checkpoint=old, seed=1, k=1)[0].conditions["alpha"]
    assert "do not read" in note


def test_held_b_is_given_to_the_net_and_left_to_the_view(tmp_path) -> None:
    cp = load_checkpoint(_checkpoint(tmp_path))
    settings = _bands("from_source")
    free = _view(settings)
    held = _view(settings, held=frozenset({"B"}))
    assert net_conditions(free, cp)["log10_shape"] is None
    assert net_conditions(held, cp)["log10_shape"] == 0.0
    assert all("B" in c.values for c in candidates_for(free, checkpoint=cp, seed=2, k=3))
    assert all("B" not in c.values for c in candidates_for(held, checkpoint=cp, seed=2, k=3))
    no_hall = _view(settings, {q: v for q, v in _data(settings).items() if q == "seebeck"})
    assert net_conditions(no_hall, cp)["notes"]["B"].startswith("given")


def test_nets_that_read_rho_are_refused(tmp_path) -> None:
    with pytest.raises(BridgeRefusal):
        load_checkpoint(_checkpoint(tmp_path, variant="flow"))


def test_a_window_replays_from_its_manifest(tmp_path) -> None:
    path = _checkpoint(tmp_path)
    settings = _bands("from_source")
    search = SearchSettings(refine=2, evaluations=4000, b_starts=False)
    view = _view(settings)
    cands = candidates_for(view, checkpoint=load_checkpoint(path), seed=9, k=5)
    first = refine_structure(view, cands, search, profiles=False)
    record = manifest(view, load_checkpoint(path), 9, 5, cands, search)
    again_view = _view(settings)
    assert again_view.fingerprint() == record["view_fingerprint"]
    again_cp = load_checkpoint(path)
    assert again_cp.digest == record["checkpoint_sha256"]
    again = candidates_for(again_view, checkpoint=again_cp, seed=record["seed"], k=record["k"])
    assert [dict(c.values) for c in again] == [c["values"] for c in record["candidates"]]
    second = refine_structure(again_view, again, search, profiles=False)
    assert second.q == first.q and second.values == first.values


def test_candidates_keep_the_view_filling(tmp_path) -> None:
    cp = load_checkpoint(_checkpoint(tmp_path))
    fixed = ExplicitBands(
        "vb_cb",
        1e24,
        band_offset_slope_ev_per_k=ALPHA,
        band_offset_slope_status="from_source",
        band_offset_slope_source="synthetic truth",
    )
    view = _view(fixed, _data(fixed))
    cands = candidates_for(view, checkpoint=cp, seed=4, k=3)
    assert cands and all("mu_300_k" not in c.values for c in cands)
    assert all(c.filling == "fixed n − p" for c in cands)


def test_a_held_b_can_be_left_out_of_the_net(tmp_path) -> None:
    cp = load_checkpoint(_checkpoint(tmp_path))
    view = _view(_bands("from_source"), held=frozenset({"B"}))
    assert net_conditions(view, cp, held_b_as_condition=False)["log10_shape"] is None
    told = candidates_for(view, checkpoint=cp, seed=2, k=3)
    free = candidates_for(view, checkpoint=cp, seed=2, k=3, held_b_as_condition=False)
    assert [c.values for c in told] != [c.values for c in free]
    assert all("B" not in c.values for c in free)
    assert free[0].conditions["B"] == "held, not given to the net"

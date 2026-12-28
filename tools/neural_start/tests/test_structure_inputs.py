"""Variant C (flow_c): the structure net's output cannot depend on ρ in any way.

Each case changes only ρ (scale, slope, point count, temperature range, removed, above the
generator's threshold so that the window's mode switches) and checks that the inputs of flow_c
are bit for bit the same, and, where torch is installed, the encoder output and the samples at a
fixed seed too."""

import numpy as np
import pytest
from neural_start.features import (
    CONDITION_NAMES,
    GLOBAL_NAMES,
    LOG_SHAPE_GIVEN,
    MAX_POINTS,
    SHAPE_COLUMN,
    SHAPE_GIVEN,
    TARGETS,
    Examples,
    measured_structure_inputs,
    structure_examples,
)
from neural_start.priors import CONFIGURATIONS, MODES, SCATTERING

N = 6
P = MAX_POINTS


def _base(rng: np.random.Generator) -> tuple[Examples, dict[str, np.ndarray]]:
    points = np.zeros((N, 3, P, 3), dtype=np.float32)
    glob = np.zeros((N, len(GLOBAL_NAMES)), dtype=np.float32)
    cond = np.zeros((N, len(CONDITION_NAMES)), dtype=np.float32)
    for k in range(N):
        t = np.log10(np.linspace(300, 700, 12))
        points[k, 0, :12, 0] = t
        points[k, 0, :12, 1] = rng.normal(2.0, 0.5, 12)
        points[k, 0, :12, 2] = 1
        points[k, 1, :12, 0] = t
        points[k, 1, :12, 1] = rng.normal(0.0, 0.1, 12)
        points[k, 1, :12, 2] = 1
        if k % 2 == 0:
            points[k, 2, :3, 0] = t[:3]
            points[k, 2, :3, 1] = rng.normal(1.0, 0.1, 3)
            points[k, 2, :3, 2] = 1
            glob[k, 1] = 1
            glob[k, 3] = 0.3
        glob[k, 0] = 1
        glob[k, 2] = -1.5
        glob[k, 4], glob[k, 5] = t.min(), t.max()
        cond[k, k % 3] = 1
        cond[k, 3 + k % 4] = 1
        cond[k, 3 + len(SCATTERING) + (2 if k % 2 == 0 else 1)] = 1
        cond[k, -2:] = [0.5, 0.8]
    targets = rng.normal(size=(N, len(TARGETS)))
    mask = np.ones((N, len(TARGETS)), dtype=bool)
    ex = Examples(
        points,
        glob,
        cond,
        targets,
        mask,
        np.full(N, -1, np.int8),
        np.full(N, -1, np.int8),
        np.arange(N, dtype=np.int64),
        np.arange(N, dtype=np.int64),
        np.full(N, -1.5),
        np.ones(N),
        np.array([2 if k % 2 == 0 else 1 for k in range(N)], np.int8),
    )
    d = {
        "structure_index": np.arange(N, dtype=np.int64),
        # Generated modes S+ρ+R_H, S+ρ and S only (no law), so both branches are exercised.
        "structure_mode": np.array([2, 1, 0, 2, 1, 0]),
        "structure_scattering": np.array([k % 4 for k in range(N)]),
        "structure_configuration": np.array([k % 3 for k in range(N)]),
        "structure_B": np.full(N, 2.0),
        "structure_G": np.full(N, 3.0),
        "structure_C": np.full(N, 0.5),
        "structure_D": np.full(N, 4.0),
    }
    return ex, d


def _rho_changes(ex: Examples) -> dict[str, Examples]:
    """Copies of `ex` that differ only in what ρ holds, as the generator would make them."""

    def copy() -> Examples:
        return Examples(**{k: np.array(v, copy=True) for k, v in ex.__dict__.items()})

    out = {}
    e = copy()
    e.points[:, 1, :, 1] += 3.0
    e.globals_[:, 2] += 1.0
    e.rho_scale += 3.0
    out["scale"] = e
    e = copy()
    e.points[:, 1, :12, 1] += np.linspace(-1, 1, 12)
    out["slope"] = e
    e = copy()
    e.points[:, 1, 12:40] = e.points[:, 1, :1]
    out["more_points"] = e
    e = copy()
    e.points[:, 1, :12, 0] = np.log10(np.linspace(5, 1200, 12))
    e.globals_[:, 4], e.globals_[:, 5] = np.log10(5), np.log10(1200)
    out["wider_range"] = e
    e = copy()
    e.points[:, 1] = 0.0
    e.globals_[:, 0] = 0.0
    e.globals_[:, 2] = 0.0
    out["removed"] = e
    # Above the threshold every ρ point is unusable: has_rho 0 and the window's effective mode
    # switches to S only (features.effective_modes), which flow_a would see in its conditions.
    e = copy()
    e.points[:, 1] = 0.0
    e.globals_[:, 0] = 0.0
    e.globals_[:, 2] = 0.0
    off = 3 + len(SCATTERING)
    e.conditions[:, off : off + len(MODES)] = 0.0
    e.conditions[:, off + MODES.index("dpb_s")] = 1.0
    e.mode[:] = MODES.index("dpb_s")
    e.target_mask[:, SHAPE_COLUMN:] = False
    out["above_threshold"] = e
    return out


def test_structure_inputs_ignore_rho() -> None:
    ex, d = _base(np.random.default_rng(0))
    ref = structure_examples(ex, d)
    for name, changed in _rho_changes(ex).items():
        got = structure_examples(changed, d)
        for field in ("globals_", "conditions", "targets", "target_mask"):
            assert np.array_equal(getattr(ref, field), getattr(got, field)), (name, field)
        assert np.array_equal(ref.points[:, [0, 2]], got.points[:, [0, 2]]), name


def test_structure_inputs_content() -> None:
    ex, d = _base(np.random.default_rng(1))
    s = structure_examples(ex, d)
    assert np.array_equal(s.globals_[:, 0], [1, 0, 1, 0, 1, 0])
    assert np.allclose(s.globals_[:, 2], np.log10(300.0))
    assert not s.conditions[:, SHAPE_GIVEN].any() and not s.conditions[:, LOG_SHAPE_GIVEN].any()
    law = [SCATTERING[k % 4] for k in range(N)]
    modes = d["structure_mode"]
    laws = slice(len(CONFIGURATIONS), len(CONFIGURATIONS) + len(SCATTERING))
    for k in range(N):
        if modes[k] == MODES.index("dpb_s"):
            assert not s.conditions[k, laws].any()
            assert not s.target_mask[k, SHAPE_COLUMN:].any()
            continue
        expect = np.log10(3.0 if law[k] == "dis" else 2.0)
        assert np.isclose(s.targets[k, SHAPE_COLUMN], expect)
        assert s.target_mask[k, SHAPE_COLUMN]
        assert s.target_mask[k, SHAPE_COLUMN + 1] == (law[k] == "acPhDis")
        assert s.conditions[k, len(CONFIGURATIONS) + k % 4] == 1.0


def test_measured_inputs_ignore_rho() -> None:
    t = [300.0, 400.0, 500.0, 600.0]
    base = {"seebeck": (t, [1e-4, 1.2e-4, 1.4e-4, 1.5e-4]), "hall": ([300.0], [2e-6])}
    ref = measured_structure_inputs(base, "vb_cb", 1, 6, "acPh")
    for rho in (None, (t, [1e-5] * 4), ([5.0, 1200.0], [1e3, 1e-9])):
        meas = dict(base) if rho is None else base | {"resistivity": rho}
        got = measured_structure_inputs(meas, "vb_cb", 1, 6, "acPh")
        for a, b in zip(ref, got, strict=True):
            assert np.array_equal(a, b)
    many = {"seebeck": (np.linspace(300, 700, 200).tolist(), np.full(200, 1e-4).tolist())}
    p, _, _ = measured_structure_inputs(many, "vb_vb", 4, 12, None)
    assert p[0, 0, :, 2].sum() == MAX_POINTS
    with pytest.raises(ValueError):
        measured_structure_inputs(base, "vb_cb", 1, 6, None, log10_shape_given=0.0)
    bad = base | {"seebeck": (t + [800.0], [1e-4, 1.2e-4, 1.4e-4, 1.5e-4, float("nan")])}
    for a, b in zip(ref, measured_structure_inputs(bad, "vb_cb", 1, 6, "acPh"), strict=True):
        assert np.array_equal(a, b)


def test_draw_shape_given() -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("zuko")
    from neural_start.nets import draw_shape_given

    n = 4000
    glob = torch.zeros(n, 4)
    glob[: n // 2, 0] = 1.0  # first half has Hall
    cond = torch.zeros(n, 11)
    target = torch.randn(n, len(TARGETS))
    mask = torch.ones(n, len(TARGETS))
    mask[::5, SHAPE_COLUMN] = 0.0  # no law: never given
    mean = torch.full((len(TARGETS),), 0.2)
    std = torch.full((len(TARGETS),), 2.0)
    torch.manual_seed(0)
    c, m = draw_shape_given(cond, glob, target, mask, mean, std)
    given = c[:, SHAPE_GIVEN] > 0
    assert not given[::5].any()
    assert torch.equal(m[:, SHAPE_COLUMN], mask[:, SHAPE_COLUMN] * (~given).float())
    other = [i for i in range(len(TARGETS)) if i != SHAPE_COLUMN]
    assert torch.equal(m[:, other], mask[:, other])
    raw = target[:, SHAPE_COLUMN] * 2.0 + 0.2
    assert torch.allclose(c[given, LOG_SHAPE_GIVEN], raw[given] * 0.5)
    assert not c[~given, LOG_SHAPE_GIVEN].any()
    hall, nohall = given[: n // 2].float().mean(), given[n // 2 :].float().mean()
    assert abs(hall - 0.3 * 0.8) < 0.04 and abs(nohall - 0.7 * 0.8) < 0.04


def test_flow_c_output_ignores_rho() -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("zuko")
    from neural_start.nets import StartNet

    ex, d = _base(np.random.default_rng(2))
    torch.manual_seed(0)
    net = StartNet("flow_c").eval()

    def run(e: Examples) -> tuple:
        s = structure_examples(e, d)
        args = [torch.from_numpy(x) for x in (s.points, s.globals_, s.conditions)]
        with torch.no_grad():
            context = net.encoder(*args)
        torch.manual_seed(7)
        samples, probs = net.sample(*args, 16)
        return context, samples, probs

    ref = run(ex)
    for name, changed in _rho_changes(ex).items():
        got = run(changed)
        for a, b in zip(ref, got, strict=True):
            assert torch.equal(a, b), name


def test_flow_a_does_see_rho() -> None:
    """The control: the same check on flow_a fails, so the test above has teeth."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("zuko")
    from neural_start.nets import StartNet

    ex, _ = _base(np.random.default_rng(3))
    torch.manual_seed(0)
    net = StartNet("flow").eval()

    def context(e: Examples) -> "torch.Tensor":
        args = [torch.from_numpy(x) for x in (e.points, e.globals_, e.conditions)]
        with torch.no_grad():
            return net.encoder(*args)

    changed = _rho_changes(ex)
    assert not torch.equal(context(ex), context(changed["scale"]))
    assert not torch.equal(context(ex), context(changed["above_threshold"]))


def test_noise_is_reproducible_from_the_generator() -> None:
    # Review 21.12: the outlier pick ignored the generator, so one seed gave other S values.
    torch = pytest.importorskip("torch")
    from neural_start.nets import add_noise

    g = torch.Generator().manual_seed(0)
    points = torch.zeros(64, 3, 20, 3)
    points[:, :, :, 0] = torch.linspace(2.0, 2.8, 20)
    points[:, :, :, 2] = 1.0
    points[:, 0, :, 1] = torch.rand(64, 20, generator=g) * 3
    points[:, 2, :, 1] = torch.rand(64, 20, generator=g) - 0.5
    glob = torch.zeros(64, 6)
    torch.manual_seed(1)
    a = add_noise(points, glob, torch.Generator().manual_seed(7))
    torch.manual_seed(2)
    b = add_noise(points, glob, torch.Generator().manual_seed(7))
    assert torch.equal(a, b)
    # R_H is rescaled after the noise to median |R_H| = 1, as measured data are.
    h = torch.sinh(a[:, 2, :, 1].double()).abs()
    assert torch.allclose(h.quantile(0.5, dim=1), torch.ones(64, dtype=torch.float64), atol=1e-5)


def test_batches_read_rows_without_copying_the_split(tmp_path) -> None:
    # Dataset plan 21.12: 3M structures do not fit if the split is copied before training.
    torch = pytest.importorskip("torch")
    pytest.importorskip("zuko")
    from neural_start import train as tr

    ex, _ = _base(np.random.default_rng(3))
    index = np.array([4, 1, 3])
    mean, std = tr.standardization(ex, index)
    rows = tr.Rows(ex, index, mean, std)
    whole = tr.tensors(ex, index, mean, std)
    got = [
        torch.cat(parts)
        for parts in zip(*tr._batches(rows, 2, False, torch.device("cpu")), strict=True)
    ]
    assert all(torch.equal(a, b) for a, b in zip(sorted_rows(got), sorted_rows(whole), strict=True))
    summary = tr.train(
        ex,
        index,
        np.array([0, 2]),
        tr.TrainConfig(variant="flow", batch=2, max_epochs=1, snapshots_min=(0.0,)),
        tmp_path,
    )
    assert summary["epochs"] == 1 and (tmp_path / "net.pt").exists()
    assert tr.load_net(tmp_path / "snapshots" / "0min")[3]["variant"] == "flow"


def sorted_rows(data):
    order = data[0].reshape(len(data[0]), -1).sum(1).argsort()
    return [x[order] for x in data]


def test_held_out_structures_do_not_depend_on_the_set_size(tmp_path) -> None:
    # Dataset plan 21.12: every size of the ladder validates on the same structures.
    from neural_start import pilot
    from neural_start.features import held_out

    small, big = np.arange(1000), np.arange(5000)
    assert np.array_equal(held_out(small, 0.05, 1), held_out(big, 0.05, 1)[:1000])
    share = held_out(np.arange(200_000), 0.05, 1).mean()
    assert 0.045 < share < 0.055
    structure = np.repeat(np.arange(4000), 3)
    tr, val = pilot._split(structure, 2000)
    assert not (tr & val).any()
    assert structure[tr].max() < 2000
    _, val_big = pilot._split(structure, 4000)
    old_block = pilot.VAL_BLOCK
    try:
        pilot.VAL_BLOCK = 2000
        _, v1 = pilot._split(structure, 2000)
        _, v2 = pilot._split(structure, 4000)
        assert np.array_equal(v1, v2)
    finally:
        pilot.VAL_BLOCK = old_block
    pilot._manifest(tmp_path, {"train_count": 10})
    pilot._manifest(tmp_path, {"train_count": 10})
    with pytest.raises(SystemExit):
        pilot._manifest(tmp_path, {"train_count": 20})


def test_alpha_columns_reach_only_a_net_trained_with_them() -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("zuko")
    from neural_start.features import ALPHA_GIVEN, ALPHA_SCALED
    from neural_start.nets import StartNet, draw_alpha_given

    ex, d = _base(np.random.default_rng(3))
    s = structure_examples(ex, d)
    args = [torch.from_numpy(x) for x in (s.points, s.globals_, s.conditions)]
    sloped = args[2].clone()
    sloped[:, ALPHA_GIVEN] = 1.0
    sloped[:, ALPHA_SCALED] = 0.6
    for alpha_condition, same in ((False, True), (True, False)):
        torch.manual_seed(0)
        net = StartNet("flow_c", alpha_condition=alpha_condition).eval()
        with torch.no_grad():
            a = net.encoder(args[0], args[1], args[2])
            b = net.encoder(args[0], args[1], sloped)
        assert torch.equal(a, b) == same

    many = sloped.repeat(400, 1)
    drawn = draw_alpha_given(many, torch.Generator().manual_seed(1))
    kept = drawn[:, ALPHA_GIVEN] == 1.0
    assert 0.6 < kept.float().mean() < 0.8
    assert torch.equal(drawn[kept, ALPHA_SCALED], many[kept, ALPHA_SCALED])
    assert not drawn[~kept][:, [ALPHA_GIVEN, ALPHA_SCALED]].any()


def test_measured_inputs_mark_a_known_slope() -> None:
    from neural_start.features import ALPHA_GIVEN, ALPHA_SCALED

    base = {"seebeck": ([300.0, 400.0, 500.0], [1e-4, 1.2e-4, 1.4e-4])}
    _, _, unknown = measured_structure_inputs(base, "vb_cb", 1, 6, "acPh")
    _, _, zero = measured_structure_inputs(base, "vb_cb", 1, 6, "acPh", alpha_ev_per_k=0.0)
    _, _, sloped = measured_structure_inputs(base, "vb_cb", 1, 6, "acPh", alpha_ev_per_k=-2.5e-4)
    assert unknown[0, ALPHA_GIVEN] == 0 and unknown[0, ALPHA_SCALED] == 0
    assert zero[0, ALPHA_GIVEN] == 1 and zero[0, ALPHA_SCALED] == 0
    assert sloped[0, ALPHA_GIVEN] == 1 and np.isclose(sloped[0, ALPHA_SCALED], -0.5)

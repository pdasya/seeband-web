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
        "structure_mode": np.array([2 if k % 2 == 0 else 1 for k in range(N)]),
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
    for k in range(N):
        expect = np.log10(3.0 if law[k] == "dis" else 2.0)
        assert np.isclose(s.targets[k, SHAPE_COLUMN], expect)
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

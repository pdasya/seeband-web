from pathlib import Path

import numpy as np
import pytest
from seeband_core.model_interface import Measurement
from seeband_core.start_net import NetInputs, dpb_start_net

# Inputs, standard normal draws and the trained torch net's samples and branch probabilities on
# them, for six synthetic windows (every configuration and mode).
TORCH = Path(__file__).parent / "data" / "start_net_torch.npz"


def test_the_numpy_net_reproduces_the_trained_torch_net_on_the_same_draws():
    with np.load(TORCH) as z:
        ref = {k: z[k] for k in z.files}
    inputs = NetInputs(ref["points"], ref["globals"], ref["conditions"])
    samples, probabilities = dpb_start_net().sample(
        inputs, len(ref["base"]), base=ref["base"].astype(np.float64)
    )
    assert np.abs(probabilities - ref["probabilities"]).max() < 1e-5
    assert np.abs(samples - ref["samples"]).max() < 1e-3


def _window(points=12):
    t = np.linspace(300.0, 700.0, points)
    return {
        "seebeck": Measurement(t, 1e-4 + 2e-7 * t),
        "resistivity": Measurement(t, 1e-5 * (t / 300.0) ** 1.5),
    }


def test_the_same_curves_give_the_same_samples():
    net = dpb_start_net()
    inputs = net.inputs(_window(), "vb_cb", "acPh", "dpb_s_rho", 1.0, 1.0)
    first, p1 = net.sample(inputs, 4)
    second, p2 = net.sample(inputs, 4)
    assert np.array_equal(first, second) and np.array_equal(p1, p2)
    assert first.shape == (1, 4, len(net.targets)) and np.isfinite(first).all()


def test_more_points_than_trained_on_are_thinned_evenly():
    net = dpb_start_net()
    inputs = net.inputs(_window(200), "vb_cb", "acPh", "dpb_s_rho", 1.0, 1.0)
    mask = inputs.points[0, net.quantities.index("seebeck"), :, 2]
    assert mask.sum() == net.max_points


def test_a_law_the_net_was_not_trained_on_is_refused():
    with pytest.raises(ValueError, match="not trained on scattering acPhGB"):
        dpb_start_net().inputs(_window(), "vb_cb", "acPhGB", "dpb_s_rho", 1.0, 1.0)

"""P35 (#265): locating the sweep fixed point of a verified DPB fit when plain sweeps diverge.

A sweep fits each stage in turn. On #265's noise-free DPB samples the sweep map repels from the
truth under ionized (step ratio ≈1.05) and acPhDis (≈2.6) scattering, and contracts under acPh
(≈0.35) and dis (≈0.58). All data here are synthetic and noise-free.
"""

from types import SimpleNamespace

import numpy as np
import pytest
from seeband_core import optimality, verified_fit
from seeband_core.band_models import DpbModel
from seeband_core.model_interface import Bounds, FitRequest, FitStopped, Measurement
from seeband_core.model_scales import default_start
from seeband_core.spb_dpb_evaluation import evaluate

TEMPERATURES_K = np.linspace(100.0, 850.0, 13)
# #265's sample: unit valley multiplicities, R = 1.2, E_g/kB = 450 K, E_F/kB = −180 K.
TRUTH = {"m_eff": 1.2, "band_gap": 450.0, "fermi_energy": -180.0, "A": 30000.0, "B": 0.8, "m1": 0.8}


def _request(mode_id, mechanism, displacement):
    """Starts alternately ×(1 ± displacement) in registry order, bounds 60–140 % of truth."""
    mode = DpbModel().describe().fit_mode(mode_id)
    truth = default_start(mode) | {k: v for k, v in TRUTH.items() if k in default_start(mode)}
    data = evaluate("dpb", mode_id, truth, TEMPERATURES_K, mechanism)
    start, bounds = dict(truth), {}
    fitted = [s.name for s in mode.parameters_for(mechanism) if s.role == "fitted"]
    for index, name in enumerate(fitted):
        start[name] = truth[name] * (1 + displacement if index % 2 == 0 else 1 - displacement)
        bounds[name] = Bounds(*sorted((0.6 * truth[name], 1.4 * truth[name])))
    measurements = {q: Measurement(TEMPERATURES_K, data[q]) for q in mode.quantities}
    return FitRequest(mode_id, measurements, start, bounds, mechanism), truth, fitted


def _step_ratios(request, sweeps):
    """Ratios of successive plain-sweep steps, in relative parameters."""
    vectors = []

    def record(update):
        vectors.append(np.array([update.parameters[n] for n in sorted(request.bounds)]))
        if len(vectors) == sweeps:
            raise FitStopped

    DpbModel().fit(request, record)
    steps = [np.linalg.norm((b - a) / a) for a, b in zip(vectors, vectors[1:], strict=False)]
    return [b / a for a, b in zip(steps, steps[1:], strict=False)]


def test_plain_ionized_sweeps_move_away_from_the_truth(monkeypatch):
    """The diagnosis: without acceleration the ionized sweep map repels at the truth."""
    monkeypatch.setattr(verified_fit._SweepAcceleration, "next_start", lambda self, final: final)
    request, _, _ = _request("dpb_s_rho", "ionized", 0.001)
    ratios = _step_ratios(request, 6)
    assert all(1.03 < r < 1.06 for r in ratios), ratios


@pytest.mark.parametrize("displacement", [0.05, 0.001])
@pytest.mark.parametrize("mode_id", ["dpb_s_rho", "dpb_s_rho_rh"])
def test_all_free_ionized_fit_recovers_the_synthetic_truth(mode_id, displacement):
    request, truth, fitted = _request(mode_id, "ionized", displacement)
    result = DpbModel().fit(request)
    assert result.status == "converged", result.diagnostics
    assert result.diagnostics.termination == "conditional_stage_optima"
    assert not result.at_bounds
    for name in fitted:
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-5), name
    for residual in result.diagnostics.residuals.values():
        assert residual.relative_l2 < 1e-6


def test_contracting_sweeps_are_never_accelerated(monkeypatch):
    """acPh contracts (≈0.35), so its sweeps and result stay those of plain iteration."""
    starts = []
    original = verified_fit._SweepAcceleration.next_start

    def watched(self, final):
        start = original(self, final)
        starts.append(start is final)
        return start

    monkeypatch.setattr(verified_fit._SweepAcceleration, "next_start", watched)
    request, truth, fitted = _request("dpb_s_rho", "acPh", 0.05)
    result = DpbModel().fit(request)
    assert result.status == "converged"
    assert starts and all(starts)
    assert result.iterations == 12
    for name in fitted:
        assert result.parameters[name] == pytest.approx(truth[name], rel=1e-5)


class _LinearEngine:
    """A sweep map G(v) = M v + c on two unbounded coordinates, with no physical model."""

    def __init__(self) -> None:
        self.free = {"x", "y"}
        self.values = {"x": 1.0, "y": 1.0}
        self.mode = SimpleNamespace(quantities=())

    def bound(self, name):
        return Bounds(-1e6, 1e6)


def test_anderson_start_finds_a_repelling_linear_fixed_point():
    """An independent check of the step: GMRES-like on v − G(v), so no contraction is needed."""
    matrix = np.array([[1.3, 0.2], [0.1, 0.4]])  # eigenvalues ≈1.32 and ≈0.38
    offset = np.array([0.5, -0.2])
    fixed = np.linalg.solve(np.eye(2) - matrix, offset)

    def sweep(v):
        return matrix @ v + offset

    def run(accelerate):
        engine = _LinearEngine()
        acceleration = verified_fit._SweepAcceleration(engine)
        v = np.array([1.0, 1.0])
        for _ in range(12):
            g = sweep(v)
            start, final = dict(zip("xy", v, strict=True)), dict(zip("xy", g, strict=True))
            acceleration.record(start, final)
            nxt = acceleration.next_start(final) if accelerate else final
            v = np.array([nxt["x"], nxt["y"]])
        return v, acceleration.active

    plain, _ = run(False)
    accelerated, active = run(True)
    assert np.linalg.norm(plain - fixed) > 10.0
    assert active
    np.testing.assert_allclose(accelerated, fixed, rtol=1e-10)


@pytest.mark.parametrize(
    ("displacement", "limited"),
    [(0.05, ("B", "D")), pytest.param(-0.05, ("D",), marks=pytest.mark.extended)],
)
def test_acphdis_fit_settled_at_bounds_is_bound_limited(displacement, limited):
    """#325: a converged fit whose bounds hold it from the truth says so; its values do not change.

    On #265's sample from ±5 % starts the fit converges with B and D at their bounds (D alone with
    the signs swapped) and residuals of 1–3 %, far above this noise-free data's.
    """
    request, _, _ = _request("dpb_s_rho", "acPhDis", displacement)
    result = DpbModel().fit(request)
    assert result.status == "converged", result.diagnostics
    assert result.diagnostics.termination == "conditional_stage_optima"
    assert result.at_bounds == limited
    assert result.diagnostics.bound_limited == limited
    assert all(r.relative_l2 > 1e-2 for r in result.diagnostics.residuals.values())


def test_fit_resting_on_a_bound_is_not_bound_limited():
    """#325: the truth at B's upper bound is at a bound, but the bound does not hold the fit."""
    request, truth, _ = _request("dpb_s_rho", "acPhDis", 0.001)
    bounds = request.bounds | {"B": Bounds(request.bounds["B"].lower, truth["B"])}
    start = request.start | {"B": truth["B"]}
    result = DpbModel().fit(
        FitRequest(request.fit_mode, request.measurements, start, bounds, request.scattering)
    )
    assert result.status == "converged", result.diagnostics
    assert result.at_bounds == ("B",)
    assert result.diagnostics.bound_limited == ()


def test_a_bound_binds_only_where_descent_presses_on_it():
    """The unprojected gradient at the edge that descent points to, on a linear residual."""
    jac = np.eye(3)
    x = np.array([1.0, 0.0, 0.5])
    lower, upper = np.zeros(3), np.ones(3)
    # Residual r = x - target: descent moves x towards the target.
    residual = x - np.array([2.0, -1.0, 0.5 + 1e-9])
    assert optimality.bound_binds(jac, residual, x, lower, upper) == [True, True, False]
    # At a bound, a target inside the bounds pulls inwards, so the bound does not bind.
    residual = x - np.array([0.5, 0.5, 0.5])
    assert optimality.bound_binds(jac, residual, x, lower, upper) == [False, False, False]


def test_a_bound_binds_by_the_nearer_finite_edge():
    """A log coordinate of a bound below 1 sits farther from it, in log units, than 1e-6."""
    jac = np.eye(2)
    # log(0.0100005) - log(0.01) = 5e-5: the public at-bound test accepts it, so this must too.
    x = np.log(np.array([0.0100005, 0.5]))
    lower = np.log(np.array([0.01, 0.1]))
    upper = np.array([np.log(1.0), np.inf])
    # Descent lowers the first towards its bound; the second presses on an infinite edge.
    residual = np.array([1.0, -1.0])
    assert optimality.bound_binds(jac, residual, x, lower, upper) == [True, False]

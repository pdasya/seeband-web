"""What the fit's process runs."""

from types import SimpleNamespace

import pytest
from seeband_api.domains.fit import worker
from seeband_core.bounded_fit import OUTSIDE_BOUNDS
from seeband_core.model_interface import Bounds, FitRequest, FitResult


def test_a_result_outside_the_bounds_never_leaves_the_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = SimpleNamespace(fit=lambda *_: FitResult({"gap": 9.0}, "converged"))
    monkeypatch.setattr(worker, "registry", SimpleNamespace(get=lambda _: model))
    request = FitRequest("mode", {}, {"gap": 1.0}, {"gap": Bounds(0.0, 3.0)})
    result = worker.run_fit("model", request, lambda _: None)
    assert result.status == "failed" and result.message == OUTSIDE_BOUNDS
    assert result.parameters == {"gap": 1.0}

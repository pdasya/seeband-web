"""Scoring of fit attempts (review 21.12): failed fits, one answer per method, kept starts."""

from neural_start import fitstats


def _attempt(q: float, start_q: float, status: str = "converged", label: str = "net_0") -> dict:
    return {
        "status": status,
        "label": label,
        "score": {"metrics": {"s": q, "s_hall": q, "all": q}},
        "start_score": {"metrics": {"s": start_q, "s_hall": start_q, "all": start_q}},
    }


def _window(attempts: list[dict], mode: str = "dpb_s_rho", hall: int = 0) -> dict:
    return {
        "key": 1,
        "structure": 1,
        "configuration": "vb_cb",
        "mode": mode,
        "points": {"seebeck": 20, "hall": hall},
        "nu": {"s": 17, "s_hall": 16, "all": 30, "s_raw": 17, "s_hall_raw": 16, "all_raw": 30},
        "truth_start_score": {"metrics": {"s": 100.0, "s_hall": 100.0, "all": 100.0}},
        "net:x": {"attempts": attempts},
    }


def test_failed_fit_never_counts_even_with_a_good_start() -> None:
    # The core returns the start on `failed`, so its score equals the start's.
    f = _window([_attempt(1.0, 1.0, status="failed"), _attempt(50.0, 60.0)])
    assert fitstats._best(f["net:x"], "s") == 50.0
    assert fitstats.final(f["net:x"], "s")["status"] == "converged"
    error = _attempt(1.0, 1.0, status="error: ValueError")
    assert fitstats.final({"attempts": [error]}, "s") is None


def test_one_answer_is_picked_by_the_structural_metric() -> None:
    a = _attempt(5.0, 9.0, label="a")
    b = _attempt(7.0, 9.0, label="b")
    a["score"]["metrics"]["all"] = 50.0
    b["score"]["metrics"]["all"] = 1.0
    f = _window([a, b])
    assert fitstats.final(f["net:x"], fitstats.structural(f))["label"] == "a"
    assert fitstats.structural(_window([a], mode="dpb_s_rho_rh")) == "s_hall"


def test_keep_start_returns_the_start_when_refine_made_it_worse() -> None:
    m = {"attempts": [_attempt(40.0, 3.0)]}
    assert fitstats.final(m, "s")["status"] == "converged"
    kept = fitstats.final(m, "s", keep_start=True)
    assert kept["status"] == "kept_start"
    assert kept["score"]["metrics"]["s"] == 3.0


def test_s_only_windows_with_hall_are_their_own_group() -> None:
    assert fitstats.group_of(_window([], mode="dpb_s", hall=5)).startswith("dpb_s (R_H")
    assert fitstats.group_of(_window([], mode="dpb_s", hall=0)) == "dpb_s"

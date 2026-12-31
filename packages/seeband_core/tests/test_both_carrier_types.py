"""VB + CB fits that try the other carrier type where the gap opens with temperature."""

import dataclasses
import time
from typing import Any

import numpy as np
import pytest
from seeband_core import band_models, both_carrier_types
from seeband_core.band_models import DpbModel
from seeband_core.both_carrier_types import fit_both_types, sign_may_mislead
from seeband_core.carrier_type import carrier_type_from_measurements
from seeband_core.math_module import NoFiniteChemicalPotentialError
from seeband_core.model_descriptions import explicit_mode_description
from seeband_core.model_interface import (
    Bounds,
    CurveRequest,
    ExplicitBands,
    FitRequest,
    FitResult,
    IterationCallback,
    IterationUpdate,
    Measurement,
    Quantity,
)
from seeband_core.smart_start import prefit

K_PER_EV = 11604.518
MODE = "dpb_s_rho_rh"
CURVES: dict[Quantity, str] = {
    "seebeck": "seebeck_v_per_k",
    "resistivity": "resistivity_ohm_m",
    "hall": "hall_m3_per_c",
}
BANDS = ExplicitBands("vb_cb", uses_chemical_potential=True, band_offset_slope_ev_per_k=3.089e-4)
# Net electrons, yet S > 0 throughout: the edges cross near 173 K and the holes are lighter.
TRUTH = {
    "m1": 1.4417,
    "mass_ratio": 2.7042,
    "A": 1e5,
    "B": 0.9231,
    "F": 1.0,
    "G": 1.0,
    "band_offset_k": 0.0392 * K_PER_EV,
    "mu_300_k": -0.003 * K_PER_EV,
}


@pytest.fixture(scope="module")
def request_with_misleading_sign() -> FitRequest:
    curves = (
        DpbModel()
        .calculate(
            CurveRequest(
                MODE,
                TRUTH,
                100.0,
                800.0,
                15,
                "acPh",
                explicit_bands=BANDS,
                band_1_degeneracy=4,
                band_2_degeneracy=12,
            )
        )
        .curves
    )
    t = np.linspace(100.0, 800.0, 15)
    rng = np.random.default_rng(2)
    data = {q: curves[name] * (1 + 0.01 * rng.normal(size=t.size)) for q, name in CURVES.items()}
    specs = explicit_mode_description(BANDS).fit_mode(MODE).parameters_for("acPh")
    return FitRequest(
        MODE,
        {q: Measurement(t, values) for q, values in data.items()},
        TRUTH
        | {"m1": 1.0, "mass_ratio": 1.0, "A": 5e4, "B": 1.0}
        | {"band_offset_k": 0.1 * K_PER_EV, "mu_300_k": 0.01 * K_PER_EV},
        {s.name: s.fit_bounds for s in specs if s.fit_bounds},
        "acPh",
        algorithm="fit-engine-v1",
        explicit_bands=BANDS,
        starts=0,
        seed=1,
        band_1_degeneracy=4,
        band_2_degeneracy=12,
        relative_errors={"seebeck": 0.01, "resistivity": 0.01, "hall": 0.01},
    )


def _fit_stuck_on_the_named_type(
    request: FitRequest, on_iteration: IterationCallback | None = None
) -> FitResult:
    """A real fit that never leaves the type S names. The search itself leaves it or not by the
    last bits of the machine's arithmetic."""
    bands = request.explicit_bands
    assert bands is not None
    named = dataclasses.replace(bands, carrier_type=bands.carrier_type or "p")
    return DpbModel().fit_one_type(dataclasses.replace(request, explicit_bands=named), on_iteration)


def _is_the_truth(result: FitResult) -> bool:
    return (result.net_electron_density_per_m3 or 0.0) > 0 and all(
        result.parameters[name] == pytest.approx(TRUTH[name], abs=60.0)
        for name in ("band_offset_k", "mu_300_k")
    )


def test_the_type_the_sign_of_s_hides_is_found(request_with_misleading_sign: FitRequest) -> None:
    request = request_with_misleading_sign
    assert carrier_type_from_measurements(request) == "p"
    assert _is_the_truth(DpbModel().fit(request))
    assert not _is_the_truth(_fit_stuck_on_the_named_type(request))
    updates: list[IterationUpdate] = []
    result = fit_both_types(request, _fit_stuck_on_the_named_type, updates.append)
    assert _is_the_truth(result)
    assert result.diagnostics is not None
    assert "against the sign of S" in result.diagnostics.termination
    # One feed: iterations count on over both fits, and one result ends it.
    counts = [u.iteration for u in updates]
    assert counts == sorted(counts)
    assert [u.stage for u in updates].count("result") == 1 and updates[-1].stage == "result"
    assert dict(updates[-1].parameters) == dict(result.parameters)


def _changed(request: FitRequest, **bands: object) -> FitRequest:
    return dataclasses.replace(
        request,
        explicit_bands=dataclasses.replace(BANDS, **bands),  # type: ignore[arg-type]
    )


def test_only_a_type_read_from_s_with_an_opening_gap_is_checked(
    request_with_misleading_sign: FitRequest,
) -> None:
    request = request_with_misleading_sign
    assert sign_may_mislead(request)
    assert not sign_may_mislead(_changed(request, carrier_type="p"))
    assert not sign_may_mislead(_changed(request, band_offset_slope_ev_per_k=0.0))
    assert not sign_may_mislead(_changed(request, band_offset_slope_ev_per_k=-3e-4))
    assert not sign_may_mislead(_changed(request, band_configuration="vb_vb"))
    assert not sign_may_mislead(dataclasses.replace(request, held=frozenset({"mu_300_k"})))
    assert not sign_may_mislead(dataclasses.replace(request, explicit_bands=None))


class _Fits:
    """Canned results: the first for the type S names, the second for the other."""

    def __init__(self, base: FitResult, *changes: dict[str, object] | Exception) -> None:
        self.base, self.changes, self.asked = base, list(changes), []  # type: ignore[var-annotated]

    def __call__(self, request: FitRequest, _callback: object = None) -> FitResult:
        self.asked.append(request)
        change = self.changes.pop(0)
        if isinstance(change, Exception):
            raise change
        chi2: Any = change.pop("chi2", None)
        result = dataclasses.replace(self.base, **change)  # type: ignore[arg-type]
        if chi2 is None:
            return result
        assert result.diagnostics is not None and result.diagnostics.engine is not None
        engine = dataclasses.replace(result.diagnostics.engine, chi2=chi2)
        return dataclasses.replace(
            result, diagnostics=dataclasses.replace(result.diagnostics, engine=engine)
        )


@pytest.fixture(scope="module")
def solution(request_with_misleading_sign: FitRequest) -> FitResult:
    request = dataclasses.replace(
        _changed(request_with_misleading_sign, carrier_type="n"), start=TRUTH
    )
    return DpbModel().fit(request)


def test_types_the_data_cannot_tell_apart_leave_the_doping_open(
    request_with_misleading_sign: FitRequest, solution: FitResult
) -> None:
    moved = dict(solution.parameters) | {"mu_300_k": 500.0, "m1": 3.0}
    p_type = {
        "chi2": 40.0,
        "parameters": moved,
        "net_electron_density_per_m3": -1e25,
        "status": "converged",
    }
    fits = _Fits(solution, p_type, {"chi2": 38.0, "status": "converged"})
    result = fit_both_types(request_with_misleading_sign, fits, None)
    assert [r.explicit_bands.carrier_type for r in fits.asked] == [None, "n"]
    assert result.status == "not_determined"
    assert result.parameters == moved
    assert result.message is not None and "type n fits as well" in result.message
    assert result.parameter_status["mu_300_k"] == result.parameter_status["m1"] == "not_determined"
    assert result.parameter_status["mass_ratio"] == solution.parameter_status["mass_ratio"]
    assert "m1" not in result.parameter_errors
    assert result.net_electron_density_per_m3 is None
    assert result.diagnostics is not None and result.diagnostics.engine is not None
    engine = result.diagnostics.engine
    assert {"mu_300_k", "m1"} <= set(result.diagnostics.unidentified)
    assert engine.span_between_minima["m1"] == (solution.parameters["m1"], 3.0)
    assert engine.alternatives[-1].chi2 == 38.0
    # A first fit that dropped the type S names has searched both already.
    dropped = _Fits(solution, {"chi2": 40.0})
    assert fit_both_types(request_with_misleading_sign, dropped, None).status == solution.status
    assert len(dropped.asked) == 1


P_TYPE: dict[str, object] = {"net_electron_density_per_m3": -1e25}


def test_a_fit_without_a_result_or_out_of_bounds_leaves_the_other(
    request_with_misleading_sign: FitRequest, solution: FitResult
) -> None:
    request = request_with_misleading_sign
    failed = P_TYPE | {"status": "failed"}
    kept = fit_both_types(request, _Fits(solution, P_TYPE | {"chi2": 900.0}, failed), None)
    assert kept.status == solution.status
    found = fit_both_types(request, _Fits(solution, failed, {"chi2": 900.0}), None)
    assert found.status == solution.status
    refused = NoFiniteChemicalPotentialError(300.0, "out")
    out = fit_both_types(request, _Fits(solution, P_TYPE | {"chi2": 900.0}, refused), None)
    assert out.diagnostics is not None and "outside the bounds" in out.diagnostics.termination
    # Any other error is the request's own.
    with pytest.raises(ValueError, match="bad"):
        fit_both_types(request, _Fits(solution, dict(P_TYPE), ValueError("bad")), None)


def test_a_worse_minimum_does_not_win_by_having_converged(
    request_with_misleading_sign: FitRequest, solution: FitResult
) -> None:
    fits = _Fits(
        solution,
        P_TYPE | {"chi2": 900.0, "status": "converged"},
        {"chi2": 40.0, "status": "stalled"},
    )
    assert fit_both_types(request_with_misleading_sign, fits, None).status == "stalled"
    # A tie keeps the minimum and says that the other type fits as well.
    near = _Fits(
        solution,
        P_TYPE | {"chi2": 40.0, "status": "stalled"},
        {"chi2": 41.0, "status": "converged"},
    )
    result = fit_both_types(request_with_misleading_sign, near, None)
    assert result.status == "not_determined"
    assert result.message is not None and "type p fits as well" in result.message
    # An unfinished fit that is worse settles nothing.
    cut = _Fits(solution, P_TYPE | {"chi2": 60.0}, {"chi2": 900.0, "status": "budget_reached"})
    result = fit_both_types(request_with_misleading_sign, cut, None)
    assert result.message is not None and "did not finish" in result.message


def _from_s(result: FitResult, s_and_hall: float, chi2: float) -> dict[str, object]:
    assert result.diagnostics is not None and result.diagnostics.engine is not None
    engine = dataclasses.replace(
        result.diagnostics.engine, chi2=chi2, band_parameters_from="seebeck"
    )
    objectives = {"seebeck": s_and_hall, "hall": 0.0}
    return {
        "diagnostics": dataclasses.replace(result.diagnostics, engine=engine, objectives=objectives)
    }


def test_with_the_bands_from_s_all_data_settle_only_a_tie_of_s(
    request_with_misleading_sign: FitRequest, solution: FitResult
) -> None:
    request = dataclasses.replace(request_with_misleading_sign, band_parameters_from="seebeck")
    tied = _Fits(solution, P_TYPE | _from_s(solution, 25.0, 5000.0), _from_s(solution, 26.0, 46.0))
    result = fit_both_types(request, tied, None)
    assert (result.net_electron_density_per_m3 or 0.0) > 0 and result.status == solution.status
    clear = _Fits(solution, P_TYPE | _from_s(solution, 25.0, 5000.0), _from_s(solution, 90.0, 95.0))
    assert (fit_both_types(request, clear, None).net_electron_density_per_m3 or 0.0) < 0


def test_both_fits_share_one_time_limit(
    request_with_misleading_sign: FitRequest, solution: FitResult
) -> None:
    fits = _Fits(solution, dict(P_TYPE), {})
    fit_both_types(dataclasses.replace(request_with_misleading_sign, budget_s=60.0), fits, None)
    first, second = (r.budget_s for r in fits.asked)
    assert first == pytest.approx(40.0) and second is not None and second <= 60.0
    # A nested fit's limit is that of each grid point, the same for both.
    nested = _Fits(solution, dict(P_TYPE), {})
    asked = dataclasses.replace(
        request_with_misleading_sign, budget_s=8.0, band_parameters_from="nested"
    )
    fit_both_types(asked, nested, None)
    assert [r.budget_s for r in nested.asked] == [8.0, 8.0]


def test_the_quick_fit_for_start_values_keeps_the_type_read_from_s(
    request_with_misleading_sign: FitRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> FitResult:
        pytest.fail("both types were fitted")

    monkeypatch.setattr(band_models, "fit_both_types", refuse)
    start = dict(request_with_misleading_sign.start)
    assert prefit("dpb", request_with_misleading_sign, start).keys() == start.keys()


@pytest.mark.parametrize("limit", [-1.0, 0.5])
def test_a_second_nested_fit_past_the_time_for_both_is_dropped(
    request_with_misleading_sign: FitRequest,
    solution: FitResult,
    monkeypatch: pytest.MonkeyPatch,
    limit: float,
) -> None:
    monkeypatch.setattr(both_carrier_types, "NESTED_LIMIT_S", limit)
    asked: list[FitRequest] = []

    def fit(request: FitRequest, callback: IterationCallback | None = None) -> FitResult:
        asked.append(request)
        if len(asked) == 2:
            assert callback is not None
            time.sleep(limit)
            # Progress past the search does not end the fit.
            callback(IterationUpdate(1, {}, start="range 1 0.100 eV x 1"))
            callback(IterationUpdate(2, {}))
            pytest.fail("the second fit went on")
        return solution

    nested = dataclasses.replace(request_with_misleading_sign, band_parameters_from="nested")
    result = fit_both_types(nested, fit, None)
    assert len(asked) == (2 if limit > 0 else 1) and result.parameters == solution.parameters
    assert result.message is not None and "did not finish" in result.message


@pytest.mark.parametrize("step", ["range", "refining lead"])
@pytest.mark.parametrize("slow", [1, 2])
def test_the_last_steps_of_a_fit_take_no_time_from_comparing_the_types(
    step: str,
    slow: int,
    request_with_misleading_sign: FitRequest,
    solution: FitResult,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(both_carrier_types, "NESTED_LIMIT_S", 0.3)
    asked: list[FitRequest] = []

    def fit(request: FitRequest, callback: IterationCallback | None = None) -> FitResult:
        asked.append(request)
        assert callback is not None
        callback(IterationUpdate(1, {}))
        if len(asked) == slow:
            callback(IterationUpdate(2, {}, start=f"{step} 1"))
            time.sleep(0.4)
            callback(IterationUpdate(3, {}, start=f"{step} 1"))
        return solution

    nested = dataclasses.replace(request_with_misleading_sign, band_parameters_from="nested")
    result = fit_both_types(nested, fit, None)
    assert len(asked) == 2 and "did not finish" not in (result.message or "")


def test_bounds_of_an_impossible_type_do_not_fail_the_fit(
    request_with_misleading_sign: FitRequest,
) -> None:
    request = request_with_misleading_sign
    # Near the conduction band edge with a gap of at least 0.1 eV: electrons only.
    bounds = dict(request.bounds) | {
        "band_offset_k": Bounds(1200.0, 3000.0),
        "mu_300_k": Bounds(1100.0, 2900.0),
        "mass_ratio": Bounds(1.0, 10.0),
    }
    start = dict(request.start) | {"band_offset_k": 1300.0, "mu_300_k": 1250.0}
    result = DpbModel().fit(dataclasses.replace(request, bounds=bounds, start=start))
    assert result.status != "failed"

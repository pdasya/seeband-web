"""Replay historical desktop inputs against reviewed regression expectations.

Golden results were captured on one Mac with Python 3.11, numpy 1.26 and scipy 1.17. The project
uses newer versions, and CI runs on Linux, so this is the check across versions and machines.
The desktop recordings are kept unchanged. fixtures/golden_expectations.json holds what each
recorded curve call gives today, frozen from the reviewed P8 to P26 corrections; a reviewed change
to a curve updates it. docs/golden-results.md gives the history and the measured differences.

CURVE_TOLERANCE is tight, because curves are direct calculations. The recorded desktop fits were of
the legacy method, and the desktop's κ chain was removed too, so those calls are inputs here and
are not replayed.

The replay goes through the model interface, so it also checks SPB and DPB in band_models. Recorded
calls name their arguments through the core's signatures, in recorded_arguments. When a refactor
renames a function or drops an argument, update these and leave the pinned fixtures unchanged. The
input tests call the core directly, through core_arguments and invoke_core.
"""

import contextlib
import copy
import hashlib
import inspect
import json
import math
from collections.abc import Iterator
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import mpmath as mp
import numpy as np
import pytest
from seeband_core import fit_module
from seeband_core import math_module as mm
from seeband_core.band_models import REFERENCE_CURVES, parabolic_band
from seeband_core.model_catalog import registry as default_registry
from seeband_core.model_interface import (
    Bounds,
    CurveKind,
    CurveRequest,
    FitRequest,
    Measurement,
    Quantity,
)

GOLDEN = Path(__file__).parent / "fixtures" / "golden"
EXAMPLES = ["01_Fe2VAl09Si01", "02_SiP", "03_AWI32_SI"]
CURVE_TOLERANCE = 1e-9
# The desktop drew μ and band densities for acPhDis without C and D, which μ and n do not depend on.
# The core asks for both in mixed scattering, so the replay supplies these; a test checks that
# other values give the same curves.
INERT_MIXED_RATIOS = {"C": 1.0, "D": 1.0}
SCATTERING_FREE_KINDS = {"chemical_potential", "carrier_concentration_by_band"}
# Number of leading arguments that are measurement arrays in each fit function.
ARRAY_ARGUMENTS = {
    "spb_see_fit": 2,
    "spb_see_res_fit": 4,
    "spb_see_res_hall_fit": 6,
    "dpb_see_fit": 2,
    "dpb_see_res_fit": 4,
    "dpb_see_res_hall_fit": 6,
}
# Fits that the desktop called with print_info as a further positional argument.
POSITIONAL_ARGUMENTS = {"dpb_see_res_fit": 12, "dpb_see_res_hall_fit": 16}
COLLAPSED_M_EFF = 1e-5
# Public methods with no recorded call.
NOT_COVERED: set[str] = set()


def recorded_calls() -> Iterator[tuple[str, str, str | None, str, dict[str, Any]]]:
    for example in EXAMPLES:
        document = json.loads((GOLDEN / f"{example}.json").read_text(encoding="utf-8"))
        for run in document["runs"]:
            for call in run["calls"]:
                yield example, run["mode"], run["scattering"], "thread", call
            for call in run["manual_curve_calls"]:
                yield example, run["mode"], run["scattering"], "slider", call
            for graph in run["graph_buttons"]:
                for call in graph["calls"]:
                    yield example, run["mode"], run["scattering"], graph["button"], call
        for call in document["d1_with_g_minimum_1"]["calls"]:
            yield example, "d1", "dis", "thread", call


CALLS = list(recorded_calls())
# The legacy fits these files record were removed from the port, and so was the desktop's κ, so
# only the other curve calls replay.
NOT_REPLAYED = ("_fit", "_thermCond_calc")
CURVE_CALLS = [case for case in CALLS if not case[4]["function"].endswith(NOT_REPLAYED)]
CALL_IDS = [
    f"{example}-{mode}-{scattering}-{source}-{call['function']}"
    for example, mode, scattering, source, call in CALLS
]


@cache
def expectations() -> dict[str, Any]:
    return json.loads((GOLDEN.parent / "golden_expectations.json").read_text())


@cache
def p17_reference() -> dict[str, Any]:
    return json.loads((GOLDEN.parent / "physics" / "p17.json").read_text())


def expected_replay(identifier: str, call: dict[str, Any]) -> Any:
    if call["function"] == "get_parabolic_band":
        # P17 replaces the desktop's sketch with E = ħ²k²/(2m); the desktop recording keeps only
        # its wavevector grid, against an independent SI reference.
        wavevector_nm_inv = call["result"][0]
        mass, edge_k = call["args"][3:5]
        curvature_k = p17_reference()["curvature_k_at_one_nm_inv_and_one_electron_mass"]
        energy_k = [edge_k + curvature_k * k**2 / mass for k in wavevector_nm_inv]
        return {"result": [wavevector_nm_inv, energy_k]}
    return expectations()["results"][call_key(identifier, call)]


def call_key(identifier: str, call: dict[str, Any]) -> str:
    # A graph can call the same function repeatedly with different band parameters.
    inputs = json.dumps([call["args"], call["kwargs"]], sort_keys=True).encode()
    return identifier + "-" + hashlib.sha256(inputs).hexdigest()[:16]


def test_expectations_cover_the_curve_calls_of_unchanged_desktop_files() -> None:
    document = expectations()
    assert document["constants"] == {"k_B": mm.kB, "e": mm.e, "h": mm.h, "m_e": mm.me}
    assert set(document["results"]) == {
        call_key(identifier, call)
        for identifier, (*_, call) in zip(CALL_IDS, CALLS, strict=True)
        if (*_, call) in CURVE_CALLS and call["function"] != "get_parabolic_band"
    }
    assert set(document["desktop_sha256"]) == {f"{name}.json" for name in EXAMPLES}
    for name, sha in document["desktop_sha256"].items():
        assert hashlib.sha256((GOLDEN / name).read_bytes()).hexdigest() == sha


@cache
def _awi32_transport_reference(temperatures: tuple[float, ...]) -> tuple[list[float], list[float]]:
    """Independent unnormalised Fermi integrals and density balance for the recorded bands."""
    weighted_seebeck, scaled_conductivity = [], []
    with mp.workdps(60):
        mass, gap, ef = mp.mpf("1.22"), mp.mpf(1947), mp.mpf(-350)
        kb_over_e = mp.mpf(str(mm.kB)) / mp.mpf(str(mm.e))

        def moment(order, eta):
            return -mp.re(mp.gamma(order + 1) * mp.polylog(order + 1, -mp.exp(eta)))

        for temperature in temperatures:
            t = mp.mpf(str(temperature))

            def balance(mu, *, t=t):
                return (
                    -moment(mp.mpf("0.5"), -mu / t)
                    + mass ** mp.mpf("1.5") * moment(mp.mpf("0.5"), (mu - gap) / t)
                    + mp.mpf(2) / 3 * (-ef / t) ** mp.mpf("1.5")
                )

            mu = mp.findroot(balance, (ef, mp.mpf(0)))
            assert abs(balance(mu)) < mp.mpf("1e-55")
            eta2 = (mu - gap) / t
            sigma1, sigma2 = moment(0, -mu / t), moment(0, eta2) / mass
            mean2 = 2 * moment(1, eta2) / moment(0, eta2)
            s2 = -kb_over_e * (mean2 - eta2)
            weighted_seebeck.append(float(s2 * sigma2 / (sigma1 + sigma2)))
            scaled_conductivity.append(float(sigma2))
    return weighted_seebeck, scaled_conductivity


AWI32_DILUTE_CALLS = [
    case
    for identifier, case in zip(CALL_IDS, CALLS, strict=True)
    if identifier.startswith("03_AWI32_SI-")
    and case[4]["function"]
    in {"dpb_ind_see_calc", "dpb_ind_see_seeOnly_calc", "dpb_ind_elecCond_calc"}
]


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(("example", "mode", "scattering", "source", "call"), AWI32_DILUTE_CALLS)
def test_the_dilute_band_of_awi32_matches_an_independent_calculation(
    example: str, mode: str, scattering: str | None, source: str, call: dict[str, Any]
) -> None:
    """The desktop underflowed the dilute band of 03_AWI32_SI (#105); here it is checked anew."""
    arguments = recorded_arguments(call)
    assert arguments["parameter_see"] == [1.22, 1947, -350]
    assert arguments["degen"] == 1.0
    if "parameter_res" in arguments:
        assert arguments["parameter_res"] == [40000, 1.0, 100, 100, 1000, 1.0]
    actual = replay(mode, scattering, call)
    see2, sigma2 = _awi32_transport_reference(tuple(actual[0]))
    a, _, c, d, f, _ = arguments.get("parameter_res", [40000, 1.0, 100, 100, 1000, 1.0])
    assert c == d  # One crossover for both bands, so band 2 has the same factor as band 1.

    def amplitude(t: float) -> float:
        # A for acPh, F·T for dis. In acPhDis the crossover Θ = (300 K)·C leaves each band the
        # fraction T/(T + Θ) of its acPh conductivity.
        if scattering == "acPh":
            return a
        if scattering == "acPhDis":
            return a * t / (t + 300.0 * c)
        return f * t

    if call["function"] == "dpb_ind_elecCond_calc":
        expected = [s * amplitude(t) for s, t in zip(sigma2, actual[0], strict=True)]
    else:
        expected = see2
    assert_close(actual[2], expected, 1e-10)


def core_arguments(
    function: str, args: list[Any], kwargs: dict[str, Any]
) -> tuple[list[Any], dict[str, Any]]:
    """Turn recorded arguments into what the core takes today."""
    arrays = ARRAY_ARGUMENTS.get(function, 0)
    converted = [np.array(value) if index < arrays else value for index, value in enumerate(args)]
    # The desktop also passed print_info, which the core no longer has.
    converted = converted[: POSITIONAL_ARGUMENTS.get(function)]
    return converted, {name: value for name, value in kwargs.items() if name != "print_info"}


def invoke_core(function: str, args: list[Any], kwargs: dict[str, Any]) -> Any:
    return getattr(fit_module.PB_fit(), function)(*args, **kwargs)


CURVE_KINDS: dict[str, CurveKind] = {
    "spb_see_calc": "measured",
    "spb_see_res_calc": "measured",
    "spb_see_res_hall_calc": "measured",
    "dpb_see_calc": "measured",
    "dpb_see_res_calc": "measured",
    "dpb_see_res_hall_calc": "measured",
    "dpb_see_with_scatter_calc": "seebeck",
    "spb_chemPot_calc": "chemical_potential",
    "dpb_chemPot_calc": "chemical_potential",
    "spb_elecCond_calc": "electrical_conductivity",
    "dpb_elecCond_calc": "electrical_conductivity",
    "dpb_ind_see_seeOnly_calc": "seebeck_by_band",
    "dpb_ind_see_calc": "seebeck_by_band",
    "dpb_ind_elecCond_calc": "electrical_conductivity_by_band",
    "dpb_ind_carCon_calc": "carrier_concentration_by_band",
    "dpb_ind_carCon_calc_m1": "carrier_concentration_by_band",
}
SPB_SCATTERING = ("A", "C", "F")
DPB_BANDS = ("m_eff", "band_gap", "fermi_energy")
DPB_SCATTERING = ("A", "B", "C", "D", "F", "G")


# The arguments of the desktop's legacy fits, which the core no longer has, so that a recorded fit
# can still give the inputs of a verified fit.
LEGACY_FIT_ARGUMENTS = {
    "spb_see_fit": (
        "temp_list",
        "see_list",
        "band_mass",
        "initial_fermi_energy",
        "limits_fermi_energy",
    ),
    "dpb_see_fit": ("temp_list", "see_list", "initial_parameter", "limits", "degen"),
    "spb_see_res_fit": (
        "temp_see_list",
        "see_list",
        "temp_res_list",
        "res_list",
        "band_mass",
        "initial_fermi_energy",
        "limits_fermi_energy",
        "initial_parameter_res",
        "limits_res",
        "scatter_type",
    ),
    "dpb_see_res_fit": (
        "temp_see_list",
        "see_list",
        "temp_res_list",
        "res_list",
        "initial_parameter_see",
        "limits_see",
        "initial_parameter_res",
        "limits_res",
        "degen",
        "scatter_type",
        "threshold",
        "max_num_iterations",
    ),
    "dpb_see_res_hall_fit": (
        "temp_see_list",
        "see_list",
        "temp_res_list",
        "res_list",
        "temp_hall_list",
        "hall_list",
        "initial_parameter_see",
        "limits_see",
        "initial_parameter_res",
        "limits_res",
        "initial_mass1",
        "limits_mass1",
        "degen",
        "scatter_type",
        "threshold",
        "max_num_iterations",
    ),
}


def recorded_arguments(call: dict[str, Any]) -> dict[str, Any]:
    """Name a recorded call's arguments from the core's signature, without print_info."""
    args, kwargs = core_arguments(
        call["function"],
        json.loads(json.dumps(call["args"])),
        json.loads(json.dumps(call["kwargs"])),
    )
    if call["function"] in LEGACY_FIT_ARGUMENTS:
        names = LEGACY_FIT_ARGUMENTS[call["function"]]
        return dict(zip(names, args, strict=False)) | kwargs
    function = getattr(fit_module.PB_fit, call["function"])
    return dict(inspect.signature(function).bind(None, *args, **kwargs).arguments)


def named(names: tuple[str, ...], values: list[Any]) -> dict[str, Any]:
    return dict(zip(names, values, strict=True))


def named_bounds(names: tuple[str, ...], limits: list[list[float]]) -> dict[str, Bounds]:
    return {
        name: Bounds(lower, upper)
        for name, lower, upper in zip(names, limits[0], limits[1], strict=True)
    }


def fit_request(fit_mode: str, call: dict[str, Any]) -> FitRequest:
    a = recorded_arguments(call)
    temperature_see = a.get("temp_see_list", a.get("temp_list"))
    measurements: dict[Quantity, Measurement] = {
        "seebeck": Measurement(temperature_see, a.get("see_list"))
    }
    if "res_list" in a:
        measurements["resistivity"] = Measurement(a["temp_res_list"], a["res_list"])
    if "hall_list" in a:
        measurements["hall"] = Measurement(a["temp_hall_list"], a["hall_list"])
    start: dict[str, Any] = {}
    bounds: dict[str, Bounds] = {}
    if "band_mass" in a:
        start["band_mass"] = a["band_mass"]
        start["fermi_energy"] = a["initial_fermi_energy"][0]
        bounds |= named_bounds(("fermi_energy",), a["limits_fermi_energy"])
        if "initial_parameter_res" in a:
            start |= named(SPB_SCATTERING, a["initial_parameter_res"])
            bounds |= named_bounds(SPB_SCATTERING, a["limits_res"])
    else:
        start |= named(DPB_BANDS, a.get("initial_parameter_see", a.get("initial_parameter")))
        bounds |= named_bounds(DPB_BANDS, a.get("limits_see", a.get("limits")))
        if "initial_parameter_res" in a:
            start |= named(DPB_SCATTERING, a["initial_parameter_res"])
            bounds |= named_bounds(DPB_SCATTERING, a["limits_res"])
    if "initial_mass1" in a:
        start["m1"] = a["initial_mass1"]
        bounds |= named_bounds(("m1",), a["limits_mass1"])
    if "max_num_iterations" in a:
        described = default_registry.get("dpb").describe().fit_mode(fit_mode)
        assert a["max_num_iterations"] == described.max_iterations
    return FitRequest(
        fit_mode,
        measurements,
        start,
        bounds,
        a.get("scatter_type"),
        band_2_degeneracy=a.get("degen", 1.0),
    )


def curve_request(fit_mode: str, scattering: str | None, call: dict[str, Any]) -> CurveRequest:
    a = recorded_arguments(call)
    parameters: dict[str, Any] = {}
    if "band_mass" in a:
        parameters["band_mass"] = a["band_mass"]
        parameters["fermi_energy"] = a["fermi_energy"]
    if "parameter_see" in a:
        parameters |= named(DPB_BANDS, a["parameter_see"])
    if "parameter_res" in a:
        names = SPB_SCATTERING if fit_mode.startswith("spb") else DPB_SCATTERING
        parameters |= named(names, a["parameter_res"])
    if "band_mass1" in a or "m1" in a:
        parameters["m1"] = a.get("band_mass1", a.get("m1"))
    kind = CURVE_KINDS[call["function"]]
    if scattering == "acPhDis" and kind in SCATTERING_FREE_KINDS and "parameter_res" not in a:
        ratios = INERT_MIXED_RATIOS if fit_mode.startswith("dpb") else {"C": 1.0}
        parameters |= ratios
    return CurveRequest(
        fit_mode,
        parameters,
        a["Tmin"],
        a["Tmax"],
        a["Tnumb"],
        a.get("scatter_type", scattering),
        kind,
        band_2_degeneracy=a.get("degen", 1.0),
    )


def replay(mode: str, scattering: str | None, call: dict[str, Any]) -> Any:
    """Run a recorded desktop call through the model interface, and return it in recorded order."""
    function = call["function"]
    if function == "get_parabolic_band":
        return list(parabolic_band(*call["args"]))
    fit_mode = "dpb_s_rho_rh" if mode == "d1" else mode
    model = default_registry.get(fit_mode.partition("_")[0])
    curve = model._calculate_with_bipolar(curve_request(fit_mode, scattering, call))
    curves = dict(curve.curves)
    # The desktop has none of the web's comparison curves.
    return [
        curve.temperature_k,
        *(values for name, values in curves.items() if name not in REFERENCE_CURVES),
    ]


def flat(value: Any) -> Iterator[float]:
    if isinstance(value, list | tuple):
        for item in value:
            yield from flat(item)
    elif hasattr(value, "tolist"):
        yield from flat(value.tolist())
    else:
        yield float(value)


def assert_close(actual: Any, expected: Any, tolerance: float) -> None:
    got, recorded = list(flat(actual)), list(flat(expected))
    assert len(got) == len(recorded)
    for index, (x, y) in enumerate(zip(got, recorded, strict=True)):
        if math.isfinite(y):
            assert abs(x - y) <= tolerance * abs(y), f"value {index}: {x} vs {y}"
        else:
            assert x == y or (math.isnan(x) and math.isnan(y)), f"value {index}: {x} vs {y}"


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(
    ("example", "mode", "scattering", "source", "call"),
    CURVE_CALLS,
    ids=[i for i, case in zip(CALL_IDS, CALLS, strict=True) if case in CURVE_CALLS],
)
def test_replay_matches_current_expectations(
    example: str, mode: str, scattering: str | None, source: str, call: dict[str, Any]
) -> None:
    identifier = f"{example}-{mode}-{scattering}-{source}-{call['function']}"
    expected = expected_replay(identifier, call)
    if "error_type" in expected:
        with pytest.raises(ValueError) as caught:
            replay(mode, scattering, call)
        assert type(caught.value).__name__ == expected["error_type"]
        assert str(caught.value) == expected["error"]
    else:
        assert_close(replay(mode, scattering, call), expected["result"], CURVE_TOLERANCE)


MIXED_DENSITY_CALLS = [
    case
    for case in CALLS
    if case[2] == "acPhDis" and CURVE_KINDS.get(case[4]["function"]) in SCATTERING_FREE_KINDS
]


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize(
    ("example", "mode", "scattering", "source", "call"),
    [case for case in CALLS if case in MIXED_DENSITY_CALLS],
    ids=[i for i, case in zip(CALL_IDS, CALLS, strict=True) if case in MIXED_DENSITY_CALLS],
)
def test_acphdis_density_curves_do_not_depend_on_the_supplied_ratios(
    example: str, mode: str, scattering: str, source: str, call: dict[str, Any]
) -> None:
    request = curve_request(mode, scattering, call)
    supplied = INERT_MIXED_RATIOS.keys() & request.parameters.keys()
    assert supplied == ({"C", "D"} if mode.startswith("dpb") else {"C"})
    model = default_registry.get(mode.partition("_")[0])
    base = model.calculate(request)
    # A crossover far above the range in band 1, and pure acoustic phonons in band 2.
    other = {"C": 7.5, "D": 0.0}
    changed = model.calculate(
        replace(request, parameters=request.parameters | {n: other[n] for n in supplied})
    )
    assert base.curves.keys() == changed.curves.keys()
    for name, values in base.curves.items():
        np.testing.assert_array_equal(values, changed.curves[name])


def same_value(first: Any, second: Any) -> bool:
    if isinstance(first, np.ndarray):
        return isinstance(second, np.ndarray) and np.array_equal(first, second)
    if isinstance(first, list | tuple):
        return (
            type(first) is type(second)
            and len(first) == len(second)
            and all(same_value(x, y) for x, y in zip(first, second, strict=True))
        )
    return bool(first == second)


def calls_with_distinct_inputs() -> list[dict[str, Any]]:
    distinct = {
        json.dumps([call["function"], call["args"], call["kwargs"]]): call
        for *_, call in CURVE_CALLS
    }
    return list(distinct.values())


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("call", calls_with_distinct_inputs(), ids=lambda call: call["function"])
def test_recorded_calls_leave_their_inputs_unchanged(call: dict[str, Any]) -> None:
    recorded_args, recorded_kwargs = copy.deepcopy(call["args"]), copy.deepcopy(call["kwargs"])
    args, kwargs = core_arguments(call["function"], recorded_args, recorded_kwargs)
    args_before, kwargs_before = copy.deepcopy(args), copy.deepcopy(kwargs)
    # Branch-constrained fits can also exhaust their existing evaluation budget.
    with contextlib.suppress(ValueError, RuntimeError):
        invoke_core(call["function"], args, kwargs)
    assert same_value(args, args_before)
    assert same_value(kwargs, kwargs_before)


def first_call(document: dict[str, Any], function: str) -> dict[str, Any]:
    calls = (call for run in document["runs"] for call in run["calls"])
    return next(call for call in calls if call["function"] == function and "error" not in call)


def count_function_entries(node: Any) -> int:
    """Count recorded calls by another route, so a new fixture section cannot be missed."""
    if isinstance(node, dict):
        return int("function" in node) + sum(count_function_entries(v) for v in node.values())
    if isinstance(node, list):
        return sum(count_function_entries(item) for item in node)
    return 0


def test_every_recorded_call_is_replayed() -> None:
    documents = [json.loads((GOLDEN / f"{name}.json").read_text("utf-8")) for name in EXAMPLES]
    assert len(CALLS) == sum(count_function_entries(document) for document in documents)


def test_coverage_of_public_methods_is_as_documented() -> None:
    public = {
        name
        for name in dir(fit_module.PB_fit)
        if not name.startswith("_") and callable(getattr(fit_module.PB_fit, name))
    }
    called = {call["function"] for *_, call in CALLS}
    assert public - called == NOT_COVERED


@pytest.mark.parametrize(
    ("scattering", "weight", "seebeck_error", "resistivity_error"),
    [("acPh", "B", 0.62177987, 0.65655133), ("dis", "G", 0.63558706, 0.74498806)],
)
def test_verified_sip_reports_an_unfinished_fit_and_large_errors(
    scattering: str, weight: str, seebeck_error: float, resistivity_error: float
) -> None:
    # Si:P is outside DPB. Before D33 the fit escaped by collapsing band 2 (m_eff below 1e-5,
    # converged with S error 0.18 and ρ error 0.86); the legacy branch floor |R| ≥ 0.001 keeps
    # band 2 physical, and the fit runs out of evaluations against the gap and band-weight bounds,
    # with large errors in both quantities. A poor fit is the valid result for this sample.
    identifier = f"02_SiP-dpb_s_rho-{scattering}-thread-dpb_see_res_fit"
    call = CALLS[CALL_IDS.index(identifier)][-1]
    request = replace(fit_request("dpb_s_rho", call), algorithm="verified-sequential-v2")

    result = default_registry.get("dpb").fit(request)

    assert result.status == "iteration_limit"
    assert result.diagnostics is not None
    assert "collapsed_m_eff" not in result.known_issues
    assert abs(result.parameters["m_eff"]) >= fit_module.LEGACY_MASS_RATIO_FLOOR
    assert result.diagnostics.termination == "evaluation_budget"
    assert set(result.at_bounds) == {"band_gap", weight}
    residuals = result.diagnostics.residuals
    assert residuals["seebeck"].relative_l2 == pytest.approx(seebeck_error, abs=5e-5)
    assert residuals["resistivity"].relative_l2 == pytest.approx(resistivity_error, abs=5e-5)
    for name, bound in request.bounds.items():
        assert bound.lower <= result.parameters[name] <= bound.upper

import numpy as np
import pytest
from seeband_core.explicit_transport import explicit_curves
from seeband_core.model_interface import Bounds, ExplicitBands, Measurement
from seeband_core.strict_ladder import fit_b_from_rho, fit_ladder
from seeband_core.strict_refine import Candidate, SearchSettings
from seeband_core.structure_view import build_structure_view

MU = ExplicitBands("vb_cb", uses_chemical_potential=True)
START = {"band_offset_k": 900.0, "mass_ratio": 1.0, "mu_300_k": -100.0, "m1": 1.0, "B": 1.0}
T = np.linspace(100.0, 600.0, 11)
SETTINGS = SearchSettings(b_starts=False, evaluations=20_000)


def _data(truth, hall=True):
    c = explicit_curves(MU, "dpb_s_rho_rh", truth, T, "acPh", 1.0, 1.0)
    out = {
        "seebeck": Measurement(T, c["seebeck_v_per_k"]),
        "resistivity": Measurement(T, c["resistivity_ohm_m"]),
    }
    if hall:
        out["hall"] = Measurement(T, c["hall_m3_per_c"])
    return out


TWO = {
    "band_offset_k": 1200.0,
    "mass_ratio": 2.0,
    "mu_300_k": -150.0,
    "m1": 1.3,
    "B": 1.0,
    "A": 30.0,
}
ONE = {**TWO, "band_offset_k": 20000.0}


def test_band_two_is_kept_where_the_data_need_it():
    view = build_structure_view(_data(TWO), MU, "acPh", START)
    fit = fit_ladder(view, [Candidate("near", TWO)], SETTINGS)
    assert fit.band_two.kept and fit.band_two.q_one > fit.band_two.threshold
    assert fit.fit.result.values["band_offset_k"] == pytest.approx(1200.0, rel=1e-3)


def test_one_band_data_drop_band_two():
    view = build_structure_view(_data(ONE), MU, "acPh", START)
    fit = fit_ladder(view, [Candidate("near", TWO)], SETTINGS)
    assert not fit.band_two.kept and fit.band_two.reason == "band 2 not needed by S and R_H"
    assert fit.fit.result.values["band_offset_k"] == pytest.approx(2.0 * 11604.518, rel=1e-3)


def test_a_band_two_held_by_the_request_is_not_tested():
    view = build_structure_view(
        _data(TWO), MU, "acPh", START | {"band_offset_k": 1200.0}, held=frozenset({"band_offset_k"})
    )
    fit = fit_ladder(view, [Candidate("near", TWO)], SETTINGS)
    assert fit.band_two.kept and fit.band_two.reason == "band 2 held by the request"


def test_b_from_rho_converges_on_pure_acph_data():
    truth = {**TWO, "B": 2.0}
    data = _data(truth)
    view = build_structure_view(data, MU, "acPh", START, held=frozenset({"B"}))
    out = fit_b_from_rho(
        view,
        [Candidate("near", truth | {"B": 1.0})],
        data["resistivity"],
        a_bounds=Bounds(1e-6, 1e9),
        settings=SETTINGS,
    )
    assert out.outcome == "converged" and len(out.rounds) <= 30
    assert out.b == pytest.approx(2.0, rel=0.02)
    assert out.ladder.band_two.kept


def test_b_from_rho_reports_the_b_of_its_structure_and_stops_on_a_cycle(monkeypatch):
    import seeband_core.strict_ladder as ladder

    data = _data(TWO)
    view = build_structure_view(data, MU, "acPh", START, held=frozenset({"B"}))
    flips = iter([0.1, 10.0, 0.1, 10.0])
    real = ladder._b_from_rho
    monkeypatch.setattr(ladder, "_b_from_rho", lambda *a: (next(flips), real(*a)[1]))
    out = ladder.fit_b_from_rho(
        view,
        [Candidate("near", TWO)],
        data["resistivity"],
        a_bounds=Bounds(1e-6, 1e9),
        settings=SETTINGS,
    )
    assert out.outcome == "oscillates"
    assert [r.b for r in out.rounds] == [1.0, 0.1, 10.0]
    assert out.b == out.rounds[-1].b == 10.0

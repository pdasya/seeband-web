import math

import pytest
from seeband_core.dos_mass import all_valley_dos_mass_me, derived_masses


def test_one_valley_keeps_the_mass_and_its_size() -> None:
    assert all_valley_dos_mass_me(1.4, 1) == pytest.approx(1.4)
    assert all_valley_dos_mass_me(-1.4, 1) == pytest.approx(1.4)


def test_n_valleys_scale_by_n_to_two_thirds() -> None:
    # Eight valleys: 8^(2/3) = 4 exactly.
    assert all_valley_dos_mass_me(0.5, 8) == pytest.approx(2.0, rel=1e-15)
    assert all_valley_dos_mass_me(1.0, 6) == pytest.approx(6 ** (2 / 3))


@pytest.mark.parametrize("name", ["m1", "b1.mass_me"])
def test_derived_from_the_band_1_mass(name: str) -> None:
    assert derived_masses({name: 1.0, "fermi_energy": 0.1}, 8) == {
        "dos_mass_1_me": pytest.approx(4.0)
    }


@pytest.mark.parametrize(
    ("parameters", "valleys"),
    [
        ({"m1": 1.0}, None),
        ({"m1": 1.0}, 0),
        ({"m1": None}, 2),
        ({"m1": math.inf}, 2),
        ({"band_mass": 1.0}, 2),
    ],
)
def test_nothing_without_a_mass_or_a_valley_count(
    parameters: dict[str, float | None], valleys: float | None
) -> None:
    assert derived_masses(parameters, valleys) == {}

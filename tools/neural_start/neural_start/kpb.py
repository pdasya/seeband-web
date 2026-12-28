"""Draw and simulate Kane + parabolic (KPB) structures for the neural start, as for DPB.

One band is a Kane band (Lin and Liu 2022 dispersion, gap E_K), the other parabolic, in either
order and of either type. E_K is held from the literature in the app by default, so the net takes
it as a condition, never as a target. Scattering is acoustic phonons only, with or without grain
boundaries, as the core allows for a Kane band.

The curves come from `composition_curves`, the function the KPB fit evaluates, and E_F(0) from
inverting `zero_temperature_excess`, so a structure here is one the app can hold. The excess is
drawn as in DPB (fill classes of |D~| = |D|/m1^1.5): S does not see m1 at fixed D~ for a Kane band
either, because E_K is an energy and the density of states scales as m^1.5 at any filling.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from seeband_core.grain_boundary import GB_BARRIER, GB_RATIO
from seeband_core.kane_model import GAP_BOUNDS
from seeband_core.kane_parabolic_model import describe_kane_parabolic
from seeband_core.model_interface import Bounds

from neural_start.composition_gen import (
    FILL_NAMES,
    OFFSET_CLASSES,
    Drawn,
    draw_density,
    draw_offset,
    fermi_energy_for,
    gb_parameters,
    labels,
    record,
    simulate_window,
)
from neural_start.priors import VALLEYS, _log_uniform, draw_window

__all__ = ["fermi_energy_for", "labels", "simulate_window"]

# Band 1 type, band 2 type. "vb_cb" has the gap Δ = E₂ − E₁; "cb_vb" has the gap −Δ.
CONFIGURATIONS = ("vb_cb", "cb_vb", "vb_vb", "cb_cb")
CONFIGURATION_WEIGHTS = (0.25, 0.25, 0.25, 0.25)
TYPES = {"vb_cb": ("vb", "cb"), "cb_vb": ("cb", "vb"), "vb_vb": ("vb", "vb"), "cb_cb": ("cb", "cb")}
KANE_FIRST_SHARE = 0.5
SCATTERING = ("acPh", "acPhGB")
SCATTERING_WEIGHTS = (0.7, 0.3)
MODES = ("kpb_s", "kpb_s_rho", "kpb_s_rho_rh")
MODE_WEIGHTS = (0.15, 0.45, 0.40)
# Kane gaps of the materials the model is for (PbTe, PbSe, PbS, SnTe, Bi₂Te₃, InSb, HgCdTe) span
# about 0.03 to 0.5 eV at their working temperatures; wider gaps barely bend the band.
KANE_GAP_EV = (0.02, 1.5)
QUANTITIES = {
    "kpb_s": ("seebeck",),
    "kpb_s_rho": ("seebeck", "resistivity"),
    "kpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
}


@dataclass
class KpbStructure(Drawn):
    configuration: str = "vb_cb"
    kane_first: bool = True
    offset_class: str = ""
    fill_class: str = ""

    @property
    def kane_gap_ev(self) -> float:
        return max(self.kane_gaps_ev)

    def app_parameters(self) -> dict[str, float]:
        """The structure as the KPB fit's parameters (names of `kane_parabolic_model`)."""
        out = {
            "fermi_energy": self.fermi_energy_k,
            "b2.edge_offset_k": self.offsets_k[1],
            "b1.mass_me": self.m1,
            "b2.mass_ratio": self.ratios[1],
            "kane_gap_ev": self.kane_gap_ev,
        }
        if self.mode != "kpb_s":
            out |= {"A": self.amplitude, "b2.weight": self.weights[1]}
            if self.scattering == "acPhGB":
                out |= {GB_RATIO: self.gb_ratio, GB_BARRIER: self.gb_barrier_k}
        return out


def mode_bounds(mode: str, scattering: str) -> dict[str, Bounds]:
    description = describe_kane_parabolic()
    fit_mode = next(m for m in description.fit_modes if m.id == mode)
    bounds = {p.name: p.fit_bounds for p in fit_mode.parameters if p.fit_bounds is not None}
    for law, overrides in fit_mode.parameter_overrides or ():
        if law == scattering:
            for p in overrides:
                if p.fit_bounds is not None:
                    bounds[p.name] = p.fit_bounds
    return bounds


def draw_structure(rng: np.random.Generator) -> KpbStructure:
    configuration = str(rng.choice(CONFIGURATIONS, p=np.array(CONFIGURATION_WEIGHTS)))
    types = TYPES[configuration]
    kane_first = bool(rng.random() < KANE_FIRST_SHARE)
    n1 = int(rng.choice(VALLEYS))
    n2 = int(rng.choice(VALLEYS))
    m1 = _log_uniform(rng, 0.02, 5.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 50.0)
    mass_ratio = (
        _log_uniform(rng, 0.05, 20.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 100.0)
    )
    offset_k, offset_class = draw_offset(rng, *types)
    density, fill_class = draw_density(rng, types, m1)
    gap = _log_uniform(rng, *KANE_GAP_EV)
    scattering = str(rng.choice(SCATTERING, p=np.array(SCATTERING_WEIGHTS)))
    mode = str(rng.choice(MODES, p=np.array(MODE_WEIGHTS)))
    if mode == "kpb_s":
        scattering = scattering.removesuffix("GB")
    amplitude, weight, gb_ratio, gb_barrier = 1.0, 1.0, 0.0, 0.0
    if mode != "kpb_s":
        bounds = mode_bounds(mode, scattering)
        a, b = bounds["A"], bounds["b2.weight"]
        amplitude = _log_uniform(rng, max(1e2, a.lower), min(1e6, a.upper))
        weight = _log_uniform(rng, max(0.1, b.lower), min(10.0, b.upper))
        if scattering == "acPhGB":
            gb_ratio, gb_barrier = gb_parameters(rng, bounds)
    windows = [draw_window(rng, QUANTITIES[mode]) for _ in range(int(rng.integers(2, 5)))]
    return KpbStructure(
        types=types,
        valleys=(n1, n2),
        offsets_k=(0.0, offset_k),
        ratios=(1.0, mass_ratio),
        weights=(1.0, weight),
        crossovers=(0.0, 0.0),
        kane_gaps_ev=(gap, 0.0) if kane_first else (0.0, gap),
        m1=m1,
        density=density,
        scattering=scattering,
        mode=mode,
        amplitude=amplitude,
        gb_ratio=gb_ratio,
        gb_barrier_k=gb_barrier,
        windows=windows,
        configuration=configuration,
        kane_first=kane_first,
        offset_class=offset_class,
        fill_class=fill_class,
    )


def check_bounds(structure: Drawn) -> str:
    """'' if every drawn value is inside the app's fit bounds, else why not."""
    assert isinstance(structure, KpbStructure)
    bounds = mode_bounds(structure.mode, structure.scattering)
    values = structure.app_parameters()
    for name in ("fermi_energy", "b2.edge_offset_k", "b2.mass_ratio"):
        b = bounds.get(name)
        if b is not None and not b.lower <= values[name] <= b.upper:
            return f"{name} outside the fit bounds"
    if not GAP_BOUNDS.lower <= structure.kane_gap_ev <= GAP_BOUNDS.upper:
        return "kane_gap_ev outside the fit bounds"
    return ""


def _row(index: int, s: KpbStructure) -> dict[str, float]:
    rho = s.mode != "kpb_s"
    gb = rho and s.scattering == "acPhGB"
    return {
        "index": index,
        "configuration": CONFIGURATIONS.index(s.configuration),
        "kane_first": int(s.kane_first),
        "n1": s.valleys[0],
        "n2": s.valleys[1],
        "m1": s.m1,
        "mass_ratio": s.ratios[1],
        "offset_k": s.offsets_k[1],
        "offset_class": OFFSET_CLASSES.index(s.offset_class),
        "fill_class": FILL_NAMES.index(s.fill_class),
        "density_per_m3": s.density,
        "kane_gap_ev": s.kane_gap_ev,
        "scattering": SCATTERING.index(s.scattering),
        "mode": MODES.index(s.mode),
        "A": s.amplitude if rho else np.nan,
        "b2.weight": s.weights[1] if rho else np.nan,
        GB_RATIO: s.gb_ratio if gb else np.nan,
        GB_BARRIER: s.gb_barrier_k if gb else np.nan,
    }


def generate_one(seed: int, index: int, slope: bool = False):
    """One KPB structure, in the record `generate.write_shard` stores."""
    from neural_start.generate import structure_rng

    s = draw_structure(structure_rng(seed, index))
    return record(index, s, _row(index, s), check_bounds)


CODES = {
    "configuration": CONFIGURATIONS,
    "offset_class": OFFSET_CLASSES,
    "fill_class": FILL_NAMES,
    "scattering": SCATTERING,
    "mode": MODES,
}

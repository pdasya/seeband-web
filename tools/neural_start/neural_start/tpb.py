"""Draw triple parabolic band (TPB) structures for the neural start, as for DPB and KPB.

Three parabolic bands of any types; band 1 is the reference (edge 0, mass m1, weight 1). Bands 2
and 3 are each placed against band 1 as DPB places band 2 (`composition_gen.draw_offset`), with
their own mass ratio, weight b and, for acPhDis, crossover ratio τ_ac/τ_dis at 300 K. Every law of
the TPB fit is drawn; grain boundaries only where ρ is fitted, as the app allows. Bands 2 and 3
are interchangeable in the model, so the table keeps band 2 the shallower one (closer to band 1's
edge in its own direction) to give the net one answer per structure.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from seeband_core.grain_boundary import GB_BARRIER, GB_RATIO, has_grain_boundary
from seeband_core.model_interface import Bounds
from seeband_core.three_band_model import describe_three_bands

from neural_start.composition_gen import (
    FILL_NAMES,
    OFFSET_CLASSES,
    SIGN,
    ConfigurationError,
    Drawn,
    draw_density,
    draw_offset,
    gb_parameters,
    record,
)
from neural_start.priors import VALLEYS, _log_uniform, draw_window

TYPE_SETS = tuple((a, b, c) for a in ("vb", "cb") for b in ("vb", "cb") for c in ("vb", "cb"))
CONFIGURATIONS = tuple("_".join(t) for t in TYPE_SETS)
# One type in 40 % of structures, as in DPB's half of same-type pairs, the rest mixed.
CONFIGURATION_WEIGHTS = tuple(0.2 if len(set(t)) == 1 else 0.1 for t in TYPE_SETS)
SCATTERING = ("acPh", "dis", "acPhDis", "ionized", "acPhGB", "disGB", "acPhDisGB")
SCATTERING_WEIGHTS = (0.30, 0.10, 0.15, 0.20, 0.10, 0.05, 0.10)
MODES = ("tpb_s", "tpb_s_rho", "tpb_s_rho_rh")
MODE_WEIGHTS = (0.15, 0.45, 0.40)
IONIZED_LOG_SPREAD = 0.5
IONIZED_TRIES = 1000
QUANTITIES = {
    "tpb_s": ("seebeck",),
    "tpb_s_rho": ("seebeck", "resistivity"),
    "tpb_s_rho_rh": ("seebeck", "resistivity", "hall"),
}


@dataclass
class TpbStructure(Drawn):
    configuration: str = "vb_vb_vb"
    offset_classes: tuple[str, ...] = ("", "", "")
    fill_class: str = ""

    def app_parameters(self) -> dict[str, float]:
        out = {"fermi_energy": self.fermi_energy_k, "b1.mass_me": self.m1}
        for k in (1, 2):
            out[f"b{k + 1}.edge_offset_k"] = self.offsets_k[k]
            out[f"b{k + 1}.mass_ratio"] = self.ratios[k]
        if self.mode != "tpb_s":
            out["F" if self.scattering in ("dis", "disGB") else "A"] = self.amplitude
            for k in (1, 2):
                out[f"b{k + 1}.weight"] = self.weights[k]
            if "Dis" in self.scattering:
                for k in range(3):
                    out[f"b{k + 1}.crossover_ratio"] = self.crossovers[k]
            if has_grain_boundary(self.scattering):
                out |= {GB_RATIO: self.gb_ratio, GB_BARRIER: self.gb_barrier_k}
        return out


def mode_bounds(mode: str, scattering: str) -> dict[str, Bounds]:
    fit_mode = next(m for m in describe_three_bands().fit_modes if m.id == mode)
    bounds = {p.name: p.fit_bounds for p in fit_mode.parameters if p.fit_bounds is not None}
    for law, overrides in fit_mode.parameter_overrides or ():
        if law == scattering:
            for p in overrides:
                if p.fit_bounds is not None:
                    bounds[p.name] = p.fit_bounds
    return bounds


def _depth(first: str, offset_k: float) -> float:
    """How far band k lies from band 1's edge into band 1's own direction (deeper: larger)."""
    return SIGN[first] * offset_k


def _mass_ratio(rng: np.random.Generator) -> float:
    return _log_uniform(rng, 0.05, 20.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 100.0)


def _ionized_band(
    rng: np.random.Generator, ratio: float, spread: float, bounds: Bounds
) -> tuple[float, float]:
    """Mass ratio M and weight b = M²·e^spread (equal impurities in isotropic valleys), both drawn
    again until b is inside the site's bounds: clipping b would pile it up on them and break b ∝ M².
    With b in 0.1–10 the mass ratios of these structures stay near 0.2–5."""
    for _ in range(IONIZED_TRIES):
        weight = ratio**2 * float(np.exp(spread))
        if bounds.lower <= weight <= bounds.upper:
            return ratio, weight
        ratio, spread = _mass_ratio(rng), float(rng.normal(0.0, IONIZED_LOG_SPREAD))
    raise ConfigurationError(f"no weight inside its bounds in {IONIZED_TRIES} draws")


def draw_structure(rng: np.random.Generator) -> TpbStructure:
    configuration = str(rng.choice(CONFIGURATIONS, p=np.array(CONFIGURATION_WEIGHTS)))
    types = TYPE_SETS[CONFIGURATIONS.index(configuration)]
    valleys = tuple(int(rng.choice(VALLEYS)) for _ in range(3))
    m1 = _log_uniform(rng, 0.05, 10.0) if rng.random() < 0.95 else _log_uniform(rng, 0.01, 100.0)
    ratios = [1.0, _mass_ratio(rng), _mass_ratio(rng)]
    # Its own stream: a redraw leaves every other draw of the structure as it was.
    redraws = rng.spawn(1)[0]
    drawn = [draw_offset(rng, types[0], types[k]) for k in (1, 2)]
    density, fill_class = draw_density(rng, types, m1)
    scattering = str(rng.choice(SCATTERING, p=np.array(SCATTERING_WEIGHTS)))
    mode = str(rng.choice(MODES, p=np.array(MODE_WEIGHTS)))
    if mode == "tpb_s" and has_grain_boundary(scattering):
        scattering = scattering.removesuffix("GB")
    amplitude, weights, crossovers = 1.0, [1.0, 1.0, 1.0], [0.0, 0.0, 0.0]
    gb_ratio = gb_barrier = 0.0
    if "Dis" in scattering:
        crossovers = [1.0, 1.0, 1.0]
    if mode != "tpb_s":
        bounds = mode_bounds(mode, scattering)
        name = "F" if scattering in ("dis", "disGB") else "A"
        a = bounds[name]
        low, high = (1e2, 1e6) if name == "A" else (0.1, 1e3)
        amplitude = _log_uniform(rng, max(low, a.lower), min(high, a.upper))
        for k in (1, 2):
            b = bounds[f"b{k + 1}.weight"]
            if scattering == "ionized":
                spread = float(rng.normal(0.0, IONIZED_LOG_SPREAD))
                ratios[k], weights[k] = _ionized_band(redraws, ratios[k], spread, b)
            else:
                weights[k] = _log_uniform(rng, max(0.1, b.lower), min(10.0, b.upper))
        if "Dis" in scattering:
            crossovers = [_log_uniform(rng, 0.03, 10.0) for _ in range(3)]
        if has_grain_boundary(scattering):
            gb_ratio, gb_barrier = gb_parameters(rng, bounds)
    windows = [draw_window(rng, QUANTITIES[mode]) for _ in range(int(rng.integers(2, 5)))]
    order = (1, 2) if _depth(types[0], drawn[0][0]) <= _depth(types[0], drawn[1][0]) else (2, 1)
    if types[order[0]] != types[order[1]] and order == (2, 1):
        order = (1, 2)  # bands of other types are told apart by type: keep the drawn order

    def pick(values: list | tuple) -> tuple:
        return (values[0], values[order[0]], values[order[1]])

    offsets = (0.0, drawn[0][0], drawn[1][0])
    classes = ("", drawn[0][1], drawn[1][1])
    return TpbStructure(
        types=pick(types),
        valleys=pick(valleys),
        offsets_k=pick(offsets),
        ratios=pick(ratios),
        weights=pick(weights),
        crossovers=pick(crossovers),
        kane_gaps_ev=(0.0, 0.0, 0.0),
        m1=m1,
        density=density,
        scattering=scattering,
        mode=mode,
        amplitude=amplitude,
        gb_ratio=gb_ratio,
        gb_barrier_k=gb_barrier,
        windows=windows,
        configuration="_".join(pick(types)),
        offset_classes=pick(classes),
        fill_class=fill_class,
    )


def check_bounds(structure: Drawn) -> str:
    assert isinstance(structure, TpbStructure)
    bounds = mode_bounds(structure.mode, structure.scattering)
    for name, value in structure.app_parameters().items():
        b = bounds.get(name)
        if b is not None and not b.lower <= value <= b.upper:
            return f"{name} outside the fit bounds"
    return ""


def _row(index: int, s: TpbStructure) -> dict[str, float]:
    rho = s.mode != "tpb_s"
    dis = rho and "Dis" in s.scattering
    gb = rho and has_grain_boundary(s.scattering)
    row: dict[str, float] = {
        "index": index,
        "configuration": CONFIGURATIONS.index(s.configuration),
        "m1": s.m1,
        "fill_class": FILL_NAMES.index(s.fill_class),
        "density_per_m3": s.density,
        "scattering": SCATTERING.index(s.scattering),
        "mode": MODES.index(s.mode),
        "amplitude": s.amplitude if rho else np.nan,
        GB_RATIO: s.gb_ratio if gb else np.nan,
        GB_BARRIER: s.gb_barrier_k if gb else np.nan,
    }
    for k in range(3):
        row[f"n{k + 1}"] = s.valleys[k]
        row[f"b{k + 1}.crossover_ratio"] = s.crossovers[k] if dis else np.nan
    for k in (1, 2):
        row[f"b{k + 1}.edge_offset_k"] = s.offsets_k[k]
        row[f"b{k + 1}.mass_ratio"] = s.ratios[k]
        row[f"b{k + 1}.weight"] = s.weights[k] if rho else np.nan
        row[f"b{k + 1}.offset_class"] = OFFSET_CLASSES.index(s.offset_classes[k])
    return row


def generate_one(seed: int, index: int, slope: bool = False):
    """One TPB structure, in the record `generate.write_shard` stores."""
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

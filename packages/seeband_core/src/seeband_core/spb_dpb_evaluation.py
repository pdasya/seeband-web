"""SPB and DPB curves at the measured temperatures, the kernel every SPB/DPB fit evaluates.

`evaluate_quantity` gives one quantity from the unchanged physical kernels (`math_module`,
ionized transport, grain boundaries, explicit bands), with exact reuse of μ(T) roots through
`CheckedRootProvider`; `evaluate` checks a built-in mode and gives each quantity it asks for.
"""

from collections import OrderedDict
from collections.abc import Mapping
from typing import TypedDict

import numpy as np

from seeband_core import band_filling, grain_boundary
from seeband_core import math_module as mm
from seeband_core.explicit_transport import explicit_curves
from seeband_core.fit_quality import CURVE_NAMES
from seeband_core.model_descriptions import explicit_mode_description, load_desktop_descriptions
from seeband_core.model_interface import ExplicitBands, Quantity
from seeband_core.transport import ionized_transport

# Physical floors on a one-branch SPB fit (D33, D35): the smallest single-band mass a
# parabolic band takes, in mₑ, and a 0 K Fermi energy of 0.1 K, about 10¹⁴ cm⁻³ at 1 mₑ. Each keeps
# the branch interval positive, so the fit engine searches it on a log coordinate.
SPB_MASS_FLOOR_ME = 0.01
SPB_FERMI_ENERGY_FLOOR_K = 0.1


class NonFiniteModelError(ValueError):
    """A trial gave non-finite predictions, as near a vanishing band mass. A fit rejects that
    trial like a point outside the density domain; a single evaluation still raises."""


class _RootArguments(TypedDict, total=False):
    potentials: np.ndarray


class CheckedRootProvider:
    """Fit-local exact reuse of successful μ(T) roots, never of failures.

    At most 32 arrays of 10000 points; keys and roots together use about 5 MB.
    Scalar types, signed zero, temperature dtype and iteration order stay distinct.
    """

    def __init__(self) -> None:
        self._roots: OrderedDict[tuple[object, ...], np.ndarray] = OrderedDict()

    def __call__(
        self,
        model: str,
        t: np.ndarray,
        mass: float,
        ef: float,
        gap: float | None = None,
        degen: float = 1.0,
    ) -> np.ndarray:
        def solve() -> np.ndarray:
            if model == "spb":
                return mm.spb_chemPot_vs_temp(t, mass, ef)
            assert gap is not None
            return mm.dpb_chemPot_vs_temp(t, gap, mass, ef, degen)

        if t.size > 10000:
            return solve()
        scalars = tuple(
            (type(value), np.asarray(value).dtype.str, np.asarray(value).tobytes())
            for value in (mass, ef, gap, degen)
            if value is not None
        )
        key = (model, t.shape, t.dtype.str, t.tobytes(), scalars)
        if key not in self._roots:
            # Copies keep a two-band root's certified μ − E_g, which `.copy()` drops (#264).
            roots = mm.copy_potentials(solve())
            roots.setflags(write=False)
            self._roots[key] = roots
            if len(self._roots) > 32:
                self._roots.popitem(last=False)
        self._roots.move_to_end(key)
        return mm.copy_potentials(self._roots[key])


def evaluate_quantity(  # noqa: C901, PLR0912, PLR0915 - the transport kernel of every fit; splitting it would reorder floating-point steps
    q: Quantity,
    t: np.ndarray,
    p: Mapping[str, float],
    fit_mode: str,
    scattering: str | None,
    degen: float,
    check_finite: bool = True,
    root_provider: CheckedRootProvider | None = None,
    *,
    band_1_degeneracy: float = 1.0,
    potentials: np.ndarray | None = None,
    band_2_degeneracy: float = 1.0,
    explicit_bands: ExplicitBands | None = None,
) -> np.ndarray:
    if explicit_bands is not None:
        # The S stage asks for S only, so that sigma and rho cannot fail its trial points.
        # The others need the measured vector, the only one that holds R_H.
        curves = explicit_curves(
            explicit_bands,
            fit_mode,
            p,
            t,
            scattering,
            band_1_degeneracy,
            band_2_degeneracy,
            kind="seebeck" if q == "seebeck" else "measured",
        )
        return curves[CURVE_NAMES[q]]
    if scattering == "ionized":
        if potentials is None and root_provider is not None:
            if fit_mode.startswith("dpb"):
                potentials = root_provider(
                    "dpb", t, p["m_eff"] / degen, p["fermi_energy"], p["band_gap"], degen
                )
            else:
                potentials = root_provider("spb", t, p["band_mass"], p["fermi_energy"])
        out = ionized_transport(
            t, p, fit_mode, degen, potentials=potentials, band_1_degeneracy=band_1_degeneracy
        )[q]
        if check_finite and not np.all(np.isfinite(out)):
            raise NonFiniteModelError("The model gave values that are not finite")
        return out
    dpb = fit_mode.startswith("dpb")
    if grain_boundary.has_grain_boundary(scattering):
        if dpb:
            raise ValueError("Grain boundaries need SPB or explicit DPB bands")
        # One band: the boundary factor g/f changes ρ alone (`grain_boundary`).
        base = grain_boundary.base_scattering(scattering)
        out = evaluate_quantity(
            q,
            t,
            p,
            fit_mode,
            base,
            degen,
            check_finite,
            root_provider,
            band_1_degeneracy=band_1_degeneracy,
            potentials=potentials,
            band_2_degeneracy=band_2_degeneracy,
        )
        if q == "resistivity":
            ratio, barrier = grain_boundary.parameters_of(p)
            crossover = p.get("C", 0.0) if base == "acPhDis" else 0.0
            log_factor = grain_boundary.spb_log_factor(
                np.asarray(t, dtype=float),
                crossover,
                ratio,
                barrier,
                grain_boundary.temperature_power(scattering),
            )
            out = grain_boundary.scale_positive(out, -log_factor)
            if check_finite and not np.all(np.isfinite(out)):
                raise NonFiniteModelError("The model gave values that are not finite")
        return out
    ef = p["fermi_energy"]
    sc = scattering
    a = p.get("F" if sc == "dis" else "A", 1.0)
    b = p.get("G" if sc == "dis" else "B", 1.0)
    c, d = 300.0 * p.get("C", 0.0), 300.0 * p.get("D", 0.0)
    roots: _RootArguments
    with np.errstate(all="ignore"):
        if dpb:
            r, gap = p["m_eff"] / degen, p["band_gap"]
            if potentials is None and root_provider is not None:
                potentials = root_provider("dpb", t, r, ef, gap, degen)
            roots = {} if potentials is None else {"potentials": potentials}
            if q == "seebeck":
                if fit_mode == "dpb_s":
                    out = mm.dpb_see_vs_temp(t, r, gap, ef, degen, **roots)
                elif sc == "acPhDis":
                    out = mm.dpb_see_vs_temp_double_scatter(t, r, gap, ef, degen, b, c, d, **roots)
                else:
                    out = mm.dpb_see_vs_temp_single_scatter(t, r, gap, ef, degen, b, **roots)
            else:
                f1, f2 = mm.dpb_fermiInt_vs_temp(0, t, r, gap, ef, degen, **roots)
                suffix = {"acPh": "acPh", "dis": "dis", "acPhDis": "acPh_dis"}[str(sc)]
                rho_args = [t, f1, f2, a, b] + ([c, d] if sc == "acPhDis" else []) + [r]
                rho = getattr(mm, "dpb_rho_vs_temp_" + suffix)(*rho_args)
                if q == "resistivity":
                    out = rho
                else:
                    fm1, fm2 = mm.dpb_fermiInt_vs_temp(-0.5, t, r, gap, ef, degen, **roots)
                    args = [t, rho, fm1, fm2, r, degen, a, b]
                    args += ([c, d] if sc == "acPhDis" else []) + [p["m1"] ** 1.5]
                    out = getattr(mm, "dpb_hall_vs_temp_" + suffix)(
                        *args, band_1_degeneracy=band_1_degeneracy
                    )
        else:
            mass = p["band_mass"]
            root_mass = mass if q == "seebeck" else np.sign(mass)
            root_t = np.asarray(t, dtype=float) if q == "hall" else t
            roots = (
                {}
                if root_provider is None
                else {"potentials": root_provider("spb", root_t, root_mass, ef)}
            )
            if q == "seebeck":
                out = mm.spb_see_vs_temp(t, ef, mass, **roots)
            elif q == "hall":
                out = mm.spb_hall_vs_temp(
                    t, ef, np.sign(mass), -np.sign(mass) * abs(mass) ** 1.5, **roots
                )
            else:
                f = mm.spb_fermiInt_vs_temp(0, t, np.sign(mass), ef, **roots)
                if sc == "acPhDis":
                    out = mm.spb_rho_vs_temp_acPh_dis(t, f, a, c)
                else:
                    out = getattr(mm, "spb_rho_vs_temp_" + str(sc))(t, f, a)
    out = np.asarray(out, dtype=float)
    if check_finite and not np.all(np.isfinite(out)):
        raise NonFiniteModelError("The model gave values that are not finite")
    return out


def evaluate(
    model_id: str,
    fit_mode: str,
    parameters: Mapping[str, float],
    temperature_k: np.ndarray,
    scattering: str | None,
    degen: float = 1.0,
    *,
    quantities: tuple[Quantity, ...] | None = None,
    check_finite: bool = True,
    band_1_degeneracy: float = 1.0,
    band_2_degeneracy: float | None = None,
    explicit_bands: ExplicitBands | None = None,
) -> dict[Quantity, np.ndarray]:
    if model_id not in ("spb", "dpb") or not fit_mode.startswith(model_id + "_"):
        raise ValueError("Unknown built-in model")
    mode = (
        explicit_mode_description(explicit_bands).fit_mode(fit_mode)
        if explicit_bands is not None and model_id == "dpb"
        else load_desktop_descriptions()[model_id].fit_mode(fit_mode)
    )
    mode.parameters_for(scattering)
    parameters = band_filling.with_fermi_energy(model_id, parameters)
    if not (0 < degen < np.inf and 0 < band_1_degeneracy < np.inf):
        raise ValueError("Band degeneracies must be positive")
    selected = mode.quantities if quantities is None else quantities
    if any(q not in mode.quantities for q in selected):
        raise ValueError("Quantity is not available for this fit mode")
    if explicit_bands is not None:
        if model_id != "dpb" or band_2_degeneracy is None:
            raise ValueError("Explicit DPB requires both absolute valley multiplicities")
        # S alone needs no conductivity scale, so it stays available where rho and R_H are not.
        curves = explicit_curves(
            explicit_bands,
            fit_mode,
            parameters,
            temperature_k,
            scattering,
            band_1_degeneracy,
            band_2_degeneracy,
            kind="seebeck" if tuple(selected) == ("seebeck",) else "measured",
        )
        return {q: curves[CURVE_NAMES[q]] for q in selected}
    return {
        q: evaluate_quantity(
            q,
            temperature_k,
            parameters,
            fit_mode,
            scattering,
            degen,
            check_finite,
            band_1_degeneracy=band_1_degeneracy,
        )
        for q in selected
    }

"""flow_c starts for the strict structure step (strict DPB plan, stage 4), offline.

`candidates_for` reads a `seeband_core.structure_view.StructureView` (S and R_H only, never ρ)
and a saved flow_c, and returns the net's starts as `strict_refine.Candidate`s that also carry
where they came from: sample index, branch, the transform version, the filling coordinate,
units, the checkpoint digest and which conditions the net was given.

What the net is told, and from where:

* points: the view's S and R_H channels as measured (sorted, non-finite points dropped by the
  view), so no part of ρ can reach the net;
* α: only where the view's slope status is `zero` or `from_source`. A slope with status
  `unknown` (the synthetic truth while it is hidden) is held by the fit but never shown to the
  net. Weights trained before the slope do not read α at all: the candidates say so;
* B: where the view holds it (by the user or because R_H is unusable) it is given as the shape
  condition, and the candidates leave it to the view.

The core code is not imported into the net, and nothing here goes into the core.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from seeband_core.explicit_transport import density_at_potential, potential_at_density
from seeband_core.strict_refine import Candidate
from seeband_core.structure_view import PARAMETER_UNITS, StructureView

from neural_start.features import measured_structure_inputs
from neural_start.priors import K_PER_EV

TRANSFORM_VERSION = "flow_c-structural-1"
KNOWN_SLOPE_STATUSES = ("zero", "from_source")
# While the net is unsure of a discrete branch of VB+CB (D = 0, E_g = 0), the other branch is
# added for the first samples too (as in the fit stand, review v3.2).
UNSURE = (0.2, 0.8)
BRANCH_SAMPLES = 8


class BridgeRefusal(ValueError):
    """The weights cannot make strict starts for this view (for example, they read ρ)."""


@dataclass(frozen=True)
class Checkpoint:
    """A saved net, with the digest of its file: the candidates name the weights they came from."""

    path: Path
    net: object
    mean: np.ndarray
    std: np.ndarray
    config: dict[str, object]
    digest: str

    @property
    def reads_alpha(self) -> bool:
        return bool(self.config.get("alpha_condition", False))


def load_checkpoint(path: Path) -> Checkpoint:
    from neural_start.train import load_net

    digest = hashlib.sha256((Path(path) / "net.pt").read_bytes()).hexdigest()
    net, mean, std, config = load_net(Path(path))
    if config.get("variant") != "flow_c":
        raise BridgeRefusal(
            f"{path}: variant {config.get('variant')} reads ρ; only flow_c may start the strict "
            "structure step"
        )
    return Checkpoint(Path(path), net.eval(), mean, std, dict(config), digest)


@dataclass(frozen=True)
class NetCandidate(Candidate):
    """A strict start from the net, with its provenance."""

    index: int = 0
    branch: tuple[bool, bool] = (False, False)  # (D = 0, E_g = 0) for VB+CB
    transform: str = TRANSFORM_VERSION
    filling: str = "mu_300_k"
    units: dict[str, str] = field(default_factory=dict)
    checkpoint: str = ""
    seed: int = 0
    conditions: dict[str, str] = field(default_factory=dict)


def net_conditions(
    view: StructureView, checkpoint: Checkpoint, held_b_as_condition: bool = True
) -> dict[str, object]:
    """What the net is given for this view: α where known (and read), the held B (unless
    `held_b_as_condition` is off: the net then samples B as if it were free), the law."""
    s = view.settings
    known = s.band_offset_slope_status in KNOWN_SLOPE_STATUSES
    alpha = float(s.band_offset_slope_ev_per_k) if known else None
    if alpha is not None and not checkpoint.reads_alpha:
        alpha_note = "known, but these weights do not read α"
    elif alpha is not None:
        alpha_note = f"given {alpha:g} eV/K ({s.band_offset_slope_status})"
    else:
        alpha_note = "not given (slope status unknown)"
    shape = None if "B" in view.free or not held_b_as_condition else float(view.values["B"])
    return {
        "alpha": alpha,
        "log10_shape": None if shape is None else math.log10(shape),
        "notes": {
            "alpha": alpha_note,
            "B": (
                f"given {shape:g} (held)"
                if shape is not None
                else "free"
                if "B" in view.free
                else "held, not given to the net"
            ),
            "hall": "used" if view.uses_hall else f"not used ({view.hall_reason})",
            "rho": "never read",
        },
    }


def _measurements(view: StructureView) -> dict[str, tuple[list[float], list[float]]]:
    out = {"seebeck": (view.seebeck.temperature_k.tolist(), view.seebeck.values.tolist())}
    if view.hall is not None:
        out["hall"] = (view.hall.temperature_k.tolist(), view.hall.values.tolist())
    return out


def _samples(view: StructureView, checkpoint: Checkpoint, seed: int, k: int, given: dict):
    import torch

    points, glob, cond = measured_structure_inputs(
        _measurements(view),
        view.settings.band_configuration,
        view.n1,
        view.n2,
        view.scattering,
        given["log10_shape"],
        given["alpha"] if checkpoint.reads_alpha else None,
    )
    net = checkpoint.net.to("cpu")
    args = [torch.from_numpy(x) for x in (points, glob, cond)]
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(seed)
        with torch.no_grad():
            s, p = net.sample(*args, k)
    samples = s.double().numpy()[0] * checkpoint.std + checkpoint.mean
    return samples, p.double().numpy()[0]


def _branches(configuration: str, probs: np.ndarray) -> list[tuple[bool, bool]]:
    if configuration != "vb_cb":
        return [(False, False)]
    pd, pg = float(probs[0]), float(probs[1])
    out = [(pd > 0.5, pg > 0.5)]
    if UNSURE[0] < pd < UNSURE[1]:
        out.append((pd <= 0.5, pg > 0.5))
    if UNSURE[0] < pg < UNSURE[1]:
        out.append((pd > 0.5, pg <= 0.5))
    return out


def structural_values(
    view: StructureView, theta: np.ndarray, zero_density: bool, zero_gap: bool
) -> dict[str, float] | None:
    """One net sample in the view's coordinates: band offset (K), mass ratio, μ(300 K) (K, where
    the view fills by it) and B (where free). m1 is left to the view: projected from R_H where it
    is used, held otherwise. Filling target "a": μ(300 K) from the intrinsic level (VB+CB) or
    from the edge of the band that holds the carriers, in units of 3 k_B·300 K·asinh."""
    cfg = view.settings.band_configuration
    deeper = -1.0 if cfg == "vb_vb" else 1.0
    offset = 0.0 if zero_gap else float(theta[0]) * deeper * K_PER_EV
    ratio = 10.0 ** float(theta[1])
    values = {"band_offset_k": offset, "mass_ratio": ratio}
    if view.settings.uses_chemical_potential:
        p = {"m1": 1.0, "mass_ratio": ratio, "band_offset_k": offset}
        n1, n2 = view.n1, view.n2
        f = 3.0 * math.sinh(float(theta[2]))
        try:
            if cfg == "vb_cb":
                intrinsic = potential_at_density(cfg, p, 0.0, 300.0, n1, n2)
                mu = intrinsic if zero_density else intrinsic + 300.0 * f
            elif cfg == "cb_cb":
                mu = min(0.0, offset) + 300.0 * f
            else:
                mu = max(0.0, offset) - 300.0 * f
            if cfg != "vb_cb":
                d = density_at_potential(cfg, p, mu, 300.0, n1, n2, resolve_compensation=True)
                if d == 0.0:
                    return None
        except Exception:
            return None
        values["mu_300_k"] = float(mu)
    if "B" in view.free:
        values["B"] = 10.0 ** float(theta[3])
    if not all(math.isfinite(v) for v in values.values()):
        return None
    return values


def candidates_for(
    view: StructureView,
    *,
    checkpoint: Checkpoint,
    seed: int,
    k: int,
    held_b_as_condition: bool = True,
) -> tuple[NetCandidate, ...]:
    """k net samples for the view (one torch seed), each in the likelier discrete branch and,
    while the net is unsure, the first `BRANCH_SAMPLES` also in the other one. Order: sample,
    then branch; deterministic for a seed. Values are raw (not placed inside the bounds: the
    strict step places and records that)."""
    given = net_conditions(view, checkpoint, held_b_as_condition)
    samples, probs = _samples(view, checkpoint, seed, k, given)
    branches = _branches(view.settings.band_configuration, probs)
    filling = "mu_300_k" if view.settings.uses_chemical_potential else "fixed n − p"
    out: list[NetCandidate] = []
    for j in range(k):
        for b, (zd, zg) in enumerate(branches):
            if b and j >= BRANCH_SAMPLES:
                break
            values = structural_values(view, samples[j], zd, zg)
            if values is None:
                continue
            out.append(
                NetCandidate(
                    label=f"flow_c#{len(out)}",
                    values=values,
                    uses_rho=False,
                    index=j,
                    branch=(zd, zg),
                    filling=filling,
                    units={n: PARAMETER_UNITS[n] for n in values},
                    checkpoint=checkpoint.digest,
                    seed=seed,
                    conditions=dict(given["notes"]),
                )
            )
    return tuple(out)


def manifest(
    view: StructureView,
    checkpoint: Checkpoint,
    seed: int,
    k: int,
    candidates: tuple[NetCandidate, ...],
    settings: object | None = None,
) -> dict[str, object]:
    """Everything needed to replay one window from the net input to the strict result."""
    return {
        "view_fingerprint": view.fingerprint(),
        "checkpoint": str(checkpoint.path),
        "checkpoint_sha256": checkpoint.digest,
        "transform": TRANSFORM_VERSION,
        "seed": seed,
        "k": k,
        "search": None if settings is None else repr(settings),
        "candidates": [
            {"label": c.label, "index": c.index, "branch": c.branch, "values": dict(c.values)}
            for c in candidates
        ],
    }

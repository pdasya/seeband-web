"""Nets for the neural start (plan v3.1, section 4), torch only. Imported only for training.

Variants:

* `mlp`: points resampled to a log-T grid with a fixed narrow kernel, an MLP, one point per
  parameter (the lower bound, like the old desktop net);
* `mdn`: learned interpolation kernels + CNN encoder, a mixture of 8 diagonal Gaussians;
* `flow`: the same encoder, a conditional neural spline flow (zuko NSF): the main candidate;
* `flow_no_rho`: as `flow` with ρ removed from the input, to check that structure comes from S;
* `flow_c`: variant C of the strict scheme: structure from S and R_H only. Inputs from
  `features.structure_examples` / `measured_structure_inputs` (no ρ, no mode switch by a ρ
  threshold, T range of S and R_H), the shape parameter given as a condition or predicted, and
  the encoder drops the ρ channel itself, so no ρ value can reach the output.

All have two logits for the discrete branches D = 0 and E_g = 0 (VB+CB only).
"""

from __future__ import annotations

import math

import torch
import zuko
from torch import nn

from neural_start.features import (
    ALPHA_FREE_CONDITIONS,
    ALPHA_GIVEN,
    ALPHA_SCALED,
    CONDITION_NAMES,
    GLOBAL_NAMES,
    LOG_SHAPE_GIVEN,
    LOG_SHAPE_INPUT_SCALE,
    SHAPE_COLUMN,
    SHAPE_GIVEN,
    STRUCTURE_CONDITION_NAMES,
    STRUCTURE_GLOBAL_NAMES,
    TARGETS,
)

GRID_NODES = 48
LOG_T_RANGE = (math.log10(2.0), math.log10(1300.0))
VARIANTS = ("mlp", "mdn", "flow", "flow_no_rho", "flow_c")
# Training of flow_c: share of windows whose shape is given, with and without Hall (without Hall
# the strict route holds B, so the given case is the common one there).
SHAPE_GIVEN_SHARE = {True: 0.3, False: 0.7}
# Share of training windows whose band offset slope α is given (status zero or from a source);
# the others learn the start with α unknown.
ALPHA_GIVEN_SHARE = 0.7


class KernelGrid(nn.Module):
    """Points (log T, value, mask) of 3 quantities onto a fixed log-T grid with Gaussian kernels:
    per node the kernel-weighted mean value and the log of the kernel weight (coverage)."""

    def __init__(self, learnable: bool, width_decades: float = 0.05) -> None:
        super().__init__()
        self.register_buffer("nodes", torch.linspace(*LOG_T_RANGE, GRID_NODES))
        log_width = torch.full((3,), math.log(width_decades))
        if learnable:
            self.log_width = nn.Parameter(log_width)
        else:
            self.register_buffer("log_width", log_width)

    def forward(self, points: torch.Tensor) -> torch.Tensor:
        # points (B, 3, P, 3) -> (B, 6, G)
        t, v, m = points[..., 0], points[..., 1], points[..., 2]
        width = self.log_width.exp().view(1, 3, 1, 1)
        diff = (t.unsqueeze(-1) - self.nodes.view(1, 1, 1, -1)) / width
        w = torch.exp(-0.5 * diff**2) * m.unsqueeze(-1)  # (B, 3, P, G)
        total = w.sum(dim=2)
        mean = (w * v.unsqueeze(-1)).sum(dim=2) / (total + 1e-6)
        coverage = torch.log1p(total)
        return torch.cat([mean, coverage], dim=1)


class Encoder(nn.Module):
    def __init__(
        self,
        variant: str,
        context: int = 192,
        alpha_condition: bool = False,
        conditions: int = 0,
    ) -> None:
        super().__init__()
        self.variant = variant
        self.grid = KernelGrid(learnable=variant != "mlp", width_decades=0.05)
        # flow_c nets trained before the slope read the condition columns in front of α.
        self.conditions = (
            len(STRUCTURE_CONDITION_NAMES) if alpha_condition else ALPHA_FREE_CONDITIONS
        )
        if variant == "flow_c":
            side = len(STRUCTURE_GLOBAL_NAMES) + self.conditions
        else:
            # Another model (KPB) brings its own condition columns; DPB's are the default.
            side = len(GLOBAL_NAMES) + (conditions or len(CONDITION_NAMES))
        if variant == "mlp":
            self.body: nn.Module = nn.Sequential(
                nn.Flatten(), nn.Linear(6 * GRID_NODES, 512), nn.GELU()
            )
            width = 512
        else:
            layers: list[nn.Module] = []
            channels = 6
            for out in (64, 64, 96, 96):
                layers += [nn.Conv1d(channels, out, 5, padding=2), nn.GELU()]
                channels = out
            layers += [
                nn.AvgPool1d(2),
                nn.Flatten(),
                nn.Linear(96 * GRID_NODES // 2, 384),
                nn.GELU(),
            ]
            self.body = nn.Sequential(*layers)
            width = 384
        self.head = nn.Sequential(
            nn.Linear(width + side, 256), nn.GELU(), nn.Linear(256, context), nn.GELU()
        )

    def forward(self, points: torch.Tensor, glob: torch.Tensor, cond: torch.Tensor) -> torch.Tensor:
        if self.variant == "flow_c":
            # Values and mask of ρ dropped: the kernel grid then gives exact zeros for it.
            points = points.clone()
            points[:, 1] = 0.0
            cond = cond[:, : self.conditions]
        elif self.variant == "flow_no_rho":
            points = points.clone()
            points[:, 1] = 0.0
            glob = glob.clone()
            glob[:, 0] = 0.0
            glob[:, 2] = 0.0
        grid = self.grid(points)
        return self.head(torch.cat([self.body(grid), glob, cond], dim=1))


class StartNet(nn.Module):
    def __init__(
        self,
        variant: str,
        components: int = 8,
        alpha_condition: bool = False,
        conditions: int = 0,
        targets: int = 0,
    ) -> None:
        super().__init__()
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant {variant}")
        self.variant = variant
        self.dim = targets or len(TARGETS)
        context = 192
        self.encoder = Encoder(variant, context, alpha_condition, conditions)
        self.branch = nn.Linear(context, 2)
        self.components = components
        if variant == "mlp":
            self.out = nn.Linear(context, self.dim)
        elif variant == "mdn":
            self.out = nn.Linear(context, components * (1 + 2 * self.dim))
        else:
            self.flow = zuko.flows.NSF(
                features=self.dim, context=context, transforms=5, hidden_features=(256, 256)
            )

    def loss(
        self,
        points: torch.Tensor,
        glob: torch.Tensor,
        cond: torch.Tensor,
        target: torch.Tensor,
        mask: torch.Tensor,
        branches: torch.Tensor,
    ) -> torch.Tensor:
        """Mean negative log-likelihood (squared error for `mlp`) of standardized targets, plus the
        branch cross-entropy where a branch applies (branches: -1, 0, 1)."""
        c = self.encoder(points, glob, cond)
        logits = self.branch(c)
        valid = branches >= 0
        branch_loss = nn.functional.binary_cross_entropy_with_logits(
            logits[valid], branches[valid].float(), reduction="sum"
        ) / max(1, int(valid.sum()))
        if self.variant == "mlp":
            err = (self.out(c) - target) ** 2 * mask
            return err.sum() / mask.sum().clamp(min=1) + branch_loss
        if self.variant == "mdn":
            k, d = self.components, self.dim
            raw = self.out(c)
            weights = torch.log_softmax(raw[:, :k], dim=1)
            mean = raw[:, k : k + k * d].view(-1, k, d)
            log_std = raw[:, k + k * d :].view(-1, k, d).clamp(-7, 5)
            z = (target.unsqueeze(1) - mean) / log_std.exp()
            per_dim = -0.5 * z**2 - log_std - 0.5 * math.log(2 * math.pi)
            log_prob = torch.logsumexp(weights + (per_dim * mask.unsqueeze(1)).sum(-1), dim=1)
            return -log_prob.mean() / d + branch_loss
        # Flow: masked columns carry standard-normal noise, so the flow keeps a fixed dimension;
        # their samples are ignored.
        filled = torch.where(mask > 0, target, torch.randn_like(target))
        return -self.flow(c).log_prob(filled).mean() / self.dim + branch_loss

    @torch.no_grad()
    def sample(
        self, points: torch.Tensor, glob: torch.Tensor, cond: torch.Tensor, count: int
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """(B, count, dim) standardized samples and (B, 2) branch probabilities."""
        c = self.encoder(points, glob, cond)
        probs = torch.sigmoid(self.branch(c))
        if self.variant == "mlp":
            return self.out(c).unsqueeze(1).expand(-1, count, -1), probs
        if self.variant == "mdn":
            k, d = self.components, self.dim
            raw = self.out(c)
            weights = torch.softmax(raw[:, :k], dim=1)
            mean = raw[:, k : k + k * d].view(-1, k, d)
            std = raw[:, k + k * d :].view(-1, k, d).clamp(-7, 5).exp()
            pick = torch.multinomial(weights, count, replacement=True)  # (B, count)
            idx = pick.unsqueeze(-1).expand(-1, -1, d)
            m = torch.gather(mean, 1, idx)
            s = torch.gather(std, 1, idx)
            return m + s * torch.randn_like(m), probs
        samples = self.flow(c).sample((count,))  # (count, B, dim)
        return samples.transpose(0, 1), probs


def draw_shape_given(
    cond: torch.Tensor,
    glob: torch.Tensor,
    target: torch.Tensor,
    mask: torch.Tensor,
    mean: torch.Tensor,
    std: torch.Tensor,
    generator: torch.Generator | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """flow_c training: per window, give the true shape as a condition (and mask it as a target)
    with probability SHAPE_GIVEN_SHARE by Hall / no Hall, where the window's mode has a law."""
    has_hall = glob[:, 0] > 0
    share = torch.where(
        has_hall,
        torch.full_like(glob[:, 0], SHAPE_GIVEN_SHARE[True]),
        torch.full_like(glob[:, 0], SHAPE_GIVEN_SHARE[False]),
    )
    draw = torch.rand(share.shape, device=share.device, generator=generator)
    given = (draw < share) & (mask[:, SHAPE_COLUMN] > 0)
    raw = target[:, SHAPE_COLUMN] * std[SHAPE_COLUMN] + mean[SHAPE_COLUMN]
    cond = cond.clone()
    cond[:, SHAPE_GIVEN] = given.float()
    value = torch.where(given, raw * LOG_SHAPE_INPUT_SCALE, torch.zeros_like(raw))
    cond[:, LOG_SHAPE_GIVEN] = value
    mask = mask.clone()
    mask[:, SHAPE_COLUMN] = mask[:, SHAPE_COLUMN] * (~given).float()
    return cond, mask


# Noise of a measurement (plan v3.1, 3.5), drawn per window at every read.
def add_noise(
    points: torch.Tensor, glob: torch.Tensor, generator: torch.Generator | None = None
) -> torch.Tensor:
    """Noisy copy of `points` (B, 3, P, 3): S, ρ, R_H in the transformed units of features.py."""
    out = points.clone()
    b, _, p, _ = points.shape
    dev = points.device

    def u(low: float, high: float, *shape: int) -> torch.Tensor:
        return low + (high - low) * torch.rand(*shape, device=dev, generator=generator)

    def n(*shape: int) -> torch.Tensor:
        return torch.randn(*shape, device=dev, generator=generator)

    t = points[..., 0]
    mask = points[..., 2]
    lo = torch.where(mask > 0, t, torch.full_like(t, 9.0)).amin(dim=2, keepdim=True)
    hi = torch.where(mask > 0, t, torch.full_like(t, -9.0)).amax(dim=2, keepdim=True)
    position = ((t - lo) / (hi - lo).clamp(min=1e-6) - 0.5) * mask  # (B, 3, P)
    drift = torch.where(
        u(0, 1, b, 3, 1) < 0.5, u(-0.05, 0.05, b, 3, 1), torch.zeros(b, 3, 1, device=dev)
    )
    factor = 1.0 + drift * 2.0 * position

    # S in k_B/e: relative 1-6 % and absolute 0.5-3 µV/K.
    s = points[:, 0, :, 1]
    rel = u(0.01, 0.06, b, 1)
    absolute = u(0.5e-6, 3e-6, b, 1) / 8.617333262e-5
    s = s * factor[:, 0] + (rel * s.abs() + absolute) * n(b, p)
    # ρ: log10 shift; relative 1-8 %; 30 % of windows get an unmodelled residual ρ0.
    r = points[:, 1, :, 1] + torch.log10(factor[:, 1].clamp(min=0.5))
    rel = u(0.01, 0.08, b, 1)
    r = r + torch.log10((1.0 + rel * n(b, p)).clamp(min=0.2))
    has_r = points[:, 1, :, 2]
    residual = (u(0, 1, b, 1) < 0.3) * u(0.0, 0.5, b, 1)
    r_min = torch.where(has_r > 0, r, torch.full_like(r, 99.0)).amin(dim=1, keepdim=True)
    r = torch.log10(10.0**r + residual * 10.0 ** r_min.clamp(max=30))
    count = has_r.sum(dim=1, keepdim=True).clamp(min=1)
    r = (r - (r * has_r).sum(dim=1, keepdim=True) / count) * has_r
    # R_H: relative 3-15 % and an absolute floor of 2 % of R*.
    # In float64: asinh(R_H / R*) reaches ~100 where R_H spans many decades in one window.
    h = torch.sinh(points[:, 2, :, 1].double().clamp(-700, 700)) * factor[:, 2].double()
    rel = u(0.03, 0.15, b, 1)
    h = h * (1.0 + rel * n(b, p)).double() + 0.02 * n(b, p).double()
    # Rescale to median |R_H| = 1 after the noise, as measured_inputs does with measured data
    # (review 21.12: the order differed). log_hall_scale keeps the clean scale; the shift is the
    # log of a median near 1 (≈ 0.01 decade), far below the scale's own spread.
    has_h = points[:, 2, :, 2] > 0
    med = torch.where(has_h, h.abs(), torch.full_like(h, torch.nan)).nanquantile(
        0.5, dim=1, keepdim=True
    )
    med = torch.nan_to_num(med, nan=1.0).clamp(min=1e-12)
    h = h / med
    out[:, 0, :, 1] = s * points[:, 0, :, 2]
    out[:, 1, :, 1] = r
    out[:, 2, :, 1] = torch.asinh(h).float() * points[:, 2, :, 2]
    # Outliers: 10 % of windows have one S point off by up to 30 %.
    hit = (u(0, 1, b) < 0.1).nonzero().flatten()
    if hit.numel():
        valid = points[hit, 0, :, 2]
        # The generator too: without it the same seed gave other outliers (review 21.12, §5).
        pick = torch.multinomial(valid + 1e-9, 1, generator=generator).flatten()
        out[hit, 0, pick, 1] *= 1.0 + u(-0.3, 0.3, hit.numel())
    return out


def draw_alpha_given(cond: torch.Tensor, generator: torch.Generator | None = None) -> torch.Tensor:
    """flow_c training: per window, keep the band offset slope given with probability
    ALPHA_GIVEN_SHARE, else mark it unknown (both columns 0)."""
    keep = torch.rand(cond.shape[0], device=cond.device, generator=generator) < ALPHA_GIVEN_SHARE
    cond = cond.clone()
    cond[:, ALPHA_GIVEN] = cond[:, ALPHA_GIVEN] * keep
    cond[:, ALPHA_SCALED] = cond[:, ALPHA_SCALED] * keep
    return cond

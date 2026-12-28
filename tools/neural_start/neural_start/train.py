"""Train one net variant on generated examples, with a time budget and early stopping."""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch

from neural_start.features import Examples
from neural_start.nets import StartNet, add_noise, draw_alpha_given, draw_shape_given


@dataclass
class TrainConfig:
    variant: str = "flow"
    filling: str = "a"
    batch: int = 512
    learning_rate: float = 1e-3
    budget_min: float = 8.0
    max_epochs: int = 200
    patience: int = 8
    seed: int = 0
    # flow_c with the band offset slope as a condition (sets generated with α).
    alpha_condition: bool = False
    # Minutes at which the best weights so far are also kept (snapshots/<m>min/net.pt), to tell
    # the effect of training time from that of the data size.
    snapshots_min: tuple[float, ...] = ()
    # Condition columns of a model other than DPB (0: DPB's `CONDITION_NAMES`).
    conditions: int = 0
    # Target columns of a model other than DPB (0: DPB's `TARGETS`).
    targets: int = 0
    # Version of the generator behind the training set ("": not recorded).
    generator_version: str = ""


def device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def standardization(
    examples: Examples, index: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Target mean and std over the training rows only (`index`), not the whole pool."""
    t, m = examples.targets, examples.target_mask
    if index is not None:
        t, m = t[index], m[index]
    mean = np.array([t[m[:, i], i].mean() if m[:, i].any() else 0.0 for i in range(t.shape[1])])
    std = np.array([t[m[:, i], i].std() if m[:, i].any() else 1.0 for i in range(t.shape[1])])
    return mean, np.where(std > 1e-9, std, 1.0)


@dataclass
class Rows:
    """Rows of `examples` read batch by batch: no copy of the whole split is made, so the
    training set can be as large as the one points array in memory (dataset plan 21.12, 3M)."""

    examples: Examples
    index: np.ndarray
    mean: np.ndarray
    std: np.ndarray

    def __len__(self) -> int:
        return len(self.index)

    def take(self, rows: np.ndarray) -> list[torch.Tensor]:
        e, k = self.examples, np.sort(self.index[rows])
        branches = np.stack([e.zero_density[k], e.zero_gap[k]], axis=1)
        return [
            torch.from_numpy(np.ascontiguousarray(e.points[k])),
            torch.from_numpy(np.ascontiguousarray(e.globals_[k])),
            torch.from_numpy(np.ascontiguousarray(e.conditions[k])),
            torch.from_numpy(((e.targets[k] - self.mean) / self.std).astype(np.float32)),
            torch.from_numpy(e.target_mask[k].astype(np.float32)),
            torch.from_numpy(branches.astype(np.int64)),
        ]


def tensors(
    examples: Examples, index: np.ndarray, mean: np.ndarray, std: np.ndarray
) -> list[torch.Tensor]:
    """The whole split at once (small sets and tests)."""
    return Rows(examples, np.sort(index), mean, std).take(np.arange(len(index)))


def _batches(data: Rows, size: int, shuffle: bool, dev: torch.device):
    n = len(data)
    order = torch.randperm(n).numpy() if shuffle else np.arange(n)
    for lo in range(0, n, size):
        yield [x.to(dev, non_blocking=True) for x in data.take(order[lo : lo + size])]


def train(
    examples: Examples,
    train_index: np.ndarray,
    val_index: np.ndarray,
    config: TrainConfig,
    out: Path,
) -> dict[str, object]:
    torch.manual_seed(config.seed)
    np.random.seed(config.seed)
    dev = device()
    mean, std = standardization(examples, train_index)
    train_data = Rows(examples, np.asarray(train_index), mean, std)
    val_data = Rows(examples, np.asarray(val_index), mean, std)
    net = StartNet(
        config.variant,
        alpha_condition=config.alpha_condition,
        conditions=config.conditions,
        targets=config.targets,
    ).to(dev)
    optimizer = torch.optim.AdamW(net.parameters(), lr=config.learning_rate, weight_decay=1e-5)
    # The epoch count is set by the time budget, so the rate drops on a plateau, not on a plan.
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, factor=0.3, patience=2)
    val_noise = torch.Generator(device=dev).manual_seed(1234)
    shape_given = config.variant == "flow_c"
    mean_t = torch.as_tensor(mean, dtype=torch.float32, device=dev)
    std_t = torch.as_tensor(std, dtype=torch.float32, device=dev)
    start = time.perf_counter()
    history: list[dict[str, float]] = []
    best = math.inf
    best_state = None
    stale = 0
    steps = 0
    taken: set[float] = set()
    if dev.type == "cuda":
        torch.cuda.reset_peak_memory_stats(dev)
    for epoch in range(config.max_epochs):
        net.train()
        total, count = 0.0, 0
        for points, glob, cond, target, mask, branches in _batches(
            train_data, config.batch, True, dev
        ):
            if shape_given:
                cond, mask = draw_shape_given(cond, glob, target, mask, mean_t, std_t)
            if config.alpha_condition:
                cond = draw_alpha_given(cond)
            loss = net.loss(add_noise(points, glob), glob, cond, target, mask, branches)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            optimizer.step()
            steps += 1
            total += loss.item() * points.shape[0]
            count += points.shape[0]
        net.eval()
        val_total, val_count = 0.0, 0
        val_noise.manual_seed(1234)
        with torch.no_grad():
            for points, glob, cond, target, mask, branches in _batches(val_data, 2048, False, dev):
                if shape_given:
                    cond, mask = draw_shape_given(
                        cond, glob, target, mask, mean_t, std_t, val_noise
                    )
                if config.alpha_condition:
                    cond = draw_alpha_given(cond, val_noise)
                loss = net.loss(
                    add_noise(points, glob, val_noise), glob, cond, target, mask, branches
                )
                val_total += float(loss) * points.shape[0]
                val_count += points.shape[0]
        val = val_total / max(1, val_count)
        elapsed = (time.perf_counter() - start) / 60
        history.append(
            {"epoch": epoch, "train": total / max(1, count), "val": val, "minutes": elapsed}
        )
        print(
            f"    epoch {epoch:3d}  train {total / max(1, count):8.4f}  val {val:8.4f}  "
            f"{elapsed:5.1f} min",
            flush=True,
        )
        scheduler.step(val)
        if val < best - 1e-4:
            best, stale = val, 0
            best_state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
        else:
            stale += 1
        for m in config.snapshots_min:
            if elapsed >= m and m not in taken and best_state is not None:
                taken.add(m)
                snap = out / "snapshots" / f"{m:g}min"
                snap.mkdir(parents=True, exist_ok=True)
                saved = {"state": best_state, "config": asdict(config), "mean": mean, "std": std}
                torch.save(saved | {"minutes": elapsed, "best_val": best}, snap / "net.pt")
        if stale >= config.patience or elapsed >= config.budget_min:
            break
    out.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"state": best_state, "config": asdict(config), "mean": mean, "std": std},
        out / "net.pt",
    )
    summary = {
        "config": asdict(config),
        "device": str(dev),
        "train_examples": int(len(train_index)),
        "val_examples": int(len(val_index)),
        "best_val": best,
        "epochs": len(history),
        "optimizer_steps": steps,
        "peak_gpu_memory_gb": (
            torch.cuda.max_memory_allocated(dev) / 1e9 if dev.type == "cuda" else None
        ),
        "minutes": history[-1]["minutes"] if history else 0.0,
        "parameters": sum(p.numel() for p in net.parameters()),
        "history": history,
    }
    (out / "train.json").write_text(json.dumps(summary, indent=2))
    return summary


def load_net(path: Path) -> tuple[StartNet, np.ndarray, np.ndarray, dict[str, object]]:
    saved = torch.load(path / "net.pt", map_location="cpu", weights_only=False)
    net = StartNet(
        saved["config"]["variant"],
        alpha_condition=saved["config"].get("alpha_condition", False),
        conditions=saved["config"].get("conditions", 0),
        targets=saved["config"].get("targets", 0),
    )
    net.load_state_dict(saved["state"])
    net.eval()
    return net, saved["mean"], saved["std"], saved["config"]

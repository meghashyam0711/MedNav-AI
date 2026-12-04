"""LSTM pedestrian trajectory predictor (PyTorch).

Input: the last OBS positions as displacements relative to the last observed
position (translation invariant), plus per-step velocities. Output: PRED future
offsets from the last observed position. Trained with an MSE loss on simulator
data (see ``dataset.py``); model selection on the validation split.

Train:  python -m app.prediction.lstm
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from app.prediction.dataset import DATA_DIR, DT, OBS, PRED, ade_fde, build
from app.prediction.kalman import kalman_forecast

MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
CHECKPOINT = MODEL_DIR / "lstm_trajectory.pt"
METRICS = MODEL_DIR / "lstm_trajectory_metrics.json"


class TrajectoryLSTM(nn.Module):
    def __init__(self, hidden: int = 96, layers: int = 2) -> None:
        super().__init__()
        self.encoder = nn.LSTM(4, hidden, num_layers=layers, batch_first=True, dropout=0.1)
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, PRED * 2))

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # x: B x OBS x 4
        _, (h, _) = self.encoder(x)
        return self.head(h[-1]).view(-1, PRED, 2)


def features(obs: np.ndarray) -> np.ndarray:
    """obs: N x OBS x 2 absolute -> N x OBS x 4 (relative position, velocity)."""
    rel = obs - obs[:, -1:, :]
    vel = np.diff(obs, axis=1, prepend=obs[:, :1, :]) / DT
    return np.concatenate([rel, vel], axis=-1).astype(np.float32)


def constant_velocity(obs: np.ndarray) -> np.ndarray:
    v = (obs[:, -1] - obs[:, -2]) / DT
    k = np.arange(1, PRED + 1)[None, :, None] * DT
    return obs[:, -1:, :] + v[:, None, :] * k


def train(epochs: int = 60, batch: int = 256, lr: float = 2e-3, seed: int = 0, device: str | None = None) -> dict:
    torch.manual_seed(seed)
    np.random.seed(seed)
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    data = build()
    tr, va = data["train"], data["val"]
    xt = torch.tensor(features(tr[:, :OBS]), device=device)
    yt = torch.tensor(tr[:, OBS:] - tr[:, OBS - 1:OBS], device=device)
    xv = torch.tensor(features(va[:, :OBS]), device=device)
    yv = torch.tensor(va[:, OBS:] - va[:, OBS - 1:OBS], device=device)
    model = TrajectoryLSTM().to(device)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=4)
    history, best, best_state, bad = [], float("inf"), None, 0
    started = time.perf_counter()
    for epoch in range(epochs):
        model.train()
        perm = torch.randperm(len(xt), device=device)
        total = 0.0
        for i in range(0, len(xt), batch):
            idx = perm[i:i + batch]
            loss = nn.functional.mse_loss(model(xt[idx]), yt[idx])
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += loss.item() * len(idx)
        model.eval()
        with torch.no_grad():
            val_ade = torch.linalg.norm(model(xv) - yv, dim=-1).mean().item()
        sched.step(val_ade)
        history.append({"epoch": epoch + 1, "train_mse": total / len(xt), "val_ade_m": val_ade})
        if val_ade < best - 1e-4:
            best, bad = val_ade, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= 10:
                break
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": best_state, "obs": OBS, "pred": PRED, "dt": DT}, CHECKPOINT)
    model.load_state_dict(best_state)
    report = {"device": device, "train_windows": int(len(tr)), "val_windows": int(len(va)),
              "epochs_run": len(history), "train_time_s": round(time.perf_counter() - started, 1),
              "best_val_ade_m": round(best, 4), "history": history, "evaluation": evaluate(model.cpu(), data)}
    METRICS.write_text(json.dumps(report, indent=2))
    return report


def evaluate(model: TrajectoryLSTM, data: dict[str, np.ndarray]) -> dict:
    out = {}
    model.eval()
    rng = np.random.default_rng(0)
    splits = {"test": data["test"], "unseen": data["unseen"], "test_noisy_5cm": data["test"]}
    for split, w in splits.items():
        obs, truth = w[:, :OBS].copy(), w[:, OBS:]
        if split.endswith("noisy_5cm"):  # position measurement noise, sigma = 5 cm
            obs = obs + rng.normal(0.0, 0.05, obs.shape).astype(np.float32)
        with torch.no_grad():
            lstm = model(torch.tensor(features(obs))).numpy() + obs[:, -1:, :]
        kal = np.stack([kalman_forecast(o, PRED, DT) for o in obs])
        out[split] = {"lstm": ade_fde(lstm, truth), "kalman": ade_fde(kal, truth),
                      "constant_velocity": ade_fde(constant_velocity(obs), truth)}
    return out


def load(path: Path = CHECKPOINT) -> TrajectoryLSTM | None:
    if not path.exists():
        return None
    ckpt = torch.load(path, map_location="cpu", weights_only=True)
    model = TrajectoryLSTM()
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    return model


if __name__ == "__main__":
    r = train()
    print(json.dumps({k: v for k, v in r.items() if k != "history"}, indent=2))

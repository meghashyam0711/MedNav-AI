"""Pedestrian trajectory prediction and robot/human conflict estimation.

No learned predictor (LSTM) exists in this project yet, so
:class:`ConstantVelocityPredictor` is used: it extrapolates each tracked person's
current velocity. This is a documented baseline, **not** a deep-learning model.
It is placed behind the :class:`TrajectoryPredictor` protocol so a trained model
can replace it later without touching the planners or the safety layer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(slots=True)
class TrackedHuman:
    id: str
    x: float
    y: float
    vx: float
    vy: float
    radius: float


@dataclass(slots=True)
class PredictedTrajectory:
    human_id: str
    dt: float
    points: list[tuple[float, float]] = field(default_factory=list)
    """Predicted positions at t = dt, 2*dt, ... (the current position is not included)."""

    def at(self, t: float) -> tuple[float, float]:
        if not self.points:
            return (0.0, 0.0)
        index = min(len(self.points) - 1, max(0, int(round(t / self.dt)) - 1))
        return self.points[index]


@dataclass(slots=True)
class Conflict:
    human_id: str
    time_s: float
    x: float
    y: float
    distance_m: float


class TrajectoryPredictor(Protocol):
    name: str
    dt: float
    horizon_s: float

    def predict(self, humans: list[TrackedHuman], time_s: float = 0.0) -> list[PredictedTrajectory]: ...


class ConstantVelocityPredictor:
    """p(t) = p0 + v0 * t (baseline; no learned model)."""

    name = "constant_velocity_baseline"

    def __init__(self, horizon_s: float = 3.0, dt: float = 0.25) -> None:
        self.horizon_s = horizon_s
        self.dt = dt

    def predict(self, humans: list[TrackedHuman], time_s: float = 0.0) -> list[PredictedTrajectory]:
        steps = max(1, int(self.horizon_s / self.dt))
        return [
            PredictedTrajectory(
                human.id, self.dt,
                [(human.x + human.vx * self.dt * k, human.y + human.vy * self.dt * k) for k in range(1, steps + 1)],
            )
            for human in humans
        ]


class _HistoryPredictor:
    """Keeps a per-person position history sampled every ``dt`` seconds."""

    def __init__(self, horizon_s: float = 3.0, dt: float = 0.25, keep: int = 8) -> None:
        self.horizon_s, self.dt, self.keep = horizon_s, dt, keep
        self.history: dict[str, list[tuple[float, float]]] = {}
        self._last_sample = -1e9
        self.fallback = ConstantVelocityPredictor(horizon_s, dt)

    def _record(self, humans: list[TrackedHuman], time_s: float) -> None:
        if time_s - self._last_sample < self.dt - 1e-6 and time_s >= self._last_sample:
            return
        self._last_sample = time_s
        seen = {h.id for h in humans}
        for pid in [k for k in self.history if k not in seen]:
            del self.history[pid]  # lost track: start a new history when seen again
        for h in humans:
            hist = self.history.setdefault(h.id, [])
            hist.append((h.x, h.y))
            del hist[:-self.keep]


class KalmanPredictor(_HistoryPredictor):
    """Constant-velocity Kalman filter over the sampled history."""

    name = "kalman_cv"

    def predict(self, humans: list[TrackedHuman], time_s: float = 0.0) -> list[PredictedTrajectory]:
        import numpy as np

        from app.prediction.kalman import kalman_forecast

        self._record(humans, time_s)
        steps = int(self.horizon_s / self.dt)
        out = []
        for h in humans:
            hist = self.history.get(h.id, [])
            if len(hist) < 3:
                out.extend(self.fallback.predict([h]))
                continue
            pts = kalman_forecast(np.asarray(hist, dtype=float), steps, self.dt)
            dx, dy = h.x - hist[-1][0], h.y - hist[-1][1]  # shift to the current (unsampled) position
            out.append(PredictedTrajectory(h.id, self.dt, [(float(x) + dx, float(y) + dy) for x, y in pts]))
        return out


class LSTMPredictor(_HistoryPredictor):
    """Trained LSTM (``app.prediction.lstm``); constant velocity until 8 samples exist."""

    name = "lstm"

    def __init__(self, horizon_s: float = 3.0, dt: float = 0.25) -> None:
        super().__init__(horizon_s, dt, keep=8)
        from app.prediction.lstm import load

        self.model = load()
        if self.model is None:
            raise FileNotFoundError("LSTM checkpoint missing - run `python -m app.prediction.lstm`")

    def predict(self, humans: list[TrackedHuman], time_s: float = 0.0) -> list[PredictedTrajectory]:
        import numpy as np
        import torch

        from app.prediction.lstm import PRED, features

        self._record(humans, time_s)
        ready = [h for h in humans if len(self.history.get(h.id, [])) >= 8]
        out = self.fallback.predict([h for h in humans if h not in ready])
        if ready:
            obs = np.asarray([self.history[h.id] for h in ready], dtype=np.float32)
            with torch.no_grad():
                offsets = self.model(torch.from_numpy(features(obs))).numpy()
            steps = min(PRED, int(self.horizon_s / self.dt))
            for h, off in zip(ready, offsets):
                # anchor at the current position (history is sampled at 4 Hz)
                out.append(PredictedTrajectory(h.id, self.dt, [(h.x + float(a), h.y + float(b)) for a, b in off[:steps]]))
        return out


def create_predictor(name: str) -> TrajectoryPredictor:
    if name in ("cv", "constant_velocity", ConstantVelocityPredictor.name):
        return ConstantVelocityPredictor()
    if name in ("kalman", KalmanPredictor.name):
        return KalmanPredictor()
    if name == "lstm":
        return LSTMPredictor()
    raise ValueError(f"Unknown predictor '{name}'")


def robot_timeline(path: list[tuple[float, float]], speed: float, dt: float, horizon_s: float) -> list[tuple[float, float]]:
    """Where the robot will be at t = dt, 2*dt, ... if it follows ``path`` at ``speed``."""

    if len(path) < 2 or speed <= 1e-3:
        return [path[0]] * max(1, int(horizon_s / dt)) if path else []
    points: list[tuple[float, float]] = []
    seg, travelled_in_seg = 0, 0.0
    for k in range(1, int(horizon_s / dt) + 1):
        remaining = speed * dt
        while seg < len(path) - 1:
            (ax, ay), (bx, by) = path[seg], path[seg + 1]
            length = math.dist((ax, ay), (bx, by))
            if travelled_in_seg + remaining <= length:
                travelled_in_seg += remaining
                remaining = 0.0
                break
            remaining -= length - travelled_in_seg
            seg += 1
            travelled_in_seg = 0.0
        if seg >= len(path) - 1:
            points.append(path[-1])
            continue
        (ax, ay), (bx, by) = path[seg], path[seg + 1]
        length = math.dist((ax, ay), (bx, by)) or 1.0
        t = travelled_in_seg / length
        points.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    return points


def find_conflicts(robot_points: list[tuple[float, float]], trajectories: list[PredictedTrajectory],
                   radii: dict[str, float], robot_radius: float, dt: float, margin: float = 0.2) -> list[Conflict]:
    """Earliest predicted overlap of the robot's timeline with each human's trajectory."""

    conflicts: list[Conflict] = []
    for trajectory in trajectories:
        limit = robot_radius + radii.get(trajectory.human_id, 0.25) + margin
        for k, (rx, ry) in enumerate(robot_points):
            if k >= len(trajectory.points):
                break
            hx, hy = trajectory.points[k]
            distance = math.hypot(rx - hx, ry - hy)
            if distance < limit:
                conflicts.append(Conflict(trajectory.human_id, (k + 1) * dt, (rx + hx) / 2, (ry + hy) / 2, distance))
                break
    conflicts.sort(key=lambda c: c.time_s)
    return conflicts

"""Constant-velocity Kalman filter (state x, y, vx, vy; position measurements)."""

from __future__ import annotations

import numpy as np


class KalmanCV:
    def __init__(self, x: float, y: float, dt: float = 0.25, q: float = 0.5, r: float = 0.05) -> None:
        self.dt = dt
        self.x = np.array([x, y, 0.0, 0.0])
        self.P = np.diag([r, r, 1.0, 1.0])
        self.F = np.eye(4)
        self.F[0, 2] = self.F[1, 3] = dt
        g = np.array([[dt * dt / 2, 0], [0, dt * dt / 2], [dt, 0], [0, dt]])
        self.Q = g @ g.T * q  # white-noise acceleration model
        self.H = np.eye(2, 4)
        self.R = np.eye(2) * r

    def predict(self) -> None:
        self.x = self.F @ self.x
        self.P = self.F @ self.P @ self.F.T + self.Q

    def update(self, zx: float, zy: float) -> None:
        y = np.array([zx, zy]) - self.H @ self.x
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(4) - K @ self.H) @ self.P

    def step(self, zx: float, zy: float) -> np.ndarray:
        self.predict()
        self.update(zx, zy)
        return self.x

    def forecast(self, steps: int) -> np.ndarray:
        px, py, vx, vy = self.x
        k = np.arange(1, steps + 1)[:, None] * self.dt
        return np.hstack([px + vx * k, py + vy * k])


def kalman_forecast(obs: np.ndarray, steps: int, dt: float = 0.25, q: float = 5.0, r: float = 0.001) -> np.ndarray:
    """q, r tuned on the validation split (grid search, ADE)."""
    kf = KalmanCV(*obs[0], dt=dt, q=q, r=r)
    if len(obs) > 1:  # initialise the velocity from the first displacement instead of zero
        kf.x[2:] = (obs[1] - obs[0]) / dt
    for zx, zy in obs[1:]:
        kf.step(float(zx), float(zy))
    return kf.forecast(steps)

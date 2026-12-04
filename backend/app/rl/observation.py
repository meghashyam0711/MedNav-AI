"""Observation / action contract shared by the Gymnasium env and the deployed PPO planner.

Observation (float32, 45 values, all roughly in [-1, 1]):
  0-1   robot linear / angular velocity (normalised by limits)
  2-4   carrot (look-ahead point on the A* route): distance/5, sin & cos of relative bearing
  5-6   next-segment direction after the carrot: sin & cos relative to heading
  7     distance to goal / 20 (clipped)
  8-31  24 lidar sectors over the 240 deg field of view: min range / range_max
  32-43 three nearest humans in the robot frame: (x/6, y/6, vx/2, vy/2)
  44    minimum lidar range / range_max over the front 60 deg

Action (2 values in [-1, 1]): v = (a0 + 1)/2 * max_speed, omega = a1 * max_angular.
The command is then scaled by the decision layer and validated by the SafetyGuard,
exactly like every classical local planner - the policy cannot bypass safety.
"""

from __future__ import annotations

import math

import numpy as np

from app.navigation.local.base import LocalGoal, LocalScene, RobotLimits, RobotState, wrap

OBS_DIM = 45
SECTORS = 24


def build_observation(state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene) -> np.ndarray:
    obs = np.zeros(OBS_DIM, dtype=np.float32)
    obs[0] = state.v / max(limits.max_speed, 1e-6)
    obs[1] = state.omega / max(limits.max_angular, 1e-6)
    cx, cy = goal.carrot
    d = math.hypot(cx - state.x, cy - state.y)
    b = wrap(math.atan2(cy - state.y, cx - state.x) - state.heading)
    obs[2], obs[3], obs[4] = min(d, 5.0) / 5.0, math.sin(b), math.cos(b)
    nxt = _after(goal.path, goal.carrot)
    nb = wrap(math.atan2(nxt[1] - cy, nxt[0] - cx) - state.heading) if nxt else b
    obs[5], obs[6] = math.sin(nb), math.cos(nb)
    obs[7] = min(goal.distance_to_goal, 20.0) / 20.0
    rmax = scene.range_max or 6.0
    if scene.ranges:
        r = np.asarray(scene.ranges, dtype=np.float32)
        chunks = np.array_split(r, SECTORS)
        obs[8:8 + SECTORS] = [float(c.min()) / rmax for c in chunks]
        mid, span = len(r) // 2, max(1, len(r) // 8)
        obs[44] = float(r[mid - span:mid + span + 1].min()) / rmax
    else:
        obs[8:8 + SECTORS] = 1.0
        obs[44] = 1.0
    c, s = math.cos(-state.heading), math.sin(-state.heading)
    humans = sorted(scene.humans, key=lambda h: (h.x - state.x) ** 2 + (h.y - state.y) ** 2)[:3]
    for i, h in enumerate(humans):
        dx, dy = h.x - state.x, h.y - state.y
        if dx * dx + dy * dy > 36.0:
            continue
        k = 32 + 4 * i
        obs[k] = (c * dx - s * dy) / 6.0
        obs[k + 1] = (s * dx + c * dy) / 6.0
        obs[k + 2] = (c * h.vx - s * h.vy) / 2.0
        obs[k + 3] = (s * h.vx + c * h.vy) / 2.0
    return np.clip(obs, -1.5, 1.5)


def action_to_command(action: np.ndarray, limits: RobotLimits) -> tuple[float, float]:
    a = np.clip(action, -1.0, 1.0)
    return float((a[0] + 1.0) / 2.0 * limits.max_speed), float(a[1] * limits.max_angular)


def _after(path: list[tuple[float, float]], carrot: tuple[float, float]) -> tuple[float, float] | None:
    """First route point beyond the carrot (for anticipating the next turn)."""
    for i in range(len(path) - 1):
        a, b = path[i], path[i + 1]
        seg = math.dist(a, b)
        if seg > 1e-6 and math.dist(a, carrot) + math.dist(carrot, b) - seg < 0.05:
            return b if math.dist(b, carrot) > 0.3 else (path[i + 2] if i + 2 < len(path) else None)
    return None

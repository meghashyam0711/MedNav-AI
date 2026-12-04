"""Data contracts shared by all local planners."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(slots=True)
class RobotState:
    x: float
    y: float
    heading: float
    v: float
    omega: float


@dataclass(slots=True)
class RobotLimits:
    radius: float
    max_speed: float
    accel: float
    decel: float
    max_angular: float
    angular_accel: float = 3.0
    heading_gain: float = 2.6
    rotate_in_place_deg: float = 65.0


@dataclass(slots=True)
class LocalGoal:
    carrot: tuple[float, float]
    """Look-ahead point on the global route."""

    goal: tuple[float, float]
    distance_to_goal: float
    path: list[tuple[float, float]] = field(default_factory=list)
    """Remaining route (starting at the robot) for path-deviation scoring."""


@dataclass(slots=True)
class MovingObstacle:
    """A tracked human (or other mover) with its predicted positions."""

    id: str
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    predicted: list[tuple[float, float]] = field(default_factory=list)
    predicted_dt: float = 0.25

    def position_at(self, t: float) -> tuple[float, float]:
        if not self.predicted or t <= 0:
            return self.x + self.vx * max(t, 0.0), self.y + self.vy * max(t, 0.0)
        index = min(len(self.predicted) - 1, max(0, int(round(t / self.predicted_dt)) - 1))
        return self.predicted[index]


@dataclass(slots=True)
class LocalScene:
    """What the robot currently perceives around itself."""

    clearance: Callable[[float, float], float]
    """Static-map clearance (metres to the nearest wall/furniture edge)."""

    points: list[tuple[float, float]] = field(default_factory=list)
    """Sensor hit points on runtime obstacles (trolleys, beds, boxes...)."""

    humans: list[MovingObstacle] = field(default_factory=list)

    static_points: list[tuple[float, float]] = field(default_factory=list)
    """Sensor hit points on walls and fixed furniture (also covered by ``clearance``)."""

    ranges: list[float] = field(default_factory=list)
    """Latest raw lidar ranges (robot frame, ``angle_min`` + i * ``angle_step``); used by learned policies."""

    angle_min: float = 0.0
    angle_step: float = 0.0
    range_max: float = 6.0


@dataclass(slots=True)
class VelocityCommand:
    v: float
    omega: float
    planner: str
    note: str = ""
    candidates: int = 0
    """How many options were evaluated (DWA samples, ORCA constraints)."""


class LocalPlanner(Protocol):
    name: str

    def compute(self, state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene,
                dt: float) -> VelocityCommand: ...


def wrap(angle: float) -> float:
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def approach_speed(limits: RobotLimits, distance_to_goal: float) -> float:
    """Highest speed from which the robot can still stop at the goal."""

    return math.sqrt(max(0.0, 2.0 * limits.decel * max(0.0, distance_to_goal - 0.05)))


def unicycle_from_heading(state: RobotState, limits: RobotLimits, target_heading: float,
                          speed: float) -> tuple[float, float]:
    """Turn a desired heading + speed into (v, omega) for a unicycle robot."""

    error = wrap(target_heading - state.heading)
    omega = max(-limits.max_angular, min(limits.max_angular, limits.heading_gain * error))
    if abs(error) > math.radians(limits.rotate_in_place_deg):
        return 0.0, omega
    return max(0.0, speed * math.cos(error) ** 2), omega

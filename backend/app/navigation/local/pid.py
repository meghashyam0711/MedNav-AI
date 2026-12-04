"""PID trajectory tracking for the differential-drive robot.

Tracks the active route segment instead of a look-ahead point:

* cross-track error ``e`` = signed lateral distance to the segment (+ = left of travel),
* heading error ``eh`` = segment direction - robot heading,
* ``omega = Kh*eh + Kp*e + Ki*integral(e) + Kd*de/dt`` (anti-windup clamp),
* ``v`` = cruise speed reduced by heading error and limited by the braking distance.

Like pure pursuit it does no obstacle reasoning; the safety layer validates commands.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.navigation.local.base import LocalGoal, LocalScene, RobotLimits, RobotState, VelocityCommand, approach_speed, wrap


@dataclass
class PIDGains:
    kh: float = 2.2
    kp: float = 1.6
    ki: float = 0.15
    kd: float = 0.35
    integral_limit: float = 1.0


@dataclass
class PIDTracker:
    gains: PIDGains = field(default_factory=PIDGains)
    name: str = "pid"
    _integral: float = 0.0
    _last_error: float | None = None
    _segment: tuple[tuple[float, float], tuple[float, float]] | None = None

    def reset(self) -> None:
        self._integral, self._last_error = 0.0, None

    def compute(self, state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene,
                dt: float) -> VelocityCommand:
        path = goal.path if len(goal.path) > 1 else [(state.x, state.y), goal.carrot]
        a, b = _active_segment(path, state, limits.radius)
        if self._segment and (math.dist(self._segment[1], b) > 0.05):
            self.reset()  # new segment: do not carry the integral over corners
        self._segment = (a, b)
        sx, sy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(sx, sy) or 1e-6
        tx, ty = sx / length, sy / length
        error = tx * (state.y - a[1]) - ty * (state.x - a[0])  # + when robot is left of the segment
        error = -error  # steer back towards the line
        heading_error = wrap(math.atan2(ty, tx) - state.heading)
        g = self.gains
        self._integral = max(-g.integral_limit, min(g.integral_limit, self._integral + error * dt))
        derivative = 0.0 if self._last_error is None or dt <= 0 else (error - self._last_error) / dt
        self._last_error = error
        omega = g.kh * heading_error + g.kp * error + g.ki * self._integral + g.kd * derivative
        omega = max(-limits.max_angular, min(limits.max_angular, omega))
        if abs(heading_error) > math.radians(limits.rotate_in_place_deg):
            return VelocityCommand(0.0, omega, self.name, "aligning", 1)
        speed = min(limits.max_speed, approach_speed(limits, goal.distance_to_goal))
        speed *= max(0.25, math.cos(heading_error)) * max(0.4, 1.0 - min(1.0, abs(error)))
        return VelocityCommand(speed, omega, self.name, f"e={error:+.2f} m", 1)


def _active_segment(path: list[tuple[float, float]], state: RobotState,
                    switch_m: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Segment whose end the robot has not reached yet (path starts at the robot)."""
    for a, b in zip(path, path[1:]):
        if math.dist((state.x, state.y), b) > max(0.4, switch_m):
            return a, b
    return path[-2], path[-1]

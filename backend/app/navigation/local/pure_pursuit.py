"""Pure pursuit: steer towards a look-ahead point on the global route.

Baseline controller with no obstacle reasoning of its own; collision avoidance
is left entirely to the safety layer (slow / stop) and to replanning.
"""

from __future__ import annotations

import math

from app.navigation.local.base import (
    LocalGoal,
    LocalScene,
    RobotLimits,
    RobotState,
    VelocityCommand,
    approach_speed,
    unicycle_from_heading,
)


class PurePursuitPlanner:
    name = "pure_pursuit"

    def compute(self, state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene,
                dt: float) -> VelocityCommand:
        bearing = math.atan2(goal.carrot[1] - state.y, goal.carrot[0] - state.x)
        speed = min(limits.max_speed, approach_speed(limits, goal.distance_to_goal))
        v, omega = unicycle_from_heading(state, limits, bearing, speed)
        return VelocityCommand(v, omega, self.name, candidates=1)

"""Local planners: turn the global route + current surroundings into a velocity command.

* ``pure_pursuit`` – geometric path tracking (baseline; no obstacle reasoning)
* ``dwa``          – Dynamic Window Approach (Fox, Burgard & Thrun 1997)
* ``orca``         – Optimal Reciprocal Collision Avoidance / velocity obstacles
                     (van den Berg et al. 2011), with humans as non-reciprocating agents

All of them return a :class:`VelocityCommand` that the safety layer validates
before the robot executes it.
"""

from app.navigation.local.base import (
    LocalGoal,
    LocalPlanner,
    LocalScene,
    MovingObstacle,
    RobotLimits,
    RobotState,
    VelocityCommand,
)
from app.navigation.local.dwa import DWAPlanner
from app.navigation.local.orca import ORCAPlanner
from app.navigation.local.pid import PIDTracker
from app.navigation.local.pure_pursuit import PurePursuitPlanner

LOCAL_PLANNERS = {"pure_pursuit": PurePursuitPlanner, "pid": PIDTracker, "dwa": DWAPlanner, "orca": ORCAPlanner}


def create_local_planner(name: str) -> LocalPlanner:
    if name == "ppo":  # optional: needs torch and a trained checkpoint
        from app.navigation.local.ppo_policy import PPOPolicyPlanner

        return PPOPolicyPlanner()
    try:
        return LOCAL_PLANNERS[name]()
    except KeyError as exc:
        raise ValueError(f"Unknown local planner '{name}'") from exc


__all__ = [
    "DWAPlanner",
    "LOCAL_PLANNERS",
    "LocalGoal",
    "LocalPlanner",
    "LocalScene",
    "MovingObstacle",
    "ORCAPlanner",
    "PurePursuitPlanner",
    "RobotLimits",
    "RobotState",
    "VelocityCommand",
    "create_local_planner",
]

"""Grid navigation (Phase 3): clearance-aware cost maps, A* planning, path smoothing.

The planner works directly on :class:`app.environment.grid.HospitalGrid`, so the
robot, the pedestrians and every frontend view share one geometry.
"""

from app.navigation.costmap import AgentProfile, CostMap, PEDESTRIAN_PROFILE, ROBOT_PROFILE
from app.navigation.planner import NoPathError, Route, plan_route

__all__ = [
    "AgentProfile",
    "CostMap",
    "NoPathError",
    "PEDESTRIAN_PROFILE",
    "ROBOT_PROFILE",
    "Route",
    "plan_route",
]

"""Dynamic (event-driven) A* replanning.

The global route is checked against what the robot currently knows (discovered
obstacles and, optionally, humans treated as temporary obstacles). When the next
part of the route is no longer traversable, a new route is planned from the
robot's pose with the blocked cells excluded. This is replanning-on-change with
A* (or Dijkstra), **not** D* Lite: each replan is a fresh search, which is fast
enough here (a few milliseconds on the hospital grid).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from app.navigation.costmap import AgentProfile, CostMap


@dataclass(slots=True)
class BlockageReport:
    blocked: bool
    distance_ahead_m: float | None = None
    point: tuple[float, float] | None = None


def route_blockage(
    costmap: CostMap,
    route: list[tuple[float, float]],
    start_index: int,
    position: tuple[float, float],
    blocked_cells: frozenset[int],
    profile: AgentProfile,
    lookahead_m: float = 12.0,
    step_m: float = 0.2,
    ignore_within_m: float = 1.0,
    obstacle_distance: Callable[[float, float], float] | None = None,
) -> BlockageReport:
    """Walk the remaining route (densely) and report the first blocked point within reach.

    A sample is blocked if its cell is in ``blocked_cells`` or, when
    ``obstacle_distance`` is given, if it is geometrically closer than the robot
    radius to a known obstacle (exact test, independent of the grid resolution).
    """

    if (not blocked_cells and obstacle_distance is None) or len(route) < 2:
        return BlockageReport(False)
    limit = profile.radius_m + 0.03
    points = [position] + route[start_index:]
    travelled = 0.0
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        steps = max(1, int(length / step_m))
        for k in range(steps + 1):
            t = k / steps
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            cx, cy = costmap.world_to_cell(x, y)
            in_cell = costmap.in_bounds(cx, cy) and costmap.index(cx, cy) in blocked_cells
            too_close = obstacle_distance is not None and obstacle_distance(x, y) < limit
            if in_cell or too_close:
                along = travelled + length * t
                # Cells right around the robot are ignored: when it skirts an obstacle
                # its own position can lie in the inflated zone, and replanning from
                # there would loop. Close-range safety is the safety layer's job.
                if along > ignore_within_m:
                    return BlockageReport(True, along, (x, y))
        travelled += length
        if travelled > lookahead_m:
            break
    return BlockageReport(False)

"""Runtime (non-architectural) obstacles: trolleys, beds, boxes, chairs, ...

Unlike the furniture baked into a layout, these objects can be placed, moved,
removed or made to *appear* while the simulation runs. Each one is an oriented
rectangle with an exact collision boundary used by:

* the virtual lidar (ray / rectangle intersection),
* the robot's physical guard and the safety layer (point / rectangle distance),
* pedestrians (they walk around them),
* the global planner, via the cells an obstacle blocks once the robot knows it.

The robot does **not** know an obstacle until its sensor has seen it
(``discovered``); undiscovered obstacles are only revealed by the lidar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.navigation.costmap import CostMap

# type -> (length along its own x axis, width), metres
OBSTACLE_DIMENSIONS: dict[str, tuple[float, float]] = {
    "trolley": (0.9, 0.55),
    "bed": (2.1, 1.0),
    "box": (0.6, 0.6),
    "chair": (0.5, 0.5),
    "table": (1.2, 0.8),
    "cabinet": (1.0, 0.5),
    "wheelchair": (0.75, 0.65),
    "equipment": (0.7, 0.7),
}


@dataclass(slots=True)
class DynamicObstacle:
    id: str
    type: str
    x: float
    y: float
    length: float
    width: float
    yaw: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    move_time_s: float = 0.0
    """Seconds left of motion (rolling trolley); 0 = static."""

    discovered: bool = False
    source: str = "scenario"

    # --------------------------------------------------------------- geometry
    def _local(self, px: float, py: float) -> tuple[float, float]:
        dx, dy = px - self.x, py - self.y
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return dx * c + dy * s, -dx * s + dy * c

    def distance_to(self, px: float, py: float) -> float:
        """Signed distance from a point to the rectangle boundary (negative inside)."""

        lx, ly = self._local(px, py)
        hx, hy = self.length / 2, self.width / 2
        qx, qy = abs(lx) - hx, abs(ly) - hy
        outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
        inside = min(max(qx, qy), 0.0)
        return outside + inside

    def ray_hit(self, ox: float, oy: float, dx: float, dy: float, max_t: float) -> float | None:
        """Distance along a unit ray to the rectangle (slab test in the local frame)."""

        lox, loy = self._local(ox, oy)
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        ldx, ldy = dx * c + dy * s, -dx * s + dy * c
        hx, hy = self.length / 2, self.width / 2
        t_min, t_max = 0.0, max_t
        for origin, direction, half in ((lox, ldx, hx), (loy, ldy, hy)):
            if abs(direction) < 1e-12:
                if abs(origin) > half:
                    return None
                continue
            t1 = (-half - origin) / direction
            t2 = (half - origin) / direction
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return None
        return t_min if t_min > 0 else None

    @property
    def radius(self) -> float:
        """Radius of the bounding circle."""

        return math.hypot(self.length, self.width) / 2

    def corners(self) -> list[tuple[float, float]]:
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        hx, hy = self.length / 2, self.width / 2
        return [
            (self.x + ax * c - ay * s, self.y + ax * s + ay * c)
            for ax, ay in ((hx, hy), (-hx, hy), (-hx, -hy), (hx, -hy))
        ]


@dataclass(slots=True)
class ObstacleField:
    obstacles: list[DynamicObstacle] = field(default_factory=list)
    version: int = 0
    _next_id: int = 1

    def add(self, type_: str, x: float, y: float, yaw: float = 0.0, *, length: float | None = None,
            width: float | None = None, source: str = "scenario", discovered: bool = False) -> DynamicObstacle:
        if type_ not in OBSTACLE_DIMENSIONS:
            raise ValueError(f"Unknown obstacle type '{type_}'")
        default_length, default_width = OBSTACLE_DIMENSIONS[type_]
        obstacle = DynamicObstacle(
            id=f"O{self._next_id}", type=type_, x=x, y=y, yaw=yaw,
            length=length or default_length, width=width or default_width,
            source=source, discovered=discovered,
        )
        self._next_id += 1
        self.obstacles.append(obstacle)
        self.version += 1
        return obstacle

    def remove(self, obstacle_id: str) -> bool:
        before = len(self.obstacles)
        self.obstacles = [o for o in self.obstacles if o.id != obstacle_id]
        self.version += 1
        return len(self.obstacles) != before

    def clear(self) -> None:
        self.obstacles = []
        self.version += 1

    def get(self, obstacle_id: str) -> DynamicObstacle | None:
        return next((o for o in self.obstacles if o.id == obstacle_id), None)

    def nearest_distance(self, px: float, py: float) -> tuple[float, DynamicObstacle | None]:
        best, which = math.inf, None
        for obstacle in self.obstacles:
            if math.hypot(px - obstacle.x, py - obstacle.y) - obstacle.radius > best:
                continue
            distance = obstacle.distance_to(px, py)
            if distance < best:
                best, which = distance, obstacle
        return best, which

    def is_free(self, px: float, py: float, radius: float) -> bool:
        return self.nearest_distance(px, py)[0] >= radius

    def step(self, dt: float) -> bool:
        """Advance moving obstacles (e.g. a trolley rolling into a corridor)."""

        moved = False
        for obstacle in self.obstacles:
            if obstacle.move_time_s > 0:
                step = min(dt, obstacle.move_time_s)
                obstacle.x += obstacle.vx * step
                obstacle.y += obstacle.vy * step
                obstacle.move_time_s -= step
                moved = True
        if moved:
            self.version += 1
        return moved

    def blocked_cells(self, costmap: CostMap, inflation: float, only_discovered: bool = False) -> frozenset[int]:
        """Grid cells whose centre lies within ``inflation`` of an obstacle."""

        blocked: set[int] = set()
        cell = costmap.cell_size_m
        for obstacle in self.obstacles:
            if only_discovered and not obstacle.discovered:
                continue
            reach = obstacle.radius + inflation
            cx, cy = costmap.world_to_cell(obstacle.x, obstacle.y)
            span = int(reach / cell) + 1
            for gx in range(cx - span, cx + span + 1):
                for gy in range(cy - span, cy + span + 1):
                    if not costmap.in_bounds(gx, gy):
                        continue
                    wx, wy = costmap.cell_to_world(gx, gy)
                    if obstacle.distance_to(wx, wy) < inflation:
                        blocked.add(costmap.index(gx, gy))
        return frozenset(blocked)

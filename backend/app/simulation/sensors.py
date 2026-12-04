"""Virtual 2D lidar (planar laser scanner).

Every ray is cast for real:

* static map: Amanatides & Woo traversal of the occupancy grid; the first
  non-walkable cell (wall, layout furniture, outside) ends the ray at the
  exact cell boundary;
* runtime obstacles: exact ray / oriented-rectangle intersection;
* humans: ray / circle intersection with each body radius.

The nearest of the three is the measured range. The frontend's blue sensor fan
is drawn from these ranges, so the visualisation *is* the measurement.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.environment.enums import CellKind
from app.navigation.costmap import CostMap
from app.simulation.obstacles import ObstacleField
from app.simulation.pedestrians import Pedestrian

HIT_NONE, HIT_WALL, HIT_FURNITURE, HIT_OBSTACLE, HIT_HUMAN = 0, 1, 2, 3, 4
HIT_NAMES = {HIT_NONE: "none", HIT_WALL: "wall", HIT_FURNITURE: "furniture", HIT_OBSTACLE: "obstacle", HIT_HUMAN: "human"}


@dataclass(slots=True)
class LidarConfig:
    range_m: float = 6.0
    fov_deg: float = 240.0
    rays: int = 121
    mount_forward_m: float = 0.12
    update_every_ticks: int = 2  # 10 Hz on a 20 Hz simulation


@dataclass(slots=True)
class LidarScan:
    origin_x: float
    origin_y: float
    heading: float
    angle_min: float
    angle_step: float
    range_max: float
    ranges: list[float] = field(default_factory=list)
    hits: list[int] = field(default_factory=list)
    hit_ids: list[str | None] = field(default_factory=list)

    def angle(self, i: int) -> float:
        return self.heading + self.angle_min + i * self.angle_step

    def point(self, i: int) -> tuple[float, float]:
        a = self.angle(i)
        return self.origin_x + math.cos(a) * self.ranges[i], self.origin_y + math.sin(a) * self.ranges[i]

    def hit_points(self, kinds: tuple[int, ...] = (HIT_WALL, HIT_FURNITURE, HIT_OBSTACLE, HIT_HUMAN)) -> list[tuple[float, float, int]]:
        return [(*self.point(i), self.hits[i]) for i in range(len(self.ranges)) if self.hits[i] in kinds]

    def ids_of(self, kind: int) -> set[str]:
        return {hid for hid, hit in zip(self.hit_ids, self.hits) if hit == kind and hid is not None}

    def min_range(self, kind: int | None = None) -> float | None:
        values = [r for r, h in zip(self.ranges, self.hits) if h != HIT_NONE and (kind is None or h == kind)]
        return min(values) if values else None


class Lidar:
    def __init__(self, costmap: CostMap, config: LidarConfig | None = None) -> None:
        self.costmap = costmap
        self.config = config or LidarConfig()
        grid = costmap.hospital_map.grid
        self._occupancy = [
            HIT_NONE if cell.walkable else (HIT_FURNITURE if cell.kind is CellKind.OBSTACLE else HIT_WALL)
            for cell in grid.iter_cells()
        ]

    def scan(self, x: float, y: float, heading: float, obstacles: ObstacleField,
             pedestrians: list[Pedestrian]) -> LidarScan:
        cfg = self.config
        fov = math.radians(min(360.0, cfg.fov_deg))
        rays = max(2, cfg.rays)
        step = fov / (rays - 1) if fov < 2 * math.pi else fov / rays
        ox = x + math.cos(heading) * cfg.mount_forward_m
        oy = y + math.sin(heading) * cfg.mount_forward_m
        scan = LidarScan(ox, oy, heading, -fov / 2, step, cfg.range_m)

        # only consider objects that can be within range
        reach = cfg.range_m
        near_obstacles = [o for o in obstacles.obstacles if math.hypot(o.x - ox, o.y - oy) - o.radius <= reach]
        near_people = [p for p in pedestrians if math.hypot(p.x - ox, p.y - oy) - p.radius <= reach]

        for i in range(rays):
            angle = heading - fov / 2 + i * step
            dx, dy = math.cos(angle), math.sin(angle)
            best, kind, hit_id = self._cast_static(ox, oy, dx, dy, reach)
            for obstacle in near_obstacles:
                t = obstacle.ray_hit(ox, oy, dx, dy, best)
                if t is not None and t < best:
                    best, kind, hit_id = t, HIT_OBSTACLE, obstacle.id
            for person in near_people:
                t = _ray_circle(ox, oy, dx, dy, person.x, person.y, person.radius)
                if t is not None and t < best:
                    best, kind, hit_id = t, HIT_HUMAN, person.id
            scan.ranges.append(best)
            scan.hits.append(kind)
            scan.hit_ids.append(hit_id)
        return scan

    def _cast_static(self, ox: float, oy: float, dx: float, dy: float, max_r: float) -> tuple[float, int, str | None]:
        cm = self.costmap
        size = cm.cell_size_m
        cx, cy = int(ox // size), int(oy // size)
        step_x = 1 if dx > 0 else -1
        step_y = 1 if dy > 0 else -1
        t_max_x = (((cx + (1 if dx > 0 else 0)) * size - ox) / dx) if abs(dx) > 1e-12 else math.inf
        t_max_y = (((cy + (1 if dy > 0 else 0)) * size - oy) / dy) if abs(dy) > 1e-12 else math.inf
        t_delta_x = size / abs(dx) if abs(dx) > 1e-12 else math.inf
        t_delta_y = size / abs(dy) if abs(dy) > 1e-12 else math.inf
        t = 0.0
        width, height = cm.width, cm.height
        while t <= max_r:
            if not (0 <= cx < width and 0 <= cy < height):
                return t, HIT_WALL, None
            code = self._occupancy[cy * width + cx]
            if code != HIT_NONE:
                return t, code, None
            if t_max_x < t_max_y:
                cx += step_x
                t = t_max_x
                t_max_x += t_delta_x
            else:
                cy += step_y
                t = t_max_y
                t_max_y += t_delta_y
        return max_r, HIT_NONE, None


def _ray_circle(ox: float, oy: float, dx: float, dy: float, cx: float, cy: float, r: float) -> float | None:
    fx, fy = ox - cx, oy - cy
    b = fx * dx + fy * dy
    c = fx * fx + fy * fy - r * r
    disc = b * b - c
    if disc < 0:
        return None
    root = math.sqrt(disc)
    t = -b - root
    if t > 0:
        return t
    t = -b + root
    return 0.0 if t > 0 else None  # origin inside the circle

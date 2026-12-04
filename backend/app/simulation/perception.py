"""Simulated perception layer.

:class:`GroundTruthPerception` reads the simulator's *known* pedestrian positions
and applies the limits a real sensor would have: range, field of view and
occlusion by walls (grid ray-casting). It is deliberately kept behind the
:class:`PerceptionProvider` interface so a camera-based detector (a later phase)
can replace it without touching the safety logic. It is not a trained model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from app.environment.enums import CellKind
from app.navigation.costmap import CostMap
from app.simulation.pedestrians import Pedestrian
from app.simulation.robot import Robot, wrap_angle


@dataclass(slots=True)
class Detection:
    """One tracked human relative to the robot."""

    pedestrian_id: str
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    distance_m: float
    gap_m: float
    bearing_rad: float
    closing_speed: float
    ttc_s: float | None
    closest_approach_m: float
    in_path: bool
    in_front: bool
    risk: str = "none"


class PerceptionProvider(Protocol):
    sensor_range_m: float

    def sense(self, robot: Robot, pedestrians: list[Pedestrian]) -> list[Detection]: ...


class GroundTruthPerception:
    """Range-, FOV- and occlusion-limited view of the simulator's ground truth."""

    def __init__(self, costmap: CostMap, sensor_range_m: float = 6.0, fov_deg: float = 360.0) -> None:
        self.costmap = costmap
        self.sensor_range_m = sensor_range_m
        self.fov_rad = math.radians(fov_deg)
        grid = costmap.hospital_map.grid
        # Walls occlude; furniture is assumed low enough to see over.
        self._occluder = [
            cell.kind in (CellKind.WALL, CellKind.VOID) for cell in grid.iter_cells()
        ]

    def sense(self, robot: Robot, pedestrians: list[Pedestrian], visible_ids: set[str] | None = None) -> list[Detection]:
        """Track humans. With ``visible_ids`` (from a lidar scan) only people the
        laser actually hit are reported; positions/velocities are ground truth."""

        detections: list[Detection] = []
        path = robot.remaining_polyline(4.5)
        rvx = robot.speed * math.cos(robot.heading)
        rvy = robot.speed * math.sin(robot.heading)
        for ped in pedestrians:
            if visible_ids is not None and ped.id not in visible_ids:
                continue
            dx, dy = ped.x - robot.x, ped.y - robot.y
            distance = math.hypot(dx, dy)
            if distance > self.sensor_range_m:
                continue
            bearing = wrap_angle(math.atan2(dy, dx) - robot.heading)
            if self.fov_rad < 2 * math.pi and abs(bearing) > self.fov_rad / 2:
                continue
            if not self.line_of_sight(robot.x, robot.y, ped.x, ped.y):
                continue
            pvx, pvy = ped.velocity
            wx, wy = pvx - rvx, pvy - rvy  # pedestrian velocity relative to robot
            radius_sum = ped.radius + robot.params.radius_m
            closing = -(dx * wx + dy * wy) / distance if distance > 1e-6 else 0.0
            ttc, closest = _closest_approach(dx, dy, wx, wy)
            in_path = bool(path) and len(path) > 1 and _distance_to_polyline(ped.x, ped.y, path) < radius_sum + 0.3
            detections.append(
                Detection(
                    pedestrian_id=ped.id,
                    x=ped.x,
                    y=ped.y,
                    vx=pvx,
                    vy=pvy,
                    radius=ped.radius,
                    distance_m=distance,
                    gap_m=max(0.0, distance - radius_sum),
                    bearing_rad=bearing,
                    closing_speed=closing,
                    ttc_s=ttc if ttc is not None and closest < radius_sum + 0.15 else None,
                    closest_approach_m=closest,
                    in_path=in_path,
                    in_front=abs(bearing) < math.radians(70),
                )
            )
        detections.sort(key=lambda d: d.distance_m)
        return detections

    def line_of_sight(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        """Grid ray-cast; False when a wall cell lies between the two points."""

        costmap = self.costmap
        steps = max(1, int(math.dist((x0, y0), (x1, y1)) / (costmap.cell_size_m * 0.5)))
        for i in range(1, steps):
            t = i / steps
            cx, cy = costmap.world_to_cell(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            if not costmap.in_bounds(cx, cy) or self._occluder[costmap.index(cx, cy)]:
                return False
        return True


def _closest_approach(px: float, py: float, wx: float, wy: float) -> tuple[float | None, float]:
    """Time and distance of closest approach under constant relative velocity."""

    w2 = wx * wx + wy * wy
    if w2 < 1e-6:
        return None, math.hypot(px, py)
    t = -(px * wx + py * wy) / w2
    if t <= 0:
        return None, math.hypot(px, py)
    return t, math.hypot(px + wx * t, py + wy * t)


def _distance_to_polyline(x: float, y: float, points: list[tuple[float, float]]) -> float:
    best = math.inf
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        sx, sy = bx - ax, by - ay
        seg = sx * sx + sy * sy
        t = 0.0 if seg < 1e-9 else max(0.0, min(1.0, ((x - ax) * sx + (y - ay) * sy) / seg))
        best = min(best, math.hypot(x - (ax + sx * t), y - (ay + sy * t)))
    return best

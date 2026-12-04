"""Robot kinematics and path following.

The robot is a unicycle (differential-drive abstraction): it can only move along
its heading and turn at a bounded rate. Speed changes are limited by acceleration
and deceleration bounds, so motion is always smooth. The robot follows the
planner's waypoints with a pure-pursuit style controller; it never teleports and
cannot enter a cell whose clearance is smaller than its own radius.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.navigation.costmap import CostMap
from app.navigation.local.base import LocalGoal, LocalScene, RobotLimits, RobotState
from app.navigation.local.pure_pursuit import PurePursuitPlanner
from app.simulation.obstacles import ObstacleField

_PURE_PURSUIT = PurePursuitPlanner()
_EMPTY_SCENE = LocalScene(clearance=lambda x, y: 10.0)


@dataclass(slots=True)
class RobotParams:
    radius_m: float = 0.35
    max_speed: float = 1.1
    accel: float = 0.6
    decel: float = 1.0
    emergency_decel: float = 3.0
    max_angular: float = 1.6
    heading_gain: float = 2.6
    rotate_in_place_deg: float = 65.0
    goal_tolerance_m: float = 0.25


def wrap_angle(angle: float) -> float:
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


@dataclass(slots=True)
class Robot:
    x: float
    y: float
    heading: float
    params: RobotParams = field(default_factory=RobotParams)
    speed: float = 0.0
    angular_speed: float = 0.0
    target_speed: float = 0.0
    odometer_m: float = 0.0
    path: list[tuple[float, float]] = field(default_factory=list)
    path_index: int = 1
    blocked_by_wall: bool = False

    # -------------------------------------------------------------- route API
    def set_path(self, waypoints: list[tuple[float, float]]) -> None:
        self.path = list(waypoints)
        self.path_index = 1 if len(self.path) > 1 else 0

    def clear_path(self) -> None:
        self.path = []
        self.path_index = 1

    @property
    def has_path(self) -> bool:
        return len(self.path) >= 2 and self.path_index < len(self.path)

    def distance_to_goal(self) -> float:
        if not self.path:
            return 0.0
        return math.dist((self.x, self.y), self.path[-1])

    def remaining_distance(self) -> float:
        if not self.has_path:
            return self.distance_to_goal() if self.path else 0.0
        total = math.dist((self.x, self.y), self.path[self.path_index])
        for i in range(self.path_index, len(self.path) - 1):
            total += math.dist(self.path[i], self.path[i + 1])
        return total

    def remaining_polyline(self, max_length_m: float = 6.0) -> list[tuple[float, float]]:
        """The next ``max_length_m`` of the route starting at the robot."""

        points = [(self.x, self.y)]
        if not self.has_path:
            return points
        travelled = 0.0
        for i in range(self.path_index, len(self.path)):
            segment = math.dist(points[-1], self.path[i])
            if travelled + segment >= max_length_m:
                t = (max_length_m - travelled) / segment if segment > 0 else 0.0
                last = points[-1]
                points.append((last[0] + (self.path[i][0] - last[0]) * t, last[1] + (self.path[i][1] - last[1]) * t))
                break
            points.append(self.path[i])
            travelled += segment
        return points

    # ------------------------------------------------------------------ control
    def state(self) -> RobotState:
        return RobotState(self.x, self.y, self.heading, self.speed, self.angular_speed)

    def limits(self) -> RobotLimits:
        p = self.params
        return RobotLimits(
            radius=p.radius_m, max_speed=p.max_speed, accel=p.accel, decel=p.decel,
            max_angular=p.max_angular, heading_gain=p.heading_gain, rotate_in_place_deg=p.rotate_in_place_deg,
        )

    def update_progress(self) -> bool:
        """Advance past reached waypoints. Returns True when the route is complete."""

        if not self.has_path:
            return bool(self.path) and self.path_index >= len(self.path)
        self._advance_waypoints()
        return self.path_index >= len(self.path)

    def local_goal(self) -> LocalGoal:
        return LocalGoal(
            carrot=self.lookahead_point(),
            goal=self.path[-1] if self.path else (self.x, self.y),
            distance_to_goal=self.remaining_distance(),
            path=self.remaining_polyline(6.0),
        )

    def apply_command(self, v_cmd: float, omega_cmd: float, dt: float, costmap: CostMap, emergency: bool,
                      obstacles: ObstacleField | None = None) -> None:
        """Execute a (validated) velocity command with the robot's dynamic limits."""

        p = self.params
        v_cmd = max(0.0, min(p.max_speed, v_cmd))
        omega_cmd = max(-p.max_angular, min(p.max_angular, omega_cmd))
        self.target_speed = v_cmd
        if v_cmd > self.speed:
            self.speed = min(v_cmd, self.speed + p.accel * dt)
        else:
            rate = p.emergency_decel if emergency else p.decel
            self.speed = max(v_cmd, self.speed - rate * dt)
        self.angular_speed = omega_cmd

        new_heading = wrap_angle(self.heading + self.angular_speed * dt)
        nx = self.x + self.speed * math.cos(new_heading) * dt
        ny = self.y + self.speed * math.sin(new_heading) * dt
        # Physical guard: the robot body may never intersect a wall or an obstacle.
        hits_wall = costmap.clearance_at_point(nx, ny) < p.radius_m * 0.85
        hits_object = obstacles is not None and not obstacles.is_free(nx, ny, p.radius_m * 0.95)
        if self.speed > 0 and (hits_wall or hits_object):
            self.blocked_by_wall = True
            self.speed = 0.0
            nx, ny = self.x, self.y
        else:
            self.blocked_by_wall = False
        self.odometer_m += math.dist((self.x, self.y), (nx, ny))
        self.x, self.y, self.heading = nx, ny, new_heading

    def step(self, dt: float, costmap: CostMap, speed_factor: float, emergency: bool) -> bool:
        """Pure-pursuit step (compatibility wrapper). Returns True on arrival."""

        arrived = self.update_progress()
        if arrived or not self.has_path:
            self.apply_command(0.0, 0.0, dt, costmap, emergency)
            if arrived:
                self.clear_path()
            return arrived
        command = _PURE_PURSUIT.compute(self.state(), self.limits(), self.local_goal(), _EMPTY_SCENE, dt)
        self.apply_command(command.v * speed_factor, command.omega, dt, costmap, emergency)
        return False

    def lookahead_point(self) -> tuple[float, float]:
        return self._lookahead_point()

    def _advance_waypoints(self) -> None:
        while self.path_index < len(self.path):
            wx, wy = self.path[self.path_index]
            last = self.path_index == len(self.path) - 1
            reach = self.params.goal_tolerance_m if last else 0.45
            if math.dist((self.x, self.y), (wx, wy)) <= reach:
                self.path_index += 1
                continue
            # passed the waypoint (projection beyond it along the segment)?
            if not last and self.path_index > 0:
                ax, ay = self.path[self.path_index - 1]
                sx, sy = wx - ax, wy - ay
                seg = sx * sx + sy * sy
                if seg > 1e-9 and ((self.x - ax) * sx + (self.y - ay) * sy) / seg > 1.0:
                    self.path_index += 1
                    continue
            break

    def _lookahead_point(self) -> tuple[float, float]:
        lookahead = max(0.6, min(1.3, 0.6 + 0.6 * self.speed))
        point = (self.x, self.y)
        remaining = lookahead
        for i in range(self.path_index, len(self.path)):
            nxt = self.path[i]
            seg = math.dist(point, nxt)
            if seg >= remaining:
                t = remaining / seg
                return point[0] + (nxt[0] - point[0]) * t, point[1] + (nxt[1] - point[1]) * t
            remaining -= seg
            point = nxt
        return self.path[-1]

"""ORCA – Optimal Reciprocal Collision Avoidance (van den Berg, Guy, Lin & Manocha, 2011).

The robot is treated as a holonomic disc for the velocity computation:

1. Preferred velocity: towards the route's look-ahead point.
2. For every neighbour an ORCA half-plane of permitted velocities is built from
   its velocity obstacle over a time horizon:
   * humans: current position + velocity (constant-velocity motion model),
     **responsibility 1.0**. People are not assumed to cooperate, so the robot
     takes the whole avoidance effort (velocity-obstacle behaviour);
   * static obstacles: nearby sensor hit points as zero-velocity discs with a
     shorter horizon.
3. A 2D linear program (RVO2's linearProgram2/3) finds the permitted velocity
   closest to the preferred one, within the maximum speed.
4. That holonomic velocity becomes (v, omega) for the unicycle base.

The linear-program code follows the reference RVO2 library structure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.navigation.local.base import (
    LocalGoal,
    LocalScene,
    RobotLimits,
    RobotState,
    VelocityCommand,
    approach_speed,
    unicycle_from_heading,
)

EPS = 1e-6
Vec = tuple[float, float]


@dataclass(slots=True)
class Line:
    point: Vec
    direction: Vec


def _det(a: Vec, b: Vec) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1]


def orca_line(rel_pos: Vec, rel_vel: Vec, own_vel: Vec, radius: float, time_horizon: float,
              time_step: float, responsibility: float) -> Line:
    """ORCA half-plane induced by one neighbour (RVO2 formulation)."""

    dist_sq = _dot(rel_pos, rel_pos)
    r_sq = radius * radius
    inv_th = 1.0 / time_horizon
    if dist_sq > r_sq:
        w = (rel_vel[0] - inv_th * rel_pos[0], rel_vel[1] - inv_th * rel_pos[1])
        w_len_sq = _dot(w, w)
        dot1 = _dot(w, rel_pos)
        if dot1 < 0.0 and dot1 * dot1 > r_sq * w_len_sq:
            w_len = math.sqrt(w_len_sq)
            unit = (w[0] / w_len, w[1] / w_len)
            direction = (unit[1], -unit[0])
            u = ((radius * inv_th - w_len) * unit[0], (radius * inv_th - w_len) * unit[1])
        else:
            leg = math.sqrt(dist_sq - r_sq)
            if _det(rel_pos, w) > 0.0:
                direction = (
                    (rel_pos[0] * leg - rel_pos[1] * radius) / dist_sq,
                    (rel_pos[0] * radius + rel_pos[1] * leg) / dist_sq,
                )
            else:
                direction = (
                    -(rel_pos[0] * leg + rel_pos[1] * radius) / dist_sq,
                    -(-rel_pos[0] * radius + rel_pos[1] * leg) / dist_sq,
                )
            dot2 = _dot(rel_vel, direction)
            u = (dot2 * direction[0] - rel_vel[0], dot2 * direction[1] - rel_vel[1])
    else:
        inv_ts = 1.0 / time_step
        w = (rel_vel[0] - inv_ts * rel_pos[0], rel_vel[1] - inv_ts * rel_pos[1])
        w_len = math.sqrt(_dot(w, w)) or EPS
        unit = (w[0] / w_len, w[1] / w_len)
        direction = (unit[1], -unit[0])
        u = ((radius * inv_ts - w_len) * unit[0], (radius * inv_ts - w_len) * unit[1])
    return Line((own_vel[0] + responsibility * u[0], own_vel[1] + responsibility * u[1]), direction)


def _lp1(lines: list[Line], i: int, radius: float, opt: Vec, direction_opt: bool) -> Vec | None:
    line = lines[i]
    dot = _dot(line.point, line.direction)
    disc = dot * dot + radius * radius - _dot(line.point, line.point)
    if disc < 0.0:
        return None
    sq = math.sqrt(disc)
    t_left, t_right = -dot - sq, -dot + sq
    for j in range(i):
        denom = _det(line.direction, lines[j].direction)
        numer = _det(lines[j].direction, (line.point[0] - lines[j].point[0], line.point[1] - lines[j].point[1]))
        if abs(denom) <= EPS:
            if numer < 0.0:
                return None
            continue
        t = numer / denom
        if denom >= 0.0:
            t_right = min(t_right, t)
        else:
            t_left = max(t_left, t)
        if t_left > t_right:
            return None
    if direction_opt:
        t = t_right if _dot(opt, line.direction) > 0.0 else t_left
    else:
        t = _dot(line.direction, (opt[0] - line.point[0], opt[1] - line.point[1]))
        t = min(max(t, t_left), t_right)
    return (line.point[0] + t * line.direction[0], line.point[1] + t * line.direction[1])


def _lp2(lines: list[Line], radius: float, opt: Vec, direction_opt: bool) -> tuple[int, Vec]:
    if direction_opt:
        result = (opt[0] * radius, opt[1] * radius)
    elif _dot(opt, opt) > radius * radius:
        n = math.sqrt(_dot(opt, opt))
        result = (opt[0] / n * radius, opt[1] / n * radius)
    else:
        result = opt
    for i, line in enumerate(lines):
        if _det(line.direction, (line.point[0] - result[0], line.point[1] - result[1])) > 0.0:
            candidate = _lp1(lines, i, radius, opt, direction_opt)
            if candidate is None:
                return i, result
            result = candidate
    return len(lines), result


def _lp3(lines: list[Line], begin: int, radius: float, result: Vec) -> Vec:
    """Minimise the maximum constraint violation when the LP is infeasible."""

    distance = 0.0
    for i in range(begin, len(lines)):
        li = lines[i]
        if _det(li.direction, (li.point[0] - result[0], li.point[1] - result[1])) > distance:
            projected: list[Line] = []
            for j in range(i):
                lj = lines[j]
                determinant = _det(li.direction, lj.direction)
                if abs(determinant) <= EPS:
                    if _dot(li.direction, lj.direction) > 0.0:
                        continue
                    point = (0.5 * (li.point[0] + lj.point[0]), 0.5 * (li.point[1] + lj.point[1]))
                else:
                    t = _det(lj.direction, (li.point[0] - lj.point[0], li.point[1] - lj.point[1])) / determinant
                    point = (li.point[0] + t * li.direction[0], li.point[1] + t * li.direction[1])
                d = (lj.direction[0] - li.direction[0], lj.direction[1] - li.direction[1])
                n = math.sqrt(_dot(d, d)) or EPS
                projected.append(Line(point, (d[0] / n, d[1] / n)))
            temp = result
            fail, candidate = _lp2(projected, radius, (-li.direction[1], li.direction[0]), True)
            result = temp if fail < len(projected) else candidate
            distance = _det(li.direction, (li.point[0] - result[0], li.point[1] - result[1]))
    return result


def solve_orca(lines: list[Line], max_speed: float, preferred: Vec) -> Vec:
    fail, result = _lp2(lines, max_speed, preferred, False)
    if fail < len(lines):
        result = _lp3(lines, fail, max_speed, result)
    return result


class ORCAPlanner:
    name = "orca"

    def __init__(self, time_horizon_s: float = 2.5, obstacle_horizon_s: float = 1.2, time_step_s: float = 0.1,
                 static_point_radius: float = 0.08, point_reach_m: float = 2.2, max_points: int = 24,
                 human_responsibility: float = 1.0, safety_margin_m: float = 0.08) -> None:
        self.time_horizon_s = time_horizon_s
        self.obstacle_horizon_s = obstacle_horizon_s
        self.time_step_s = time_step_s
        self.static_point_radius = static_point_radius
        self.point_reach_m = point_reach_m
        self.max_points = max_points
        self.human_responsibility = human_responsibility
        self.safety_margin_m = safety_margin_m

    def compute(self, state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene,
                dt: float) -> VelocityCommand:
        speed = min(limits.max_speed, approach_speed(limits, goal.distance_to_goal))
        to_carrot = (goal.carrot[0] - state.x, goal.carrot[1] - state.y)
        dist = math.hypot(*to_carrot)
        preferred = (to_carrot[0] / dist * speed, to_carrot[1] / dist * speed) if dist > EPS else (0.0, 0.0)
        own = (state.v * math.cos(state.heading), state.v * math.sin(state.heading))
        robot_r = limits.radius + self.safety_margin_m

        lines: list[Line] = []
        for human in scene.humans:
            rel_pos = (human.x - state.x, human.y - state.y)
            if math.hypot(*rel_pos) > 6.0:
                continue
            rel_vel = (own[0] - human.vx, own[1] - human.vy)
            lines.append(orca_line(rel_pos, rel_vel, own, robot_r + human.radius, self.time_horizon_s,
                                   self.time_step_s, self.human_responsibility))
        points = sorted(
            (p for p in scene.points + scene.static_points
             if math.hypot(p[0] - state.x, p[1] - state.y) < self.point_reach_m),
            key=lambda p: math.hypot(p[0] - state.x, p[1] - state.y),
        )[: self.max_points]
        for px, py in points:
            rel_pos = (px - state.x, py - state.y)
            lines.append(orca_line(rel_pos, own, own, robot_r + self.static_point_radius,
                                   self.obstacle_horizon_s, self.time_step_s, 1.0))

        velocity = solve_orca(lines, max(speed, 1e-3), preferred) if lines else preferred
        magnitude = math.hypot(*velocity)
        if magnitude < 0.03:
            # no useful velocity: turn towards the route while standing still
            bearing = math.atan2(to_carrot[1], to_carrot[0])
            _, omega = unicycle_from_heading(state, limits, bearing, 0.0)
            return VelocityCommand(0.0, omega * 0.5, self.name, "holding: no collision-free velocity", len(lines))
        v, omega = unicycle_from_heading(state, limits, math.atan2(velocity[1], velocity[0]), magnitude)
        return VelocityCommand(v, omega, self.name, candidates=len(lines))

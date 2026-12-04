"""Dynamic Window Approach (Fox, Burgard & Thrun, 1997).

1. **Dynamic window**: the (v, omega) pairs reachable within one control period
   given the robot's acceleration limits (and the absolute speed limits).
2. **Rollout**: each sampled pair is simulated as a circular arc for
   ``horizon_s`` seconds.
3. **Admissibility**: an arc is rejected if the robot body would touch a wall,
   furniture, a runtime obstacle (sensor points) or a human at their
   *predicted* position at that time, or if the robot could not brake before
   the closest obstacle on the arc (v <= sqrt(2 * decel * clearance)).
4. **Objective**: weighted sum of heading towards the route's look-ahead point,
   clearance, speed, and closeness to the global route.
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
    wrap,
)


class DWAPlanner:
    name = "dwa"

    def __init__(
        self,
        horizon_s: float = 1.6,
        rollout_dt: float = 0.2,
        window_s: float = 0.3,
        v_samples: int = 7,
        w_samples: int = 11,
        w_heading: float = 0.8,
        w_clearance: float = 0.5,
        w_speed: float = 0.35,
        w_path: float = 0.4,
        w_progress: float = 0.9,
        clearance_cap_m: float = 0.3,
        carrot_distance_m: float = 2.0,
        min_gap_m: float = 0.04,
        point_reach_m: float = 3.5,
    ) -> None:
        self.horizon_s = horizon_s
        self.rollout_dt = rollout_dt
        self.window_s = window_s
        self.v_samples = v_samples
        self.w_samples = w_samples
        self.weights = (w_heading, w_clearance, w_speed, w_path)
        self.w_progress = w_progress
        # Clearance above the cap is "safe enough": it must not compete with progress,
        # otherwise standing still (maximum clearance) beats driving.
        self.clearance_cap_m = clearance_cap_m
        self.carrot_distance_m = carrot_distance_m
        self.min_gap_m = min_gap_m
        self.point_reach_m = point_reach_m

    def dynamic_window(self, state: RobotState, limits: RobotLimits, top_speed: float) -> tuple[float, float, float, float]:
        w = self.window_s
        v_lo = max(0.0, state.v - limits.decel * w)
        v_hi = min(top_speed, state.v + limits.accel * w)
        v_hi = max(v_hi, v_lo)
        w_lo = max(-limits.max_angular, state.omega - limits.angular_accel * w)
        w_hi = min(limits.max_angular, state.omega + limits.angular_accel * w)
        return v_lo, v_hi, w_lo, w_hi

    def compute(self, state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene,
                dt: float) -> VelocityCommand:
        top_speed = min(limits.max_speed, approach_speed(limits, goal.distance_to_goal))
        v_lo, v_hi, w_lo, w_hi = self.dynamic_window(state, limits, top_speed)
        points = [p for p in scene.points if math.hypot(p[0] - state.x, p[1] - state.y) < self.point_reach_m]
        humans = [h for h in scene.humans if math.hypot(h.x - state.x, h.y - state.y) < self.point_reach_m + 2.0]
        w_heading, w_clear, w_speed, w_path = self.weights
        carrot = _point_along(goal.path, self.carrot_distance_m) if len(goal.path) > 1 else goal.carrot
        start_to_carrot = math.hypot(carrot[0] - state.x, carrot[1] - state.y)
        max_progress = max(1e-6, limits.max_speed * self.horizon_s)

        best: tuple[float, float, float] | None = None
        best_moving: tuple[float, float, float] | None = None
        evaluated = 0
        for i in range(self.v_samples):
            v = v_lo + (v_hi - v_lo) * i / max(1, self.v_samples - 1)
            for j in range(self.w_samples):
                omega = w_lo + (w_hi - w_lo) * j / max(1, self.w_samples - 1)
                evaluated += 1
                rollout = self._rollout(state, limits, v, omega, scene, points, humans)
                if rollout is None:
                    continue
                min_clear, fx, fy, fth = rollout
                # can the robot still brake before the closest obstacle on this arc?
                if v > math.sqrt(2.0 * limits.decel * max(0.0, min_clear)) + 1e-6:
                    continue
                heading_score = 1.0 - abs(wrap(math.atan2(carrot[1] - fy, carrot[0] - fx) - fth)) / math.pi
                # Clearance only penalises arcs that come closer than the safety band;
                # beyond it, more distance must not outweigh making progress.
                clear_penalty = max(0.0, self.clearance_cap_m - min_clear) / self.clearance_cap_m
                speed_score = v / max(limits.max_speed, 1e-6)
                progress = (start_to_carrot - math.hypot(carrot[0] - fx, carrot[1] - fy)) / max_progress
                deviation = _distance_to_polyline(fx, fy, goal.path) if len(goal.path) > 1 else 0.0
                score = (w_heading * heading_score - w_clear * clear_penalty + w_speed * speed_score
                         + self.w_progress * progress - w_path * min(deviation, 1.5))
                if best is None or score > best[0]:
                    best = (score, v, omega)
                if v > 0.02 and (best_moving is None or score > best_moving[0]):
                    best_moving = (score, v, omega)

        if best is None:
            return VelocityCommand(0.0, 0.0, self.name, "no admissible velocity in the dynamic window", evaluated)
        # stall breaker: do not stand still when an almost equally good forward option exists
        if best[1] <= 0.02 and best_moving is not None and best_moving[0] >= best[0] - 0.05:
            best = best_moving
        return VelocityCommand(best[1], best[2], self.name, candidates=evaluated)

    def _rollout(self, state: RobotState, limits: RobotLimits, v: float, omega: float, scene: LocalScene,
                 points: list[tuple[float, float]], humans: list) -> tuple[float, float, float, float] | None:
        x, y, th = state.x, state.y, state.heading
        min_clear = math.inf
        steps = max(1, int(self.horizon_s / self.rollout_dt))
        for k in range(1, steps + 1):
            th += omega * self.rollout_dt
            x += v * math.cos(th) * self.rollout_dt
            y += v * math.sin(th) * self.rollout_dt
            t = k * self.rollout_dt
            clear = scene.clearance(x, y) - limits.radius
            for px, py in points:
                d = math.hypot(px - x, py - y) - limits.radius
                if d < clear:
                    clear = d
            for human in humans:
                hx, hy = human.position_at(t)
                d = math.hypot(hx - x, hy - y) - limits.radius - human.radius
                if d < clear:
                    clear = d
            if clear < self.min_gap_m:
                return None
            min_clear = min(min_clear, clear)
            if v < 1e-3 and k >= 1:
                # rotating on the spot: one sample is representative
                break
        return min_clear, x, y, th


def _point_along(points: list[tuple[float, float]], distance: float) -> tuple[float, float]:
    remaining = distance
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        if length >= remaining:
            t = remaining / length if length > 0 else 0.0
            return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        remaining -= length
    return points[-1]


def _distance_to_polyline(x: float, y: float, points: list[tuple[float, float]]) -> float:
    best = math.inf
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        sx, sy = bx - ax, by - ay
        seg = sx * sx + sy * sy
        t = 0.0 if seg < 1e-9 else max(0.0, min(1.0, ((x - ax) * sx + (y - ay) * sy) / seg))
        best = min(best, math.hypot(x - ax - sx * t, y - ay - sy * t))
    return best

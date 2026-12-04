"""Human-aware safety controller.

Safe distance (between body centres) grows with robot speed::

    stop_distance = r_robot + r_human + margin + v * t_reaction + v^2 / (2 * a_emergency)
    slow_distance = stop_distance + slow_buffer + v * t_slow

Behaviour:

* **caution** – a relevant human (in the robot's path or in the frontal cone)
  closer than ``slow_distance`` or on a near-miss course: speed is scaled down
  linearly between the stop and slow distances.
* **stop** – a relevant human inside ``stop_distance`` or a near miss within one
  second: emergency deceleration to standstill.
* **resume** – only after the path has been continuously clear for
  ``resume_delay_s`` (hysteresis, so the robot does not stutter).
* **replan** – after ``replan_after_s`` of standing still the engine replans with
  nearby humans as temporary obstacles.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.navigation.local.base import LocalScene, MovingObstacle, VelocityCommand
from app.simulation.perception import Detection
from app.simulation.prediction import Conflict
from app.simulation.robot import Robot


@dataclass(slots=True)
class SafetyParams:
    margin_m: float = 0.3
    reaction_s: float = 0.25
    slow_buffer_m: float = 1.2
    slow_time_s: float = 1.0
    critical_ttc_s: float = 1.0
    caution_ttc_s: float = 2.5
    resume_delay_s: float = 1.2
    replan_after_s: float = 4.0
    replan_cooldown_s: float = 6.0
    min_caution_factor: float = 0.25


@dataclass(slots=True)
class SafetyDecision:
    state: str
    speed_factor: float
    emergency: bool
    stop_distance_m: float
    slow_distance_m: float
    reason: str
    blocking_id: str | None
    request_replan: bool


class SafetyController:
    def __init__(self, params: SafetyParams | None = None) -> None:
        self.params = params or SafetyParams()
        self.state = "clear"
        self.clear_for_s = 0.0
        self.stopped_for_s = 0.0
        self.since_replan_s = math.inf
        self.replans = 0
        self.last = SafetyDecision("clear", 1.0, False, 0.0, 0.0, "path clear", None, False)

    def reset(self) -> None:
        self.state = "clear"
        self.clear_for_s = 0.0
        self.stopped_for_s = 0.0
        self.since_replan_s = math.inf

    def distances(self, robot: Robot, human_radius: float = 0.25) -> tuple[float, float]:
        p = self.params
        v = max(0.0, robot.speed)
        stop = (
            robot.params.radius_m + human_radius + p.margin_m
            + v * p.reaction_s + v * v / (2.0 * robot.params.emergency_decel)
        )
        return stop, stop + p.slow_buffer_m + v * p.slow_time_s

    def evaluate(self, robot: Robot, detections: list[Detection], dt: float, moving_intent: bool) -> SafetyDecision:
        p = self.params
        self.since_replan_s += dt
        worst_factor = 1.0
        critical: Detection | None = None
        caution: Detection | None = None
        stop_d, slow_d = self.distances(robot)

        for det in detections:
            stop_i, slow_i = self.distances(robot, det.radius)
            relevant = det.in_path or det.in_front
            det.risk = "low" if det.distance_m < slow_i + 1.0 else "none"
            if not relevant:
                # very close humans beside/behind the robot are still noted
                if det.gap_m < 0.15 and moving_intent and det.in_front:
                    det.risk = "critical"
                continue
            near_miss_critical = det.ttc_s is not None and det.ttc_s < p.critical_ttc_s
            near_miss_caution = det.ttc_s is not None and det.ttc_s < p.caution_ttc_s
            if det.distance_m < stop_i or near_miss_critical:
                det.risk = "critical"
                if critical is None or det.distance_m < critical.distance_m:
                    critical = det
            elif det.distance_m < slow_i or near_miss_caution:
                factor = (det.distance_m - stop_i) / max(1e-6, slow_i - stop_i)
                if near_miss_caution and det.ttc_s is not None:
                    factor = min(factor, det.ttc_s / p.caution_ttc_s)
                factor = max(p.min_caution_factor, min(1.0, factor))
                if factor >= 0.95:
                    det.risk = "low"  # noticed, but no speed change needed
                    continue
                det.risk = "high" if factor < 0.5 else "medium"
                if factor < worst_factor:
                    worst_factor = factor
                    caution = det

        request_replan = False
        if critical is not None:
            self.state = "stop"
            self.clear_for_s = 0.0
        elif self.state == "stop":
            self.clear_for_s += dt
            if self.clear_for_s >= p.resume_delay_s:
                self.state = "caution" if caution else "clear"
        else:
            self.state = "caution" if caution else "clear"

        if self.state == "stop" and moving_intent:
            self.stopped_for_s += dt
            if self.stopped_for_s >= p.replan_after_s and self.since_replan_s >= p.replan_cooldown_s:
                request_replan = True
                self.since_replan_s = 0.0
                self.replans += 1
        else:
            self.stopped_for_s = 0.0

        if self.state == "stop":
            blocking = critical
            reason = (
                f"Emergency stop: {blocking.pedestrian_id} {blocking.distance_m:.1f} m away"
                if blocking
                else f"Holding: confirming path is clear ({self.clear_for_s:.1f}/{p.resume_delay_s:.1f} s)"
            )
            decision = SafetyDecision("stop", 0.0, critical is not None, stop_d, slow_d, reason,
                                      blocking.pedestrian_id if blocking else self.last.blocking_id, request_replan)
        elif self.state == "caution" and caution is not None:
            decision = SafetyDecision(
                "caution", worst_factor, False, stop_d, slow_d,
                f"Human {caution.pedestrian_id} {caution.distance_m:.1f} m ahead - reducing speed to "
                f"{worst_factor * 100:.0f}%",
                caution.pedestrian_id, False,
            )
        else:
            decision = SafetyDecision("clear", 1.0, False, stop_d, slow_d, "Path clear", None, False)
        self.last = decision
        return decision


# ---------------------------------------------------------------------------
# Command validation (override authority)
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class GuardDecision:
    v: float
    omega: float
    behavior: str
    """continue | slowing | stopping | waiting_for_crossing | holding"""

    overridden: bool
    reason: str
    emergency: bool
    proposed_v: float
    proposed_omega: float
    planner: str


class SafetyGuard:
    """Validates every velocity command before execution and may override it.

    Order of authority:
    1. human safety zones (``SafetyController``): stop or scale speed;
    2. crossing rule: if a walking person's predicted path crosses the robot's
       route roughly perpendicular to it soon, wait until they have passed;
    3. forward collision check: simulate the command for its braking horizon
       against walls/furniture (clearance field), sensed obstacles (lidar points)
       and predicted human positions; halve the speed until it is safe, or stop.
    """

    def __init__(self, margin_m: float = 0.05, check_dt: float = 0.1, crossing_window_s: float = 4.0,
                 crossing_cos: float = 0.55, crossing_min_speed: float = 0.35) -> None:
        self.margin_m = margin_m
        self.check_dt = check_dt
        self.crossing_window_s = crossing_window_s
        self.crossing_cos = crossing_cos
        self.crossing_min_speed = crossing_min_speed
        self.overrides = 0
        self.crossing_waits = 0
        self.crossing_release_ticks = 12  # 0.6 s at 20 Hz without a crossing conflict
        self._waiting_for: str | None = None
        self._crossing_clear_ticks = 0

    def reset(self) -> None:
        self._waiting_for = None
        self._crossing_clear_ticks = 0

    def validate(self, command: VelocityCommand, robot: Robot, scene: LocalScene, conflicts: list[Conflict],
                 humans: list[MovingObstacle], human_zone: SafetyDecision) -> GuardDecision:
        v, omega = command.v, command.omega
        behavior, reason, emergency = "continue", "Command accepted", False

        # 1. human safety zones
        if human_zone.state == "stop":
            if v > 1e-3 and robot.speed < 0.05 and self._separating(robot, humans, min(v, 0.25), omega):
                # standing still next to someone: only slow moves that open the gap to everyone
                v, behavior, reason = min(v, 0.25), "slowing", "Escaping: moving away from nearby people"
            else:
                v, behavior, reason, emergency = 0.0, "stopping", human_zone.reason, human_zone.emergency
        elif human_zone.state == "caution":
            v *= human_zone.speed_factor
            behavior, reason = "slowing", human_zone.reason

        # 2. pedestrians crossing the route: wait for them (with release hysteresis)
        crossing = self._crossing(robot, conflicts, humans)
        if crossing is not None:
            self._crossing_clear_ticks = 0
        elif self._waiting_for is not None:
            self._crossing_clear_ticks += 1
            if self._crossing_clear_ticks < self.crossing_release_ticks:
                crossing = (self._waiting_for, 0.0)
            else:
                self._waiting_for = None
        if crossing is not None and behavior != "stopping":
            if self._waiting_for != crossing[0]:
                self.crossing_waits += 1
            self._waiting_for = crossing[0]
            v, omega = 0.0, 0.0
            behavior = "waiting_for_crossing"
            reason = f"Waiting for {crossing[0]} to cross the route"

        # 3. forward collision check of the (possibly scaled) command
        if v > 1e-3:
            safe_v, hit = self._safe_speed(robot, scene, humans, v, omega)
            if safe_v < v - 1e-6:
                v = safe_v
                if v <= 1e-3:
                    behavior = "stopping"
                    emergency = robot.speed > 0.3
                else:
                    behavior = "slowing" if behavior == "continue" else behavior
                reason = f"Command limited: predicted contact with {hit}"

        overridden = abs(v - command.v) > 0.02 or abs(omega - command.omega) > 0.05
        if overridden:
            self.overrides += 1
        return GuardDecision(v, omega, behavior, overridden, reason, emergency, command.v, command.omega, command.planner)

    def _crossing(self, robot: Robot, conflicts: list[Conflict], humans: list[MovingObstacle]) -> tuple[str, float] | None:
        by_id = {h.id: h for h in humans}
        hx, hy = math.cos(robot.heading), math.sin(robot.heading)
        for conflict in conflicts:
            if conflict.time_s > self.crossing_window_s:
                break
            human = by_id.get(conflict.human_id)
            if human is None:
                continue
            speed = math.hypot(human.vx, human.vy)
            if speed < self.crossing_min_speed:
                continue
            cos = abs((human.vx * hx + human.vy * hy) / speed)
            ahead = (conflict.x - robot.x) * hx + (conflict.y - robot.y) * hy > 0.2
            if cos < self.crossing_cos and ahead:
                return conflict.human_id, conflict.time_s
        return None

    @staticmethod
    def _separating(robot: Robot, humans: list[MovingObstacle], v: float, omega: float, horizon: float = 0.6) -> bool:
        th = robot.heading + omega * horizon / 2
        x, y = robot.x + v * horizon * math.cos(th), robot.y + v * horizon * math.sin(th)
        near = [h for h in humans if math.hypot(h.x - robot.x, h.y - robot.y) < 2.0]
        return bool(near) and all(
            math.hypot(hx - x, hy - y) > math.hypot(h.x - robot.x, h.y - robot.y) + 0.03
            for h in near for hx, hy in (h.position_at(horizon),))

    def _safe_speed(self, robot: Robot, scene: LocalScene, humans: list[MovingObstacle], v: float,
                    omega: float) -> tuple[float, str]:
        hit = ""
        for _ in range(4):
            contact = self._first_contact(robot, scene, humans, v, omega)
            if contact is None:
                return v, hit
            hit = contact
            v *= 0.5
            if v < 0.05:
                break
        return 0.0, hit

    def _first_contact(self, robot: Robot, scene: LocalScene, humans: list[MovingObstacle], v: float,
                       omega: float) -> str | None:
        p = robot.params
        horizon = max(0.6, v / p.decel + 0.4)
        x, y, th = robot.x, robot.y, robot.heading
        radius = p.radius_m + self.margin_m
        steps = max(1, int(horizon / self.check_dt))
        start_clear = scene.clearance(x, y)
        # Walls and fixed furniture: the global planner already guarantees the route
        # fits the robot, so only real contact is vetoed (no extra margin; otherwise
        # narrow doorways become impassable). Moving out of a tight spot is allowed.
        # just inside the 1 cm contact tolerance used by the metrics, plus a speed-dependent
        # margin for the gap between this arc model and the real (lagging) dynamics
        wall_limit = p.radius_m - 0.004 + 0.05 * v
        for k in range(1, steps + 1):
            th += omega * self.check_dt
            x += v * math.cos(th) * self.check_dt
            y += v * math.sin(th) * self.check_dt
            t = k * self.check_dt
            clear = scene.clearance(x, y)
            if clear < wall_limit and clear < start_clear:
                return f"wall/furniture in {t:.1f} s"
            for px, py in scene.points:
                if math.hypot(px - x, py - y) < radius and math.hypot(px - robot.x, py - robot.y) > math.hypot(px - x, py - y) - 1e-6:
                    return f"obstacle in {t:.1f} s"
            for human in humans:
                hx, hy = human.position_at(t)
                if math.hypot(hx - x, hy - y) < radius + human.radius:
                    return f"{human.id} in {t:.1f} s"
        return None

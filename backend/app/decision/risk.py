"""Weighted risk model and time-to-collision estimation.

Risk score (all factors in [0, 1]):

    R = sum_i w_i * f_i / sum_i w_i

    f_distance   = clamp(1 - gap / d_safe)                  gap = nearest footprint gap
    f_velocity   = clamp(closing_speed / v_ref)             0 when moving apart
    f_collision  = 1 if d_min <= 0 else exp(-d_min^2 / (2 sigma^2))   d_min = predicted
                   closest footprint gap within the horizon (0 if no approach)
    f_ttc        = clamp(1 - ttc / ttc_horizon)              0 when no collision course
    f_density    = clamp(near_hits / (rays * density_ref))  lidar hits on obstacles/humans < 2.5 m
    f_congestion = clamp(people_within_4m / capacity)
    f_clearance  = clamp(1 - route_clearance / clearance_ref)

Levels: LOW < moderate <= MODERATE < high <= HIGH < critical <= CRITICAL.
A heuristic for the simulation; not a validated safety measure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.decision.schemas import DecisionContext, HumanObservation, RiskAssessment, RiskLevel, TTCEstimate


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


@dataclass
class RiskConfig:
    weights: dict[str, float] = field(default_factory=lambda: {
        "distance": 0.25, "relative_velocity": 0.12, "collision_probability": 0.2, "ttc": 0.2,
        "obstacle_density": 0.06, "congestion": 0.09, "route_clearance": 0.08,
    })
    safe_distance_m: float = 2.5
    reference_speed: float = 2.0
    ttc_horizon_s: float = 5.0
    sigma_m: float = 0.35
    density_reference: float = 0.25
    congestion_capacity: int = 6
    congestion_radius_m: float = 4.0
    clearance_reference_m: float = 1.0
    moderate: float = 0.3
    high: float = 0.55
    critical: float = 0.75
    # imminent-collision floor (same thresholds as the SafetyController): a contact
    # predicted within these times can never be averaged away by calm surroundings
    critical_ttc_s: float = 1.0
    high_ttc_s: float = 2.5

    def level(self, score: float) -> RiskLevel:
        if score >= self.critical:
            return RiskLevel.CRITICAL
        if score >= self.high:
            return RiskLevel.HIGH
        if score >= self.moderate:
            return RiskLevel.MODERATE
        return RiskLevel.LOW


def analytic_ttc(px: float, py: float, vx: float, vy: float, radius_sum: float) -> float | None:
    """Earliest t >= 0 with |p + v t| = R (p, v relative). None if paths never meet or diverge."""

    c = px * px + py * py - radius_sum * radius_sum
    if c <= 0:
        return 0.0
    a = vx * vx + vy * vy
    b = 2 * (px * vx + py * vy)
    if a < 1e-9 or b >= 0:  # no relative motion, or moving apart
        return None
    disc = b * b - 4 * a * c
    if disc < 0:  # closest approach stays outside R
        return None
    return (-b - math.sqrt(disc)) / (2 * a)


def estimate_ttc(ctx: DecisionContext, human: HumanObservation, horizon_s: float) -> TTCEstimate:
    r = ctx.robot
    rvx, rvy = r.speed * math.cos(r.heading), r.speed * math.sin(r.heading)
    px, py = human.x - r.x, human.y - r.y
    vx, vy = human.vx - rvx, human.vy - rvy
    radius_sum = ctx.robot_radius + human.radius
    dist = math.hypot(px, py)
    closing = -(px * vx + py * vy) / dist if dist > 1e-6 else 0.0
    # closest approach under constant relative velocity
    a = vx * vx + vy * vy
    t_star = clamp(-(px * vx + py * vy) / a, 0.0, horizon_s) if a > 1e-9 else 0.0
    closest = math.hypot(px + vx * t_star, py + vy * t_star) - radius_sum

    if human.predicted and len(ctx.route_ahead) > 1:
        # sample the robot along its route against the predicted trajectory
        speed = max(r.speed, 0.3)
        robot_pts = _timeline(ctx.route_ahead, speed, human.predicted_dt, len(human.predicted))
        best = math.inf
        for k, ((hx, hy), (qx, qy)) in enumerate(zip(human.predicted, robot_pts)):
            gap = math.hypot(hx - qx, hy - qy) - radius_sum
            best = min(best, gap)
            if gap <= 0:
                return TTCEstimate(human_id=human.id, ttc_s=(k + 1) * human.predicted_dt, method="predicted",
                                   closest_distance_m=round(max(best, 0.0), 3), closing_speed=closing)
        closest = min(closest, best)
    ttc = analytic_ttc(px, py, vx, vy, radius_sum)
    if ttc is not None and ttc > horizon_s:
        ttc = None
    return TTCEstimate(human_id=human.id, ttc_s=ttc, method="analytic",
                       closest_distance_m=round(max(closest, 0.0), 3), closing_speed=closing)


def _timeline(path: list[tuple[float, float]], speed: float, dt: float, n: int) -> list[tuple[float, float]]:
    out, seg, along = [], 0, 0.0
    for k in range(1, n + 1):
        target = speed * dt * k
        while seg < len(path) - 1 and along + math.dist(path[seg], path[seg + 1]) < target:
            along += math.dist(path[seg], path[seg + 1])
            seg += 1
        if seg >= len(path) - 1:
            out.append(path[-1])
            continue
        (ax, ay), (bx, by) = path[seg], path[seg + 1]
        length = math.dist((ax, ay), (bx, by)) or 1.0
        t = (target - along) / length
        out.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    return out


class WeightedRiskModel:
    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()

    def assess(self, ctx: DecisionContext) -> RiskAssessment:
        cfg = self.config
        r = ctx.robot
        worst: tuple[float, TTCEstimate | None, HumanObservation | None] = (0.0, None, None)
        nearest_gap: float | None = None
        f_dist = f_vel = f_col = f_ttc = 0.0
        near_people = 0
        for human in ctx.humans:
            gap = math.hypot(human.x - r.x, human.y - r.y) - ctx.robot_radius - human.radius
            if gap <= cfg.congestion_radius_m:
                near_people += 1
            nearest_gap = gap if nearest_gap is None else min(nearest_gap, gap)
            est = estimate_ttc(ctx, human, cfg.ttc_horizon_s)
            d = clamp(1 - max(gap, 0.0) / cfg.safe_distance_m)
            v = clamp(est.closing_speed / cfg.reference_speed)
            col = 1.0 if est.closest_distance_m <= 0 else math.exp(-est.closest_distance_m ** 2 / (2 * cfg.sigma_m ** 2))
            if est.ttc_s is None and est.closing_speed <= 0:
                col *= 0.3  # moving apart: closest approach already passed
            t = 0.0 if est.ttc_s is None else clamp(1 - est.ttc_s / cfg.ttc_horizon_s)
            combined = d + v + col + t
            if combined > worst[0]:
                worst = (combined, est, human)
            f_dist, f_vel, f_col, f_ttc = max(f_dist, d), max(f_vel, v), max(f_col, col), max(f_ttc, t)

        factors = {
            "distance": f_dist,
            "relative_velocity": f_vel,
            "collision_probability": f_col,
            "ttc": f_ttc,
            "obstacle_density": clamp(ctx.obstacle_hits_near / max(1.0, ctx.lidar_rays * cfg.density_reference)),
            "congestion": clamp(near_people / cfg.congestion_capacity),
            "route_clearance": 1.0 if ctx.route_blocked else clamp(1 - ctx.known_obstacle_clearance_m / cfg.clearance_reference_m),
        }
        total_w = sum(cfg.weights.values()) or 1.0
        score = clamp(sum(cfg.weights[k] * factors[k] for k in factors) / total_w)
        note = None
        ttc = worst[1].ttc_s if worst[1] else None
        if ttc is not None and worst[1].closest_distance_m <= 0:
            floor = cfg.critical if ttc <= cfg.critical_ttc_s else cfg.high if ttc <= cfg.high_ttc_s else 0.0
            if floor > score:
                score, note = floor, f"imminent-collision floor (TTC {ttc:.1f} s)"
        return RiskAssessment(floor_applied=note,
            score=round(score, 4), level=cfg.level(score), factors={k: round(v, 3) for k, v in factors.items()},
            weights=dict(cfg.weights), nearest_human_m=None if nearest_gap is None else round(nearest_gap, 3),
            congestion=factors["congestion"], route_clearance_m=round(ctx.known_obstacle_clearance_m, 3),
            critical_human_id=worst[2].id if worst[2] else None, ttc=worst[1],
        )

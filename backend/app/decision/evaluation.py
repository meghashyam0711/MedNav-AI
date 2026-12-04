"""Offline evaluation of the decision layer.

* ``ttc_accuracy``: random straight-line encounters; ground-truth TTC from fine
  time stepping vs. the estimate (analytic, and trajectory-based with noisy
  constant-velocity predictions).
* ``risk_classification``: random encounters labelled by an oracle that looks at
  the true future (time and distance of the closest approach) vs. the risk level.
* ``compare_strategies``: closed-loop scenario runs, weighted vs. fuzzy.

Run:  python -m app.decision.evaluation
"""

from __future__ import annotations

import json
import math
import random
from collections import Counter

from app.decision.risk import WeightedRiskModel, estimate_ttc
from app.decision.schemas import DecisionContext, HumanObservation, RiskLevel, RobotStateModel

R_ROBOT, R_HUMAN = 0.35, 0.26
LEVELS = [RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.CRITICAL]


def _encounter(rng: random.Random):
    speed = rng.uniform(0.0, 1.2)
    hx, hy = rng.uniform(0.5, 7.0), rng.uniform(-3.0, 3.0)
    heading = rng.uniform(-math.pi, math.pi)
    hs = rng.uniform(0.0, 1.5)
    return speed, hx, hy, hs * math.cos(heading), hs * math.sin(heading)


def _truth(speed, hx, hy, hvx, hvy, horizon=8.0, dt=0.01):
    """First contact time and closest gap/time over the horizon (robot drives straight +x)."""
    best_gap, best_t = math.inf, 0.0
    for k in range(int(horizon / dt) + 1):
        t = k * dt
        gap = math.hypot(hx + hvx * t - speed * t, hy + hvy * t) - R_ROBOT - R_HUMAN
        if gap <= 0:
            return t, 0.0, t
        if gap < best_gap:
            best_gap, best_t = gap, t
    return None, best_gap, best_t


def _ctx(speed, human: HumanObservation) -> DecisionContext:
    return DecisionContext(time_s=0.0, robot=RobotStateModel(x=0, y=0, heading=0, speed=speed),
                           humans=[human], route_ahead=[(float(x), 0.0) for x in range(0, 15)])


def ttc_accuracy(n: int = 300, seed: int = 3, noise: float = 0.1) -> dict:
    rng = random.Random(seed)
    errors = {"analytic": [], "predicted": []}
    misses = Counter()
    for _ in range(n):
        speed, hx, hy, hvx, hvy = _encounter(rng)
        true_t, _, _ = _truth(speed, hx, hy, hvx, hvy)
        nvx, nvy = hvx + rng.gauss(0, noise), hvy + rng.gauss(0, noise)
        pred = [(hx + nvx * k * 0.25, hy + nvy * k * 0.25) for k in range(1, 21)]
        for method, predicted in (("analytic", []), ("predicted", pred)):
            human = HumanObservation(id="H", x=hx, y=hy, vx=nvx, vy=nvy, radius=R_HUMAN, predicted=predicted)
            est = estimate_ttc(_ctx(max(speed, 0.31) if method == "predicted" else speed, human), human, 5.0)
            if true_t is not None and true_t <= 5.0:
                if est.ttc_s is None:
                    misses[method] += 1
                else:
                    errors[method].append(abs(est.ttc_s - true_t))
            elif est.ttc_s is not None and est.ttc_s < 2.0:
                misses[f"{method}_false_alarm"] += 1
    return {m: {"mae_s": round(sum(e) / len(e), 3) if e else None, "samples": len(e),
                "missed": misses[m], "false_alarms_lt_2s": misses[f"{m}_false_alarm"]} for m, e in errors.items()}


def oracle_level(true_t, gap, t_gap) -> RiskLevel:
    if true_t is not None and true_t < 1.5:
        return RiskLevel.CRITICAL
    if true_t is not None and true_t < 3.5:
        return RiskLevel.HIGH
    if (true_t is not None and true_t < 6) or (gap < 0.8 and t_gap < 4):
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def risk_classification(n: int = 400, seed: int = 5) -> dict:
    rng = random.Random(seed)
    model = WeightedRiskModel()
    confusion = {a.value: {b.value: 0 for b in LEVELS} for a in LEVELS}
    exact = within_one = under = 0
    for _ in range(n):
        speed, hx, hy, hvx, hvy = _encounter(rng)
        truth = oracle_level(*_truth(speed, hx, hy, hvx, hvy))
        human = HumanObservation(id="H", x=hx, y=hy, vx=hvx, vy=hvy, radius=R_HUMAN)
        level = model.assess(_ctx(speed, human)).level
        confusion[truth.value][level.value] += 1
        d = LEVELS.index(level) - LEVELS.index(truth)
        exact += d == 0
        within_one += abs(d) <= 1
        under += d < 0 and truth in (RiskLevel.HIGH, RiskLevel.CRITICAL)
    return {"samples": n, "accuracy": round(exact / n, 3), "within_one_level": round(within_one / n, 3),
            "dangerous_underestimates": under, "confusion_truth_vs_predicted": confusion}


def compare_strategies(scenarios: list[str] | None = None, planner: str = "pure_pursuit") -> list[dict]:
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService
    from app.navigation.costmap import CostMap
    from app.simulation.benchmark import run_scenario

    s = get_settings()
    hm = EnvironmentService(LayoutRepository(s.layout_dir), s).get_hospital_map("general_hospital")
    cm = CostMap(hm)
    rows = []
    for scenario in scenarios or ["dynamic_pedestrians", "static_obstacles", "complex"]:
        for strategy in ("weighted", "fuzzy"):
            r = run_scenario(hm, cm, scenario, planner, decision_strategy=strategy)
            rows.append({k: r.get(k) for k in (
                "scenario_id", "decision_strategy", "status", "duration_s", "path_length_m", "collisions",
                "min_human_distance_m", "safety_overrides", "stops", "replans", "decision_latency_ms",
                "decision_latency_p95_ms", "action_counts")})
    return rows


if __name__ == "__main__":
    from pathlib import Path

    result = {"ttc": ttc_accuracy(n=3000), "risk": risk_classification(n=3000), "strategies": compare_strategies()}
    out = Path(__file__).resolve().parents[2] / "models" / "decision_evaluation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps(result, indent=2, default=str))

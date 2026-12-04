"""Central decision engine: risk -> (fuzzy | weighted) speed policy -> action selection -> record."""

from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timezone

from app.decision.actions import ActionEvaluator
from app.decision.fuzzy import FuzzyController
from app.decision.risk import RiskConfig, WeightedRiskModel
from app.decision.schemas import (
    Action,
    DecisionContext,
    DecisionKind,
    DecisionRecord,
    FuzzyOutput,
    NavigationResponse,
    RiskLevel,
    SafetyEvent,
)
from app.decision.store import DecisionStore

KIND = {
    Action.CONTINUE: DecisionKind.MAINTAIN, Action.REDUCE_SPEED: DecisionKind.SLOW_DOWN, Action.STOP: DecisionKind.HALT,
    Action.WAIT: DecisionKind.HOLD, Action.RECALCULATE_ROUTE: DecisionKind.REPLAN_ROUTE,
    Action.ALTERNATIVE_ROUTE: DecisionKind.REPLAN_ROUTE, Action.RESUME: DecisionKind.RESUME,
}
WEIGHTED_SPEED = {RiskLevel.LOW: 1.0, RiskLevel.MODERATE: 0.8, RiskLevel.HIGH: 0.35, RiskLevel.CRITICAL: 0.0}
FACTOR_TEXT = {
    "distance": "person close", "relative_velocity": "person approaching fast", "collision_probability":
    "predicted path conflict", "ttc": "short time-to-collision", "obstacle_density": "cluttered surroundings",
    "congestion": "congested corridor", "route_clearance": "route blocked or narrow",
}


class DecisionEngine:
    def __init__(self, strategy: str = "fuzzy", risk_config: RiskConfig | None = None,
                 store: DecisionStore | None = None, run_key: str = "live") -> None:
        if strategy not in ("fuzzy", "weighted"):
            raise ValueError(f"Unknown decision strategy '{strategy}'")
        self.strategy = strategy
        self.risk_model = WeightedRiskModel(risk_config)
        self.fuzzy = FuzzyController()
        self.evaluator = ActionEvaluator()
        self.store = store
        self.run_key = run_key
        self.history: deque[DecisionRecord] = deque(maxlen=200)
        self.safety_events: deque[SafetyEvent] = deque(maxlen=200)
        self.latest: DecisionRecord | None = None
        self.latencies_ms: deque[float] = deque(maxlen=500)
        self._next_id = 1
        self._next_event = 1

    def decide(self, ctx: DecisionContext) -> DecisionRecord:
        started = time.perf_counter()
        risk = self.risk_model.assess(ctx)
        fuzzy_out: FuzzyOutput | None = None
        if self.strategy == "fuzzy":
            nearest = risk.nearest_human_m if risk.nearest_human_m is not None else 6.0
            closing = risk.ttc.closing_speed if risk.ttc else 0.0
            values = {"distance": nearest, "rel_speed": closing, "risk": risk.score,
                      "congestion": risk.congestion, "clearance": 0.0 if ctx.route_blocked else risk.route_clearance_m}
            out, fired = self.fuzzy.infer(values)
            fuzzy_out = FuzzyOutput(speed_factor=round(out["speed"], 3), urgency=round(out["urgency"], 3),
                                    avoidance=round(out["avoidance"], 3), fired_rules=fired)
            speed = fuzzy_out.speed_factor
        else:
            speed = WEIGHTED_SPEED[risk.level]

        candidates = self.evaluator.evaluate(ctx, risk, speed)
        chosen = self.evaluator.select(candidates)
        action = chosen.action
        # Only actions that call for it constrain speed: proximity-based slowing while
        # continuing is already done by the SafetyController/SafetyGuard (no duplication).
        if action in (Action.STOP, Action.WAIT):
            factor = 0.0
        elif action is Action.REDUCE_SPEED:
            factor = max(speed, 0.35)
        elif action is Action.RECALCULATE_ROUTE:
            factor = 0.0 if risk.level is RiskLevel.CRITICAL else 0.5  # replan in place at critical risk
        else:
            factor = 1.0
        drivers = sorted(risk.factors.items(), key=lambda kv: kv[1] * risk.weights[kv[0]], reverse=True)
        drivers_text = ", ".join(FACTOR_TEXT[k] for k, v in drivers[:2] if v > 0.15) or "clear surroundings"
        ttc_text = f"; TTC {risk.ttc.ttc_s:.1f} s with {risk.ttc.human_id}" if risk.ttc and risk.ttc.ttc_s is not None else ""
        reason = f"{chosen.reason} ({risk.level.value.lower()} risk {risk.score:.2f}: {drivers_text}{ttc_text})"

        record = DecisionRecord(
            decision_id=self._next_id, time_s=round(ctx.time_s, 2),
            wall_time=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), strategy=self.strategy,
            robot=ctx.robot,
            observations={
                "pedestrians_detected": len(ctx.humans), "nearest_human_m": risk.nearest_human_m,
                "congestion": round(risk.congestion, 3), "route_clearance_m": risk.route_clearance_m,
                "route_blocked": ctx.route_blocked, "alternative_available": ctx.alternative_available,
                "alternative_detour_ratio": ctx.alternative_detour_ratio, "eta_s": ctx.eta_s,
                "waiting_s": round(ctx.waiting_s, 2),
            },
            risk=risk, fuzzy=fuzzy_out, candidates=candidates, decision=KIND[action], selected_action=action,
            risk_level=risk.level, reason=reason,
            navigation=NavigationResponse(speed_factor=round(factor, 3),
                                          replan_requested=action in (Action.RECALCULATE_ROUTE, Action.ALTERNATIVE_ROUTE)),
            priority=ctx.priority, latency_ms=round((time.perf_counter() - started) * 1000, 3),
        )
        self._next_id += 1
        self.latencies_ms.append(record.latency_ms)
        changed = self.latest is None or (self.latest.selected_action, self.latest.risk_level) != (action, risk.level)
        self.latest = record
        if changed:
            self.history.append(record)
            if self.store and (action is not Action.CONTINUE or risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL)):
                self.store.save_decision(self.run_key, record)
        return record

    def safety_event(self, time_s: float, kind: str, severity: str, message: str,
                     proposed_v: float | None = None, executed_v: float | None = None) -> SafetyEvent:
        event = SafetyEvent(event_id=self._next_event, time_s=round(time_s, 2), kind=kind, severity=severity,
                            message=message, proposed_v=proposed_v, executed_v=executed_v)
        self._next_event += 1
        self.safety_events.append(event)
        if self.store:
            self.store.save_safety_event(self.run_key, event)
        return event

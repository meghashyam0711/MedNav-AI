"""Multi-action evaluation with hard safety constraints.

1. Safety gate (independent of priority) decides which actions are *allowed*:
   CRITICAL -> STOP (or RECALCULATE if the route is blocked); HIGH -> no
   CONTINUE/RESUME; blocked route -> no CONTINUE/RESUME.
2. Allowed actions are ranked by  total = (1 - w_p) * safety + w_p * progress,
   with w_p growing with delivery priority. Priority only reorders allowed
   actions; it can never make a disallowed action selectable.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.decision.schemas import Action, CandidateAction, DecisionContext, Priority, RiskAssessment, RiskLevel


@dataclass
class ActionConfig:
    priority_weight: dict[Priority, float] = field(default_factory=lambda: {
        Priority.NORMAL: 0.3, Priority.HIGH: 0.42, Priority.EMERGENCY: 0.55})
    max_wait_s: dict[Priority, float] = field(default_factory=lambda: {
        Priority.NORMAL: 8.0, Priority.HIGH: 5.0, Priority.EMERGENCY: 3.0})
    max_detour_ratio: float = 2.5


class ActionEvaluator:
    def __init__(self, config: ActionConfig | None = None) -> None:
        self.config = config or ActionConfig()

    def evaluate(self, ctx: DecisionContext, risk: RiskAssessment, speed_factor: float) -> list[CandidateAction]:
        cfg, s, level = self.config, risk.score, risk.level
        w_p = cfg.priority_weight[ctx.priority]
        waited_long = ctx.waiting_s >= cfg.max_wait_s[ctx.priority]
        alt_ok = ctx.alternative_available and (ctx.alternative_detour_ratio or 99) <= cfg.max_detour_ratio
        detour = ctx.alternative_detour_ratio or 2.0

        def allowed(action: Action) -> tuple[bool, str]:
            if level is RiskLevel.CRITICAL and action not in (Action.STOP, Action.RECALCULATE_ROUTE):
                return False, "critical risk: only an immediate stop is permitted"
            if level is RiskLevel.CRITICAL and action is Action.RECALCULATE_ROUTE and not (ctx.route_blocked or waited_long):
                return False, "critical risk: stop first"  # replanning (no motion) allowed after waiting
            if action in (Action.CONTINUE, Action.RESUME) and (level is RiskLevel.HIGH or ctx.route_blocked):
                return False, "route not safe enough to keep moving"
            if action is Action.WAIT and waited_long:
                return False, f"already waited {ctx.waiting_s:.0f} s; slow down or replan instead"
            if action is Action.RESUME and not ctx.stopped:
                return False, "robot is not stopped"
            if action is Action.RESUME and level is not RiskLevel.LOW and not waited_long:
                return False, "hysteresis: resume only once risk is low"
            if action is Action.CONTINUE and ctx.stopped:
                return False, "use RESUME after a stop"
            if action is Action.ALTERNATIVE_ROUTE and not alt_ok:
                return False, "no acceptable alternative route"
            if action is Action.ALTERNATIVE_ROUTE and level in (RiskLevel.LOW, RiskLevel.MODERATE) and not ctx.route_blocked:
                return False, "current route is fine; no reason to switch"
            return True, ""

        table = {
            Action.CONTINUE: (1 - s, 1.0, f"risk {s:.2f} acceptable, keep going"),
            Action.RESUME: (1 - s, 1.0, "path is clear again, resume"),
            # slowing down makes no progress on a blocked route
            Action.REDUCE_SPEED: (1 - 0.5 * s, 0.0 if ctx.route_blocked else 0.3 + 0.5 * speed_factor,
                                  f"reduce to {speed_factor:.0%} of cruise"),
            Action.STOP: (1.0, 0.0, "stop immediately"),
            Action.WAIT: (0.95, 0.15 if not waited_long else 0.0, "hold position until people pass"),
            Action.RECALCULATE_ROUTE: (0.85 if (ctx.route_blocked or waited_long) else 0.55,
                                       0.6 if ctx.route_blocked else 0.3, "plan a new route around the blockage"),
            Action.ALTERNATIVE_ROUTE: (0.9 - 0.3 * s, max(0.0, 1.0 - (detour - 1.0) * 0.5),
                                       f"take alternative route ({detour:.2f}x length)"),
        }
        candidates = []
        for action, (safety, progress, reason) in table.items():
            ok, why = allowed(action)
            total = (1 - w_p) * safety + w_p * progress if ok else 0.0
            candidates.append(CandidateAction(action=action, allowed=ok, safety=round(safety, 3),
                                              progress=round(progress, 3), total=round(total, 3),
                                              reason=reason if ok else why))
        return candidates

    @staticmethod
    def select(candidates: list[CandidateAction]) -> CandidateAction:
        allowed = [c for c in candidates if c.allowed]
        return max(allowed, key=lambda c: c.total) if allowed else next(c for c in candidates if c.action is Action.STOP)

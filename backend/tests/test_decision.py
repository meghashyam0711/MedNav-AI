"""Phase 7: risk assessment, TTC, fuzzy inference, action selection, priority, persistence."""

from __future__ import annotations

import functools
import itertools
import math

import pytest

from app.decision.actions import ActionEvaluator
from app.decision.engine import DecisionEngine
from app.decision.fuzzy import FuzzyController, membership
from app.decision.priority import DeliveryScheduler
from app.decision.risk import WeightedRiskModel, analytic_ttc
from app.decision.schemas import (
    Action,
    DecisionContext,
    HumanObservation,
    Priority,
    RiskLevel,
    RobotStateModel,
)
from app.decision.store import DecisionStore
from app.simulation.engine import DT, SimulationEngine
from app.simulation.pedestrians import Pedestrian


@functools.cache
def _hospital_map():
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService

    s = get_settings()
    return EnvironmentService(LayoutRepository(s.layout_dir), s).get_hospital_map("general_hospital")


def _run(engine, predicate, max_s: float) -> None:
    for _ in range(int(max_s / DT)):
        engine.step(DT)
        if predicate(engine):
            return
    raise AssertionError(f"condition not reached within {max_s}s")


ROUTE = [(float(x), 0.0) for x in range(0, 12)]


def ctx(humans=(), speed=1.0, **kw) -> DecisionContext:
    return DecisionContext(time_s=1.0, robot=RobotStateModel(x=0, y=0, heading=0, speed=speed),
                           humans=list(humans), route_ahead=ROUTE, **kw)


def person(pid, x, y, vx=0.0, vy=0.0) -> HumanObservation:
    return HumanObservation(id=pid, x=x, y=y, vx=vx, vy=vy, radius=0.26)


def allowed(record) -> set[Action]:
    return {c.action for c in record.candidates if c.allowed}


@pytest.fixture(params=["fuzzy", "weighted"])
def engine(request) -> DecisionEngine:
    return DecisionEngine(strategy=request.param)


# ---------------------------------------------------------------- 10 scenarios
def test_1_empty_corridor(engine) -> None:
    rec = engine.decide(ctx())
    assert rec.risk_level is RiskLevel.LOW and rec.risk.score < 0.1
    assert rec.selected_action is Action.CONTINUE and rec.navigation.speed_factor == 1.0
    assert rec.risk.nearest_human_m is None


def test_2_single_pedestrian_approaching(engine) -> None:
    rec = engine.decide(ctx([person("H1", 4.0, 0.0, vx=-1.2)]))
    assert rec.risk.ttc is not None and rec.risk.ttc.human_id == "H1"
    assert rec.risk.ttc.ttc_s == pytest.approx((4.0 - 0.61) / 2.2, abs=0.3)
    assert rec.risk_level is not RiskLevel.LOW
    assert rec.selected_action is not Action.CONTINUE
    assert "H1" in rec.reason


def test_3_multiple_crossing_pedestrians(engine) -> None:
    single = engine.decide(ctx([person("C1", 2.5, -2.0, vy=1.2)])).risk.score
    crowd = engine.decide(ctx([person("C1", 2.5, -2.0, vy=1.2), person("C2", 3.0, 2.0, vy=-1.2),
                               person("C3", 2.0, -1.5, vy=1.0)]))
    assert crowd.risk.score >= single
    assert crowd.risk.factors["congestion"] > 0
    assert crowd.selected_action is not Action.CONTINUE


def test_4_high_congestion(engine) -> None:
    people = [person(f"P{i}", 1.0 + i * 0.5, 1.6 if i % 2 else -1.6) for i in range(6)]
    rec = engine.decide(ctx(people))
    assert rec.risk.factors["congestion"] >= 0.8
    assert rec.risk.score > engine.decide(ctx()).risk.score


def test_5_sudden_obstacle_blocks_route(engine) -> None:
    rec = engine.decide(ctx(route_blocked=True, known_obstacle_clearance_m=0.0))
    assert rec.risk.factors["route_clearance"] == 1.0
    assert Action.CONTINUE not in allowed(rec)
    assert rec.selected_action is Action.RECALCULATE_ROUTE and rec.navigation.replan_requested


def test_6_high_priority_delivery_waits_less(engine) -> None:
    situation = dict(humans=[person("H1", 1.4, 0.0)], waiting_s=6.0, stopped=True, speed=0.0)
    normal = engine.decide(ctx(priority=Priority.NORMAL, **situation))
    high = engine.decide(ctx(priority=Priority.HIGH, **situation))
    assert Action.WAIT in allowed(normal) and Action.WAIT not in allowed(high)
    # urgency never unlocks motion that the safety gate refused
    for rec in (normal, high):
        if rec.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            assert not {Action.CONTINUE, Action.RESUME} & allowed(rec)


def test_7_emergency_with_blocked_route_takes_alternative(engine) -> None:
    rec = engine.decide(ctx(priority=Priority.EMERGENCY, route_blocked=True, alternative_available=True,
                            alternative_detour_ratio=1.3, known_obstacle_clearance_m=0.0))
    assert Action.CONTINUE not in allowed(rec)
    assert rec.selected_action is Action.ALTERNATIVE_ROUTE and rec.navigation.replan_requested


def test_8_alternative_route_selection_respects_detour_limit(engine) -> None:
    blocked = dict(route_blocked=True, alternative_available=True, known_obstacle_clearance_m=0.0)
    assert Action.ALTERNATIVE_ROUTE in allowed(engine.decide(ctx(alternative_detour_ratio=1.2, **blocked)))
    assert Action.ALTERNATIVE_ROUTE not in allowed(engine.decide(ctx(alternative_detour_ratio=3.0, **blocked)))
    # a clear route at low risk is never abandoned
    assert Action.ALTERNATIVE_ROUTE not in allowed(engine.decide(ctx(alternative_available=True,
                                                                     alternative_detour_ratio=1.0)))


def test_9_critical_risk_forces_stop(engine) -> None:
    rec = engine.decide(ctx([person("H1", 0.75, 0.0, vx=-1.0)], priority=Priority.EMERGENCY))
    assert rec.risk_level is RiskLevel.CRITICAL
    assert allowed(rec) == {Action.STOP}
    assert rec.selected_action is Action.STOP and rec.navigation.speed_factor == 0.0


def test_10_safety_override_in_simulation() -> None:
    """A person appears close in front of an emergency delivery: safety still stops the robot."""

    eng = SimulationEngine(_hospital_map(), pedestrian_count=0, seed=1)
    eng.set_destination("space_1", auto_start=True, priority=Priority.EMERGENCY)
    _run(eng, lambda e: e.robot.speed > 0.8, 30)
    x, y = eng.robot.remaining_polyline(1.0)[-1]
    blocker = Pedestrian(id="blocker", role="visitor", x=x, y=y, heading=0.0, preferred_speed=1.0, radius=0.25,
                         appearance=1, state="waiting", dwell_s=1e9)
    eng.pedestrians.pedestrians.append(blocker)
    _run(eng, lambda e: e.robot.speed == 0.0, 3)
    gap = math.dist((x, y), (eng.robot.x, eng.robot.y)) - 0.25 - eng.robot.params.radius_m
    assert gap > 0.1 and eng.priority is Priority.EMERGENCY
    assert eng.robot_status() == "stopped_for_safety"
    assert any(e.kind in ("emergency_stop", "command_override", "collision_risk")
               for e in eng.decision_engine.safety_events)


# ------------------------------------------------------- invariants and parts
def test_critical_risk_never_commands_motion(engine) -> None:
    for waited in (0.0, 20.0):
        rec = engine.decide(ctx([person("H1", 0.75, 0.0, vx=-1.0)], waiting_s=waited, route_blocked=waited > 0,
                                priority=Priority.EMERGENCY))
        assert rec.risk_level is RiskLevel.CRITICAL and rec.navigation.speed_factor == 0.0


def test_priority_never_bypasses_safety_gate() -> None:
    evaluator, model = ActionEvaluator(), WeightedRiskModel()
    cases = [ctx([person("H", d, 0.0, vx=v)], waiting_s=w, stopped=s, speed=0.0 if s else 1.0)
             for d, v, w, s in itertools.product((0.7, 1.2, 2.5), (0.0, -1.0), (0.0, 10.0), (False, True))]
    for c in cases:
        risk = model.assess(c)
        sets = []
        for p in Priority:
            c2 = c.model_copy(update={"priority": p})
            sets.append({x.action for x in evaluator.evaluate(c2, risk, 0.5) if x.allowed})
            if risk.level is RiskLevel.CRITICAL:
                assert sets[-1] <= {Action.STOP, Action.RECALCULATE_ROUTE}
            if risk.level is RiskLevel.HIGH:
                assert not {Action.CONTINUE, Action.RESUME} & sets[-1]
        # higher priority can only remove waiting options, never add motion
        motion = {Action.CONTINUE, Action.RESUME, Action.REDUCE_SPEED}
        assert sets[2] & motion <= sets[0] & motion | {Action.REDUCE_SPEED}


def test_analytic_ttc() -> None:
    assert analytic_ttc(5.0, 0.0, -1.0, 0.0, 1.0) == pytest.approx(4.0)
    assert analytic_ttc(5.0, 0.0, 1.0, 0.0, 1.0) is None  # diverging
    assert analytic_ttc(0.5, 0.0, 0.0, 0.0, 1.0) == 0.0  # already overlapping
    assert analytic_ttc(5.0, 3.0, -1.0, 0.0, 1.0) is None  # passes by


def test_fuzzy_membership_and_inference() -> None:
    assert membership(5.0, (0, 2, 8, 10)) == 1.0
    assert membership(1.0, (0, 2, 8, 10)) == pytest.approx(0.5)
    assert membership(11.0, (0, 2, 8, 10)) == 0.0
    f = FuzzyController()
    danger, rules = f.infer({"distance": 0.3, "rel_speed": 1.5, "risk": 0.9, "congestion": 0.5, "clearance": 0.2})
    calm, _ = f.infer({"distance": 6.0, "rel_speed": 0.0, "risk": 0.05, "congestion": 0.0, "clearance": 2.0})
    assert rules and 0.0 <= danger["speed"] <= 1.0
    assert danger["speed"] < 0.3 < 0.8 < calm["speed"]
    assert danger["urgency"] > calm["urgency"]


def test_risk_levels_and_monotonic_distance() -> None:
    model = WeightedRiskModel()
    scores = [model.assess(ctx([person("H", d, 0.0, vx=-0.8)])).score for d in (6.0, 3.0, 1.5, 0.8)]
    assert scores == sorted(scores)
    cfg = model.config
    assert cfg.level(0.0) is RiskLevel.LOW and cfg.level(cfg.critical) is RiskLevel.CRITICAL


def test_priority_scheduler_orders_and_preempts() -> None:
    s = DeliveryScheduler()
    n = s.add("clinic_1", "Clinic 1", Priority.NORMAL, now_s=0.0)
    h = s.add("clinic_2", "Clinic 2", Priority.HIGH, now_s=5.0)
    assert s.next_task(10.0).task_id == h.task_id
    n.status = "active"
    assert s.should_preempt(n, 10.0) is None
    e = s.add("ed", "ED", Priority.EMERGENCY, now_s=11.0, route_risk=0.5)
    assert s.next_task(12.0).task_id == e.task_id and s.should_preempt(n, 12.0).task_id == e.task_id
    # aging: a long-waiting normal task eventually beats a fresh high task
    s2 = DeliveryScheduler()
    old = s2.add("a", "A", Priority.NORMAL, now_s=0.0)
    s2.add("b", "B", Priority.HIGH, now_s=290.0)
    assert s2.next_task(300.0).task_id == old.task_id


def test_store_persists_decisions_and_events() -> None:
    store = DecisionStore(":memory:")
    eng = DecisionEngine(store=store)
    eng.decide(ctx([person("H1", 0.75, 0.0, vx=-1.0)]))
    eng.safety_event(1.0, "emergency_stop", "critical", "test", proposed_v=1.0, executed_v=0.0)
    counts = store.counts()
    assert counts["decisions"] >= 1 and counts["safety_events"] == 1
    assert store.recent_decisions(5)[0]["selected_action"] == "STOP"


def test_decision_latency_is_small() -> None:
    eng = DecisionEngine()
    people = [person(f"P{i}", 1.5 + i, (-1) ** i * 1.0, vx=-0.5) for i in range(8)]
    for _ in range(50):
        eng.decide(ctx(people))
    assert sum(eng.latencies_ms) / len(eng.latencies_ms) < 20.0

"""Headless scenario benchmark: every scenario x local planner, plus A* vs Dijkstra.

Each run uses a fresh engine with the same seed, so the comparison is fair and
repeatable. Runs execute as fast as the CPU allows (no real-time pacing).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.environment.builder import HospitalMap
from app.navigation.costmap import ROBOT_PROFILE, CostMap
from app.navigation.planner import plan_route
from app.navigation.service import room_goal_cell
from app.simulation.engine import DT, SimulationEngine
from app.simulation.scenarios import SCENARIOS, ScenarioParams


@dataclass(slots=True)
class BenchmarkResult:
    runs: list[dict] = field(default_factory=list)
    global_planners: list[dict] = field(default_factory=list)
    wall_time_s: float = 0.0


def run_scenario(hospital_map: HospitalMap, costmap: CostMap, scenario_id: str, local_planner: str,
                 global_planner: str = "astar", seed: int = 7, time_limit_s: float = 300.0,
                 decision_strategy: str = "fuzzy") -> dict:
    engine = SimulationEngine(hospital_map, costmap=costmap, pedestrian_count=0, seed=seed,
                              decision_strategy=decision_strategy)
    engine.load_scenario(scenario_id, ScenarioParams(local_planner=local_planner, global_planner=global_planner,
                                                     seed=seed))
    engine.scenario = engine.scenario and type(engine.scenario)(**{
        **{f: getattr(engine.scenario, f) for f in engine.scenario.__dataclass_fields__},
        "time_limit_s": time_limit_s,
    })
    engine.start_mission()
    started = time.perf_counter()
    steps = 0
    while engine.mission_status == "executing" and steps < int((time_limit_s + 5) / DT):
        engine.step(DT)
        steps += 1
    wall = time.perf_counter() - started
    run = engine.metrics.history[-1] if engine.metrics.history else engine.metrics.current
    result = run.to_dict() if run is not None else {}
    lat = sorted(engine.decision_engine.latencies_ms)
    result.update({
        "sim_steps": steps, "ms_per_step": round(wall / max(1, steps) * 1000, 3),
        "decision_strategy": decision_strategy,
        "decision_latency_ms": round(sum(lat) / len(lat), 3) if lat else None,
        "decision_latency_p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 3) if lat else None,
        "decision_changes": len(engine.decision_engine.history),
        "action_counts": dict(engine.decision_action_counts),
    })
    return result


def compare_global_planners(hospital_map: HospitalMap, costmap: CostMap, scenario_id: str) -> list[dict]:
    spec = SCENARIOS[scenario_id]
    start = costmap.nearest_traversable(*costmap.world_to_cell(spec.start[0], spec.start[1]), ROBOT_PROFILE)
    goal = room_goal_cell(costmap, hospital_map, spec.goal_room_id, ROBOT_PROFILE)
    rows = []
    for algorithm in ("astar", "dijkstra"):
        started = time.perf_counter()
        route = plan_route(costmap, start, goal, ROBOT_PROFILE, algorithm=algorithm)  # type: ignore[arg-type]
        rows.append({
            "scenario_id": scenario_id,
            "algorithm": algorithm,
            "time_ms": round((time.perf_counter() - started) * 1000, 2),
            "expanded_nodes": route.expanded_nodes,
            "path_length_m": round(route.length_m, 2),
            "path_cells": len(route.cells),
        })
    return rows


def run_benchmark(hospital_map: HospitalMap, costmap: CostMap, scenarios: list[str] | None = None,
                  local_planners: list[str] | None = None, global_planner: str = "astar", seed: int = 7,
                  time_limit_s: float = 300.0) -> BenchmarkResult:
    started = time.perf_counter()
    result = BenchmarkResult()
    for scenario_id in scenarios or list(SCENARIOS):
        result.global_planners.extend(compare_global_planners(hospital_map, costmap, scenario_id))
        for planner in local_planners or ["pure_pursuit", "pid", "dwa", "orca"]:
            result.runs.append(run_scenario(hospital_map, costmap, scenario_id, planner, global_planner, seed,
                                            time_limit_s))
    result.wall_time_s = round(time.perf_counter() - started, 2)
    return result

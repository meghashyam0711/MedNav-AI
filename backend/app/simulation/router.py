"""Simulation and navigation endpoints (REST commands + WebSocket state stream)."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Annotated

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect

from app.decision.schemas import DecisionConfigRequest, DeliveryRequest
from app.navigation.costmap import PEDESTRIAN_PROFILE, ROBOT_PROFILE
from app.navigation.service import NavigationService, get_navigation_service
from app.simulation.engine import DT
from app.simulation.models import (
    BenchmarkRequest,
    DestinationRequest,
    ObstaclePlaceRequest,
    ObstacleRemoveRequest,
    PlanRequest,
    PlanResponse,
    ScenarioParamsRequest,
    ScenarioSummary,
    SettingsRequest,
    SimulationInfo,
    SimulationSnapshot,
    Vec2,
)
from app.simulation.runtime import SimulationRuntime, get_simulation_runtime
from app.simulation.scenarios import SCENARIOS, ScenarioParams

router = APIRouter(tags=["simulation"])
RuntimeDep = Annotated[SimulationRuntime, Depends(get_simulation_runtime)]
NavigationDep = Annotated[NavigationService, Depends(get_navigation_service)]


# ----------------------------------------------------------------- navigation
@router.post("/navigation/plan", response_model=PlanResponse, tags=["navigation"],
             summary="Plan a clearance-aware A* route on the hospital grid")
async def plan(request: PlanRequest, navigation: NavigationDep) -> PlanResponse:
    profile = ROBOT_PROFILE if request.agent == "robot" else PEDESTRIAN_PROFILE
    route = navigation.plan(
        request.layout,
        (request.start.x, request.start.y),
        goal_room_id=request.goal_room_id,
        goal_world=(request.goal.x, request.goal.y) if request.goal else None,
        profile=profile,
        algorithm=request.algorithm,
    )
    return PlanResponse(
        layout_id=navigation.costmap(request.layout).hospital_map.layout_id,
        agent=profile.name,
        waypoints=[Vec2(x=round(x, 3), y=round(y, 3)) for x, y in route.waypoints],
        cells=len(route.cells),
        length_m=round(route.length_m, 2),
        expanded_nodes=route.expanded_nodes,
    )


@router.post("/navigation/compare", tags=["navigation"],
             summary="Plan the same request with A* and Dijkstra and compare the searches")
async def compare(request: PlanRequest, navigation: NavigationDep) -> list[dict]:
    import time

    profile = ROBOT_PROFILE if request.agent == "robot" else PEDESTRIAN_PROFILE
    rows = []
    for algorithm in ("astar", "dijkstra"):
        started = time.perf_counter()
        route = navigation.plan(
            request.layout, (request.start.x, request.start.y), goal_room_id=request.goal_room_id,
            goal_world=(request.goal.x, request.goal.y) if request.goal else None, profile=profile,
            algorithm=algorithm,
        )
        rows.append({
            "algorithm": algorithm,
            "time_ms": round((time.perf_counter() - started) * 1000, 2),
            "expanded_nodes": route.expanded_nodes,
            "path_length_m": round(route.length_m, 2),
            "path_cells": len(route.cells),
        })
    return rows


# ------------------------------------------------------------------ scenarios
def _params(request: ScenarioParamsRequest | None, base: ScenarioParams | None = None) -> ScenarioParams:
    params = ScenarioParams(**{k: v for k, v in vars(base).items()}) if base else ScenarioParams()
    if request is not None:
        for key, value in request.model_dump(exclude_none=True).items():
            setattr(params, key, value)
    return params


@router.get("/scenarios", response_model=list[ScenarioSummary], tags=["scenarios"])
async def list_scenarios() -> list[ScenarioSummary]:
    return [
        ScenarioSummary(
            id=s.id, name=s.name, category=s.category, description=s.description, goal_room_id=s.goal_room_id,
            walkers=len(s.walkers), ambient_pedestrians=s.ambient_pedestrians, obstacles=len(s.obstacles),
            events=len(s.events), highlights=list(s.highlights),
        )
        for s in SCENARIOS.values()
    ]


@router.post("/scenarios/{scenario_id}/load", response_model=SimulationSnapshot, tags=["scenarios"],
             summary="Load a scenario; the robot waits at the start with its planned route")
async def load_scenario(scenario_id: str, runtime: RuntimeDep,
                        request: ScenarioParamsRequest | None = None) -> SimulationSnapshot:
    runtime.engine.load_scenario(scenario_id, _params(request))
    runtime.engine.running = True
    return runtime.engine.snapshot()


@router.post("/scenarios/clear", response_model=SimulationSnapshot, tags=["scenarios"],
             summary="Leave scenario mode (free delivery mode)")
async def clear_scenario(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.clear_scenario()
    runtime.engine.running = True
    return runtime.engine.snapshot()


@router.put("/scenarios/params", response_model=SimulationSnapshot, tags=["scenarios"],
            summary="Change scenario parameters live (also kept for resets)")
async def scenario_params(request: ScenarioParamsRequest, runtime: RuntimeDep) -> SimulationSnapshot:
    changes = request.model_dump(exclude_none=True)
    obstacle_count = changes.pop("obstacle_count", None)
    changes.pop("seed", None)
    changes.pop("include_walkers", None)
    runtime.engine.update_params(**changes)
    if obstacle_count is not None or request.seed is not None or request.include_walkers is not None:
        # these change the initial world: reload the scenario with the new values
        engine = runtime.engine
        if engine.scenario is not None:
            engine.load_scenario(engine.scenario.id, _params(request, engine.scenario_params))
    return runtime.engine.snapshot()


@router.post("/scenarios/start", response_model=SimulationSnapshot, tags=["scenarios"])
async def scenario_start(runtime: RuntimeDep) -> SimulationSnapshot:
    engine = runtime.engine
    if engine.scenario is not None and engine.scenario_state in ("completed", "failed", "cancelled"):
        engine.reset()
    engine.running = True
    engine.start_mission()
    return engine.snapshot()


@router.post("/scenarios/pause", response_model=SimulationSnapshot, tags=["scenarios"],
             summary="Freeze the whole simulation (people, obstacles and robot)")
async def scenario_pause(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.running = False
    return runtime.engine.snapshot()


@router.post("/scenarios/resume", response_model=SimulationSnapshot, tags=["scenarios"])
async def scenario_resume(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.running = True
    return runtime.engine.snapshot()


@router.post("/scenarios/reset", response_model=SimulationSnapshot, tags=["scenarios"])
async def scenario_reset(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.reset()
    runtime.engine.running = True
    return runtime.engine.snapshot()


@router.post("/scenarios/obstacles", response_model=SimulationSnapshot, tags=["scenarios"],
             summary="Place an obstacle (unknown to the robot until its lidar sees it)")
async def place_obstacle(request: ObstaclePlaceRequest, runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.place_obstacle(request.type, request.x, request.y, request.yaw)
    return runtime.engine.snapshot()


@router.post("/scenarios/obstacles/remove", response_model=SimulationSnapshot, tags=["scenarios"])
async def remove_obstacle(request: ObstacleRemoveRequest, runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.remove_obstacle(request.id, request.x, request.y)
    return runtime.engine.snapshot()


@router.post("/scenarios/obstacles/randomise", response_model=SimulationSnapshot, tags=["scenarios"])
async def randomise_obstacles(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.randomise_obstacles()
    return runtime.engine.snapshot()


@router.get("/scenarios/metrics", tags=["scenarios"], summary="Current run, history and per-planner summary")
async def scenario_metrics(runtime: RuntimeDep) -> dict:
    recorder = runtime.engine.metrics
    return {
        "current": recorder.current.to_dict() if recorder.current else None,
        "history": [run.to_dict() for run in reversed(recorder.history)],
        "summary": recorder.summary(),
    }


@router.post("/scenarios/benchmark", tags=["scenarios"],
             summary="Start the headless comparison of every scenario x local planner (background job)")
async def start_benchmark(request: BenchmarkRequest, runtime: RuntimeDep) -> dict:
    for scenario_id in request.scenarios or []:
        if scenario_id not in SCENARIOS:
            from app.simulation.engine import SimulationError

            raise SimulationError("scenario_not_found", f"Unknown scenario '{scenario_id}'", 404)
    return await runtime.start_benchmark(request.scenarios, list(request.local_planners), request.global_planner,
                                         request.time_limit_s, request.seed)


@router.get("/scenarios/benchmark", tags=["scenarios"], summary="Status / results of the last benchmark")
async def benchmark_status(runtime: RuntimeDep) -> dict:
    return runtime.benchmark


# ----------------------------------------------------------------- simulation
@router.get("/simulation/info", response_model=SimulationInfo)
async def info(runtime: RuntimeDep) -> SimulationInfo:
    return runtime.engine.info()


@router.get("/simulation/state", response_model=SimulationSnapshot)
async def state(runtime: RuntimeDep) -> SimulationSnapshot:
    return runtime.engine.snapshot()


@router.post("/simulation/destination", response_model=SimulationSnapshot,
             summary="Select a destination room; plans a route that awaits confirmation")
async def destination(request: DestinationRequest, runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.set_destination(request.room_id, auto_start=request.auto_start, priority=request.priority)
    return runtime.engine.snapshot()


# ------------------------------------------------------------------ decisions
@router.get("/decision/status", tags=["decision"], summary="Latest decision, priority and strategy")
async def decision_status(runtime: RuntimeDep) -> dict:
    snap = runtime.engine._decision_snapshot()
    return snap.model_dump(mode="json")


@router.get("/decision/risk", tags=["decision"], summary="Current risk assessment")
async def decision_risk(runtime: RuntimeDep) -> dict | None:
    record = runtime.engine.decision_record
    return record.risk.model_dump(mode="json") if record else None


@router.get("/decision/action", tags=["decision"], summary="Current robot action and navigation response")
async def decision_action(runtime: RuntimeDep) -> dict:
    record = runtime.engine.decision_record
    return {
        "mission_status": runtime.engine.mission_status,
        "action": record.selected_action.value if record else None,
        "decision": record.decision.value if record else None,
        "reason": record.reason if record else None,
        "navigation": record.navigation.model_dump() if record else None,
    }


@router.get("/decision/history", tags=["decision"], summary="Decision history (memory + persisted)")
async def decision_history(runtime: RuntimeDep, limit: Annotated[int, Query(ge=1, le=500)] = 50) -> dict:
    engine = runtime.engine.decision_engine
    return {
        "recent": [r.model_dump(mode="json") for r in list(engine.history)[-limit:][::-1]],
        "persisted": engine.store.recent_decisions(limit) if engine.store else [],
        "counts": engine.store.counts() if engine.store else None,
    }


@router.get("/decision/safety-events", tags=["decision"])
async def safety_events(runtime: RuntimeDep, limit: Annotated[int, Query(ge=1, le=500)] = 50) -> dict:
    engine = runtime.engine.decision_engine
    return {
        "recent": [e.model_dump(mode="json") for e in list(engine.safety_events)[-limit:][::-1]],
        "persisted": engine.store.recent_safety_events(limit) if engine.store else [],
    }


@router.get("/decision/deliveries", tags=["decision"], summary="Delivery queue ordered by priority score")
async def deliveries(runtime: RuntimeDep) -> dict:
    engine = runtime.engine
    return {
        "active": engine.scheduler.active().model_dump(mode="json") if engine.scheduler.active() else None,
        "queue": [t.model_dump(mode="json") for t in engine.scheduler.queued(engine.time_s)],
        "all": [t.model_dump(mode="json") for t in engine.scheduler.tasks],
    }


@router.post("/decision/deliveries", tags=["decision"], response_model=SimulationSnapshot,
             summary="Queue a delivery (normal / high / emergency); dispatched by priority score")
async def add_delivery(request: DeliveryRequest, runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.add_delivery(request.room_id, request.priority)
    return runtime.engine.snapshot()


@router.put("/decision/config", tags=["decision"], summary="Switch strategy or risk thresholds")
async def decision_config(request: DecisionConfigRequest, runtime: RuntimeDep) -> dict:
    engine = runtime.engine.decision_engine
    if request.strategy:
        engine.strategy = request.strategy
    cfg = engine.risk_model.config
    for key in ("moderate", "high", "critical"):
        value = getattr(request, key)
        if value is not None:
            setattr(cfg, key, value)
    if not cfg.moderate < cfg.high < cfg.critical:
        from app.simulation.engine import SimulationError

        raise SimulationError("invalid_thresholds", "Thresholds must satisfy moderate < high < critical.", 422)
    return {"strategy": engine.strategy, "moderate": cfg.moderate, "high": cfg.high, "critical": cfg.critical,
            "weights": cfg.weights}


@router.post("/simulation/mission/start", response_model=SimulationSnapshot,
             summary="Confirm the pending route and start driving")
async def start(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.start_mission()
    return runtime.engine.snapshot()


@router.post("/simulation/mission/pause", response_model=SimulationSnapshot)
async def pause(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.pause()
    return runtime.engine.snapshot()


@router.post("/simulation/mission/resume", response_model=SimulationSnapshot)
async def resume(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.resume()
    return runtime.engine.snapshot()


@router.post("/simulation/mission/cancel", response_model=SimulationSnapshot)
async def cancel(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.cancel()
    return runtime.engine.snapshot()


@router.post("/simulation/return-home", response_model=SimulationSnapshot)
async def return_home(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.return_home()
    return runtime.engine.snapshot()


@router.post("/simulation/reset", response_model=SimulationSnapshot)
async def reset(runtime: RuntimeDep) -> SimulationSnapshot:
    runtime.engine.reset()
    return runtime.engine.snapshot()


@router.put("/simulation/settings", response_model=SimulationSnapshot)
async def settings(request: SettingsRequest, runtime: RuntimeDep) -> SimulationSnapshot:
    engine = runtime.engine
    if request.pedestrian_count is not None:
        engine.set_pedestrian_count(request.pedestrian_count)
    if request.time_scale is not None:
        engine.time_scale = request.time_scale
    if request.max_speed is not None:
        engine.set_max_speed(request.max_speed)
    if request.running is not None:
        engine.running = request.running
    return engine.snapshot()


@router.post("/simulation/step", response_model=SimulationSnapshot,
             summary="Advance the simulation manually (debugging and tests)")
async def step(runtime: RuntimeDep, steps: Annotated[int, Query(ge=1, le=2000)] = 1) -> SimulationSnapshot:
    for _ in range(steps):
        runtime.engine.step(DT)
    return runtime.engine.snapshot()


# ------------------------------------------------------------------ websocket
ws_router = APIRouter()


@ws_router.websocket("/ws/simulation")
async def simulation_stream(websocket: WebSocket) -> None:
    """Pushes a ``SimulationSnapshot`` JSON message every tick (20 Hz)."""

    runtime = get_simulation_runtime()
    await websocket.accept()
    queue = runtime.subscribe()
    try:
        await websocket.send_text(
            '{"type":"hello","info":' + runtime.engine.info().model_dump_json() + "}"
        )
        await websocket.send_text(runtime.engine.snapshot().model_dump_json())
        receiver = asyncio.create_task(_drain(websocket))
        try:
            while not receiver.done():
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait({getter, receiver}, return_when=asyncio.FIRST_COMPLETED)
                if getter in done:
                    await websocket.send_text(getter.result())
                else:
                    getter.cancel()
        finally:
            receiver.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await receiver
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        runtime.unsubscribe(queue)


async def _drain(websocket: WebSocket) -> None:
    """Consume client messages (keep-alives) until the socket closes."""

    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
        while True:
            await websocket.receive_text()

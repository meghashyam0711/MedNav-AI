"""End-to-end obstacle-avoidance scenarios in the reconstructed hospital.

Covers the required cases: single / multiple moving pedestrians, single /
multiple static obstacles, pedestrian crossing, narrow corridor, an obstacle
appearing during motion, simultaneous conflicts, stop & resume, replanning.
"""

from __future__ import annotations

import math

import pytest

from app.navigation.costmap import CostMap
from app.simulation.benchmark import compare_global_planners, run_scenario
from app.simulation.engine import DT, SimulationEngine
from app.simulation.metrics import MetricsRecorder
from app.simulation.scenarios import SCENARIOS, ScenarioParams


@pytest.fixture(scope="module")
def world():
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService

    settings = get_settings()
    hm = EnvironmentService(LayoutRepository(settings.layout_dir), settings).get_hospital_map("general_hospital")
    return hm, CostMap(hm)


def drive(engine: SimulationEngine, max_s: float = 300.0, watch=None) -> None:
    for _ in range(int(max_s / DT)):
        engine.step(DT)
        if watch is not None:
            watch(engine)
        if engine.mission_status != "executing":
            return


def free_engine(world, planner: str = "dwa") -> SimulationEngine:
    hm, cm = world
    return SimulationEngine(hm, costmap=cm, pedestrian_count=0, seed=3, local_planner=planner)


# ------------------------------------------------------------------ single
@pytest.mark.parametrize("planner", ["pure_pursuit", "pid", "dwa", "orca"])
def test_single_moving_pedestrian_head_on(world, planner) -> None:
    engine = free_engine(world, planner)
    engine.robot.x, engine.robot.y, engine.robot.heading = 60.2, 17.0, math.pi
    engine.pedestrians.add_scripted("nurse", [(40.0, 17.0), (64.0, 17.0)], 1.2)
    engine.set_destination("clinics_reception", auto_start=True)
    drive(engine)
    run = engine.metrics.history[-1]
    assert run.status == "success"
    assert run.collisions == 0
    assert run.min_human_distance_m > 0.0


def test_single_static_obstacle_is_detected_and_avoided(world) -> None:
    engine = free_engine(world, "dwa")
    engine.robot.x, engine.robot.y, engine.robot.heading = 60.2, 17.0, math.pi
    engine.set_destination("clinics_reception")
    engine.obstacles.add("trolley", 52.0, 17.0)  # on the planned route, not yet known
    assert not engine.obstacles.obstacles[0].discovered
    engine.start_mission()
    drive(engine)
    run = engine.metrics.history[-1]
    assert run.status == "success" and run.collisions == 0
    assert engine.obstacles.obstacles[0].discovered
    assert run.min_obstacle_distance_m > 0.0
    assert any("Lidar detected trolley" in e.message for e in engine.events) or run.detected_obstacles


def test_pedestrian_crossing_makes_the_robot_wait(world) -> None:
    engine = free_engine(world, "pure_pursuit")
    engine.robot.x, engine.robot.y, engine.robot.heading = 60.2, 17.0, math.pi
    # repeatedly crosses the main street in front of the robot
    engine.pedestrians.add_scripted("doctor", [(48.2, 13.8), (45.8, 19.8)], 1.1, pause_s=0.5)
    for _ in range(int(3.0 / DT)):  # phase the doctor so they cross just as the robot arrives
        engine.step(DT)
    engine.set_destination("clinics_reception", auto_start=True)
    behaviours: set[str] = set()
    drive(engine, watch=lambda e: behaviours.add(e.guard_decision.behavior if e.guard_decision else ""))
    run = engine.metrics.history[-1]
    assert run.status == "success" and run.collisions == 0
    assert "waiting_for_crossing" in behaviours
    assert run.crossing_waits >= 1


def test_obstacle_dropped_onto_the_route_triggers_replanning(world) -> None:
    engine = free_engine(world, "orca")
    engine.set_destination("pathology_lab", auto_start=True)
    for _ in range(int(8 / DT)):
        engine.step(DT)
    # block the corridor ahead completely with beds across it
    ahead = engine.robot.remaining_polyline(7.0)[-1]
    for offset in (-1.0, 0.0, 1.0):
        engine.obstacles.add("bed", ahead[0] + offset * 0.0, ahead[1] + offset * 0.9, math.pi / 2 * 0)
    previous_version = engine.route_version
    drive(engine)
    run = engine.metrics.history[-1]
    assert run.collisions == 0
    assert engine.route_version > previous_version
    assert run.replans >= 1 or run.status == "success"


# ---------------------------------------------------------------- scenarios
@pytest.mark.parametrize("scenario_id", list(SCENARIOS))
@pytest.mark.parametrize("planner", ["pure_pursuit", "pid", "dwa", "orca"])
def test_every_scenario_completes_without_collision(world, scenario_id, planner) -> None:
    hm, cm = world
    result = run_scenario(hm, cm, scenario_id, planner, time_limit_s=300)
    assert result["status"] == "success", result
    assert result["collisions"] == 0


def test_multiple_moving_pedestrians_scenario_a(world) -> None:
    hm, cm = world
    engine = SimulationEngine(hm, costmap=cm, pedestrian_count=0)
    engine.load_scenario("dynamic_pedestrians", ScenarioParams(local_planner="orca"))
    walkers = [p for p in engine.pedestrians.pedestrians if p.script]
    assert len(walkers) == len(SCENARIOS["dynamic_pedestrians"].walkers)
    speeds = {round(p.preferred_speed, 2) for p in walkers}
    assert len(speeds) >= 4  # different walking speeds
    engine.start_mission()
    stopped_then_resumed = {"stopped": False, "resumed": False}

    def watch(e: SimulationEngine) -> None:
        status = e.robot_status()
        if status in ("stopped_for_safety", "waiting_for_crossing", "slowing"):
            stopped_then_resumed["stopped"] = True
        elif status == "moving" and stopped_then_resumed["stopped"]:
            stopped_then_resumed["resumed"] = True

    drive(engine, watch=watch)
    run = engine.metrics.history[-1]
    assert run.status == "success" and run.collisions == 0
    assert stopped_then_resumed == {"stopped": True, "resumed": True}  # reacts to people, then continues


def test_multiple_static_obstacles_force_a_detour_scenario_b(world) -> None:
    hm, cm = world
    engine = SimulationEngine(hm, costmap=cm, pedestrian_count=0)
    engine.load_scenario("static_obstacles", ScenarioParams(local_planner="dwa"))
    planned = engine.route_length
    assert all(not o.discovered for o in engine.obstacles.obstacles)
    engine.start_mission()
    had_alternative = {"seen": False}
    drive(engine, watch=lambda e: had_alternative.update(seen=had_alternative["seen"] or bool(e.alternative_route)))
    run = engine.metrics.history[-1]
    assert run.status == "success" and run.collisions == 0
    assert run.replans >= 1 and had_alternative["seen"]
    assert run.path_length_m > planned * 1.3  # the blocked corridor forced a detour
    assert len(run.detected_obstacles) >= 8


def test_complex_scenario_narrow_passage_and_unexpected_obstacle_c(world) -> None:
    hm, cm = world
    engine = SimulationEngine(hm, costmap=cm, pedestrian_count=0)
    engine.load_scenario("complex", ScenarioParams(local_planner="orca"))
    engine.start_mission()
    through_gap: list[float] = []

    def watch(e: SimulationEngine) -> None:
        if abs(e.robot.x - 30.15) < 0.3:
            through_gap.append(e.robot.y)

    drive(engine, watch=watch)
    run = engine.metrics.history[-1]
    assert run.status == "success" and run.collisions == 0
    assert through_gap and all(16.25 + 0.3 < y < 17.75 - 0.3 for y in through_gap)  # inside the 1.5 m gap
    assert engine.events_fired == ["trolley rolls out of the chemistry lab"]
    assert any(o.source == "event" for o in engine.obstacles.obstacles)
    assert run.max_pedestrians >= 15  # crowd + walkers: simultaneous conflicts


def test_scenario_parameters_are_applied(world) -> None:
    hm, cm = world
    engine = SimulationEngine(hm, costmap=cm, pedestrian_count=0)
    params = ScenarioParams(pedestrian_count=3, obstacle_count=4, pedestrian_speed=1.5, sensor_range_m=4.0,
                            sensor_fov_deg=180, sensor_rays=91, robot_speed=0.8, local_planner="orca",
                            global_planner="dijkstra")
    engine.load_scenario("complex", params)
    assert len(engine.obstacles.obstacles) == 4
    assert len(engine.pedestrians.ambient) == 3
    assert engine.pedestrians.speed_scale == 1.5
    assert engine.robot.params.max_speed == 0.8
    assert engine.global_planner == "dijkstra" and engine.local_planner.name == "orca"
    engine.step(DT)
    assert engine.scan is not None and len(engine.scan.ranges) == 91
    assert max(engine.scan.ranges) <= 4.0 + 1e-9


def test_obstacle_editing_and_randomisation(world) -> None:
    hm, cm = world
    engine = SimulationEngine(hm, costmap=cm, pedestrian_count=0)
    engine.load_scenario("static_obstacles")
    before = {(o.x, o.y) for o in engine.obstacles.obstacles}
    engine.randomise_obstacles()
    after = {(o.x, o.y) for o in engine.obstacles.obstacles}
    assert before != after
    fixed = {(p.x, p.y) for p in SCENARIOS["static_obstacles"].obstacles if p.fixed}
    assert fixed <= after  # the deliberate blockage stays where it is
    new_id = engine.place_obstacle("chair", 60.0, 36.4)
    assert engine.obstacles.get(new_id) is not None
    assert engine.remove_obstacle(x=60.0, y=36.4) == new_id


def test_global_planner_comparison(world) -> None:
    hm, cm = world
    rows = compare_global_planners(hm, cm, "static_obstacles")
    astar, dijkstra = rows
    assert astar["algorithm"] == "astar" and dijkstra["algorithm"] == "dijkstra"
    assert astar["path_length_m"] == pytest.approx(dijkstra["path_length_m"], abs=0.5)
    assert dijkstra["expanded_nodes"] > astar["expanded_nodes"]


def test_metrics_count_each_contact_once() -> None:
    recorder = MetricsRecorder()
    recorder.start(scenario_id="x", scenario_name="x", global_planner="astar", local_planner="dwa", time_s=0.0,
                   odometer=0.0, route_length=10.0)
    for gap in (0.5, -0.05, -0.1, 0.2, -0.02, 0.4):
        recorder.update(odometer=1.0, pedestrians=2, obstacle_gap=gap, human_gap=1.0, wall_gap=1.0, detected=set())
    run = recorder.finish("success", 12.0)
    assert run is not None and run.collisions == 2
    assert run.min_obstacle_distance_m == pytest.approx(-0.1)
    assert recorder.summary()[0]["success_rate"] == 1.0

"""Robot kinematics, pedestrians, perception, safety and the mission state machine."""

from __future__ import annotations

import math

import pytest

from app.simulation.engine import DT, SimulationEngine, SimulationError
from app.simulation.pedestrians import Pedestrian
from app.simulation.perception import Detection
from app.simulation.robot import Robot, RobotParams
from app.simulation.safety import SafetyController


@pytest.fixture(scope="module")
def hospital_map():
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService

    settings = get_settings()
    return EnvironmentService(LayoutRepository(settings.layout_dir), settings).get_hospital_map("general_hospital")


@pytest.fixture()
def empty_engine(hospital_map) -> SimulationEngine:
    return SimulationEngine(hospital_map, pedestrian_count=0, seed=1)


def run_until(engine: SimulationEngine, predicate, max_s: float) -> float:
    for _ in range(int(max_s / DT)):
        engine.step(DT)
        if predicate(engine):
            return engine.time_s
    raise AssertionError(f"condition not reached within {max_s}s (status {engine.mission_status})")


# ------------------------------------------------------------------- mission
def test_mission_requires_confirmation_then_arrives(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    start = (engine.robot.x, engine.robot.y)
    engine.set_destination("space_1")
    assert engine.mission_status == "awaiting_confirmation"
    assert engine.robot_status() == "awaiting_confirmation"
    for _ in range(40):
        engine.step(DT)
    assert math.dist(start, (engine.robot.x, engine.robot.y)) < 1e-6  # does not move unconfirmed
    snapshot = engine.snapshot()
    assert len(snapshot.mission.route) >= 2 and snapshot.mission.route_length_m > 5

    engine.start_mission()
    run_until(engine, lambda e: e.mission_status == "arrived", 120)
    room = engine.hospital_map.room("space_1")
    assert room is not None
    cell = engine.costmap.world_to_cell(engine.robot.x, engine.robot.y)
    assert engine.hospital_map.grid.cell(*cell).room_id == "space_1"
    assert engine.snapshot().mission.progress == 1.0


def test_robot_follows_the_route_and_never_touches_walls(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    engine.set_destination("pathology_lab", auto_start=True)
    route = list(engine.route)
    worst_clearance = math.inf
    max_deviation = 0.0
    while engine.mission_status == "executing" and engine.time_s < 200:
        engine.step(DT)
        worst_clearance = min(worst_clearance, engine.costmap.clearance_at_point(engine.robot.x, engine.robot.y))
        max_deviation = max(max_deviation, _distance_to_polyline((engine.robot.x, engine.robot.y), route))
    assert engine.mission_status == "arrived"
    assert worst_clearance >= engine.robot.params.radius_m * 0.85
    assert max_deviation < 0.8  # physically follows the planned route


def test_acceleration_and_turn_rate_are_bounded(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    engine.set_destination("clinic_4", auto_start=True)
    params: RobotParams = engine.robot.params
    previous_speed, previous_heading = engine.robot.speed, engine.robot.heading
    for _ in range(400):
        engine.step(DT)
        dv = engine.robot.speed - previous_speed
        assert dv <= params.accel * DT + 1e-9
        assert -dv <= params.emergency_decel * DT + 1e-9
        turn = abs(math.remainder(engine.robot.heading - previous_heading, 2 * math.pi))
        assert turn <= params.max_angular * DT + 1e-9
        assert engine.robot.speed <= params.max_speed + 1e-9
        previous_speed, previous_heading = engine.robot.speed, engine.robot.heading


def test_pause_resume_and_cancel(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    engine.set_destination("ed_admin", auto_start=True)
    for _ in range(60):
        engine.step(DT)
    engine.pause()
    for _ in range(60):
        engine.step(DT)  # decelerate
    assert engine.robot.speed == pytest.approx(0.0)
    held = (engine.robot.x, engine.robot.y)
    for _ in range(20):
        engine.step(DT)
    assert math.dist(held, (engine.robot.x, engine.robot.y)) < 1e-6
    engine.resume()
    for _ in range(40):
        engine.step(DT)
    assert engine.robot.speed > 0
    engine.cancel()
    assert engine.mission_status == "cancelled" and engine.snapshot().mission.route == []


def test_restricted_and_unknown_destinations(empty_engine: SimulationEngine) -> None:
    with pytest.raises(SimulationError) as restricted:
        empty_engine.set_destination("ct_scan")
    assert restricted.value.status == 403
    with pytest.raises(SimulationError) as unknown:
        empty_engine.set_destination("roof")
    assert unknown.value.status == 404
    with pytest.raises(SimulationError):
        empty_engine.start_mission()  # nothing pending


# --------------------------------------------------------------- pedestrians
def test_pedestrians_never_enter_walls_or_overlap(hospital_map) -> None:
    engine = SimulationEngine(hospital_map, pedestrian_count=24, seed=3)
    cm = engine.costmap
    moved = 0.0
    starts = {p.id: (p.x, p.y) for p in engine.pedestrians.pedestrians}
    for _ in range(int(60 / DT)):
        engine.step(DT)
        peds = engine.pedestrians.pedestrians
        for p in peds:
            assert cm.clearance_at_point(p.x, p.y) >= p.radius - 1e-6, (p.id, p.x, p.y)
            cell = cm.world_to_cell(p.x, p.y)
            assert cm.restricted_room[cm.index(*cell)] is None
        for i, a in enumerate(peds):
            for b in peds[i + 1:]:
                assert math.dist((a.x, a.y), (b.x, b.y)) >= a.radius + b.radius - 0.08
    for p in engine.pedestrians.pedestrians:
        if p.id in starts:
            moved += math.dist(starts[p.id], (p.x, p.y))
    assert moved > 20  # they actually walk around
    roles = {p.role for p in engine.pedestrians.pedestrians}
    assert len(roles) >= 3


def test_pedestrian_count_is_adjustable(hospital_map) -> None:
    engine = SimulationEngine(hospital_map, pedestrian_count=5, seed=2)
    assert len(engine.pedestrians.pedestrians) == 5
    engine.set_pedestrian_count(12)
    assert len(engine.pedestrians.pedestrians) == 12
    engine.set_pedestrian_count(0)
    assert engine.pedestrians.pedestrians == []


# ---------------------------------------------------------------- perception
def test_perception_respects_range_and_wall_occlusion(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    cm = engine.costmap
    clinic_4 = cm.cell_to_world(31, 10)
    clinic_5 = cm.cell_to_world(43, 10)  # behind the shared wall at x = 37
    same_room = cm.cell_to_world(34, 12)
    far_away = cm.cell_to_world(150, 90)
    engine.robot.x, engine.robot.y, engine.robot.heading = (*clinic_4, 0.0)
    peds = [_ped("near", *same_room), _ped("hidden", *clinic_5), _ped("far", *far_away)]
    detected = {d.pedestrian_id for d in engine.perception.sense(engine.robot, peds)}
    assert detected == {"near"}
    assert engine.snapshot().perception.source == "simulated_ground_truth"


# -------------------------------------------------------------------- safety
def _robot_at_speed(speed: float) -> Robot:
    robot = Robot(x=0.0, y=0.0, heading=0.0)
    robot.speed = speed
    return robot


def _detection(distance: float, *, in_path: bool = True, ttc: float | None = None) -> Detection:
    return Detection(
        pedestrian_id="P1", x=distance, y=0.0, vx=0.0, vy=0.0, radius=0.25, distance_m=distance,
        gap_m=max(0.0, distance - 0.6), bearing_rad=0.0, closing_speed=0.0, ttc_s=ttc,
        closest_approach_m=0.0, in_path=in_path, in_front=True,
    )


def test_safe_distance_grows_with_speed() -> None:
    safety = SafetyController()
    stop_slow, _ = safety.distances(_robot_at_speed(0.0))
    stop_fast, slow_fast = safety.distances(_robot_at_speed(1.1))
    assert stop_fast > stop_slow
    assert slow_fast > stop_fast


def test_safety_slows_stops_and_resumes_with_hysteresis() -> None:
    safety = SafetyController()
    robot = _robot_at_speed(1.0)
    stop_d, slow_d = safety.distances(robot)

    caution = safety.evaluate(robot, [_detection((stop_d + slow_d) / 2)], DT, moving_intent=True)
    assert caution.state == "caution" and 0.25 <= caution.speed_factor < 0.95

    stop = safety.evaluate(robot, [_detection(stop_d * 0.8)], DT, moving_intent=True)
    assert stop.state == "stop" and stop.speed_factor == 0.0 and stop.emergency

    # the human steps away: the robot waits resume_delay_s before moving again
    resumed_after = 0.0
    while True:
        decision = safety.evaluate(_robot_at_speed(0.0), [], DT, moving_intent=True)
        resumed_after += DT
        if decision.state != "stop":
            break
    assert resumed_after == pytest.approx(safety.params.resume_delay_s, abs=DT * 1.5)


def test_humans_beside_the_route_do_not_stop_the_robot() -> None:
    safety = SafetyController()
    beside = _detection(0.9, in_path=False)
    beside.in_front = False
    decision = safety.evaluate(_robot_at_speed(0.8), [beside], DT, moving_intent=True)
    assert decision.state == "clear"


def test_long_stop_requests_a_replan() -> None:
    safety = SafetyController()
    robot = _robot_at_speed(0.0)
    blocker = _detection(0.7)
    requested = False
    for _ in range(int(5.0 / DT)):
        requested = requested or safety.evaluate(robot, [blocker], DT, moving_intent=True).request_replan
    assert requested and safety.replans == 1


def test_robot_stops_for_a_pedestrian_standing_in_its_path(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    engine.set_destination("space_1", auto_start=True)
    run_until(engine, lambda e: e.robot.speed > 0.8, 30)
    # put a stationary person 1.6 m ahead, on the route
    ahead = engine.robot.remaining_polyline(1.6)[-1]
    person = _ped("blocker", *ahead)
    engine.pedestrians.pedestrians.append(person)
    person.state = "waiting"
    person.dwell_s = 1e9
    run_until(engine, lambda e: e.robot_status() == "stopped_for_safety", 5)
    run_until(engine, lambda e: e.robot.speed == 0.0, 3)
    gap = math.dist((person.x, person.y), (engine.robot.x, engine.robot.y)) - person.radius - engine.robot.params.radius_m
    assert gap > 0.15  # stopped before contact
    events = " ".join(e.message for e in engine.events)
    assert "Emergency stop" in events or "Decision: stop" in events or "Decision: wait" in events
    # person leaves: robot resumes and still arrives
    engine.pedestrians.pedestrians.remove(person)
    run_until(engine, lambda e: e.mission_status == "arrived", 120)


def test_lingering_person_steps_aside_and_the_robot_still_arrives(empty_engine: SimulationEngine) -> None:
    engine = empty_engine
    engine.set_destination("doctors_rest", auto_start=True)
    run_until(engine, lambda e: e.robot.speed > 0.8, 30)
    ahead = engine.robot.remaining_polyline(1.8)[-1]
    person = _ped("lingerer", *ahead)
    person.state = "dwelling"
    person.dwell_s = 1e9  # would never leave on their own
    engine.pedestrians.pedestrians.append(person)
    run_until(engine, lambda e: e.robot_status() == "stopped_for_safety", 5)
    run_until(engine, lambda e: e.mission_status == "arrived", 180)
    assert person.state == "walking" or person not in engine.pedestrians.pedestrians or person.dwell_s < 1e9


def test_pharmacy_dock_is_not_a_pedestrian_destination(hospital_map) -> None:
    engine = SimulationEngine(hospital_map, pedestrian_count=30, seed=11)
    for _ in range(int(40 / DT)):
        engine.step(DT)
        assert all(p.goal_room_id != "pharmacy" for p in engine.pedestrians.pedestrians)


# -------------------------------------------------------------------- helpers
def _ped(pid: str, x: float, y: float) -> Pedestrian:
    return Pedestrian(id=pid, role="visitor", x=x, y=y, heading=0.0, preferred_speed=1.0, radius=0.25, appearance=1)


def _distance_to_polyline(point: tuple[float, float], line: list[tuple[float, float]]) -> float:
    best = math.inf
    px, py = point
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        sx, sy = bx - ax, by - ay
        seg = sx * sx + sy * sy
        t = 0.0 if seg == 0 else max(0.0, min(1.0, ((px - ax) * sx + (py - ay) * sy) / seg))
        best = min(best, math.hypot(px - ax - sx * t, py - ay - sy * t))
    return best

"""Global (A*, Dijkstra) and local (pure pursuit, DWA, ORCA) planners and the safety guard."""

from __future__ import annotations

import math

import pytest

from app.navigation.costmap import ROBOT_PROFILE, CostMap
from app.navigation.local import (
    DWAPlanner,
    LocalGoal,
    LocalScene,
    MovingObstacle,
    ORCAPlanner,
    PurePursuitPlanner,
    RobotLimits,
    RobotState,
    VelocityCommand,
    create_local_planner,
)
from app.navigation.local.orca import orca_line, solve_orca
from app.navigation.planner import plan_route
from app.navigation.service import room_goal_cell
from app.simulation.prediction import Conflict
from app.simulation.robot import Robot
from app.simulation.safety import SafetyDecision, SafetyGuard

LIMITS = RobotLimits(radius=0.35, max_speed=1.1, accel=0.6, decel=1.0, max_angular=1.6)
OPEN = LocalScene(clearance=lambda x, y: 10.0)
GOAL_EAST = LocalGoal(carrot=(2.0, 0.0), goal=(10.0, 0.0), distance_to_goal=10.0,
                      path=[(0.0, 0.0), (10.0, 0.0)])


@pytest.fixture(scope="module")
def costmap():
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService

    settings = get_settings()
    hm = EnvironmentService(LayoutRepository(settings.layout_dir), settings).get_hospital_map("general_hospital")
    return CostMap(hm)


# ------------------------------------------------------------------ global
def test_dijkstra_matches_astar_cost_but_expands_more(costmap) -> None:
    start = costmap.nearest_traversable(*costmap.world_to_cell(70.2, 36.4), ROBOT_PROFILE)
    goal = room_goal_cell(costmap, costmap.hospital_map, "stay_room_1", ROBOT_PROFILE)
    a = plan_route(costmap, start, goal, ROBOT_PROFILE, algorithm="astar", smooth=False)
    d = plan_route(costmap, start, goal, ROBOT_PROFILE, algorithm="dijkstra", smooth=False)

    def cost(route):
        return sum(math.dist(p, q) * costmap.step_cost(q[0], q[1], ROBOT_PROFILE)
                   for p, q in zip(route.cells, route.cells[1:]))

    assert cost(a) == pytest.approx(cost(d), rel=1e-6)  # both optimal for the same cost model
    assert d.expanded_nodes > a.expanded_nodes * 2


def test_unknown_global_planner_rejected(costmap) -> None:
    with pytest.raises(ValueError):
        plan_route(costmap, (0, 0), (1, 1), ROBOT_PROFILE, algorithm="dstar")


# ------------------------------------------------------------------- local
def test_factory_builds_each_local_planner() -> None:
    for name in ("pure_pursuit", "dwa", "orca"):
        assert create_local_planner(name).name == name
    with pytest.raises(ValueError):
        create_local_planner("teb")


def test_pure_pursuit_turns_on_the_spot_for_targets_behind() -> None:
    cmd = PurePursuitPlanner().compute(RobotState(0, 0, math.pi, 0, 0), LIMITS, GOAL_EAST, OPEN, 0.05)
    assert cmd.v == 0.0 and abs(cmd.omega) == pytest.approx(LIMITS.max_angular)


def test_dwa_respects_the_dynamic_window() -> None:
    dwa = DWAPlanner()
    state = RobotState(0, 0, 0, 0.5, 0.0)
    v_lo, v_hi, w_lo, w_hi = dwa.dynamic_window(state, LIMITS, LIMITS.max_speed)
    assert v_lo == pytest.approx(0.5 - LIMITS.decel * dwa.window_s)
    assert v_hi == pytest.approx(0.5 + LIMITS.accel * dwa.window_s)
    cmd = dwa.compute(state, LIMITS, GOAL_EAST, OPEN, 0.05)
    assert v_lo - 1e-9 <= cmd.v <= v_hi + 1e-9
    assert w_lo - 1e-9 <= cmd.omega <= w_hi + 1e-9


def test_dwa_drives_straight_in_free_space_and_swerves_around_an_obstacle() -> None:
    dwa = DWAPlanner()
    state = RobotState(0, 0, 0, 0.8, 0.0)
    free = dwa.compute(state, LIMITS, GOAL_EAST, OPEN, 0.05)
    assert free.v > 0.7 and abs(free.omega) < 0.2
    wall_of_points = [(1.2, y / 10) for y in range(-3, 4)]  # small obstacle dead ahead
    blocked = dwa.compute(state, LIMITS, GOAL_EAST, LocalScene(clearance=lambda x, y: 10.0, points=wall_of_points), 0.05)
    assert abs(blocked.omega) > 0.3 or blocked.v < free.v - 0.2


def test_dwa_reports_when_no_velocity_is_admissible() -> None:
    dwa = DWAPlanner()
    boxed = LocalScene(clearance=lambda x, y: 0.0)  # robot already touching everything
    cmd = dwa.compute(RobotState(0, 0, 0, 0.0, 0.0), LIMITS, GOAL_EAST, boxed, 0.05)
    assert cmd.v == 0.0 and "no admissible" in cmd.note


def test_orca_half_plane_keeps_head_on_agents_apart() -> None:
    # robot at the origin moving +x at 1 m/s, human 3 m ahead walking towards it
    own = (1.0, 0.0)
    line = orca_line((3.0, 0.0), (2.0, 0.0), own, 0.6, 2.5, 0.1, 1.0)
    velocity = solve_orca([line], 1.1, own)
    # the new velocity must not lead to a collision within the horizon (constant velocities)
    human_v = (-1.0, 0.0)
    rel_v = (velocity[0] - human_v[0], velocity[1] - human_v[1])
    closest = min(math.hypot(3.0 - rel_v[0] * t, -rel_v[1] * t) for t in [k * 0.05 for k in range(51)])
    assert closest >= 0.6 - 1e-3
    assert abs(velocity[1]) > 0.05 or math.hypot(*velocity) < 0.9  # sidesteps or slows


def test_orca_planner_avoids_a_human_on_collision_course() -> None:
    orca = ORCAPlanner()
    human = MovingObstacle("P1", 2.5, 0.0, -1.0, 0.0, 0.25)
    cmd = orca.compute(RobotState(0, 0, 0, 1.0, 0.0), LIMITS, GOAL_EAST, LocalScene(clearance=lambda x, y: 10.0,
                                                                                       humans=[human]), 0.05)
    assert cmd.candidates == 1
    assert abs(cmd.omega) > 0.05 or cmd.v < 0.9


# ------------------------------------------------------------- safety guard
def _clear() -> SafetyDecision:
    return SafetyDecision("clear", 1.0, False, 0.9, 2.1, "Path clear", None, False)


def test_guard_accepts_safe_commands_and_vetoes_collisions() -> None:
    guard = SafetyGuard()
    robot = Robot(x=0.0, y=0.0, heading=0.0)
    ok = guard.validate(VelocityCommand(1.0, 0.0, "test"), robot, OPEN, [], [], _clear())
    assert ok.v == pytest.approx(1.0) and not ok.overridden
    scene = LocalScene(clearance=lambda x, y: 10.0, points=[(0.8, 0.0)])
    vetoed = guard.validate(VelocityCommand(1.0, 0.0, "test"), robot, scene, [], [], _clear())
    assert vetoed.v < 0.3 and vetoed.overridden and "obstacle" in vetoed.reason


def test_guard_scales_speed_in_human_caution_zone_and_stops_in_stop_zone() -> None:
    guard = SafetyGuard()
    robot = Robot(x=0.0, y=0.0, heading=0.0)
    caution = SafetyDecision("caution", 0.4, False, 0.9, 2.1, "Human ahead", "P1", False)
    stop = SafetyDecision("stop", 0.0, True, 0.9, 2.1, "Emergency stop", "P1", False)
    assert guard.validate(VelocityCommand(1.0, 0.0, "t"), robot, OPEN, [], [], caution).v == pytest.approx(0.4)
    stopped = guard.validate(VelocityCommand(1.0, 0.0, "t"), robot, OPEN, [], [], stop)
    assert stopped.v == 0.0 and stopped.emergency and stopped.behavior == "stopping"


def test_guard_waits_for_a_crossing_pedestrian_and_releases_after() -> None:
    guard = SafetyGuard()
    robot = Robot(x=0.0, y=0.0, heading=0.0)
    crosser = MovingObstacle("P2", 2.0, -3.0, 0.0, 1.2, 0.25)  # walking across the robot's path
    conflict = Conflict("P2", 1.6, 2.0, 0.0, 0.3)
    waiting = guard.validate(VelocityCommand(1.0, 0.0, "t"), robot, OPEN, [conflict], [crosser], _clear())
    assert waiting.behavior == "waiting_for_crossing" and waiting.v == 0.0
    for _ in range(guard.crossing_release_ticks + 1):
        released = guard.validate(VelocityCommand(1.0, 0.0, "t"), robot, OPEN, [], [crosser], _clear())
    assert released.behavior == "continue" and released.v == pytest.approx(1.0)
    assert guard.crossing_waits == 1

"""Cost map and A* planner."""

from __future__ import annotations

import math

import pytest

from app.environment.builder import build_hospital_map
from app.navigation.costmap import PEDESTRIAN_PROFILE, ROBOT_PROFILE, CostMap
from app.navigation.planner import NoPathError, line_traversable, plan_route
from app.navigation.service import NavigationError, NavigationService
from tests.conftest import make_layout


@pytest.fixture(scope="module")
def nav():
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService

    settings = get_settings()
    return NavigationService(EnvironmentService(LayoutRepository(settings.layout_dir), settings))


@pytest.fixture(scope="module")
def costmap(nav) -> CostMap:
    return nav.costmap("general_hospital")


def home(costmap: CostMap) -> tuple[float, float]:
    room = costmap.hospital_map.room("pharmacy")
    assert room is not None and room.access_point is not None
    return costmap.cell_to_world(room.access_point.x, room.access_point.y)


def test_clearance_is_zero_or_negative_on_walls_and_grows_inward() -> None:
    cm = CostMap(build_hospital_map(make_layout()))
    assert cm.clearance_at(1, 1) < 0  # wall
    # corridor cell on the grid edge: the outside is one cell away -> half a cell of clearance
    assert cm.clearance_at(0, 9) == pytest.approx(0.5 * cm.cell_size_m)
    assert cm.clearance_at(5, 5) > cm.clearance_at(6, 7)  # deeper inside room_a


def test_clearance_interpolates_continuously(costmap: CostMap) -> None:
    x, y = home(costmap)
    centre = costmap.clearance_at_point(x, y)
    assert centre == pytest.approx(costmap.clearance_at(*costmap.world_to_cell(x, y)), abs=0.25)


def test_route_is_continuous_and_collision_free(costmap: CostMap) -> None:
    start = costmap.nearest_traversable(*costmap.world_to_cell(*home(costmap)), ROBOT_PROFILE)
    goal_room = costmap.hospital_map.room("pathology_lab")
    assert start and goal_room
    from app.navigation.service import room_goal_cell

    goal = room_goal_cell(costmap, costmap.hospital_map, "pathology_lab", ROBOT_PROFILE)
    route = plan_route(costmap, start, goal, ROBOT_PROFILE)
    for (ax, ay), (bx, by) in zip(route.cells, route.cells[1:]):
        assert max(abs(ax - bx), abs(ay - by)) == 1
    assert all(costmap.clearance_at(x, y) >= ROBOT_PROFILE.radius_m for x, y in route.cells)
    key = [costmap.world_to_cell(x, y) for x, y in route.waypoints]
    for a, b in zip(key, key[1:]):
        assert line_traversable(costmap, a, b, ROBOT_PROFILE)
    assert len(route.waypoints) < len(route.cells)  # smoothing removed the staircase
    straight = math.dist(route.waypoints[0], route.waypoints[-1])
    assert straight <= route.length_m < straight * 2.5


def test_robot_never_routes_through_restricted_rooms(costmap: CostMap) -> None:
    from app.navigation.service import room_goal_cell

    start = costmap.nearest_traversable(*costmap.world_to_cell(*home(costmap)), ROBOT_PROFILE)
    assert start
    for target in ("stay_room_1", "doctors_rest", "labs_staff"):
        goal = room_goal_cell(costmap, costmap.hospital_map, target, ROBOT_PROFILE)
        route = plan_route(costmap, start, goal, ROBOT_PROFILE)
        assert all(costmap.restricted_room[costmap.index(x, y)] is None for x, y in route.cells)


def test_restricted_and_unknown_destinations_are_rejected(nav, costmap) -> None:
    with pytest.raises(NavigationError) as restricted:
        nav.plan("general_hospital", home(costmap), goal_room_id="mri")
    assert restricted.value.code == "restricted_area" and restricted.value.status == 403
    with pytest.raises(NavigationError) as unknown:
        nav.plan("general_hospital", home(costmap), goal_room_id="helipad")
    assert unknown.value.status == 404


def test_dynamic_blocked_cells_are_respected(costmap: CostMap) -> None:
    from app.navigation.service import room_goal_cell

    start = costmap.nearest_traversable(*costmap.world_to_cell(*home(costmap)), ROBOT_PROFILE)
    goal = room_goal_cell(costmap, costmap.hospital_map, "stay_room_1", ROBOT_PROFILE)
    assert start
    ring = frozenset(
        costmap.index(start[0] + dx, start[1] + dy)
        for dx in range(-3, 4) for dy in range(-3, 4) if max(abs(dx), abs(dy)) == 3
    )
    with pytest.raises(NoPathError):  # the start is fenced in completely
        plan_route(costmap, start, goal, ROBOT_PROFILE, blocked=ring)

    free = plan_route(costmap, start, goal, ROBOT_PROFILE)
    middle = free.cells[len(free.cells) // 2]
    detour = plan_route(costmap, start, goal, ROBOT_PROFILE, blocked=frozenset({costmap.index(*middle)}))
    assert middle not in detour.cells


def test_pedestrians_prefer_corridors_over_cutting_through_rooms(costmap: CostMap) -> None:
    room_cell = next(i for i, inside in enumerate(costmap.in_room) if inside and costmap.clearance_m[i] > 1.2)
    corridor_cell = next(i for i, inside in enumerate(costmap.in_room) if not inside and costmap.clearance_m[i] > 1.2)
    rx, ry = room_cell % costmap.width, room_cell // costmap.width
    cx, cy = corridor_cell % costmap.width, corridor_cell // costmap.width
    assert costmap.step_cost(rx, ry, PEDESTRIAN_PROFILE) > costmap.step_cost(cx, cy, PEDESTRIAN_PROFILE)
    # the robot also prefers corridors, but less strongly (rooms are its destinations)
    assert costmap.step_cost(rx, ry, ROBOT_PROFILE) > costmap.step_cost(cx, cy, ROBOT_PROFILE)

def test_planning_is_fast_enough_for_real_time(nav, costmap) -> None:
    import time

    started = time.perf_counter()
    route = nav.plan("general_hospital", home(costmap), goal_room_id="stay_room_1")
    assert route.length_m > 40
    assert time.perf_counter() - started < 0.5

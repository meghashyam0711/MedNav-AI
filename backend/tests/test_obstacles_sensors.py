"""Runtime obstacles, the virtual lidar and the constant-velocity predictor."""

from __future__ import annotations

import math

import pytest

from app.navigation.costmap import CostMap
from app.simulation.obstacles import DynamicObstacle, ObstacleField
from app.simulation.pedestrians import Pedestrian
from app.simulation.prediction import ConstantVelocityPredictor, TrackedHuman, find_conflicts, robot_timeline
from app.simulation.sensors import HIT_HUMAN, HIT_NONE, HIT_OBSTACLE, HIT_WALL, Lidar, LidarConfig


@pytest.fixture(scope="module")
def costmap():
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService

    settings = get_settings()
    hm = EnvironmentService(LayoutRepository(settings.layout_dir), settings).get_hospital_map("general_hospital")
    return CostMap(hm)


# --------------------------------------------------------------- obstacles
def test_rectangle_distance_and_rotation() -> None:
    box = DynamicObstacle("O1", "box", 0.0, 0.0, 2.0, 1.0)
    assert box.distance_to(0.0, 0.0) == pytest.approx(-0.5)
    assert box.distance_to(2.0, 0.0) == pytest.approx(1.0)
    assert box.distance_to(2.0, 1.5) == pytest.approx(math.hypot(1.0, 1.0))
    rotated = DynamicObstacle("O2", "box", 0.0, 0.0, 2.0, 1.0, yaw=math.pi / 2)
    assert rotated.distance_to(0.0, 2.0) == pytest.approx(1.0)  # long side now along y


def test_ray_rectangle_intersection() -> None:
    box = DynamicObstacle("O1", "box", 5.0, 0.0, 1.0, 1.0)
    assert box.ray_hit(0.0, 0.0, 1.0, 0.0, 10.0) == pytest.approx(4.5)
    assert box.ray_hit(0.0, 0.0, -1.0, 0.0, 10.0) is None
    assert box.ray_hit(0.0, 0.0, 1.0, 0.0, 3.0) is None  # beyond range
    assert box.ray_hit(0.0, 2.0, 1.0, 0.0, 10.0) is None  # passes above


def test_field_blocked_cells_cover_the_footprint(costmap) -> None:
    field = ObstacleField()
    bed = field.add("bed", 50.0, 17.0)
    cells = field.blocked_cells(costmap, inflation=0.3)
    cx, cy = costmap.world_to_cell(bed.x, bed.y)
    assert costmap.index(cx, cy) in cells
    far = costmap.world_to_cell(bed.x + 3.0, bed.y)
    assert costmap.index(*far) not in cells
    assert field.blocked_cells(costmap, 0.3, only_discovered=True) == frozenset()


def test_moving_obstacle_advances_then_stops() -> None:
    field = ObstacleField()
    trolley = field.add("trolley", 0.0, 0.0)
    trolley.vx, trolley.move_time_s = 1.0, 0.5
    for _ in range(20):
        field.step(0.05)
    assert trolley.x == pytest.approx(0.5)
    assert trolley.move_time_s == 0.0


# ------------------------------------------------------------------- lidar
def _ped(pid: str, x: float, y: float) -> Pedestrian:
    return Pedestrian(id=pid, role="visitor", x=x, y=y, heading=0.0, preferred_speed=1.0, radius=0.25, appearance=1)


def test_lidar_measures_walls_at_the_true_distance(costmap) -> None:
    lidar = Lidar(costmap, LidarConfig(range_m=12.0, fov_deg=360, rays=360, mount_forward_m=0.0))
    # main street (y cells 39..45 => world 15.6..18.4); robot on its centre line, facing
    # south towards the ED storage wall (no door at this x)
    scan = lidar.scan(60.2, 17.0, math.pi / 2, ObstacleField(), [])
    forward = scan.ranges[len(scan.ranges) // 2]
    assert scan.hits[len(scan.ranges) // 2] == HIT_WALL
    assert forward == pytest.approx(18.4 - 17.0, abs=0.01)  # the wall cell begins at y = 18.4
    # facing north here the ray passes through the Emergency Waiting door into the room
    north = lidar.scan(60.2, 17.0, -math.pi / 2, ObstacleField(), [])
    assert north.ranges[len(north.ranges) // 2] > 5.0


def test_lidar_reports_obstacles_humans_and_occlusion(costmap) -> None:
    lidar = Lidar(costmap, LidarConfig(range_m=6.0, fov_deg=60, rays=61, mount_forward_m=0.0))
    field = ObstacleField()
    box = field.add("box", 56.0, 17.0)
    hidden = _ped("hidden", 54.0, 17.0)  # directly behind the box
    visible = _ped("visible", 57.0, 16.3)
    scan = lidar.scan(60.0, 17.0, math.pi, field, [hidden, visible])
    centre = len(scan.ranges) // 2
    assert scan.hits[centre] == HIT_OBSTACLE
    assert scan.hit_ids[centre] == box.id
    assert scan.ranges[centre] == pytest.approx(60.0 - 56.3, abs=0.01)
    assert "visible" in scan.ids_of(HIT_HUMAN)
    assert "hidden" not in scan.ids_of(HIT_HUMAN)
    assert len(scan.ranges) == 61


def test_lidar_rays_end_at_range_when_nothing_is_hit(costmap) -> None:
    lidar = Lidar(costmap, LidarConfig(range_m=1.0, fov_deg=30, rays=7, mount_forward_m=0.0))
    scan = lidar.scan(60.2, 17.0, math.pi, ObstacleField(), [])
    assert all(r == pytest.approx(1.0) for r in scan.ranges)
    assert set(scan.hits) == {HIT_NONE}


# -------------------------------------------------------------- prediction
def test_constant_velocity_predictor_extrapolates_linearly() -> None:
    predictor = ConstantVelocityPredictor(horizon_s=2.0, dt=0.5)
    (trajectory,) = predictor.predict([TrackedHuman("P1", 0.0, 0.0, 1.0, 0.5, 0.25)])
    assert predictor.name == "constant_velocity_baseline"
    assert trajectory.points == [(0.5, 0.25), (1.0, 0.5), (1.5, 0.75), (2.0, 1.0)]


def test_conflict_detected_for_head_on_encounter() -> None:
    timeline = robot_timeline([(0.0, 0.0), (10.0, 0.0)], speed=1.0, dt=0.25, horizon_s=3.0)
    predictor = ConstantVelocityPredictor(horizon_s=3.0, dt=0.25)
    trajectories = predictor.predict([TrackedHuman("P1", 5.0, 0.0, -1.0, 0.0, 0.25),
                                      TrackedHuman("P2", 5.0, 3.0, 0.0, 1.0, 0.25)])
    conflicts = find_conflicts(timeline, trajectories, {"P1": 0.25, "P2": 0.25}, 0.35, 0.25)
    assert [c.human_id for c in conflicts] == ["P1"]
    assert conflicts[0].time_s == pytest.approx(2.25, abs=0.3)

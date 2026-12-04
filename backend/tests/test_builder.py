"""Unit tests for materialising a layout configuration onto the grid."""

from __future__ import annotations

from app.environment.builder import build_hospital_map
from app.environment.enums import CellKind, CorridorKind, ObstacleKind
from app.environment.geometry import Point, Rect
from tests.conftest import make_layout


def test_corridor_cells_are_walkable(base_layout) -> None:
    grid = build_hospital_map(base_layout).grid
    cell = grid.cell(0, 9)
    assert cell.kind is CellKind.CORRIDOR
    assert cell.walkable
    assert cell.corridor_id == "corr_main"
    assert cell.corridor_kind is CorridorKind.MAIN
    assert cell.room_id is None


def test_room_walls_block_and_interior_is_walkable(base_layout) -> None:
    grid = build_hospital_map(base_layout).grid

    wall = grid.cell(1, 1)
    assert wall.kind is CellKind.WALL
    assert wall.blocked
    assert wall.room_id == "room_a"

    floor = grid.cell(5, 5)
    assert floor.kind is CellKind.ROOM
    assert floor.walkable
    assert floor.room_id == "room_a"


def test_doors_are_walkable_openings(base_layout) -> None:
    grid = build_hospital_map(base_layout).grid
    for x in (4, 5):
        cell = grid.cell(x, 8)
        assert cell.kind is CellKind.DOOR
        assert cell.walkable
        assert cell.room_id == "room_a"
    # the rest of that wall stays blocked
    assert grid.cell(3, 8).kind is CellKind.WALL


def test_obstacle_cells_become_blocked(base_layout) -> None:
    grid = build_hospital_map(base_layout).grid
    for x, y in Rect(x=2, y=2, width=3, height=2).cells():
        cell = grid.cell(x, y)
        assert cell.kind is CellKind.OBSTACLE
        assert cell.blocked
        assert cell.obstacle_id == "obs_bed"


def test_room_records_count_cells_and_area(base_layout) -> None:
    hospital_map = build_hospital_map(base_layout)
    room = hospital_map.room("room_a")
    assert room is not None
    assert room.bounds == Rect(x=1, y=1, width=8, height=8)
    assert room.interior_bounds == Rect(x=2, y=2, width=6, height=6)
    assert room.area_cells == 64
    # 36 interior cells - 6 obstacle cells + 2 door cells
    assert room.walkable_cells == 32
    assert room.blocked_cells == 32
    assert room.area_m2 == 16.0
    assert len(room.doors) == 1
    assert room.doors[0].cell_count == 2


def test_access_point_defaults_next_to_a_door(base_layout) -> None:
    room = build_hospital_map(base_layout).room("room_a")
    assert room is not None
    assert room.access_point == Point(x=4, y=7)


def test_explicit_access_point_is_preserved() -> None:
    layout = make_layout(
        rooms=[
            {
                "id": "room_a",
                "name": "Pharmacy",
                "type": "pharmacy",
                "bounds": {"x": 1, "y": 1, "width": 8, "height": 8},
                "doors": [
                    {"id": "room_a_door", "bounds": {"x": 4, "y": 8, "width": 2, "height": 1}}
                ],
                "access_point": {"x": 6, "y": 6},
            }
        ]
    )
    room = build_hospital_map(layout).room("room_a")
    assert room is not None
    assert room.access_point == Point(x=6, y=6)


def test_walls_and_doors_are_exposed_as_derived_obstacles(base_layout) -> None:
    obstacles = {obstacle.id: obstacle for obstacle in build_hospital_map(base_layout).obstacles}

    assert obstacles["obs_bed"].source == "config"
    assert obstacles["obs_bed"].blocking is True

    walls = obstacles["room_a__walls"]
    assert walls.source == "derived"
    assert walls.type is ObstacleKind.WALL
    assert walls.blocking is True
    assert walls.cell_count == 28 - 2  # perimeter of an 8x8 room minus the 2 door cells

    door = obstacles["room_a_door"]
    assert door.type is ObstacleKind.DOOR
    assert door.blocking is False


def test_stats_are_consistent(base_layout) -> None:
    hospital_map = build_hospital_map(base_layout)
    stats = hospital_map.stats()
    assert stats.total_cells == 400
    assert stats.walkable_cells + stats.blocked_cells == stats.total_cells
    assert stats.reachable_cells == stats.walkable_cells  # fully connected layout
    assert stats.room_count == 2
    assert stats.corridor_count == 1
    assert stats.door_count == 2
    assert 0.0 < stats.walkable_ratio < 1.0


def test_encoded_rows_have_grid_shape(base_layout) -> None:
    hospital_map = build_hospital_map(base_layout)
    rows = hospital_map.grid.encode_rows()
    assert len(rows) == 20
    assert all(len(row) == 20 for row in rows)
    assert rows[9] == "C" * 20
    assert rows[0] == "X" * 20


def test_grid_info_reports_metric_size(base_layout) -> None:
    info = build_hospital_map(base_layout).grid_info()
    assert (info.width, info.height) == (20, 20)
    assert (info.width_m, info.height_m) == (10.0, 10.0)
    assert info.origin == "top-left"

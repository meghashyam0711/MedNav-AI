"""Unit tests for the occupancy grid."""

from __future__ import annotations

import pytest

from app.environment.enums import CellKind
from app.environment.grid import CELL_CHARS, CoordinateOutOfBoundsError, HospitalGrid


def test_cell_codes_are_unique_and_case_insensitive_safe() -> None:
    codes = list(CELL_CHARS.values())
    assert len(codes) == len(set(codes))
    # clients with case-insensitive mapping keys must not collapse two codes
    assert len({code.lower() for code in codes}) == len(codes)


def test_fresh_grid_is_void_and_blocked() -> None:
    grid = HospitalGrid(width=4, height=3)
    assert grid.total_cells == 12
    assert grid.count_walkable() == 0
    for cell in grid.iter_cells():
        assert cell.kind is CellKind.VOID
        assert cell.blocked
        assert not cell.walkable


def test_cell_access_and_bounds_errors() -> None:
    grid = HospitalGrid(width=4, height=3)
    assert grid.cell(3, 2).x == 3
    assert grid.in_bounds(0, 0)
    assert not grid.in_bounds(4, 0)
    assert not grid.in_bounds(0, -1)
    assert grid.cell_or_none(99, 99) is None
    with pytest.raises(CoordinateOutOfBoundsError):
        grid.cell(4, 0)


def test_invalid_dimensions_rejected() -> None:
    with pytest.raises(ValueError):
        HospitalGrid(width=0, height=5)


def test_world_coordinate_conversion_round_trip() -> None:
    grid = HospitalGrid(width=10, height=10, cell_size_m=0.5)
    assert grid.cell_center_world(0, 0) == (0.25, 0.25)
    assert grid.cell_center_world(4, 2) == (2.25, 1.25)
    assert grid.world_to_cell(2.25, 1.25) == (4, 2)


def test_neighbours_are_four_connected_and_clipped() -> None:
    grid = HospitalGrid(width=3, height=3)
    assert len(list(grid.neighbours(1, 1))) == 4
    assert len(list(grid.neighbours(0, 0))) == 2


def test_walkable_regions_and_reachability() -> None:
    grid = HospitalGrid(width=5, height=3)
    # two separate walkable pockets: column 0 and column 4
    for y in range(3):
        for x in (0, 4):
            cell = grid.cell(x, y)
            cell.walkable = True
            cell.kind = CellKind.CORRIDOR

    regions = grid.walkable_regions()
    assert [len(region) for region in regions] == [3, 3]
    assert grid.count_walkable() == 6

    reachable = grid.reachable_from([(0, 0)])
    assert reachable == {(0, 0), (0, 1), (0, 2)}
    assert grid.reachable_from([(1, 1)]) == set()


def test_encode_rows_matches_cell_kinds() -> None:
    grid = HospitalGrid(width=3, height=2)
    grid.cell(0, 0).kind = CellKind.WALL
    room = grid.cell(1, 0)
    room.kind = CellKind.ROOM
    room.walkable = True
    door = grid.cell(2, 0)
    door.kind = CellKind.DOOR
    door.walkable = True

    rows = grid.encode_rows()
    assert rows[0] == "#RD"
    assert rows[1] == "XXX"


def test_to_grid_cell_exposes_full_cell_state() -> None:
    grid = HospitalGrid(width=2, height=2, cell_size_m=1.0)
    cell = grid.cell(1, 1)
    cell.kind = CellKind.ROOM
    cell.walkable = True
    cell.room_id = "ward_a"

    payload = grid.to_grid_cell(1, 1)
    assert payload.room_id == "ward_a"
    assert payload.walkable is True
    assert payload.blocked is False
    assert (payload.world_x_m, payload.world_y_m) == (1.5, 1.5)

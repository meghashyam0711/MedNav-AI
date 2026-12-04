"""Unit tests for layout validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.environment.layout_schema import HospitalLayoutConfig
from app.environment.validation import validate_layout
from tests.conftest import layout_dict, make_layout

ROOM_A_DOOR = {"id": "room_a_door", "bounds": {"x": 4, "y": 8, "width": 2, "height": 1}}


def codes(config: HospitalLayoutConfig) -> set[str]:
    return {issue.code for issue in validate_layout(config).issues}


def room(**overrides: object) -> dict:
    data = {
        "id": "room_a",
        "name": "Pharmacy",
        "type": "pharmacy",
        "bounds": {"x": 1, "y": 1, "width": 8, "height": 8},
        "doors": [ROOM_A_DOOR],
    }
    data.update(overrides)
    return data


def test_base_layout_is_valid(base_layout) -> None:
    report = validate_layout(base_layout)
    assert report.valid
    assert report.error_count == 0
    assert report.warning_count == 0
    assert report.stats is not None
    assert report.stats.reachable_cells == report.stats.walkable_cells


def test_schema_rejects_impossible_values() -> None:
    with pytest.raises(ValidationError):
        make_layout(grid={"width": 4, "height": 4, "cell_size_m": 0.5})  # below minimum
    with pytest.raises(ValidationError):
        make_layout(grid={"width": 20, "height": 20, "cell_size_m": 0.0})
    with pytest.raises(ValidationError):
        make_layout(rooms=[room(type="operating_theatre")])  # unknown room type


def test_room_out_of_bounds_detected() -> None:
    config = make_layout(
        rooms=[room(bounds={"x": 15, "y": 1, "width": 8, "height": 8})], obstacles=[]
    )
    assert "ROOM_OUT_OF_BOUNDS" in codes(config)


def test_room_too_small_detected() -> None:
    config = make_layout(
        rooms=[
            room(
                bounds={"x": 1, "y": 1, "width": 2, "height": 8},
                doors=[{"id": "d", "bounds": {"x": 1, "y": 4, "width": 1, "height": 1}}],
            )
        ],
        obstacles=[],
    )
    assert "ROOM_TOO_SMALL" in codes(config)


def test_overlapping_rooms_detected() -> None:
    data = layout_dict()
    data["rooms"][1]["bounds"] = {"x": 4, "y": 4, "width": 8, "height": 8}
    config = HospitalLayoutConfig.model_validate(data)
    assert "ROOM_OVERLAP" in codes(config)


def test_corridor_cutting_through_room_detected() -> None:
    config = make_layout(
        corridors=[
            {
                "id": "corr_main",
                "name": "Main Corridor",
                "kind": "main",
                "bounds": {"x": 0, "y": 8, "width": 20, "height": 2},
            }
        ]
    )
    assert "CORRIDOR_ROOM_OVERLAP" in codes(config)


def test_corridor_out_of_bounds_detected() -> None:
    config = make_layout(
        corridors=[
            {
                "id": "corr_main",
                "name": "Main Corridor",
                "kind": "main",
                "bounds": {"x": 0, "y": 9, "width": 25, "height": 2},
            }
        ]
    )
    assert "CORRIDOR_OUT_OF_BOUNDS" in codes(config)


def test_room_without_door_detected() -> None:
    config = make_layout(rooms=[room(doors=[])], obstacles=[])
    assert "ROOM_WITHOUT_DOOR" in codes(config)


def test_door_not_on_wall_detected() -> None:
    config = make_layout(
        rooms=[room(doors=[{"id": "d", "bounds": {"x": 4, "y": 4, "width": 1, "height": 1}}])],
        obstacles=[],
    )
    assert "DOOR_NOT_ON_WALL" in codes(config)


def test_door_at_corner_detected() -> None:
    config = make_layout(
        rooms=[room(doors=[{"id": "d", "bounds": {"x": 1, "y": 8, "width": 1, "height": 1}}])],
        obstacles=[],
    )
    assert "DOOR_AT_CORNER" in codes(config)


def test_door_outside_room_detected() -> None:
    config = make_layout(
        rooms=[room(doors=[{"id": "d", "bounds": {"x": 12, "y": 8, "width": 1, "height": 1}}])],
        obstacles=[],
    )
    assert "DOOR_OUTSIDE_ROOM" in codes(config)


def test_door_invalid_shape_detected() -> None:
    config = make_layout(
        rooms=[room(doors=[{"id": "d", "bounds": {"x": 3, "y": 8, "width": 2, "height": 2}}])],
        obstacles=[],
    )
    assert "DOOR_INVALID_SHAPE" in codes(config)


def test_obstacle_out_of_bounds_detected() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "obs_x",
                "name": "Rack",
                "type": "storage",
                "bounds": {"x": 19, "y": 19, "width": 3, "height": 3},
            }
        ]
    )
    assert "OBSTACLE_OUT_OF_BOUNDS" in codes(config)


def test_obstacle_outside_free_space_detected() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "obs_x",
                "name": "Rack",
                "type": "storage",
                "bounds": {"x": 12, "y": 2, "width": 2, "height": 2},
            }
        ]
    )
    assert "OBSTACLE_NOT_IN_FREE_SPACE" in codes(config)


def test_obstacle_blocking_a_door_detected() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "obs_x",
                "name": "Rack",
                "type": "storage",
                "bounds": {"x": 4, "y": 7, "width": 2, "height": 2},
            }
        ]
    )
    assert "OBSTACLE_BLOCKS_DOOR" in codes(config)


def test_obstacle_overlap_is_a_warning() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "obs_1",
                "name": "Bed 1",
                "type": "furniture",
                "bounds": {"x": 2, "y": 2, "width": 3, "height": 2},
            },
            {
                "id": "obs_2",
                "name": "Bed 2",
                "type": "furniture",
                "bounds": {"x": 3, "y": 2, "width": 3, "height": 2},
            },
        ]
    )
    report = validate_layout(config)
    assert report.valid
    assert report.warning_count == 1
    assert report.issues[0].code == "OBSTACLE_OVERLAP"


def test_obstacle_with_unknown_room_detected() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "obs_x",
                "name": "Bed",
                "type": "furniture",
                "bounds": {"x": 2, "y": 2, "width": 3, "height": 2},
                "room_id": "does_not_exist",
            }
        ]
    )
    assert "OBSTACLE_UNKNOWN_ROOM" in codes(config)


def test_duplicate_identifier_detected() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "room_a",
                "name": "Bed",
                "type": "furniture",
                "bounds": {"x": 2, "y": 2, "width": 3, "height": 2},
            }
        ]
    )
    assert "DUPLICATE_ID" in codes(config)


def test_access_point_outside_room_detected() -> None:
    config = make_layout(rooms=[room(access_point={"x": 0, "y": 0})], obstacles=[])
    assert "ACCESS_POINT_OUTSIDE_ROOM" in codes(config)


def test_isolated_region_detected_without_corridors() -> None:
    config = make_layout(corridors=[])
    found = codes(config)
    assert "ISOLATED_REGION" in found
    assert "NO_CORRIDORS" in found


def test_unreachable_room_detected() -> None:
    data = layout_dict()
    # door of room_b faces the outer void instead of the corridor
    data["rooms"][1]["doors"] = [
        {"id": "room_b_door", "bounds": {"x": 4, "y": 18, "width": 2, "height": 1}}
    ]
    config = HospitalLayoutConfig.model_validate(data)
    found = codes(config)
    assert "ROOM_UNREACHABLE" in found
    assert "ISOLATED_REGION" in found


def test_fully_blocked_room_is_a_warning() -> None:
    config = make_layout(
        obstacles=[
            {
                "id": "obs_full",
                "name": "Storage Racks",
                "type": "storage",
                "bounds": {"x": 2, "y": 2, "width": 6, "height": 6},
            }
        ]
    )
    report = validate_layout(config)
    assert {issue.code for issue in report.issues} == {"ROOM_FULLY_BLOCKED"}
    assert report.valid  # a blocked room is unusual but not structurally invalid


def test_layout_without_rooms_is_invalid() -> None:
    config = make_layout(rooms=[], obstacles=[])
    report = validate_layout(config)
    assert not report.valid
    assert "NO_ROOMS" in {issue.code for issue in report.issues}


def test_issues_carry_location_and_entity_context() -> None:
    config = make_layout(
        rooms=[room(bounds={"x": 15, "y": 1, "width": 8, "height": 8})], obstacles=[]
    )
    issue = next(i for i in validate_layout(config).issues if i.code == "ROOM_OUT_OF_BOUNDS")
    assert issue.entity_id == "room_a"
    assert issue.location is not None
    assert "leaves the 20x20 grid" in issue.message

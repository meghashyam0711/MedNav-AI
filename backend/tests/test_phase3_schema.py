"""Phase 3 extensions of the layout model: shared walls, wall obstacles, outdoor areas."""

from __future__ import annotations

from app.environment.builder import build_hospital_map
from app.environment.enums import CellKind, DoorKind
from app.environment.validation import validate_layout
from tests.conftest import layout_dict, make_layout


def two_rooms_sharing_a_wall(**room_b_overrides: object) -> dict:
    data = layout_dict(obstacles=[])
    data["rooms"] = [
        {
            "id": "room_a",
            "name": "A",
            "type": "office",
            "bounds": {"x": 1, "y": 1, "width": 8, "height": 8},
            "doors": [{"id": "a_door", "bounds": {"x": 4, "y": 8, "width": 2, "height": 1}}],
        },
        {
            "id": "room_b",
            "name": "B",
            "type": "clinic",
            "bounds": {"x": 8, "y": 1, "width": 8, "height": 8},  # shares column x=8
            "doors": [
                {"id": "b_door", "bounds": {"x": 11, "y": 8, "width": 2, "height": 1}},
                {"id": "ab_door", "bounds": {"x": 8, "y": 4, "width": 1, "height": 2}},
            ],
            **room_b_overrides,
        },
    ]
    return data


def test_rooms_may_share_one_wall_line() -> None:
    config = make_layout(**two_rooms_sharing_a_wall())
    report = validate_layout(config)
    assert report.valid, [i.message for i in report.issues]


def test_overlap_deeper_than_a_wall_is_still_an_error() -> None:
    data = two_rooms_sharing_a_wall(bounds={"x": 7, "y": 1, "width": 8, "height": 8})
    data["rooms"][1]["doors"] = [{"id": "b_door", "bounds": {"x": 10, "y": 8, "width": 2, "height": 1}}]
    report = validate_layout(make_layout(**data))
    assert "ROOM_OVERLAP" in {issue.code for issue in report.issues}


def test_door_in_a_shared_wall_connects_both_rooms() -> None:
    hospital_map = build_hospital_map(make_layout(**two_rooms_sharing_a_wall()))
    grid = hospital_map.grid
    assert grid.cell(8, 2).kind is CellKind.WALL  # shared wall
    assert grid.cell(8, 4).kind is CellKind.DOOR  # survives the neighbour's wall pass
    assert grid.cell(8, 4).walkable


def test_wall_obstacles_become_structural_walls() -> None:
    config = make_layout(
        obstacles=[
            {"id": "seal", "name": "Exterior wall", "type": "wall",
             "bounds": {"x": 0, "y": 9, "width": 1, "height": 2}}
        ]
    )
    grid = build_hospital_map(config).grid
    assert grid.cell(0, 9).kind is CellKind.WALL
    assert grid.encode_rows()[9][0] == "#"


def test_outdoor_area_inside_the_building_is_rejected() -> None:
    config = make_layout(
        outdoor_areas=[{"id": "garden", "name": "Garden", "kind": "garden",
                        "bounds": {"x": 2, "y": 2, "width": 3, "height": 3}}]
    )
    assert "OUTDOOR_AREA_OVERLAP" in {issue.code for issue in validate_layout(config).issues}


def test_new_fields_flow_into_records() -> None:
    data = layout_dict()
    data["rooms"][0]["department"] = "Pharmacy"
    data["rooms"][0]["restricted"] = True
    data["rooms"][0]["doors"][0]["kind"] = "exterior"
    data["obstacles"][0]["asset"] = "hospital_bed"
    data["obstacles"][0]["facing"] = "south"
    hospital_map = build_hospital_map(make_layout(**data))
    room = hospital_map.room("room_a")
    assert room is not None
    assert room.department == "Pharmacy"
    assert room.restricted is True
    assert room.doors[0].kind is DoorKind.EXTERIOR
    bed = next(o for o in hospital_map.obstacles if o.id == "obs_bed")
    assert bed.asset == "hospital_bed"
    assert bed.facing is not None and bed.facing.value == "south"


def test_phase1_layouts_are_unchanged_by_three_pass_painting(repository) -> None:
    # standard_hospital has no shared walls: counts must equal the Phase 1 values
    stats = build_hospital_map(repository.get("standard_hospital")).stats()
    assert stats.walkable_cells == 3540
    assert stats.reachable_cells == 3540

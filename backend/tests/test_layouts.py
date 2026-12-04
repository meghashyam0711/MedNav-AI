"""Integration tests for the hospital layout configurations shipped in app/config/layouts."""

from __future__ import annotations

import pytest

from app.environment.builder import build_hospital_map
from app.environment.enums import RoomType
from app.environment.validation import validate_layout

REQUIRED_DEPARTMENT_TYPES = {
    RoomType.EMERGENCY,
    RoomType.WARD,
    RoomType.PHARMACY,
    RoomType.LABORATORY,
    RoomType.RECEPTION,
    RoomType.STORAGE,
}


def test_layout_directory_loads_without_errors(repository) -> None:
    assert repository.load_errors == {}
    assert set(repository.list_ids()) == {
        "small_clinic",
        "standard_hospital",
        "large_hospital",
        "general_hospital",
    }


def test_default_layout_is_available(service) -> None:
    assert service.default_layout_id == "standard_hospital"


ALL_LAYOUTS = ["small_clinic", "standard_hospital", "large_hospital", "general_hospital"]


@pytest.mark.parametrize("layout_id", ALL_LAYOUTS)
def test_shipped_layouts_are_valid(repository, layout_id: str) -> None:
    report = validate_layout(repository.get(layout_id))
    assert report.valid, [issue.message for issue in report.issues if issue.severity == "error"]
    assert report.error_count == 0
    assert report.warning_count == 0
    assert report.stats is not None
    assert report.stats.reachable_cells == report.stats.walkable_cells


@pytest.mark.parametrize("layout_id", ALL_LAYOUTS)
def test_every_room_has_a_door_and_an_access_point(repository, layout_id: str) -> None:
    hospital_map = build_hospital_map(repository.get(layout_id))
    assert hospital_map.rooms
    for room in hospital_map.rooms:
        assert room.doors, f"{room.id} has no door"
        assert room.access_point is not None, f"{room.id} has no access point"
        assert room.walkable_cells > 0


def test_standard_hospital_covers_all_required_departments(repository) -> None:
    config = repository.get("standard_hospital")
    assert {room.type for room in config.rooms} >= REQUIRED_DEPARTMENT_TYPES
    assert config.grid.width == 80
    assert config.grid.height == 60
    assert config.grid.cell_size_m == 0.5
    kinds = {corridor.kind.value for corridor in config.corridors}
    assert kinds == {"main", "secondary"}


def test_layouts_offer_different_sizes_and_arrangements(repository) -> None:
    sizes = {
        config.id: (config.grid.width, config.grid.height, len(config.rooms))
        for config in repository.list_configs()
    }
    assert sizes["small_clinic"] == (40, 30, 8)
    assert sizes["standard_hospital"] == (80, 60, 16)
    assert sizes["large_hospital"] == (120, 90, 24)


def test_obstacles_cover_all_supported_obstacle_kinds(repository) -> None:
    obstacles = build_hospital_map(repository.get("standard_hospital")).obstacles
    kinds = {obstacle.type.value for obstacle in obstacles}
    assert kinds == {"wall", "door", "furniture", "medical_equipment", "storage"}

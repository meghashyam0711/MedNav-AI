"""The reconstruction of the reference architectural plan (Image 1)."""

from __future__ import annotations

import pytest

from app.environment.builder import build_hospital_map
from app.environment.enums import CellKind, DoorKind, RoomType


@pytest.fixture(scope="module")
def hospital(request):
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository

    return build_hospital_map(LayoutRepository(get_settings().layout_dir).get("general_hospital"))


def test_departments_from_the_reference_plan_are_present(hospital) -> None:
    departments = {room.department for room in hospital.rooms}
    assert {
        "Clinics Department",
        "Labs Department",
        "Main Entrance",
        "Radiology Department",
        "Emergency Department",
        "Pharmacy",
    } <= departments


def test_required_room_types_are_reconstructed(hospital) -> None:
    types = {room.type for room in hospital.rooms}
    for required in (
        RoomType.ENTRANCE, RoomType.RECEPTION, RoomType.EMERGENCY, RoomType.WARD,
        RoomType.LABORATORY, RoomType.PHARMACY, RoomType.RADIOLOGY, RoomType.NURSE_STATION,
        RoomType.STORAGE, RoomType.WAITING, RoomType.CLINIC,
    ):
        assert required in types, required
    names = {room.name for room in hospital.rooms}
    assert {"X-Ray Room", "MRI Suite", "CT Scan", "Main Entrance Hall", "Patient Sorting (Triage)"} <= names


def test_imaging_rooms_are_restricted(hospital) -> None:
    restricted = {room.id for room in hospital.rooms if room.restricted}
    assert {"xray", "mri", "ct_scan", "central_control", "chemical_stores"} <= restricted


def test_building_has_exterior_entrances(hospital) -> None:
    entrances = {room.id for room in hospital.rooms if any(d.kind is DoorKind.EXTERIOR for d in room.doors)}
    assert {"entrance_hall", "ambulance_entrance", "ed_waiting", "south_entrance"} <= entrances


def test_relative_arrangement_matches_the_plan(hospital) -> None:
    def centre(room_id: str) -> tuple[int, int]:
        room = hospital.room(room_id)
        assert room is not None
        return room.center.x, room.center.y

    entrance, radiology, ed, clinics, labs = (
        centre("entrance_hall"), centre("mri"), centre("space_1"), centre("clinic_5"), centre("pathology_lab")
    )
    assert clinics[0] < entrance[0] < ed[0]  # west wing / centre / east
    assert entrance[1] < radiology[1]  # radiology south of the entrance
    assert clinics[1] < labs[1]  # clinics north of labs
    assert labs[0] < radiology[0] < ed[0]


def test_envelope_is_closed(hospital) -> None:
    """No walkable cell touches the outside: every corridor end is walled."""

    grid = hospital.grid
    for cell in grid.iter_cells():
        if not cell.walkable or cell.kind is CellKind.DOOR:
            continue
        for neighbour in grid.neighbours(cell.x, cell.y):
            assert neighbour.kind is not CellKind.VOID, (cell.x, cell.y)


def test_furniture_and_medical_equipment_are_placed(hospital) -> None:
    assets = {obstacle.asset for obstacle in hospital.obstacles if obstacle.asset}
    assert {
        "hospital_bed", "reception_desk", "nurse_counter", "lab_bench", "mri_scanner",
        "ct_scanner", "xray_table", "waiting_bench", "storage_shelf", "desk",
    } <= assets


def test_outdoor_areas_include_both_courtyards(hospital) -> None:
    kinds = {area.kind.value for area in hospital.config.outdoor_areas}
    assert {"courtyard", "plaza", "parking"} <= kinds
    assert sum(1 for a in hospital.config.outdoor_areas if a.kind.value == "courtyard") == 2

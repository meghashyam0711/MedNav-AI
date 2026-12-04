"""Authoring tool that generates the hospital layout JSON files.

The generated files under ``app/config/layouts/`` are the source of truth that
the backend loads at runtime; this script only exists so that the (error prone)
cell arithmetic of a floor plan is computed instead of hand written. Hand edits
to the JSON files are perfectly fine - just do not re-run this script afterwards
without re-applying them.

Usage (from the ``backend`` directory)::

    python tools/generate_layouts.py
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "app" / "config" / "layouts"

# Obstacle template per room type: (name, obstacle type, width, height)
ROOM_FURNITURE: dict[str, tuple[str, str, int, int]] = {
    "emergency": ("Resuscitation Trolley", "medical_equipment", 3, 2),
    "ward": ("Patient Bed", "furniture", 3, 2),
    "pharmacy": ("Medicine Cabinet", "storage", 3, 2),
    "laboratory": ("Laboratory Bench", "medical_equipment", 3, 2),
    "reception": ("Waiting Bench", "furniture", 3, 2),
    "storage": ("Supply Rack", "storage", 3, 2),
    "utility": ("Utility Cabinet", "furniture", 3, 2),
}


@dataclass
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def max_x(self) -> int:
        return self.x + self.width - 1

    @property
    def max_y(self) -> int:
        return self.y + self.height - 1

    def intersects(self, other: "Rect") -> bool:
        return not (
            other.x > self.max_x
            or other.max_x < self.x
            or other.y > self.max_y
            or other.max_y < self.y
        )

    def as_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


@dataclass
class RoomBand:
    """A rectangular region of the floor that is split into rooms side by side."""

    x0: int
    x1: int
    y0: int
    y1: int
    door_side: str  # "top" or "bottom"
    rooms: list[tuple[str, str, str]] = field(default_factory=list)  # (id, name, type)


@dataclass
class CorridorDef:
    id: str
    name: str
    kind: str
    rect: Rect


@dataclass
class CorridorObstacleDef:
    id: str
    name: str
    type: str
    rect: Rect


def build_layout(
    *,
    layout_id: str,
    name: str,
    description: str,
    width: int,
    height: int,
    cell_size_m: float,
    corridors: list[CorridorDef],
    bands: list[RoomBand],
    corridor_obstacles: list[CorridorObstacleDef] | None = None,
) -> dict:
    rooms: list[dict] = []
    obstacles: list[dict] = []

    for band in bands:
        for room_rect, (room_id, room_name, room_type) in _split_band(band):
            door = _door_for(room_rect, band.door_side)
            rooms.append(
                {
                    "id": room_id,
                    "name": room_name,
                    "type": room_type,
                    "bounds": room_rect.as_dict(),
                    "doors": [{"id": f"{room_id}_door", "bounds": door.as_dict()}],
                }
            )
            obstacles.extend(_furniture_for(room_id, room_rect, room_type, door))

    for corridor_obstacle in corridor_obstacles or []:
        obstacles.append(
            {
                "id": corridor_obstacle.id,
                "name": corridor_obstacle.name,
                "type": corridor_obstacle.type,
                "bounds": corridor_obstacle.rect.as_dict(),
            }
        )

    return {
        "id": layout_id,
        "name": name,
        "description": description,
        "version": "1.0",
        "grid": {"width": width, "height": height, "cell_size_m": cell_size_m},
        "corridors": [
            {
                "id": corridor.id,
                "name": corridor.name,
                "kind": corridor.kind,
                "bounds": corridor.rect.as_dict(),
            }
            for corridor in corridors
        ],
        "rooms": rooms,
        "obstacles": obstacles,
    }


def _split_band(band: RoomBand) -> list[tuple[Rect, tuple[str, str, str]]]:
    total_width = band.x1 - band.x0 + 1
    count = len(band.rooms)
    if count == 0:
        return []
    base, remainder = divmod(total_width, count)
    if base < 5:
        raise ValueError(f"Band {band.x0}..{band.x1} is too narrow for {count} rooms")

    result: list[tuple[Rect, tuple[str, str, str]]] = []
    cursor = band.x0
    for index, room in enumerate(band.rooms):
        room_width = base + (1 if index < remainder else 0)
        result.append(
            (
                Rect(cursor, band.y0, room_width, band.y1 - band.y0 + 1),
                room,
            )
        )
        cursor += room_width
    return result


def _door_for(room: Rect, side: str) -> Rect:
    door_width = min(3, room.width - 2)
    door_x = room.x + (room.width - door_width) // 2
    door_y = room.max_y if side == "bottom" else room.y
    return Rect(door_x, door_y, door_width, 1)


def _furniture_for(room_id: str, room: Rect, room_type: str, door: Rect) -> list[dict]:
    """Place furniture along the two interior side walls, keeping the middle free."""

    template = ROOM_FURNITURE.get(room_type)
    if template is None:
        return []
    item_name, item_type, item_w, item_h = template

    interior = Rect(room.x + 1, room.y + 1, room.width - 2, room.height - 2)
    if interior.height < item_h + 2:
        return []

    door_lane = Rect(door.x - 1, door.y - 2, door.width + 2, 5)
    if interior.width >= 2 * item_w + 3:
        columns = [interior.x, interior.max_x - item_w + 1]
    elif interior.width >= item_w + 2:
        columns = [interior.x]
    else:
        return []
    items: list[dict] = []
    index = 0
    for column_x in columns:
        row_y = interior.y + 1
        placed = 0
        while row_y + item_h - 1 <= interior.max_y - 1 and placed < 3:
            candidate = Rect(column_x, row_y, item_w, item_h)
            if not candidate.intersects(door_lane):
                index += 1
                items.append(
                    {
                        "id": f"{room_id}_obs_{index}",
                        "name": f"{item_name} {index}",
                        "type": item_type,
                        "bounds": candidate.as_dict(),
                        "room_id": room_id,
                    }
                )
                placed += 1
            row_y += item_h + 2
    return items


# --------------------------------------------------------------------- layouts
def small_clinic() -> dict:
    return build_layout(
        layout_id="small_clinic",
        name="Small Clinic (20m x 15m)",
        description=(
            "Compact single-floor clinic with one main corridor crossing, used for quick "
            "simulation runs and unit tests."
        ),
        width=40,
        height=30,
        cell_size_m=0.5,
        corridors=[
            CorridorDef("corr_main_h", "Main Corridor", "main", Rect(0, 13, 40, 4)),
            CorridorDef("corr_main_v", "Central Corridor", "main", Rect(18, 0, 4, 30)),
        ],
        bands=[
            RoomBand(
                0,
                17,
                0,
                12,
                "bottom",
                [
                    ("ed_main", "Emergency Department", "emergency"),
                    ("reception_main", "Reception", "reception"),
                ],
            ),
            RoomBand(
                22,
                39,
                0,
                12,
                "bottom",
                [
                    ("pharmacy_main", "Pharmacy", "pharmacy"),
                    ("lab_main", "Diagnostic Laboratory", "laboratory"),
                ],
            ),
            RoomBand(
                0,
                17,
                17,
                29,
                "top",
                [
                    ("ward_a", "Patient Ward A", "ward"),
                    ("ward_b", "Patient Ward B", "ward"),
                ],
            ),
            RoomBand(
                22,
                39,
                17,
                29,
                "top",
                [
                    ("ward_c", "Patient Ward C", "ward"),
                    ("storage_main", "Storage Room", "storage"),
                ],
            ),
        ],
    )


def standard_hospital() -> dict:
    return build_layout(
        layout_id="standard_hospital",
        name="Standard Hospital Floor (40m x 30m)",
        description=(
            "Default MedNav AI environment: emergency department, pharmacy, diagnostic "
            "laboratory, reception, six patient wards and storage rooms connected by two main "
            "corridors and two secondary corridors."
        ),
        width=80,
        height=60,
        cell_size_m=0.5,
        corridors=[
            CorridorDef("corr_main_h", "Main Corridor", "main", Rect(0, 27, 80, 6)),
            CorridorDef("corr_main_v", "Central Spine Corridor", "main", Rect(37, 0, 6, 60)),
            CorridorDef("corr_sec_north", "North Service Corridor", "secondary", Rect(0, 13, 80, 3)),
            CorridorDef("corr_sec_south", "South Service Corridor", "secondary", Rect(0, 45, 80, 3)),
        ],
        bands=[
            RoomBand(
                0,
                36,
                0,
                12,
                "bottom",
                [
                    ("ed_main", "Emergency Department", "emergency"),
                    ("ed_triage", "Emergency Triage", "emergency"),
                ],
            ),
            RoomBand(
                43,
                79,
                0,
                12,
                "bottom",
                [
                    ("pharmacy_main", "Central Pharmacy", "pharmacy"),
                    ("lab_main", "Diagnostic Laboratory", "laboratory"),
                ],
            ),
            RoomBand(
                0,
                36,
                16,
                26,
                "bottom",
                [
                    ("ward_a", "Patient Ward A", "ward"),
                    ("ward_b", "Patient Ward B", "ward"),
                ],
            ),
            RoomBand(
                43,
                79,
                16,
                26,
                "bottom",
                [
                    ("reception_main", "Reception", "reception"),
                    ("storage_north", "Storage Room North", "storage"),
                ],
            ),
            RoomBand(
                0,
                36,
                33,
                44,
                "top",
                [
                    ("ward_c", "Patient Ward C", "ward"),
                    ("ward_d", "Patient Ward D", "ward"),
                ],
            ),
            RoomBand(
                43,
                79,
                33,
                44,
                "top",
                [
                    ("ward_e", "Patient Ward E", "ward"),
                    ("storage_blood", "Blood Sample Store", "storage"),
                ],
            ),
            RoomBand(
                0,
                36,
                48,
                59,
                "top",
                [
                    ("lab_imaging", "Imaging Laboratory", "laboratory"),
                    ("pharmacy_annex", "Pharmacy Annex", "pharmacy"),
                ],
            ),
            RoomBand(
                43,
                79,
                48,
                59,
                "top",
                [
                    ("ward_f", "Patient Ward F", "ward"),
                    ("storage_supply", "Supply Storage", "storage"),
                ],
            ),
        ],
        corridor_obstacles=[
            CorridorObstacleDef(
                "corr_obs_linen", "Linen Trolley", "furniture", Rect(10, 27, 3, 2)
            ),
            CorridorObstacleDef(
                "corr_obs_xray", "Mobile X-Ray Unit", "medical_equipment", Rect(60, 31, 3, 2)
            ),
        ],
    )


def large_hospital() -> dict:
    return build_layout(
        layout_id="large_hospital",
        name="Large Hospital Floor (60m x 45m)",
        description=(
            "Scaled-up environment with 24 departments, used to verify that the environment "
            "engine and renderer stay performant on larger grids."
        ),
        width=120,
        height=90,
        cell_size_m=0.5,
        corridors=[
            CorridorDef("corr_main_h", "Main Corridor", "main", Rect(0, 42, 120, 6)),
            CorridorDef("corr_main_v", "Central Spine Corridor", "main", Rect(57, 0, 6, 90)),
            CorridorDef("corr_sec_north", "North Service Corridor", "secondary", Rect(0, 18, 120, 3)),
            CorridorDef("corr_sec_south", "South Service Corridor", "secondary", Rect(0, 66, 120, 3)),
        ],
        bands=[
            RoomBand(
                0,
                56,
                0,
                17,
                "bottom",
                [
                    ("ed_main", "Emergency Department", "emergency"),
                    ("ed_triage", "Emergency Triage", "emergency"),
                    ("ed_trauma", "Trauma Bay", "emergency"),
                ],
            ),
            RoomBand(
                63,
                119,
                0,
                17,
                "bottom",
                [
                    ("pharmacy_main", "Central Pharmacy", "pharmacy"),
                    ("lab_main", "Diagnostic Laboratory", "laboratory"),
                    ("lab_blood", "Blood Analysis Laboratory", "laboratory"),
                ],
            ),
            RoomBand(
                0,
                56,
                21,
                41,
                "bottom",
                [
                    ("ward_a", "Patient Ward A", "ward"),
                    ("ward_b", "Patient Ward B", "ward"),
                    ("ward_c", "Patient Ward C", "ward"),
                ],
            ),
            RoomBand(
                63,
                119,
                21,
                41,
                "bottom",
                [
                    ("reception_main", "Main Reception", "reception"),
                    ("reception_admin", "Admissions Desk", "reception"),
                    ("storage_north", "Storage Room North", "storage"),
                ],
            ),
            RoomBand(
                0,
                56,
                48,
                65,
                "top",
                [
                    ("ward_d", "Patient Ward D", "ward"),
                    ("ward_e", "Patient Ward E", "ward"),
                    ("ward_f", "Patient Ward F", "ward"),
                ],
            ),
            RoomBand(
                63,
                119,
                48,
                65,
                "top",
                [
                    ("ward_g", "Patient Ward G", "ward"),
                    ("ward_icu", "Intensive Care Unit", "ward"),
                    ("storage_south", "Storage Room South", "storage"),
                ],
            ),
            RoomBand(
                0,
                56,
                69,
                89,
                "top",
                [
                    ("lab_imaging", "Imaging Laboratory", "laboratory"),
                    ("lab_pathology", "Pathology Laboratory", "laboratory"),
                    ("pharmacy_annex", "Pharmacy Annex", "pharmacy"),
                ],
            ),
            RoomBand(
                63,
                119,
                69,
                89,
                "top",
                [
                    ("ward_h", "Patient Ward H", "ward"),
                    ("ward_i", "Patient Ward I", "ward"),
                    ("storage_supply", "Supply Storage", "storage"),
                ],
            ),
        ],
        corridor_obstacles=[
            CorridorObstacleDef(
                "corr_obs_linen", "Linen Trolley", "furniture", Rect(14, 42, 3, 2)
            ),
            CorridorObstacleDef(
                "corr_obs_xray", "Mobile X-Ray Unit", "medical_equipment", Rect(96, 46, 3, 2)
            ),
            CorridorObstacleDef(
                "corr_obs_waste", "Waste Container", "storage", Rect(57, 70, 2, 2)
            ),
        ],
    )


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for layout in (small_clinic(), standard_hospital(), large_hospital()):
        target = OUTPUT_DIR / f"{layout['id']}.json"
        target.write_text(json.dumps(layout, indent=2) + "\n", encoding="utf-8")
        print(
            f"wrote {target.name}: {len(layout['rooms'])} rooms, "
            f"{len(layout['corridors'])} corridors, {len(layout['obstacles'])} obstacles"
        )


if __name__ == "__main__":
    main()

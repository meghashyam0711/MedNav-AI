"""Reconstructs the reference architectural plan (Image 1) as a MedNav layout.

Source: the supplied site plan with the Clinics, Labs, Main Entrance, Radiology
and Emergency departments.

Reconstruction rules
--------------------
* 1 cell = 0.4 m. The orthogonal central and east blocks of the plan are mapped
  directly from image pixels (~8 px per cell, cell = (px - 200) / 8,
  row = (py - 350) / 8).
* The 45-degree Clinics/Labs wing is *straightened* into two axis-aligned blocks
  at the same relative position (Clinics north-west, Labs south-west) because the
  occupancy grid is axis-aligned. Room order and adjacencies are preserved.
* Neighbouring rooms share one wall line (supported since Phase 3).
* Corridor cells that touch the outside are sealed with wall obstacles
  automatically, so the building envelope is always closed.
* Furniture is placed procedurally per room type: against walls, outside door
  lanes, and only where the room stays fully connected.
* The plan has no pharmacy or patient wards: the retail strip next to the main
  entrance becomes the Pharmacy (robot home), the ED treatment spaces
  "Space 1/2" become Observation Wards, and the "Room for stay" rooms are wards.

Usage (from ``backend``)::

    python tools/generate_general_hospital.py
"""

from __future__ import annotations

import json
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.environment.builder import build_hospital_map  # noqa: E402
from app.environment.enums import CellKind  # noqa: E402
from app.environment.layout_schema import HospitalLayoutConfig  # noqa: E402
from app.environment.validation import validate_layout  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[1] / "app" / "config" / "layouts" / "general_hospital.json"

GRID_W, GRID_H, CELL = 208, 112, 0.4

Rect4 = tuple[int, int, int, int]  # inclusive x0, y0, x1, y1 (walls lie on the edges)
DoorDef = tuple[str, int, int] | tuple[str, int, int, str]  # side, a, b[, kind]


@dataclass
class RoomDef:
    id: str
    name: str
    type: str
    dept: str
    rect: Rect4
    doors: list[DoorDef]
    restricted: bool = False
    furnish: bool = True


@dataclass
class Placed:
    asset: str
    kind: str
    x: int
    y: int
    w: int
    h: int
    facing: str


# ----------------------------------------------------------------------- plan
C, E, R, ED, L, P, IN = (
    "Clinics Department",
    "Main Entrance",
    "Radiology Department",
    "Emergency Department",
    "Labs Department",
    "Pharmacy",
    "Inpatient Rooms",
)

ROOMS: list[RoomDef] = [
    # --- Clinics Department (straightened north-west wing) ---------------------
    RoomDef("clinics_waiting", "Clinics Waiting", "waiting", C, (6, 4, 26, 38),
            [("W", 20, 23, "exterior"), ("E", 19, 22), ("S", 13, 18)]),
    RoomDef("clinic_4", "Clinic 4", "clinic", C, (26, 4, 37, 17), [("S", 30, 32)]),
    RoomDef("clinic_5", "Clinic 5", "clinic", C, (37, 4, 48, 17), [("S", 41, 43)]),
    RoomDef("clinic_6", "Clinic 6", "clinic", C, (48, 4, 59, 17), [("S", 52, 54)]),
    RoomDef("clinic_7", "Clinic 7", "clinic", C, (59, 4, 70, 17), [("S", 63, 65)]),
    RoomDef("clinics_manager", "Clinics Manager", "office", C, (70, 4, 79, 17), [("S", 73, 75)]),
    RoomDef("clinics_doctors", "Doctors' Room", "office", C, (79, 4, 88, 17), [("S", 82, 84)]),
    RoomDef("clinics_reception", "Reception & Inquiries", "reception", C, (26, 24, 38, 38),
            [("N", 30, 33), ("S", 30, 33)]),
    RoomDef("clinics_secretary", "Clinics Secretary", "office", C, (38, 24, 45, 38), [("N", 40, 42)]),
    RoomDef("sample_withdrawal", "Sample Withdrawal", "clinic", C, (45, 24, 55, 38), [("N", 48, 51)]),
    RoomDef("clinic_3", "Clinic 3", "clinic", C, (55, 24, 66, 38), [("N", 59, 61)]),
    RoomDef("clinic_2", "Clinic 2", "clinic", C, (66, 24, 77, 38), [("N", 70, 72)]),
    RoomDef("clinic_1", "Clinic 1", "clinic", C, (77, 24, 88, 38), [("N", 81, 83)]),
    # --- Main entrance block ----------------------------------------------------
    RoomDef("waiting_hall", "Main Waiting", "waiting", E, (88, 15, 102, 38),
            [("W", 19, 22), ("S", 91, 99), ("E", 18, 35)]),
    RoomDef("entrance_hall", "Main Entrance Hall", "entrance", E, (102, 15, 136, 38),
            [("N", 112, 126, "exterior"), ("S", 110, 128)], furnish=False),
    RoomDef("retail", "Retail", "retail", E, (136, 15, 143, 23), [("W", 18, 20)]),
    RoomDef("pharmacy", "Pharmacy", "pharmacy", P, (136, 23, 143, 38), [("W", 29, 32), ("S", 138, 141)]),
    # --- Emergency department, north row --------------------------------------
    RoomDef("ed_waiting", "Emergency Waiting", "waiting", ED, (143, 22, 157, 38),
            [("N", 147, 152, "exterior"), ("S", 147, 153)]),
    RoomDef("ed_core", "Public Elevators & Stairs", "circulation", ED, (157, 29, 174, 38), [("S", 163, 168)]),
    RoomDef("ed_admin", "Administration", "office", ED, (174, 22, 197, 30), [("S", 184, 186)]),
    RoomDef("ed_information", "ED Information", "reception", ED, (174, 30, 197, 38), [("S", 180, 186)]),
    RoomDef("ambulance_entrance", "Ambulance Entrance", "entrance", ED, (190, 38, 198, 45),
            [("E", 40, 43, "exterior"), ("W", 40, 44)], furnish=False),
    # --- Central services south of the main street ----------------------------
    RoomDef("central_storage", "Central Storage", "storage", E, (57, 46, 70, 56), [("N", 61, 63)]),
    RoomDef("public_wc_west", "Public WC", "utility", E, (70, 46, 88, 56), [("N", 77, 80)]),
    RoomDef("inquiries", "Inquiries", "reception", E, (88, 46, 95, 56), [("N", 90, 92), ("E", 49, 52)]),
    RoomDef("service_core", "Service Elevators & Stairs", "circulation", E, (102, 46, 129, 56),
            [("N", 112, 116), ("W", 49, 52)]),
    RoomDef("public_wc_central", "Public WC (Central)", "utility", E, (129, 46, 143, 56), [("N", 134, 137)]),
    # --- Labs Department (straightened south-west wing) ------------------------
    RoomDef("labs_waiting", "Labs Waiting", "waiting", L, (6, 46, 24, 60),
            [("W", 50, 54, "exterior"), ("N", 12, 16), ("S", 12, 15)]),
    RoomDef("labs_reception", "Labs Reception", "reception", L, (24, 46, 38, 60), [("N", 29, 32), ("S", 29, 32)]),
    RoomDef("labs_sample", "Sample Collection", "laboratory", L, (38, 46, 50, 60), [("N", 42, 44), ("S", 42, 44)]),
    RoomDef("pathology_lab", "Pathology Lab", "laboratory", L, (6, 66, 20, 77), [("N", 11, 13)]),
    RoomDef("blood_lab", "Blood Analysis Lab", "laboratory", L, (20, 66, 35, 77), [("N", 26, 28)]),
    RoomDef("chemistry_lab", "Clinical Chemistry Lab", "laboratory", L, (35, 66, 50, 77), [("N", 41, 43)]),
    RoomDef("microbiology_lab", "Microbiology Lab", "laboratory", L, (6, 77, 20, 87), [("S", 11, 13)]),
    RoomDef("chemical_stores", "Chemical Stores", "storage", L, (20, 77, 30, 87), [("S", 24, 26)], restricted=True),
    RoomDef("ordinary_stores", "Ordinary Stores", "storage", L, (30, 77, 40, 87), [("S", 34, 36)]),
    RoomDef("labs_staff", "Labs Staff Room", "staff", L, (40, 77, 50, 87), [("S", 44, 46)]),
    # --- Radiology Department ---------------------------------------------------
    RoomDef("radiology_nurse", "Radiology Nurse Station", "nurse_station", R, (75, 56, 84, 66), [("E", 60, 62)]),
    RoomDef("radiology_waiting", "Radiology Waiting", "waiting", R, (84, 56, 95, 66), [("E", 58, 64)]),
    RoomDef("xray", "X-Ray Room", "radiology", R, (75, 66, 95, 78), [("E", 70, 73), ("S", 90, 92)], restricted=True),
    RoomDef("rad_shared", "Radiology Shared Space", "staff", R, (57, 78, 66, 87), [("S", 60, 62)]),
    RoomDef("technicians", "Technicians", "staff", R, (66, 78, 75, 87), [("S", 69, 71)]),
    RoomDef("rad_changing", "Radiology Changing", "staff", R, (75, 78, 82, 87), [("S", 77, 79)]),
    RoomDef("rad_storage", "Radiology Storage", "storage", R, (82, 78, 88, 87), [("S", 84, 86)]),
    RoomDef("xray_control", "X-Ray Control", "radiology", R, (88, 78, 95, 87), [("S", 90, 92)]),
    RoomDef("patient_changing", "Patient Changing", "staff", R, (102, 56, 116, 66), [("W", 59, 62)]),
    RoomDef("mri", "MRI Suite", "radiology", R, (102, 66, 116, 80), [("W", 70, 74)], restricted=True),
    RoomDef("mri_control", "MRI Control", "radiology", R, (102, 80, 109, 87), [("S", 104, 106), ("N", 104, 106)]),
    RoomDef("mri_changing", "MRI Changing", "staff", R, (109, 80, 116, 87), [("S", 111, 113)]),
    RoomDef("ct_control", "CT Control", "radiology", R, (116, 77, 123, 87), [("S", 118, 120)]),
    RoomDef("ct_scan", "CT Scan", "radiology", R, (123, 77, 143, 87), [("S", 130, 134), ("W", 80, 83)],
            restricted=True),
    # --- Emergency department, south part --------------------------------------
    RoomDef("ed_storage", "ED Storage", "storage", ED, (143, 46, 156, 52), [("E", 48, 50)]),
    RoomDef("plaster_cast", "Plaster Cast Room", "emergency", ED, (143, 52, 156, 58), [("E", 54, 56)]),
    RoomDef("space_2", "Observation Ward 2", "ward", ED, (143, 58, 156, 70), [("E", 62, 65)]),
    RoomDef("nurse_station_2", "Nurse Station 2", "nurse_station", ED, (143, 70, 156, 77), [("E", 72, 75)]),
    RoomDef("ed_manager", "ED Manager", "office", ED, (143, 77, 150, 87), [("S", 145, 147)]),
    RoomDef("ed_secretary", "ED Secretary", "office", ED, (150, 77, 156, 87), [("S", 152, 154)]),
    RoomDef("patient_sorting", "Patient Sorting (Triage)", "emergency", ED, (163, 46, 176, 55), [("W", 49, 52)]),
    RoomDef("ed_elevators", "Bed Elevators", "circulation", ED, (176, 46, 183, 55), [("E", 49, 52)]),
    RoomDef("space_1", "Observation Ward 1", "ward", ED, (163, 61, 176, 72), [("N", 168, 171), ("W", 65, 68)]),
    RoomDef("nurse_station_1", "Nurse Station 1", "nurse_station", ED, (176, 61, 183, 72),
            [("N", 178, 180), ("E", 65, 67)]),
    RoomDef("mission_stores", "Mission Stores", "storage", ED, (163, 72, 170, 80), [("W", 75, 77)]),
    RoomDef("ed_nurses_1", "Nurses' Room", "staff", ED, (170, 72, 176, 80), [("N", 172, 174)]),
    RoomDef("ed_nurses_2", "Nurses' Room 2", "staff", ED, (176, 72, 183, 80), [("E", 75, 77)]),
    RoomDef("ed_workers_1", "ED Workers", "staff", ED, (163, 80, 172, 87), [("S", 166, 168)]),
    RoomDef("ed_workers_2", "ED Workers 2", "staff", ED, (172, 80, 183, 87), [("S", 176, 178)]),
    # --- South row --------------------------------------------------------------
    RoomDef("stay_room_1", "Room for Stay 1", "ward", IN, (6, 94, 20, 104), [("N", 11, 14)]),
    RoomDef("stay_room_2", "Room for Stay 2", "ward", IN, (20, 94, 34, 104), [("N", 25, 28)]),
    RoomDef("labs_nurses", "Labs Nurse Station", "nurse_station", L, (34, 94, 44, 104), [("N", 37, 39)]),
    RoomDef("shared_space_1", "Shared Space", "staff", L, (44, 94, 56, 104), [("N", 48, 50)]),
    RoomDef("rad_nurses", "Radiology Nurses", "staff", R, (56, 94, 64, 104), [("N", 58, 60)]),
    RoomDef("shared_space_2", "Staff Lounge", "staff", R, (64, 94, 76, 104), [("N", 68, 70)]),
    RoomDef("rad_manager", "Radiology Manager", "office", R, (76, 94, 86, 104), [("N", 79, 81)]),
    RoomDef("rad_secretary", "Radiology Secretary", "office", R, (86, 94, 95, 104), [("N", 89, 91)]),
    RoomDef("south_entrance", "South Entrance", "entrance", E, (95, 94, 102, 104),
            [("N", 97, 100), ("S", 97, 100, "exterior")], furnish=False),
    RoomDef("central_control", "Central Control", "radiology", R, (102, 94, 116, 104), [("N", 107, 110)],
            restricted=True),
    RoomDef("main_reading", "Main Reading Room", "office", R, (116, 94, 129, 104), [("N", 121, 123)]),
    RoomDef("stairs_south", "Staff Stairs", "circulation", ED, (129, 94, 136, 104), [("N", 131, 133)]),
    RoomDef("doctor_room_1", "Doctor Room 1", "office", ED, (136, 94, 145, 104), [("N", 139, 141)]),
    RoomDef("doctor_room_2", "Doctor Room 2", "office", ED, (145, 94, 154, 104), [("N", 148, 150)]),
    RoomDef("doctor_room_3", "Doctor Room 3", "office", ED, (154, 94, 163, 104), [("N", 157, 159)]),
    RoomDef("doctors_rest", "Doctors' Rest", "staff", ED, (163, 94, 177, 104), [("N", 168, 171)]),
    RoomDef("ed_changing", "ED Changing", "staff", ED, (177, 94, 184, 104), [("N", 179, 181)]),
    RoomDef("ed_staff_wc", "Staff WC", "utility", ED, (184, 94, 190, 104), [("N", 186, 188)]),
]

CORRIDORS: list[tuple[str, str, str, Rect4]] = [
    ("main_street", "Main Hospital Street", "main", (6, 39, 189, 45)),
    ("clinic_corridor", "Clinics Corridor", "secondary", (27, 18, 87, 23)),
    ("central_spine", "Central Spine", "main", (96, 46, 101, 87)),
    ("labs_corridor", "Labs Corridor", "secondary", (6, 61, 50, 65)),
    ("labs_link", "Labs Link Corridor", "secondary", (51, 46, 56, 87)),
    ("ed_corridor", "ED Corridor", "main", (157, 46, 162, 87)),
    ("ops_link", "Operations Link", "secondary", (163, 56, 183, 60)),
    ("ed_east_corridor", "ED East Corridor", "secondary", (184, 46, 190, 87)),
    ("south_corridor", "South Corridor", "main", (6, 88, 190, 93)),
]

OUTDOOR: list[tuple[str, str, str, Rect4]] = [
    ("entrance_plaza", "Entrance Plaza", "plaza", (89, 2, 142, 14)),
    ("ed_planter", "ED Garden", "garden", (158, 22, 173, 28)),
    ("west_courtyard", "Healing Garden", "courtyard", (57, 57, 74, 77)),
    ("inner_courtyard", "Inner Courtyard", "courtyard", (117, 57, 142, 76)),
    ("ambulance_bay", "Ambulance Bay", "parking", (192, 48, 206, 100)),
    ("drop_off", "Drop-off Lane", "road", (144, 2, 206, 18)),
    ("south_road", "Service Road", "road", (0, 106, 207, 111)),
    ("west_lawn", "West Lawn", "garden", (0, 0, 4, 104)),
]

# --------------------------------------------------------------- furniture
# asset, obstacle type, length along wall, depth from wall, max count, gap to neighbours
TEMPLATES: dict[str, list[tuple[str, str, int, int, int, int]]] = {
    "ward": [("hospital_bed", "furniture", 3, 5, 8, 1)],
    "emergency": [("treatment_bed", "furniture", 3, 5, 3, 1), ("medical_cart", "medical_equipment", 2, 1, 2, 1)],
    "clinic": [("desk", "furniture", 4, 2, 1, 1), ("exam_bed", "furniture", 5, 2, 1, 1),
               ("cabinet", "storage", 3, 1, 1, 1)],
    "office": [("desk", "furniture", 4, 2, 2, 1), ("cabinet", "storage", 3, 1, 2, 1)],
    "staff": [("lockers", "storage", 5, 1, 2, 1), ("sofa", "furniture", 5, 2, 1, 1),
              ("table", "furniture", 3, 2, 1, 1)],
    "waiting": [("waiting_bench", "furniture", 6, 2, 12, 1), ("plant", "furniture", 1, 1, 4, 1)],
    "reception": [("reception_desk", "furniture", 7, 2, 1, 1), ("cabinet", "storage", 3, 1, 2, 1),
                  ("plant", "furniture", 1, 1, 1, 1)],
    "nurse_station": [("nurse_counter", "furniture", 6, 2, 1, 1), ("shelf", "storage", 4, 1, 2, 1)],
    "laboratory": [("lab_bench", "medical_equipment", 6, 2, 6, 1), ("fume_hood", "medical_equipment", 3, 2, 1, 1)],
    "pharmacy": [("pharmacy_shelf", "storage", 5, 1, 3, 0), ("counter", "furniture", 4, 2, 1, 1)],
    "storage": [("storage_shelf", "storage", 5, 2, 8, 1)],
    "radiology": [("control_desk", "furniture", 5, 2, 1, 1)],
    "circulation": [("elevator", "furniture", 4, 4, 3, 1), ("stairs", "furniture", 4, 7, 1, 1)],
    "utility": [("wc_cubicles", "furniture", 6, 3, 2, 1), ("sink_counter", "furniture", 4, 1, 1, 1)],
    "retail": [("shop_counter", "furniture", 4, 2, 1, 1), ("shop_shelf", "storage", 4, 1, 2, 1)],
}

# Rooms whose main equipment is placed explicitly (asset, type, x, y, w, h, facing)
EXPLICIT: dict[str, list[tuple[str, str, int, int, int, int, str]]] = {
    "mri": [("mri_scanner", "medical_equipment", 106, 68, 6, 10, "south")],
    "ct_scan": [("ct_scanner", "medical_equipment", 129, 79, 10, 4, "east")],
    "xray": [("xray_table", "medical_equipment", 81, 70, 7, 3, "east"),
             ("xray_unit", "medical_equipment", 83, 74, 3, 2, "north")],
    "entrance_hall": [
        ("information_desk", "furniture", 115, 31, 9, 2, "north"),
        ("column", "furniture", 107, 19, 1, 1, "north"),
        ("column", "furniture", 131, 19, 1, 1, "north"),
        ("column", "furniture", 107, 33, 1, 1, "north"),
        ("column", "furniture", 131, 33, 1, 1, "north"),
        ("waiting_bench", "furniture", 104, 24, 2, 6, "east"),
        ("waiting_bench", "furniture", 133, 24, 2, 6, "west"),
        ("plant", "furniture", 103, 16, 1, 1, "south"),
        ("plant", "furniture", 134, 16, 1, 1, "south"),
    ],
    "ambulance_entrance": [("stretcher", "medical_equipment", 192, 39, 4, 1, "south")],
}


def interior(rect: Rect4) -> Rect4:
    x0, y0, x1, y1 = rect
    return x0 + 1, y0 + 1, x1 - 1, y1 - 1


def door_cells(room: RoomDef) -> list[tuple[int, int]]:
    x0, y0, x1, y1 = room.rect
    cells: list[tuple[int, int]] = []
    for door in room.doors:
        side, a, b = door[0], door[1], door[2]
        for v in range(a, b + 1):
            cells.append({"N": (v, y0), "S": (v, y1), "W": (x0, v), "E": (x1, v)}[side])
    return cells


def door_lanes(room: RoomDef, depth: int = 3) -> set[tuple[int, int]]:
    """Cells just inside every door on this room's walls (its own doors and doors of
    neighbours in shared walls) that must stay free so the door can be used."""

    x0, y0, x1, y1 = room.rect
    lanes: set[tuple[int, int]] = set()
    for other in ROOMS:
        for cx, cy in door_cells(other):
            if not (x0 <= cx <= x1 and y0 <= cy <= y1):
                continue
            if cy == y0:
                inward = (0, 1)
            elif cy == y1:
                inward = (0, -1)
            elif cx == x0:
                inward = (1, 0)
            elif cx == x1:
                inward = (-1, 0)
            else:
                continue
            for lateral in (-1, 0, 1):
                for d in range(1, depth + 1):
                    lx = cx + inward[0] * d + (lateral if inward[0] == 0 else 0)
                    ly = cy + inward[1] * d + (lateral if inward[1] == 0 else 0)
                    lanes.add((lx, ly))
    return lanes


def connected(free: set[tuple[int, int]], targets: set[tuple[int, int]]) -> bool:
    if not free:
        return False
    start = next(iter(free))
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (nx, ny) in free and (nx, ny) not in seen:
                seen.add((nx, ny))
                queue.append((nx, ny))
    return len(seen) == len(free) and targets <= seen


def furnish(room: RoomDef) -> list[Placed]:
    ix0, iy0, ix1, iy1 = interior(room.rect)
    cells = {(x, y) for x in range(ix0, ix1 + 1) for y in range(iy0, iy1 + 1)}
    lanes = door_lanes(room)
    entry = {c for c in door_lanes(room, depth=1) if c in cells}
    occupied: set[tuple[int, int]] = set()
    padded: set[tuple[int, int]] = set()
    placed: list[Placed] = []

    explicit = EXPLICIT.get(room.id, [])
    for asset, kind, x, y, w, h, facing in explicit:
        footprint = {(cx, cy) for cx in range(x, x + w) for cy in range(y, y + h)}
        occupied |= footprint
        placed.append(Placed(asset, kind, x, y, w, h, facing))
    if not room.furnish or (explicit and room.type != "radiology"):
        return placed

    # Try the wall opposite the first door first, then the side walls.
    first_side = room.doors[0][0] if room.doors else "S"
    opposite = {"N": "S", "S": "N", "E": "W", "W": "E"}[first_side]
    order = [opposite] + [s for s in ("N", "S", "W", "E") if s not in (opposite, first_side)] + [first_side]

    for asset, kind, length, depth, max_count, gap in TEMPLATES.get(room.type, []):
        count = 0
        for side in order:
            if count >= max_count:
                break
            horizontal = side in ("N", "S")
            span = range(ix0, ix1 - length + 2) if horizontal else range(iy0, iy1 - length + 2)
            pos_list = list(span)
            step = 1
            i = 0
            while i < len(pos_list) and count < max_count:
                s = pos_list[i]
                if horizontal:
                    w, h = length, depth
                    x, y = s, (iy0 if side == "N" else iy1 - depth + 1)
                    facing = "south" if side == "N" else "north"
                else:
                    w, h = depth, length
                    x, y = (ix0 if side == "W" else ix1 - depth + 1), s
                    facing = "east" if side == "W" else "west"
                footprint = {(cx, cy) for cx in range(x, x + w) for cy in range(y, y + h)}
                if (
                    footprint <= cells
                    and not footprint & lanes
                    and not footprint & padded
                    and not footprint & occupied
                ):
                    free = cells - occupied - footprint
                    if connected(free, entry):
                        occupied |= footprint
                        padded |= {
                            (cx, cy)
                            for cx in range(x - gap, x + w + gap)
                            for cy in range(y - gap, y + h + gap)
                        }
                        placed.append(Placed(asset, kind, x, y, w, h, facing))
                        count += 1
                        i += length + gap
                        continue
                i += step
    return placed


def to_rect(rect: Rect4) -> dict[str, int]:
    x0, y0, x1, y1 = rect
    return {"x": x0, "y": y0, "width": x1 - x0 + 1, "height": y1 - y0 + 1}


def door_rect(room: RoomDef, door: DoorDef) -> dict[str, int]:
    x0, y0, x1, y1 = room.rect
    side, a, b = door[0], door[1], door[2]
    if side in ("N", "S"):
        return {"x": a, "y": y0 if side == "N" else y1, "width": b - a + 1, "height": 1}
    return {"x": x0 if side == "W" else x1, "y": a, "width": 1, "height": b - a + 1}


def build_config(seal: list[dict] | None = None) -> dict:
    rooms_json = []
    obstacles: list[dict] = []
    for room in ROOMS:
        doors = []
        for index, door in enumerate(room.doors):
            kind = door[3] if len(door) == 4 else "interior"
            doors.append({"id": f"{room.id}_door_{index + 1}", "bounds": door_rect(room, door), "kind": kind})
        rooms_json.append(
            {
                "id": room.id,
                "name": room.name,
                "type": room.type,
                "department": room.dept,
                "restricted": room.restricted,
                "bounds": to_rect(room.rect),
                "doors": doors,
            }
        )
        for index, item in enumerate(furnish(room)):
            obstacles.append(
                {
                    "id": f"{room.id}_{item.asset}_{index + 1}",
                    "name": item.asset.replace("_", " ").title(),
                    "type": item.kind,
                    "bounds": {"x": item.x, "y": item.y, "width": item.w, "height": item.h},
                    "room_id": room.id,
                    "asset": item.asset,
                    "facing": item.facing,
                }
            )
    obstacles += seal or []
    return {
        "id": "general_hospital",
        "name": "MedNav General Hospital",
        "description": (
            "Reconstruction of the reference architectural plan: Clinics and Labs departments "
            "(west wing, straightened), Main Entrance with waiting hall and pharmacy, Radiology "
            "(X-ray, MRI, CT) around two courtyards, and the Emergency Department with "
            "observation wards and an ambulance entrance."
        ),
        "version": "3.0",
        "grid": {"width": GRID_W, "height": GRID_H, "cell_size_m": CELL},
        "architecture": {
            "wall_height_m": 3.0,
            "door_height_m": 2.2,
            "window_sill_m": 0.9,
            "window_head_m": 2.4,
            "wall_thickness_m": 0.2,
        },
        "corridors": [
            {"id": cid, "name": name, "kind": kind, "bounds": to_rect(rect)}
            for cid, name, kind, rect in CORRIDORS
        ],
        "rooms": rooms_json,
        "obstacles": obstacles,
        "outdoor_areas": [
            {"id": oid, "name": name, "kind": kind, "bounds": to_rect(rect)}
            for oid, name, kind, rect in OUTDOOR
        ],
    }


def seal_envelope(config: dict) -> list[dict]:
    """Wall obstacles for every corridor cell touching the outside (8-neighbourhood)."""

    hospital_map = build_hospital_map(HospitalLayoutConfig.model_validate(config))
    grid = hospital_map.grid
    seal: set[tuple[int, int]] = set()
    for cell in grid.iter_cells():
        if cell.kind is not CellKind.CORRIDOR:
            continue
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                neighbour = grid.cell_or_none(cell.x + dx, cell.y + dy)
                if neighbour is None or neighbour.kind is CellKind.VOID:
                    seal.add((cell.x, cell.y))
    # merge into horizontal runs, then keep single cells as 1x1
    walls: list[dict] = []
    done: set[tuple[int, int]] = set()
    for y in range(grid.height):
        x = 0
        while x < grid.width:
            if (x, y) in seal and (x, y) not in done:
                start = x
                while (x, y) in seal:
                    done.add((x, y))
                    x += 1
                walls.append(
                    {
                        "id": f"envelope_{len(walls) + 1}",
                        "name": "Exterior wall",
                        "type": "wall",
                        "bounds": {"x": start, "y": y, "width": x - start, "height": 1},
                    }
                )
            else:
                x += 1
    return walls


def main() -> None:
    preliminary = build_config()
    config = build_config(seal_envelope(preliminary))
    report = validate_layout(HospitalLayoutConfig.model_validate(config))
    for issue in report.issues:
        print(f"  {issue.severity.value:7} {issue.code}: {issue.message}")
    OUTPUT.write_text(json.dumps(config, indent=1) + "\n", encoding="utf-8")
    furniture = sum(1 for o in config["obstacles"] if o.get("asset"))
    print(
        f"wrote {OUTPUT.name}: {len(config['rooms'])} rooms, {len(config['corridors'])} corridors, "
        f"{furniture} furniture items, valid={report.valid}"
    )
    if report.stats:
        print(f"  walkable={report.stats.walkable_cells} reachable={report.stats.reachable_cells}")


if __name__ == "__main__":
    main()

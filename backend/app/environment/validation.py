"""Validation of hospital layout configurations.

Two classes of checks are performed:

**Structural** – coordinates inside the grid, minimum room size, overlapping
rooms, corridors cutting through rooms, doors that are not on a wall, obstacles
outside free space, duplicate identifiers.

**Topological** – the walkable area must form a single connected region and every
room must be reachable from the corridor network.

Schema-level problems (negative coordinates, zero width, unknown room type,
out-of-range grid dimensions) are rejected earlier by the Pydantic models in
:mod:`app.environment.layout_schema`.
"""

from __future__ import annotations

from app.environment.builder import HospitalMap, build_hospital_map
from app.environment.enums import CellKind, Severity
from app.environment.geometry import Point, Rect
from app.environment.layout_schema import (
    MIN_ROOM_SIDE,
    CorridorSpec,
    HospitalLayoutConfig,
    RoomSpec,
)
from app.environment.schemas import ValidationIssue, ValidationReport

MAX_REPORTED_ISSUES = 200


class _IssueCollector:
    def __init__(self) -> None:
        self.issues: list[ValidationIssue] = []

    def add(
        self,
        code: str,
        severity: Severity,
        message: str,
        *,
        entity_id: str | None = None,
        related_id: str | None = None,
        location: Point | None = None,
    ) -> None:
        if len(self.issues) >= MAX_REPORTED_ISSUES:
            return
        self.issues.append(
            ValidationIssue(
                code=code,
                severity=severity,
                message=message,
                entity_id=entity_id,
                related_id=related_id,
                location=location,
            )
        )

    def error(self, code: str, message: str, **kwargs: object) -> None:
        self.add(code, Severity.ERROR, message, **kwargs)  # type: ignore[arg-type]

    def warning(self, code: str, message: str, **kwargs: object) -> None:
        self.add(code, Severity.WARNING, message, **kwargs)  # type: ignore[arg-type]

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity is Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity is Severity.WARNING)


def validate_layout(
    config: HospitalLayoutConfig, *, analyse_connectivity: bool = True
) -> ValidationReport:
    """Validate ``config`` and return a structured report."""

    collector = _IssueCollector()
    _check_identifiers(config, collector)
    _check_composition(config, collector)
    _check_rooms(config, collector)
    _check_corridors(config, collector)
    _check_doors(config, collector)
    _check_obstacles(config, collector)
    _check_outdoor_areas(config, collector)

    stats = None
    if collector.error_count == 0 and analyse_connectivity:
        hospital_map = build_hospital_map(config)
        _check_connectivity(hospital_map, collector)
        stats = hospital_map.stats()

    return ValidationReport(
        valid=collector.error_count == 0,
        layout_id=config.id,
        error_count=collector.error_count,
        warning_count=collector.warning_count,
        issues=collector.issues,
        stats=stats,
    )


# --------------------------------------------------------------- structural
def _check_identifiers(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    seen: dict[str, str] = {}
    entries: list[tuple[str, str]] = []
    entries += [(room.id, "room") for room in config.rooms]
    entries += [(door.id, "door") for room in config.rooms for door in room.doors]
    entries += [(corridor.id, "corridor") for corridor in config.corridors]
    entries += [(obstacle.id, "obstacle") for obstacle in config.obstacles]

    for identifier, kind in entries:
        if identifier in seen:
            issues.error(
                "DUPLICATE_ID",
                f"Identifier '{identifier}' is used by more than one entity "
                f"({seen[identifier]} and {kind}); identifiers must be unique.",
                entity_id=identifier,
            )
        else:
            seen[identifier] = kind


def _check_composition(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    if not config.rooms:
        issues.error(
            "NO_ROOMS", "The layout defines no rooms; a hospital needs at least one room."
        )
    if not config.corridors:
        issues.warning(
            "NO_CORRIDORS",
            "The layout defines no corridors; rooms can only be connected through doors.",
        )


def _check_rooms(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    grid_rect = config.grid.as_rect()
    for room in config.rooms:
        if not grid_rect.contains_rect(room.bounds):
            issues.error(
                "ROOM_OUT_OF_BOUNDS",
                f"Room '{room.id}' spans {_fmt(room.bounds)} which leaves the "
                f"{config.grid.width}x{config.grid.height} grid.",
                entity_id=room.id,
                location=Point(x=room.bounds.x, y=room.bounds.y),
            )
        if room.bounds.width < MIN_ROOM_SIDE or room.bounds.height < MIN_ROOM_SIDE:
            issues.error(
                "ROOM_TOO_SMALL",
                f"Room '{room.id}' is {room.bounds.width}x{room.bounds.height} cells; "
                f"at least {MIN_ROOM_SIDE}x{MIN_ROOM_SIDE} is required for walls plus floor.",
                entity_id=room.id,
            )
        if room.access_point is not None:
            interior = room.bounds.interior()
            if interior is None or not interior.contains_point(
                room.access_point.x, room.access_point.y
            ):
                issues.error(
                    "ACCESS_POINT_OUTSIDE_ROOM",
                    f"Access point of room '{room.id}' is not inside the room floor.",
                    entity_id=room.id,
                    location=room.access_point,
                )

    for first, second in _pairs(config.rooms):
        overlap = first.bounds.intersection(second.bounds)
        if overlap is not None and not _is_shared_wall(first.bounds, second.bounds, overlap):
            issues.error(
                "ROOM_OVERLAP",
                f"Rooms '{first.id}' and '{second.id}' overlap on {_fmt(overlap)}.",
                entity_id=first.id,
                related_id=second.id,
                location=Point(x=overlap.x, y=overlap.y),
            )


def _check_corridors(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    grid_rect = config.grid.as_rect()
    for corridor in config.corridors:
        if not grid_rect.contains_rect(corridor.bounds):
            issues.error(
                "CORRIDOR_OUT_OF_BOUNDS",
                f"Corridor '{corridor.id}' spans {_fmt(corridor.bounds)} which leaves the "
                f"{config.grid.width}x{config.grid.height} grid.",
                entity_id=corridor.id,
                location=Point(x=corridor.bounds.x, y=corridor.bounds.y),
            )
        for room in config.rooms:
            overlap = corridor.bounds.intersection(room.bounds)
            if overlap is not None:
                issues.error(
                    "CORRIDOR_ROOM_OVERLAP",
                    f"Corridor '{corridor.id}' overlaps room '{room.id}' on {_fmt(overlap)}; "
                    "corridors must run between room footprints.",
                    entity_id=corridor.id,
                    related_id=room.id,
                    location=Point(x=overlap.x, y=overlap.y),
                )


def _check_doors(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    for room in config.rooms:
        if not room.doors:
            issues.error(
                "ROOM_WITHOUT_DOOR",
                f"Room '{room.id}' has no door and can never be entered.",
                entity_id=room.id,
            )
        for door in room.doors:
            if door.bounds.width != 1 and door.bounds.height != 1:
                issues.error(
                    "DOOR_INVALID_SHAPE",
                    f"Door '{door.id}' is {door.bounds.width}x{door.bounds.height}; a door must "
                    "be one cell thick along the wall it sits in.",
                    entity_id=door.id,
                    related_id=room.id,
                )
            if not room.bounds.contains_rect(door.bounds):
                issues.error(
                    "DOOR_OUTSIDE_ROOM",
                    f"Door '{door.id}' at {_fmt(door.bounds)} is not inside the footprint of "
                    f"room '{room.id}'.",
                    entity_id=door.id,
                    related_id=room.id,
                    location=Point(x=door.bounds.x, y=door.bounds.y),
                )
                continue
            for x, y in door.bounds.cells():
                if not room.bounds.is_perimeter_cell(x, y):
                    issues.error(
                        "DOOR_NOT_ON_WALL",
                        f"Door '{door.id}' covers cell ({x}, {y}) which is not part of the wall "
                        f"ring of room '{room.id}'.",
                        entity_id=door.id,
                        related_id=room.id,
                        location=Point(x=x, y=y),
                    )
                    break
                if room.bounds.is_corner_cell(x, y):
                    issues.error(
                        "DOOR_AT_CORNER",
                        f"Door '{door.id}' covers corner cell ({x}, {y}) of room '{room.id}'.",
                        entity_id=door.id,
                        related_id=room.id,
                        location=Point(x=x, y=y),
                    )
                    break


def _check_obstacles(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    grid_rect = config.grid.as_rect()
    free_spaces: list[Rect] = [
        interior
        for interior in (room.bounds.interior() for room in config.rooms)
        if interior is not None
    ]
    free_spaces += [corridor.bounds for corridor in config.corridors]
    door_bounds = [(door.id, door.bounds) for room in config.rooms for door in room.doors]

    for obstacle in config.obstacles:
        if not grid_rect.contains_rect(obstacle.bounds):
            issues.error(
                "OBSTACLE_OUT_OF_BOUNDS",
                f"Obstacle '{obstacle.id}' spans {_fmt(obstacle.bounds)} which leaves the grid.",
                entity_id=obstacle.id,
                location=Point(x=obstacle.bounds.x, y=obstacle.bounds.y),
            )
            continue

        if not any(space.contains_rect(obstacle.bounds) for space in free_spaces):
            issues.error(
                "OBSTACLE_NOT_IN_FREE_SPACE",
                f"Obstacle '{obstacle.id}' at {_fmt(obstacle.bounds)} is not fully inside a room "
                "floor or corridor; obstacles may only occupy otherwise walkable space.",
                entity_id=obstacle.id,
                location=Point(x=obstacle.bounds.x, y=obstacle.bounds.y),
            )

        if obstacle.room_id is not None and config.room_by_id(obstacle.room_id) is None:
            issues.error(
                "OBSTACLE_UNKNOWN_ROOM",
                f"Obstacle '{obstacle.id}' references unknown room '{obstacle.room_id}'.",
                entity_id=obstacle.id,
                related_id=obstacle.room_id,
            )

        for door_id, bounds in door_bounds:
            overlap = obstacle.bounds.intersection(bounds)
            if overlap is not None:
                issues.error(
                    "OBSTACLE_BLOCKS_DOOR",
                    f"Obstacle '{obstacle.id}' blocks door '{door_id}' on {_fmt(overlap)}.",
                    entity_id=obstacle.id,
                    related_id=door_id,
                    location=Point(x=overlap.x, y=overlap.y),
                )

    for first, second in _pairs(config.obstacles):
        overlap = first.bounds.intersection(second.bounds)
        if overlap is not None:
            issues.warning(
                "OBSTACLE_OVERLAP",
                f"Obstacles '{first.id}' and '{second.id}' overlap on {_fmt(overlap)}.",
                entity_id=first.id,
                related_id=second.id,
                location=Point(x=overlap.x, y=overlap.y),
            )


# -------------------------------------------------------------- topological
def _check_connectivity(hospital_map: HospitalMap, issues: _IssueCollector) -> None:
    grid = hospital_map.grid
    regions = grid.walkable_regions()
    if not regions:
        issues.error(
            "NO_WALKABLE_CELLS",
            "The layout contains no walkable cell; the robot would have nowhere to drive.",
        )
        return

    for region in regions[1:]:
        sample_x, sample_y = region[0]
        issues.error(
            "ISOLATED_REGION",
            f"{len(region)} walkable cells around ({sample_x}, {sample_y}) are isolated from the "
            f"main walkable region of {len(regions[0])} cells.",
            location=Point(x=sample_x, y=sample_y),
        )

    reachable = grid.reachable_from(hospital_map.seed_cells())
    for room in hospital_map.rooms:
        interior = room.interior_bounds
        floor_cells = (
            {
                (x, y)
                for x, y in interior.cells()
                if grid.is_walkable(x, y)
                and grid.cell(x, y).room_id == room.id
                and grid.cell(x, y).kind is CellKind.ROOM
            }
            if interior is not None
            else set()
        )
        if not floor_cells:
            issues.warning(
                "ROOM_FULLY_BLOCKED",
                f"Room '{room.id}' has no walkable floor left after obstacle placement.",
                entity_id=room.id,
            )
            continue
        if not floor_cells & reachable:
            issues.error(
                "ROOM_UNREACHABLE",
                f"Room '{room.id}' cannot be reached from the corridor network.",
                entity_id=room.id,
                location=room.center,
            )


def _check_outdoor_areas(config: HospitalLayoutConfig, issues: _IssueCollector) -> None:
    grid_rect = config.grid.as_rect()
    built: list[tuple[str, Rect]] = [(room.id, room.bounds) for room in config.rooms]
    built += [(corridor.id, corridor.bounds) for corridor in config.corridors]
    for area in config.outdoor_areas:
        if not grid_rect.contains_rect(area.bounds):
            issues.error(
                "OUTDOOR_AREA_OUT_OF_BOUNDS",
                f"Outdoor area '{area.id}' spans {_fmt(area.bounds)} which leaves the grid.",
                entity_id=area.id,
            )
        for other_id, bounds in built:
            overlap = area.bounds.intersection(bounds)
            if overlap is not None:
                issues.error(
                    "OUTDOOR_AREA_OVERLAP",
                    f"Outdoor area '{area.id}' overlaps '{other_id}' on {_fmt(overlap)}; "
                    "outdoor areas must lie outside the building.",
                    entity_id=area.id,
                    related_id=other_id,
                    location=Point(x=overlap.x, y=overlap.y),
                )


# --------------------------------------------------------------------- helpers
def _is_shared_wall(first: Rect, second: Rect, overlap: Rect) -> bool:
    """Neighbouring rooms may share one wall line: a 1-cell-thick overlap on both rings."""

    if overlap.width != 1 and overlap.height != 1:
        return False
    return all(
        first.is_perimeter_cell(x, y) and second.is_perimeter_cell(x, y)
        for x, y in overlap.cells()
    )


def _pairs(items: tuple[RoomSpec, ...] | tuple[CorridorSpec, ...] | tuple) -> list[tuple]:
    return [
        (items[i], items[j]) for i in range(len(items)) for j in range(i + 1, len(items))
    ]


def _fmt(rect: Rect) -> str:
    return f"[x={rect.x}, y={rect.y}, w={rect.width}, h={rect.height}]"

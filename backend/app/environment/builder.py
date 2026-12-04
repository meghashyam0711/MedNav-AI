"""Turns a :class:`HospitalLayoutConfig` into a materialised hospital map.

Painting order (later layers win):

1. corridors  -> walkable corridor cells
2. room walls -> blocked wall ring
3. room floor -> walkable room cells
4. doors      -> walkable openings in the wall ring
5. obstacles  -> blocked cells (doors stay walkable)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.environment.enums import (
    BLOCKING_OBSTACLE_KINDS,
    CellKind,
    ObstacleKind,
)
from app.environment.geometry import Point, Rect
from app.environment.grid import CELL_CHARS, HospitalGrid
from app.environment.layout_schema import HospitalLayoutConfig, RoomSpec
from app.environment.schemas import (
    CellLegendEntry,
    CorridorRecord,
    DoorRecord,
    EnvironmentStats,
    GridInfo,
    ObstacleRecord,
    RoomRecord,
)

CELL_LEGEND: dict[str, CellLegendEntry] = {
    CELL_CHARS["void"]: CellLegendEntry(
        kind=CellKind.VOID, walkable=False, label="Outside / structural void"
    ),
    CELL_CHARS["wall"]: CellLegendEntry(kind=CellKind.WALL, walkable=False, label="Wall"),
    CELL_CHARS["room"]: CellLegendEntry(kind=CellKind.ROOM, walkable=True, label="Room floor"),
    CELL_CHARS["corridor_main"]: CellLegendEntry(
        kind=CellKind.CORRIDOR, walkable=True, label="Main corridor"
    ),
    CELL_CHARS["corridor_secondary"]: CellLegendEntry(
        kind=CellKind.CORRIDOR, walkable=True, label="Secondary corridor"
    ),
    CELL_CHARS["door"]: CellLegendEntry(kind=CellKind.DOOR, walkable=True, label="Door"),
    CELL_CHARS["obstacle"]: CellLegendEntry(
        kind=CellKind.OBSTACLE, walkable=False, label="Static obstacle"
    ),
}


@dataclass(slots=True)
class HospitalMap:
    """A built hospital environment: grid + derived records + statistics."""

    config: HospitalLayoutConfig
    grid: HospitalGrid
    rooms: list[RoomRecord] = field(default_factory=list)
    corridors: list[CorridorRecord] = field(default_factory=list)
    obstacles: list[ObstacleRecord] = field(default_factory=list)

    # --------------------------------------------------------------- accessors
    @property
    def layout_id(self) -> str:
        return self.config.id

    def room(self, room_id: str) -> RoomRecord | None:
        return next((room for room in self.rooms if room.id == room_id), None)

    def grid_info(self) -> GridInfo:
        spec = self.config.grid
        return GridInfo(
            width=spec.width,
            height=spec.height,
            cell_size_m=spec.cell_size_m,
            width_m=round(spec.width_m, 3),
            height_m=round(spec.height_m, 3),
        )

    def seed_cells(self) -> list[tuple[int, int]]:
        """Preferred BFS seeds for reachability analysis (corridor cells first)."""

        for corridor in self.corridors:
            for x, y in corridor.bounds.cells():
                if self.grid.is_walkable(x, y):
                    return [(x, y)]
        for cell in self.grid.iter_cells():
            if cell.walkable:
                return [(cell.x, cell.y)]
        return []

    def stats(self) -> EnvironmentStats:
        total = self.grid.total_cells
        walkable = self.grid.count_walkable()
        reachable = len(self.grid.reachable_from(self.seed_cells()))
        return EnvironmentStats(
            total_cells=total,
            walkable_cells=walkable,
            blocked_cells=total - walkable,
            walkable_ratio=round(walkable / total, 4) if total else 0.0,
            reachable_cells=reachable,
            room_count=len(self.rooms),
            corridor_count=len(self.corridors),
            obstacle_count=len(self.obstacles),
            door_count=sum(len(room.doors) for room in self.rooms),
        )


def build_hospital_map(config: HospitalLayoutConfig) -> HospitalMap:
    """Materialise ``config`` onto a fresh grid.

    The builder is deliberately permissive: it paints whatever the configuration
    describes (clipping to the grid) so that an invalid layout can still be
    rendered and explained by the validator. Use
    :func:`app.environment.validation.validate_layout` to decide whether a layout
    is usable.
    """

    spec = config.grid
    grid = HospitalGrid(width=spec.width, height=spec.height, cell_size_m=spec.cell_size_m)
    hospital_map = HospitalMap(config=config, grid=grid)

    _paint_corridors(hospital_map)
    _paint_rooms(hospital_map)
    _paint_obstacles(hospital_map)
    _collect_room_records(hospital_map)
    return hospital_map


# --------------------------------------------------------------------- painting
def _paint_corridors(hospital_map: HospitalMap) -> None:
    grid = hospital_map.grid
    for corridor in hospital_map.config.corridors:
        painted = 0
        for x, y in corridor.bounds.cells():
            cell = grid.cell_or_none(x, y)
            if cell is None:
                continue
            cell.kind = CellKind.CORRIDOR
            cell.walkable = True
            cell.corridor_id = corridor.id
            cell.corridor_kind = corridor.kind
            cell.room_id = None
            painted += 1
        hospital_map.corridors.append(
            CorridorRecord(
                id=corridor.id,
                name=corridor.name,
                kind=corridor.kind,
                bounds=corridor.bounds,
                cell_count=corridor.bounds.area,
                walkable_cells=painted,
            )
        )


def _paint_rooms(hospital_map: HospitalMap) -> None:
    """Paint all wall rings, then all floors, then all doors.

    Three passes (rather than room by room) let neighbouring rooms share a wall
    and let a door in a shared wall survive the neighbour's wall pass.
    """

    grid = hospital_map.grid
    rooms = hospital_map.config.rooms
    for room in rooms:
        for x, y in room.bounds.perimeter_cells():
            cell = grid.cell_or_none(x, y)
            if cell is None:
                continue
            cell.kind = CellKind.WALL
            cell.walkable = False
            cell.room_id = room.id
            cell.corridor_id = None
            cell.corridor_kind = None

    for room in rooms:
        interior = room.bounds.interior()
        if interior is None:
            continue
        for x, y in interior.cells():
            cell = grid.cell_or_none(x, y)
            if cell is None:
                continue
            cell.kind = CellKind.ROOM
            cell.walkable = True
            cell.room_id = room.id
            cell.corridor_id = None
            cell.corridor_kind = None

    for room in rooms:
        for door in room.doors:
            for x, y in door.bounds.cells():
                cell = grid.cell_or_none(x, y)
                if cell is None:
                    continue
                cell.kind = CellKind.DOOR
                cell.walkable = True
                cell.room_id = room.id


def _paint_obstacles(hospital_map: HospitalMap) -> None:
    grid = hospital_map.grid
    for obstacle in hospital_map.config.obstacles:
        blocking = obstacle.type in BLOCKING_OBSTACLE_KINDS
        painted = 0
        for x, y in obstacle.bounds.cells():
            cell = grid.cell_or_none(x, y)
            if cell is None:
                continue
            cell.obstacle_id = obstacle.id
            if blocking:
                # Configured walls (e.g. closing a corridor end) are structural.
                cell.kind = CellKind.WALL if obstacle.type is ObstacleKind.WALL else CellKind.OBSTACLE
                cell.walkable = False
            painted += 1
        hospital_map.obstacles.append(
            ObstacleRecord(
                id=obstacle.id,
                name=obstacle.name,
                type=obstacle.type,
                bounds=obstacle.bounds,
                cell_count=obstacle.bounds.area,
                blocking=blocking,
                room_id=obstacle.room_id,
                source="config",
                asset=obstacle.asset,
                facing=obstacle.facing,
            )
        )

    # Walls and doors are implied by room footprints; expose them as obstacles so
    # that API consumers see the complete static-obstacle picture.
    for room in hospital_map.config.rooms:
        door_cells = {cell for door in room.doors for cell in door.bounds.cells()}
        wall_cells = sum(
            1 for cell in room.bounds.perimeter_cells() if cell not in door_cells
        )
        if wall_cells:
            hospital_map.obstacles.append(
                ObstacleRecord(
                    id=f"{room.id}__walls",
                    name=f"{room.name} walls",
                    type=ObstacleKind.WALL,
                    bounds=room.bounds,
                    cell_count=wall_cells,
                    blocking=True,
                    room_id=room.id,
                    source="derived",
                )
            )
        for door in room.doors:
            hospital_map.obstacles.append(
                ObstacleRecord(
                    id=door.id,
                    name=f"{room.name} door",
                    type=ObstacleKind.DOOR,
                    bounds=door.bounds,
                    cell_count=door.bounds.area,
                    blocking=False,
                    room_id=room.id,
                    source="derived",
                )
            )


# ---------------------------------------------------------------------- records
def _collect_room_records(hospital_map: HospitalMap) -> None:
    grid = hospital_map.grid
    cell_area = hospital_map.config.grid.cell_size_m**2
    for room in hospital_map.config.rooms:
        walkable = 0
        blocked = 0
        for x, y in room.bounds.cells():
            cell = grid.cell_or_none(x, y)
            if cell is None:
                continue
            if cell.walkable and cell.room_id == room.id:
                walkable += 1
            else:
                blocked += 1
        hospital_map.rooms.append(
            RoomRecord(
                id=room.id,
                name=room.name,
                type=room.type,
                bounds=room.bounds,
                interior_bounds=room.bounds.interior(),
                center=room.bounds.center(),
                access_point=room.access_point or _default_access_point(hospital_map, room),
                doors=[
                    DoorRecord(
                        id=door.id,
                        room_id=room.id,
                        bounds=door.bounds,
                        cell_count=door.bounds.area,
                        kind=door.kind,
                    )
                    for door in room.doors
                ],
                area_cells=room.bounds.area,
                walkable_cells=walkable,
                blocked_cells=blocked,
                area_m2=round(room.bounds.area * cell_area, 2),
                department=room.department,
                restricted=room.restricted,
            )
        )


def _default_access_point(hospital_map: HospitalMap, room: RoomSpec) -> Point | None:
    """First walkable room cell adjacent to a door, else the interior centre."""

    grid = hospital_map.grid
    for door in room.doors:
        for x, y in door.bounds.cells():
            for neighbour in grid.neighbours(x, y):
                if neighbour.walkable and neighbour.room_id == room.id and neighbour.kind is CellKind.ROOM:
                    return Point(x=neighbour.x, y=neighbour.y)

    interior: Rect | None = room.bounds.interior()
    if interior is None:
        return None
    centre = interior.center()
    if grid.is_walkable(centre.x, centre.y):
        return centre
    for x, y in interior.cells():
        if grid.is_walkable(x, y):
            return Point(x=x, y=y)
    return None

"""Occupancy grid used to represent the hospital floor.

The grid is intentionally dependency-free so that Phase 2 (robot simulation,
sensors, planners) can consume it directly without touching the API layer.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Iterator

from pydantic import BaseModel, Field

from app.environment.enums import CellKind, CorridorKind

CELL_CHARS: dict[str, str] = {
    "void": "X",
    "wall": "#",
    "room": "R",
    "corridor_main": "C",
    "corridor_secondary": "~",
    "door": "D",
    "obstacle": "O",
}
"""Single-character codes used by the compact row encoding of the map API.

The codes never differ only by letter case, so clients with case-insensitive
object keys can consume the legend safely.
"""

NEIGHBOUR_OFFSETS: tuple[tuple[int, int], ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))
"""4-connected neighbourhood. Phase 2 planners may widen this."""


@dataclass(slots=True)
class Cell:
    """Mutable internal representation of one grid cell."""

    x: int
    y: int
    kind: CellKind = CellKind.VOID
    walkable: bool = False
    room_id: str | None = None
    corridor_id: str | None = None
    corridor_kind: CorridorKind | None = None
    obstacle_id: str | None = None

    @property
    def blocked(self) -> bool:
        return not self.walkable

    @property
    def char(self) -> str:
        if self.kind is CellKind.OBSTACLE:
            return CELL_CHARS["obstacle"]
        if self.kind is CellKind.DOOR:
            return CELL_CHARS["door"]
        if self.kind is CellKind.WALL:
            return CELL_CHARS["wall"]
        if self.kind is CellKind.ROOM:
            return CELL_CHARS["room"]
        if self.kind is CellKind.CORRIDOR:
            if self.corridor_kind is CorridorKind.SECONDARY:
                return CELL_CHARS["corridor_secondary"]
            return CELL_CHARS["corridor_main"]
        return CELL_CHARS["void"]


class GridCell(BaseModel):
    """API representation of a single grid cell."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    kind: CellKind
    walkable: bool
    blocked: bool
    room_id: str | None = None
    corridor_id: str | None = None
    corridor_kind: CorridorKind | None = None
    obstacle_id: str | None = None
    world_x_m: float
    world_y_m: float


class CoordinateOutOfBoundsError(ValueError):
    """Raised when a coordinate outside the grid is addressed."""

    def __init__(self, x: int, y: int, width: int, height: int) -> None:
        super().__init__(
            f"Coordinate ({x}, {y}) is outside the grid bounds "
            f"0..{width - 1} x 0..{height - 1}"
        )
        self.x = x
        self.y = y


@dataclass(slots=True)
class HospitalGrid:
    """A ``width x height`` occupancy grid of :class:`Cell` objects."""

    width: int
    height: int
    cell_size_m: float = 0.5
    _cells: list[list[Cell]] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Grid dimensions must be positive")
        if not self._cells:
            self._cells = [
                [Cell(x=x, y=y) for x in range(self.width)] for y in range(self.height)
            ]

    # ------------------------------------------------------------------ access
    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def cell(self, x: int, y: int) -> Cell:
        if not self.in_bounds(x, y):
            raise CoordinateOutOfBoundsError(x, y, self.width, self.height)
        return self._cells[y][x]

    def cell_or_none(self, x: int, y: int) -> Cell | None:
        return self._cells[y][x] if self.in_bounds(x, y) else None

    def rows(self) -> list[list[Cell]]:
        return self._cells

    def iter_cells(self) -> Iterator[Cell]:
        for row in self._cells:
            yield from row

    def is_walkable(self, x: int, y: int) -> bool:
        cell = self.cell_or_none(x, y)
        return bool(cell and cell.walkable)

    def neighbours(self, x: int, y: int) -> Iterator[Cell]:
        for dx, dy in NEIGHBOUR_OFFSETS:
            cell = self.cell_or_none(x + dx, y + dy)
            if cell is not None:
                yield cell

    # ------------------------------------------------------------ world coords
    def cell_center_world(self, x: int, y: int) -> tuple[float, float]:
        """Metric centre of a cell, in metres from the top-left grid corner."""

        if not self.in_bounds(x, y):
            raise CoordinateOutOfBoundsError(x, y, self.width, self.height)
        return ((x + 0.5) * self.cell_size_m, (y + 0.5) * self.cell_size_m)

    def world_to_cell(self, world_x_m: float, world_y_m: float) -> tuple[int, int]:
        return int(world_x_m // self.cell_size_m), int(world_y_m // self.cell_size_m)

    # ---------------------------------------------------------------- analytics
    @property
    def total_cells(self) -> int:
        return self.width * self.height

    def count_walkable(self) -> int:
        return sum(1 for cell in self.iter_cells() if cell.walkable)

    def walkable_regions(self) -> list[list[tuple[int, int]]]:
        """All connected components of walkable cells, largest first."""

        seen: set[tuple[int, int]] = set()
        regions: list[list[tuple[int, int]]] = []
        for cell in self.iter_cells():
            if not cell.walkable or (cell.x, cell.y) in seen:
                continue
            regions.append(self._flood_fill((cell.x, cell.y), seen))
        regions.sort(key=len, reverse=True)
        return regions

    def reachable_from(self, seeds: Iterable[tuple[int, int]]) -> set[tuple[int, int]]:
        """Breadth-first reachable walkable cells from one or more seed cells."""

        visited: set[tuple[int, int]] = set()
        queue: deque[tuple[int, int]] = deque()
        for x, y in seeds:
            if self.is_walkable(x, y) and (x, y) not in visited:
                visited.add((x, y))
                queue.append((x, y))
        while queue:
            x, y = queue.popleft()
            for neighbour in self.neighbours(x, y):
                key = (neighbour.x, neighbour.y)
                if neighbour.walkable and key not in visited:
                    visited.add(key)
                    queue.append(key)
        return visited

    def _flood_fill(
        self, seed: tuple[int, int], seen: set[tuple[int, int]]
    ) -> list[tuple[int, int]]:
        region: list[tuple[int, int]] = []
        queue: deque[tuple[int, int]] = deque([seed])
        seen.add(seed)
        while queue:
            x, y = queue.popleft()
            region.append((x, y))
            for neighbour in self.neighbours(x, y):
                key = (neighbour.x, neighbour.y)
                if neighbour.walkable and key not in seen:
                    seen.add(key)
                    queue.append(key)
        return region

    # ---------------------------------------------------------------- encoding
    def encode_rows(self) -> list[str]:
        """Compact, row-wise string encoding of the grid (see :data:`CELL_CHARS`)."""

        return ["".join(cell.char for cell in row) for row in self._cells]

    def to_grid_cell(self, x: int, y: int) -> GridCell:
        cell = self.cell(x, y)
        world_x, world_y = self.cell_center_world(x, y)
        return GridCell(
            x=cell.x,
            y=cell.y,
            kind=cell.kind,
            walkable=cell.walkable,
            blocked=cell.blocked,
            room_id=cell.room_id,
            corridor_id=cell.corridor_id,
            corridor_kind=cell.corridor_kind,
            obstacle_id=cell.obstacle_id,
            world_x_m=round(world_x, 4),
            world_y_m=round(world_y, 4),
        )

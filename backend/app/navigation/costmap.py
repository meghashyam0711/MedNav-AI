"""Clearance-aware cost map built from the static occupancy grid.

For every cell we pre-compute the Euclidean-ish (chamfer) distance to the nearest
blocked cell. An agent of radius ``r`` may stand on a cell when that clearance is
at least ``r`` (measured from the cell centre to the edge of the blocking cell).
Cells close to walls get an extra cost, so routes keep to the middle of corridors
instead of scraping along walls.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

from app.environment.builder import HospitalMap
from app.environment.enums import CellKind

SQRT2 = math.sqrt(2.0)


@dataclass(frozen=True, slots=True)
class AgentProfile:
    """Footprint and preferences of a navigating agent."""

    name: str
    radius_m: float
    comfort_clearance_m: float
    """Clearance below which a cell becomes more expensive (keeps paths centred)."""

    wall_penalty: float = 4.0
    avoid_restricted: bool = True
    room_penalty: float = 0.0
    """Extra cost per room cell (pedestrians prefer corridors when passing through)."""


ROBOT_PROFILE = AgentProfile("robot", radius_m=0.35, comfort_clearance_m=1.0, wall_penalty=6.0, room_penalty=0.4)
PEDESTRIAN_PROFILE = AgentProfile(
    "pedestrian", radius_m=0.26, comfort_clearance_m=0.5, wall_penalty=2.0, room_penalty=0.3
)


@dataclass(slots=True)
class CostMap:
    """Static navigation data derived from one :class:`HospitalMap`."""

    hospital_map: HospitalMap
    width: int = field(init=False)
    height: int = field(init=False)
    cell_size_m: float = field(init=False)
    clearance_m: list[float] = field(init=False, repr=False)
    """Distance from each cell centre to the nearest blocked cell's edge (metres)."""

    restricted_room: list[str | None] = field(init=False, repr=False)
    """Room id for cells inside restricted rooms (walls included), else ``None``."""

    in_room: list[bool] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        grid = self.hospital_map.grid
        self.width = grid.width
        self.height = grid.height
        self.cell_size_m = grid.cell_size_m
        self.clearance_m = self._compute_clearance()

        restricted = {room.id for room in self.hospital_map.config.rooms if room.restricted}
        self.restricted_room = [None] * (self.width * self.height)
        self.in_room = [False] * (self.width * self.height)
        for cell in grid.iter_cells():
            index = cell.y * self.width + cell.x
            if cell.room_id is not None and cell.kind in (CellKind.ROOM, CellKind.DOOR, CellKind.OBSTACLE):
                self.in_room[index] = True
                if cell.room_id in restricted:
                    self.restricted_room[index] = cell.room_id

    # ---------------------------------------------------------------- geometry
    def index(self, x: int, y: int) -> int:
        return y * self.width + x

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def world_to_cell(self, wx: float, wy: float) -> tuple[int, int]:
        return int(wx // self.cell_size_m), int(wy // self.cell_size_m)

    def cell_to_world(self, x: int, y: int) -> tuple[float, float]:
        return (x + 0.5) * self.cell_size_m, (y + 0.5) * self.cell_size_m

    def clearance_at(self, x: int, y: int) -> float:
        if not self.in_bounds(x, y):
            return -0.5 * self.cell_size_m
        return self.clearance_m[self.index(x, y)]

    def clearance_at_world(self, wx: float, wy: float) -> float:
        return self.clearance_at(*self.world_to_cell(wx, wy))

    def fits(self, x: int, y: int, profile: AgentProfile) -> bool:
        return self.clearance_at(x, y) >= profile.radius_m

    # ------------------------------------------------------------- traversal
    def traversable(
        self,
        x: int,
        y: int,
        profile: AgentProfile,
        allowed_rooms: frozenset[str] = frozenset(),
        blocked: frozenset[int] = frozenset(),
    ) -> bool:
        if not self.in_bounds(x, y):
            return False
        index = self.index(x, y)
        if self.clearance_m[index] < profile.radius_m or index in blocked:
            return False
        if profile.avoid_restricted:
            room = self.restricted_room[index]
            if room is not None and room not in allowed_rooms:
                return False
        return True

    def step_cost(self, x: int, y: int, profile: AgentProfile) -> float:
        """Multiplier >= 1 applied to the geometric length of a step into (x, y)."""

        index = self.index(x, y)
        clearance = self.clearance_m[index]
        cost = 1.0
        if clearance < profile.comfort_clearance_m:
            deficit = (profile.comfort_clearance_m - clearance) / profile.comfort_clearance_m
            cost += profile.wall_penalty * deficit * deficit
        if profile.room_penalty and self.in_room[index]:
            cost += profile.room_penalty
        return cost

    def nearest_traversable(
        self,
        x: int,
        y: int,
        profile: AgentProfile,
        allowed_rooms: frozenset[str] = frozenset(),
        max_radius: int = 12,
    ) -> tuple[int, int] | None:
        """Closest traversable cell to (x, y) by ring search (used for snapping)."""

        if self.traversable(x, y, profile, allowed_rooms):
            return x, y
        best: tuple[int, int] | None = None
        best_d = math.inf
        for r in range(1, max_radius + 1):
            for dx in range(-r, r + 1):
                for dy in (-r, r) if abs(dx) != r else range(-r, r + 1):
                    nx, ny = x + dx, y + dy
                    if self.traversable(nx, ny, profile, allowed_rooms):
                        d = dx * dx + dy * dy
                        if d < best_d:
                            best, best_d = (nx, ny), d
            if best is not None:
                return best
        return None

    # --------------------------------------------------------------- internals
    def _compute_clearance(self) -> list[float]:
        """Multi-source Dijkstra (chamfer 1 / sqrt 2) from every blocked cell."""

        grid = self.hospital_map.grid
        size = self.width * self.height
        dist = [math.inf] * size
        heap: list[tuple[float, int, int]] = []
        for cell in grid.iter_cells():
            if not cell.walkable:
                index = cell.y * self.width + cell.x
                dist[index] = 0.0
                heapq.heappush(heap, (0.0, cell.x, cell.y))
        # the outside of the grid counts as blocked too
        for x in range(self.width):
            for y in (0, self.height - 1):
                index = y * self.width + x
                if dist[index] > 1.0:
                    dist[index] = 1.0
                    heapq.heappush(heap, (1.0, x, y))
        for y in range(self.height):
            for x in (0, self.width - 1):
                index = y * self.width + x
                if dist[index] > 1.0:
                    dist[index] = 1.0
                    heapq.heappush(heap, (1.0, x, y))

        neighbours = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                      (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2))
        while heap:
            d, x, y = heapq.heappop(heap)
            if d > dist[y * self.width + x]:
                continue
            for dx, dy, step in neighbours:
                nx, ny = x + dx, y + dy
                if 0 <= nx < self.width and 0 <= ny < self.height:
                    nd = d + step
                    nindex = ny * self.width + nx
                    if nd < dist[nindex]:
                        dist[nindex] = nd
                        heapq.heappush(heap, (nd, nx, ny))

        # Signed: blocked cells are negative (-half a cell at their centre), so the
        # field can be interpolated continuously across a wall edge.
        return [(value - 0.5) * self.cell_size_m for value in dist]

    def clearance_at_point(self, wx: float, wy: float) -> float:
        """Bilinear interpolation of the clearance field at a world position (metres).

        Approximates the distance from (wx, wy) to the nearest wall/obstacle edge with
        sub-cell precision; negative values mean the point is inside an obstacle.
        """

        gx = wx / self.cell_size_m - 0.5
        gy = wy / self.cell_size_m - 0.5
        x0, y0 = math.floor(gx), math.floor(gy)
        fx, fy = gx - x0, gy - y0

        def value(x: int, y: int) -> float:
            if not self.in_bounds(x, y):
                return -0.5 * self.cell_size_m
            return self.clearance_m[y * self.width + x]

        top = value(x0, y0) * (1 - fx) + value(x0 + 1, y0) * fx
        bottom = value(x0, y0 + 1) * (1 - fx) + value(x0 + 1, y0 + 1) * fx
        return top * (1 - fy) + bottom * fy

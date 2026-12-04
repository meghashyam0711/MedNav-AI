"""A* path planning on the clearance-aware cost map, plus path smoothing.

* 8-connected search; a diagonal step is only allowed when both adjacent
  orthogonal cells are traversable (no corner cutting through walls).
* Octile-distance heuristic (admissible because every step cost is >= length).
* Line-of-sight smoothing removes the staircase pattern of grid paths; a shortcut
  is accepted only if every cell along it is traversable for the agent's radius.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

from app.navigation.costmap import SQRT2, AgentProfile, CostMap

Cell = tuple[int, int]

_STEPS: tuple[tuple[int, int, float], ...] = (
    (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
    (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2),
)


class NoPathError(RuntimeError):
    """Raised when no traversable route exists between start and goal."""


@dataclass(frozen=True, slots=True)
class Route:
    """A planned route: the raw grid path and its smoothed world-space waypoints."""

    cells: tuple[Cell, ...]
    waypoints: tuple[tuple[float, float], ...]
    length_m: float
    expanded_nodes: int

    @property
    def start(self) -> tuple[float, float]:
        return self.waypoints[0]

    @property
    def goal(self) -> tuple[float, float]:
        return self.waypoints[-1]


def plan_route(
    costmap: CostMap,
    start: Cell,
    goal: Cell,
    profile: AgentProfile,
    *,
    allowed_rooms: frozenset[str] = frozenset(),
    blocked: frozenset[int] = frozenset(),
    smooth: bool = True,
    max_expansions: int = 400_000,
    algorithm: str = "astar",
) -> Route:
    """Plan from ``start`` to ``goal`` (grid cells). Raises :class:`NoPathError`.

    ``algorithm`` selects the search: ``"astar"`` (octile heuristic) or
    ``"dijkstra"`` (zero heuristic, the uninformed baseline). Both share the same
    cost model, so they return equally cheap paths; A* expands fewer nodes.
    """

    if algorithm not in ("astar", "dijkstra"):
        raise ValueError(f"Unknown global planner '{algorithm}'")

    if not costmap.traversable(*start, profile, allowed_rooms, blocked):
        raise NoPathError(f"start cell {start} is not traversable for '{profile.name}'")
    if not costmap.traversable(*goal, profile, allowed_rooms, blocked):
        raise NoPathError(f"goal cell {goal} is not traversable for '{profile.name}'")

    cells = _astar(costmap, start, goal, profile, allowed_rooms, blocked, max_expansions,
                   heuristic_weight=1.0 if algorithm == "astar" else 0.0)
    expanded = cells[1]
    path = cells[0]
    key_cells = _smooth(costmap, path, profile, allowed_rooms, blocked) if smooth else path
    waypoints = tuple(costmap.cell_to_world(x, y) for x, y in key_cells)
    length = sum(
        math.dist(waypoints[i], waypoints[i + 1]) for i in range(len(waypoints) - 1)
    )
    return Route(cells=tuple(path), waypoints=waypoints, length_m=length, expanded_nodes=expanded)


def _astar(
    costmap: CostMap,
    start: Cell,
    goal: Cell,
    profile: AgentProfile,
    allowed_rooms: frozenset[str],
    blocked: frozenset[int],
    max_expansions: int,
    heuristic_weight: float = 1.0,
) -> tuple[list[Cell], int]:
    width = costmap.width
    gx, gy = goal

    def heuristic(x: int, y: int) -> float:
        if heuristic_weight == 0.0:
            return 0.0  # Dijkstra
        dx, dy = abs(x - gx), abs(y - gy)
        return heuristic_weight * ((dx + dy) + (SQRT2 - 2.0) * min(dx, dy))

    start_index = costmap.index(*start)
    goal_index = costmap.index(*goal)
    g_score: dict[int, float] = {start_index: 0.0}
    came_from: dict[int, int] = {}
    closed: set[int] = set()
    open_heap: list[tuple[float, float, int, int, int]] = [
        (heuristic(*start), 0.0, start_index, start[0], start[1])
    ]
    traversable_cache: dict[int, bool] = {}

    def ok(x: int, y: int) -> bool:
        index = y * width + x
        cached = traversable_cache.get(index)
        if cached is None:
            cached = costmap.traversable(x, y, profile, allowed_rooms, blocked)
            traversable_cache[index] = cached
        return cached

    expanded = 0
    while open_heap:
        _, g, index, x, y = heapq.heappop(open_heap)
        if index in closed:
            continue
        if index == goal_index:
            path = [(x, y)]
            while index in came_from:
                index = came_from[index]
                path.append((index % width, index // width))
            path.reverse()
            return path, expanded
        closed.add(index)
        expanded += 1
        if expanded > max_expansions:
            break
        for dx, dy, length in _STEPS:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < costmap.width and 0 <= ny < costmap.height):
                continue
            nindex = ny * width + nx
            if nindex in closed or not ok(nx, ny):
                continue
            if dx and dy and not (ok(x + dx, y) and ok(x, y + dy)):
                continue  # no corner cutting
            tentative = g + length * costmap.step_cost(nx, ny, profile)
            if tentative < g_score.get(nindex, math.inf):
                g_score[nindex] = tentative
                came_from[nindex] = index
                heapq.heappush(open_heap, (tentative + heuristic(nx, ny), tentative, nindex, nx, ny))
    raise NoPathError(f"no route from {start} to {goal} for '{profile.name}'")


def line_traversable(
    costmap: CostMap,
    a: Cell,
    b: Cell,
    profile: AgentProfile,
    allowed_rooms: frozenset[str] = frozenset(),
    blocked: frozenset[int] = frozenset(),
) -> bool:
    """True if every cell touched by the segment a->b is traversable (supercover)."""

    x0, y0 = a
    x1, y1 = b
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x1 > x0 else -1
    sy = 1 if y1 > y0 else -1
    x, y = x0, y0
    n = dx + dy
    error = dx - dy
    dx2, dy2 = dx * 2, dy * 2
    for _ in range(n + 1):
        if not costmap.traversable(x, y, profile, allowed_rooms, blocked):
            return False
        if error > 0:
            x += sx
            error -= dy2
        elif error < 0:
            y += sy
            error += dx2
        else:  # passes exactly through a corner: check both neighbours
            if not (
                costmap.traversable(x + sx, y, profile, allowed_rooms, blocked)
                and costmap.traversable(x, y + sy, profile, allowed_rooms, blocked)
            ):
                return False
            x += sx
            y += sy
            error += dx2 - dy2
    return True


def _smooth(
    costmap: CostMap,
    path: list[Cell],
    profile: AgentProfile,
    allowed_rooms: frozenset[str],
    blocked: frozenset[int],
) -> list[Cell]:
    """Greedy line-of-sight shortcutting. Shortcuts may not lower average clearance
    much, so the smoothed route still keeps away from walls."""

    if len(path) <= 2:
        return list(path)
    result = [path[0]]
    anchor = 0
    while anchor < len(path) - 1:
        furthest = anchor + 1
        # scan forward; limit look-ahead to keep it linear-ish on long routes
        for candidate in range(min(len(path) - 1, anchor + 80), anchor + 1, -1):
            if line_traversable(costmap, path[anchor], path[candidate], profile, allowed_rooms, blocked) and (
                _min_clearance(costmap, path[anchor], path[candidate])
                >= min(profile.comfort_clearance_m * 0.7, _path_min_clearance(costmap, path, anchor, candidate))
            ):
                furthest = candidate
                break
        result.append(path[furthest])
        anchor = furthest
    return result


def _cells_on_segment(a: Cell, b: Cell) -> list[Cell]:
    steps = max(abs(b[0] - a[0]), abs(b[1] - a[1]), 1)
    return [
        (round(a[0] + (b[0] - a[0]) * t / steps), round(a[1] + (b[1] - a[1]) * t / steps))
        for t in range(steps + 1)
    ]


def _min_clearance(costmap: CostMap, a: Cell, b: Cell) -> float:
    return min(costmap.clearance_at(x, y) for x, y in _cells_on_segment(a, b))


def _path_min_clearance(costmap: CostMap, path: list[Cell], i: int, j: int) -> float:
    return min(costmap.clearance_at(x, y) for x, y in path[i : j + 1])

"""Navigation application service: cost-map caching and room goal resolution."""

from __future__ import annotations

from collections import deque
from functools import lru_cache

from app.environment.builder import HospitalMap
from app.environment.enums import CellKind
from app.environment.service import EnvironmentService, get_environment_service
from app.navigation.costmap import ROBOT_PROFILE, AgentProfile, CostMap
from app.navigation.planner import NoPathError, Route, plan_route


class NavigationError(Exception):
    """A planning request that cannot be satisfied (bad goal, restricted, no path)."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def room_goal_cell(
    costmap: CostMap, hospital_map: HospitalMap, room_id: str, profile: AgentProfile
) -> tuple[int, int]:
    """A comfortable cell just inside a room, close to its access point.

    Breadth-first search from the access point over the room floor; prefer the first
    cell that leaves ~0.2 m of extra clearance around the agent.
    """

    room = hospital_map.room(room_id)
    if room is None:
        raise NavigationError("room_not_found", f"Unknown room '{room_id}'.", 404)
    grid = hospital_map.grid
    allowed = frozenset({room_id})
    start = room.access_point or room.center
    queue = deque([(start.x, start.y)])
    seen = {(start.x, start.y)}
    fallback: tuple[int, int] | None = None
    while queue:
        x, y = queue.popleft()
        cell = grid.cell_or_none(x, y)
        if cell is None or cell.room_id != room_id:
            continue
        if cell.kind is CellKind.ROOM and costmap.traversable(x, y, profile, allowed):
            if costmap.clearance_at(x, y) >= profile.radius_m + 0.2:
                return x, y
            if fallback is None:
                fallback = (x, y)
        if len(seen) > 900:
            break
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (nx, ny) not in seen:
                neighbour = grid.cell_or_none(nx, ny)
                if neighbour is not None and neighbour.room_id == room_id:
                    seen.add((nx, ny))
                    queue.append((nx, ny))
    if fallback is not None:
        return fallback
    raise NavigationError(
        "room_unreachable",
        f"Room '{room.name}' has no floor area large enough for the {profile.name}.",
        409,
    )


class NavigationService:
    """Caches one cost map per layout and plans routes on it."""

    def __init__(self, environment: EnvironmentService) -> None:
        self._environment = environment
        self._costmaps: dict[str, CostMap] = {}

    def costmap(self, layout_id: str | None = None) -> CostMap:
        hospital_map = self._environment.get_hospital_map(layout_id)
        cached = self._costmaps.get(hospital_map.layout_id)
        if cached is None or cached.hospital_map is not hospital_map:
            cached = CostMap(hospital_map)
            self._costmaps[hospital_map.layout_id] = cached
        return cached

    def plan(
        self,
        layout_id: str | None,
        start_world: tuple[float, float],
        *,
        goal_room_id: str | None = None,
        goal_world: tuple[float, float] | None = None,
        profile: AgentProfile = ROBOT_PROFILE,
        allow_restricted_goal: bool = False,
        blocked: frozenset[int] = frozenset(),
        algorithm: str = "astar",
    ) -> Route:
        costmap = self.costmap(layout_id)
        hospital_map = costmap.hospital_map
        allowed: frozenset[str] = frozenset()

        if goal_room_id is not None:
            room = hospital_map.room(goal_room_id)
            if room is None:
                raise NavigationError("room_not_found", f"Unknown room '{goal_room_id}'.", 404)
            if room.restricted and not allow_restricted_goal:
                raise NavigationError(
                    "restricted_area",
                    f"'{room.name}' is a restricted area; the robot may not enter it.",
                    403,
                )
            if room.restricted:
                allowed = frozenset({room.id})
            goal = room_goal_cell(costmap, hospital_map, goal_room_id, profile)
        elif goal_world is not None:
            snapped = costmap.nearest_traversable(*costmap.world_to_cell(*goal_world), profile)
            if snapped is None:
                raise NavigationError("goal_blocked", "The goal point is not reachable.", 409)
            goal = snapped
        else:
            raise NavigationError("missing_goal", "Provide a goal room or a goal point.")

        start = costmap.nearest_traversable(*costmap.world_to_cell(*start_world), profile, allowed)
        if start is None:
            raise NavigationError("start_blocked", "The start position is not on free floor.", 409)
        try:
            route = plan_route(costmap, start, goal, profile, allowed_rooms=allowed, blocked=blocked,
                               algorithm=algorithm)
        except NoPathError as exc:
            raise NavigationError("no_path", f"No route found: {exc}", 409) from exc
        # begin the route exactly at the agent's position for smooth following
        if route.waypoints and (start_world != route.waypoints[0]):
            waypoints = (start_world,) + route.waypoints[1:] if len(route.waypoints) > 1 else route.waypoints
            route = Route(route.cells, waypoints, route.length_m, route.expanded_nodes)
        return route


@lru_cache(maxsize=1)
def get_navigation_service() -> NavigationService:
    return NavigationService(get_environment_service())

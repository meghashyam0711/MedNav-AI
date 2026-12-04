"""Pedestrian simulation: hospital staff, patients and visitors.

Each pedestrian picks a role-appropriate destination, plans a route with the same
A* planner as the robot (pedestrian profile: smaller radius, prefers corridors,
never enters restricted rooms), and walks it at an individual speed.

Local interaction is a lightweight social-force model:
* slow down when someone (or the robot) is ahead in the walking direction;
* keep to the right when meeting someone head-on;
* small repulsion from neighbours.

Every move is validated against the clearance field and against the footprints of
other agents, so pedestrians cannot pass through walls, furniture, each other or
the robot.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from app.environment.builder import HospitalMap
from app.environment.enums import CellKind, DoorKind, RoomType
from app.navigation.costmap import PEDESTRIAN_PROFILE, CostMap
from app.navigation.planner import NoPathError, plan_route
from app.simulation.obstacles import ObstacleField
from app.simulation.robot import Robot, wrap_angle

ROLE_MIX: tuple[tuple[str, float], ...] = (
    ("visitor", 0.3),
    ("patient", 0.25),
    ("nurse", 0.2),
    ("doctor", 0.17),
    ("child", 0.08),
)

ROLE_SPEED: dict[str, tuple[float, float]] = {
    "doctor": (1.15, 1.45),
    "nurse": (1.05, 1.4),
    "visitor": (0.95, 1.3),
    "patient": (0.55, 0.85),
    "child": (0.9, 1.2),
}

ROLE_ROOMS: dict[str, dict[RoomType, float]] = {
    "doctor": {RoomType.CLINIC: 3, RoomType.WARD: 3, RoomType.OFFICE: 2, RoomType.STAFF: 2,
               RoomType.NURSE_STATION: 2, RoomType.EMERGENCY: 2, RoomType.LABORATORY: 1, RoomType.RADIOLOGY: 1},
    # The pharmacy dispensary doubles as the robot's dock and is staff/robot only.
    "nurse": {RoomType.WARD: 4, RoomType.NURSE_STATION: 4, RoomType.EMERGENCY: 2, RoomType.STAFF: 2,
              RoomType.STORAGE: 1, RoomType.CLINIC: 1},
    "patient": {RoomType.WAITING: 4, RoomType.CLINIC: 3, RoomType.LABORATORY: 2, RoomType.RECEPTION: 2,
                RoomType.WARD: 1},
    "visitor": {RoomType.WAITING: 4, RoomType.WARD: 3, RoomType.RECEPTION: 2,
                RoomType.RETAIL: 1, RoomType.ENTRANCE: 2},
    "child": {RoomType.WAITING: 4, RoomType.ENTRANCE: 2, RoomType.RETAIL: 1},
}
CORRIDOR_TRIP_WEIGHT = 2.5
EXIT_WEIGHT: dict[str, float] = {"visitor": 1.2, "patient": 0.8, "child": 0.6, "doctor": 0.1, "nurse": 0.1}


@dataclass(slots=True)
class Pedestrian:
    id: str
    role: str
    x: float
    y: float
    heading: float
    preferred_speed: float
    radius: float
    appearance: int
    speed: float = 0.0
    state: str = "walking"
    path: list[tuple[float, float]] = field(default_factory=list)
    path_index: int = 0
    dwell_s: float = 0.0
    stuck_s: float = 0.0
    exiting: bool = False
    goal_room_id: str | None = None
    script: list[tuple[float, float]] | None = None
    """Scenario pedestrians walk back and forth along these world waypoints."""

    script_index: int = 0
    script_pause_s: float = 1.0
    yield_cooldown_s: float = 0.0

    @property
    def velocity(self) -> tuple[float, float]:
        return self.speed * math.cos(self.heading), self.speed * math.sin(self.heading)


class PedestrianManager:
    """Owns all pedestrians and advances them each tick."""

    def __init__(self, hospital_map: HospitalMap, costmap: CostMap, rng: random.Random,
                 obstacles: ObstacleField | None = None) -> None:
        self.hospital_map = hospital_map
        self.costmap = costmap
        self.rng = rng
        self.obstacles = obstacles or ObstacleField()
        self.pedestrians: list[Pedestrian] = []
        self.target_count = 0
        self.speed_scale = 1.0
        self.zone: tuple[float, float, float, float] | None = None
        self._next_id = 1
        self._respawn_s = 0.0
        self._blocked_version = -1
        self._blocked: frozenset[int] = frozenset()
        profile = PEDESTRIAN_PROFILE
        self._corridor_cells = [
            (cell.x, cell.y)
            for cell in hospital_map.grid.iter_cells()
            if cell.kind is CellKind.CORRIDOR and costmap.clearance_at(cell.x, cell.y) >= 0.45
        ]
        self._room_cells: dict[str, list[tuple[int, int]]] = {}
        for cell in hospital_map.grid.iter_cells():
            if cell.kind is CellKind.ROOM and cell.room_id and costmap.traversable(cell.x, cell.y, profile):
                if costmap.clearance_at(cell.x, cell.y) >= 0.3:
                    self._room_cells.setdefault(cell.room_id, []).append((cell.x, cell.y))
        self._entrances = [
            room for room in hospital_map.rooms
            if any(door.kind is DoorKind.EXTERIOR for door in room.doors) and room.id in self._room_cells
        ]

    # ------------------------------------------------------------- population
    @property
    def ambient(self) -> list[Pedestrian]:
        return [p for p in self.pedestrians if p.script is None]

    def set_count(self, count: int) -> None:
        """Number of free-roaming (non-scripted) pedestrians."""

        self.target_count = count
        while len(self.ambient) > count:
            self.pedestrians.remove(self.ambient[-1])
        while len(self.ambient) < count:
            if not self._spawn(initial=True):
                break

    def set_zone(self, zone: tuple[float, float, float, float] | None) -> None:
        """Keep free-roaming people inside a world rectangle (crowded-area scenarios)."""

        self.zone = zone

    def add_scripted(self, role: str, waypoints: list[tuple[float, float]], speed: float,
                     pause_s: float = 1.0) -> Pedestrian | None:
        """A scenario pedestrian walking back and forth along ``waypoints``."""

        x, y = waypoints[0]
        cell = self.costmap.nearest_traversable(*self.costmap.world_to_cell(x, y), PEDESTRIAN_PROFILE)
        if cell is None:
            return None
        x, y = self.costmap.cell_to_world(*cell)
        ped = Pedestrian(
            id=f"S{self._next_id}", role=role, x=x, y=y, heading=0.0, preferred_speed=speed,
            radius=0.18 if role == "child" else 0.25, appearance=self.rng.randrange(1_000_000),
            script=list(waypoints), script_index=0, script_pause_s=pause_s,
        )
        self._next_id += 1
        self.pedestrians.append(ped)
        self._choose_destination(ped)
        return ped

    def _in_zone(self, cell: tuple[int, int]) -> bool:
        if self.zone is None:
            return True
        x, y = self.costmap.cell_to_world(*cell)
        x0, y0, x1, y1 = self.zone
        return x0 <= x <= x1 and y0 <= y <= y1

    def _corridor_pool(self) -> list[tuple[int, int]]:
        pool = [c for c in self._corridor_cells if self._in_zone(c)]
        return pool or self._corridor_cells

    def _spawn(self, initial: bool) -> bool:
        if self.zone is not None:
            pool = self._corridor_pool()
        elif initial or not self._entrances:
            pool = self._corridor_cells if self.rng.random() < 0.7 else [
                c for cells in self._room_cells.values() for c in cells
            ]
        else:
            room = self.rng.choice(self._entrances)
            pool = self._room_cells[room.id]
        for _ in range(30):
            cx, cy = self.rng.choice(pool)
            wx, wy = self.costmap.cell_to_world(cx, cy)
            if self._free_of_agents(wx, wy, 0.25, None, None, margin=0.4) and self.obstacles.is_free(wx, wy, 0.4):
                break
        else:
            return False
        role = self._pick_role()
        low, high = ROLE_SPEED[role]
        ped = Pedestrian(
            id=f"P{self._next_id}",
            role=role,
            x=wx,
            y=wy,
            heading=self.rng.uniform(-math.pi, math.pi),
            preferred_speed=self.rng.uniform(low, high),
            radius=0.18 if role == "child" else 0.25,
            appearance=self.rng.randrange(1_000_000),
        )
        self._next_id += 1
        self.pedestrians.append(ped)
        self._choose_destination(ped)
        return True

    def _pick_role(self) -> str:
        roll = self.rng.random()
        acc = 0.0
        for role, weight in ROLE_MIX:
            acc += weight
            if roll <= acc:
                return role
        return ROLE_MIX[-1][0]

    # ----------------------------------------------------------- destinations
    def _choose_destination(self, ped: Pedestrian) -> None:
        if ped.script:
            self._next_script_leg(ped)
            return
        options: list[tuple[str, float]] = [("__corridor__", CORRIDOR_TRIP_WEIGHT)]
        weights = ROLE_ROOMS[ped.role]
        for room in self.hospital_map.rooms:
            if room.restricted or room.id not in self._room_cells:
                continue
            if self.zone is not None and not self._in_zone((room.center.x, room.center.y)):
                continue
            weight = weights.get(room.type, 0.0)
            if weight:
                options.append((room.id, weight))
        if self._entrances and self.zone is None:
            options.append(("__exit__", EXIT_WEIGHT[ped.role]))

        for _ in range(6):
            choice = self._weighted(options)
            ped.exiting = choice == "__exit__"
            if choice == "__corridor__":
                goal = self.rng.choice(self._corridor_pool())
                ped.goal_room_id = None
            elif choice == "__exit__":
                room = self.rng.choice(self._entrances)
                goal = self._exit_cell(room.id)
                ped.goal_room_id = room.id
            else:
                goal = self.rng.choice(self._room_cells[choice])
                ped.goal_room_id = choice
            if self._plan(ped, goal):
                ped.state = "walking"
                return
        ped.state = "waiting"
        ped.dwell_s = 2.0

    def _next_script_leg(self, ped: Pedestrian) -> None:
        assert ped.script
        ped.script_index = (ped.script_index + 1) % len(ped.script)
        tx, ty = ped.script[ped.script_index]
        goal = self.costmap.nearest_traversable(*self.costmap.world_to_cell(tx, ty), PEDESTRIAN_PROFILE)
        if goal is not None and self._plan(ped, goal):
            ped.state = "walking"
            return
        ped.state = "waiting"
        ped.dwell_s = 1.0

    def _obstacle_cells(self) -> frozenset[int]:
        if self._blocked_version != self.obstacles.version:
            self._blocked = self.obstacles.blocked_cells(self.costmap, PEDESTRIAN_PROFILE.radius_m + 0.05)
            self._blocked_version = self.obstacles.version
        return self._blocked

    def _exit_cell(self, room_id: str) -> tuple[int, int]:
        room = self.hospital_map.room(room_id)
        assert room is not None
        exterior = next(door for door in room.doors if door.kind is DoorKind.EXTERIOR)
        dx = exterior.bounds.x + exterior.bounds.width // 2
        dy = exterior.bounds.y + exterior.bounds.height // 2
        cells = self._room_cells[room_id]
        return min(cells, key=lambda c: (c[0] - dx) ** 2 + (c[1] - dy) ** 2)

    def _weighted(self, options: list[tuple[str, float]]) -> str:
        total = sum(weight for _, weight in options)
        roll = self.rng.uniform(0, total)
        acc = 0.0
        for value, weight in options:
            acc += weight
            if roll <= acc:
                return value
        return options[-1][0]

    def _plan(self, ped: Pedestrian, goal: tuple[int, int], blocked: frozenset[int] = frozenset()) -> bool:
        start = self.costmap.nearest_traversable(*self.costmap.world_to_cell(ped.x, ped.y), PEDESTRIAN_PROFILE)
        if start is None:
            return False
        blocked = (blocked | self._obstacle_cells()) - {self.costmap.index(*start), self.costmap.index(*goal)}
        try:
            route = plan_route(self.costmap, start, goal, PEDESTRIAN_PROFILE, blocked=frozenset(blocked),
                               max_expansions=60_000)
        except NoPathError:
            return False
        ped.path = list(route.waypoints)
        ped.path_index = 1 if len(ped.path) > 1 else 0
        return True

    def request_yield(self, pedestrian_id: str, robot: Robot) -> None:
        """The robot is held up by this person: they stop lingering and step aside."""

        ped = next((p for p in self.pedestrians if p.id == pedestrian_id), None)
        if ped is None or ped.yield_cooldown_s > 0:
            return
        ped.yield_cooldown_s = 2.0
        if ped.state in ("dwelling", "waiting"):
            self._choose_destination(ped)
        # route around the robot, not through it (also when jostling against it while "walking")
        self._replan_around(ped, robot)

    # ------------------------------------------------------------------ update
    def step(self, dt: float, robot: Robot) -> None:
        for ped in list(self.pedestrians):
            self._step_one(ped, dt, robot)
        if len(self.ambient) < self.target_count:
            self._respawn_s -= dt
            if self._respawn_s <= 0:
                self._spawn(initial=False)
                self._respawn_s = self.rng.uniform(1.5, 4.0)

    def _step_one(self, ped: Pedestrian, dt: float, robot: Robot) -> None:
        ped.yield_cooldown_s = max(0.0, ped.yield_cooldown_s - dt)
        if ped.state in ("dwelling", "waiting"):
            ped.speed = max(0.0, ped.speed - 2.0 * dt)
            ped.dwell_s -= dt
            if ped.dwell_s > 0 and self._in_front_of_robot(ped, robot):
                # people lingering in a corridor make way for an approaching robot
                ped.dwell_s = 0.0
                self._choose_destination(ped)
                self._replan_around(ped, robot)
                return
            if ped.dwell_s <= 0:
                self._choose_destination(ped)
            return

        # advance along the route
        while ped.path_index < len(ped.path) and math.dist((ped.x, ped.y), ped.path[ped.path_index]) < 0.35:
            ped.path_index += 1
        if ped.path_index >= len(ped.path):
            self._arrive(ped)
            return

        tx, ty = ped.path[ped.path_index]
        desired_heading = math.atan2(ty - ped.y, tx - ped.x)
        dir_x, dir_y = math.cos(desired_heading), math.sin(desired_heading)
        base_speed = ped.preferred_speed * self.speed_scale
        speed = base_speed
        push_x = push_y = 0.0

        neighbours: list[tuple[float, float, float, bool]] = [
            (other.x, other.y, other.radius, False) for other in self.pedestrians if other is not ped
        ]
        neighbours.append((robot.x, robot.y, robot.params.radius_m, True))
        for ox, oy, oradius, is_robot in neighbours:
            rx, ry = ox - ped.x, oy - ped.y
            distance = math.hypot(rx, ry)
            if distance < 1e-6 or distance > 2.0:
                continue
            gap = distance - ped.radius - oradius
            ahead = (rx * dir_x + ry * dir_y) / distance
            if ahead > 0.5:  # within ~60 degrees of the walking direction
                caution = 0.9 if is_robot else 0.6
                speed = min(speed, base_speed * max(0.0, min(1.0, (gap - 0.05) / caution)))
                # keep right: sidestep perpendicular to own heading (right = +90 deg on the plan)
                side = 0.6 if is_robot else 0.35
                push_x += -dir_y * side * (1.0 - min(1.0, gap / 1.2))
                push_y += dir_x * side * (1.0 - min(1.0, gap / 1.2))
            if gap < 0.5:
                strength = (0.5 - gap) * (1.2 if is_robot else 0.8)
                push_x -= rx / distance * strength
                push_y -= ry / distance * strength

        ped.heading = _turn_towards(ped.heading, desired_heading, 5.0 * dt)
        vx = math.cos(ped.heading) * speed + push_x * 0.6
        vy = math.sin(ped.heading) * speed + push_y * 0.6
        moved = self._try_move(ped, ped.x + vx * dt, ped.y + vy * dt, robot)
        if not moved:
            moved = self._try_move(
                ped, ped.x + math.cos(ped.heading) * speed * dt, ped.y + math.sin(ped.heading) * speed * dt, robot
            )
        slide = max(speed, 0.3 * base_speed)
        for offset in (0.5, -0.5, 1.0, -1.0, 1.57, -1.57) if not moved else ():
            # squeezed against furniture: slide along it instead of freezing
            a = desired_heading + offset
            if self._try_move(ped, ped.x + math.cos(a) * slide * dt, ped.y + math.sin(a) * slide * dt, robot):
                moved, vx, vy = True, math.cos(a) * slide, math.sin(a) * slide
                break
        ped.speed = math.hypot(vx, vy) if moved else 0.0

        if ped.speed < 0.08:
            ped.stuck_s += dt
            if ped.stuck_s > 3.5:
                ped.stuck_s = 0.0
                self._replan_around(ped, robot)
        else:
            ped.stuck_s = max(0.0, ped.stuck_s - dt)

    def _in_front_of_robot(self, ped: Pedestrian, robot: Robot, reach: float = 2.2) -> bool:
        if not robot.has_path:
            return False
        dx, dy = ped.x - robot.x, ped.y - robot.y
        distance = math.hypot(dx, dy)
        if distance > reach or distance < 1e-6:
            return False
        cell = self.costmap.world_to_cell(ped.x, ped.y)
        if self.costmap.in_bounds(*cell) and self.costmap.in_room[self.costmap.index(*cell)]:
            return False  # inside a room people may stay where they are
        return (dx * math.cos(robot.heading) + dy * math.sin(robot.heading)) / distance > 0.3

    def _try_move(self, ped: Pedestrian, nx: float, ny: float, robot: Robot) -> bool:
        if self.costmap.clearance_at_point(nx, ny) < ped.radius:
            return False
        cell = self.costmap.world_to_cell(nx, ny)
        if not self.costmap.in_bounds(*cell) or self.costmap.restricted_room[self.costmap.index(*cell)] is not None:
            return False
        if not self._free_of_agents(nx, ny, ped.radius, ped, robot, margin=0.02, current=(ped.x, ped.y)):
            return False
        new_gap, _ = self.obstacles.nearest_distance(nx, ny)
        if new_gap < ped.radius and new_gap <= self.obstacles.nearest_distance(ped.x, ped.y)[0]:
            return False  # never walk into a trolley, bed, box, ...
        ped.x, ped.y = nx, ny
        return True

    def _free_of_agents(
        self,
        x: float,
        y: float,
        radius: float,
        me: Pedestrian | None,
        robot: Robot | None,
        margin: float,
        current: tuple[float, float] | None = None,
    ) -> bool:
        agents: list[tuple[float, float, float]] = [
            (other.x, other.y, other.radius) for other in self.pedestrians if other is not me
        ]
        if robot is not None:
            agents.append((robot.x, robot.y, robot.params.radius_m))
        for ox, oy, oradius in agents:
            limit = radius + oradius + margin
            new_d = math.hypot(x - ox, y - oy)
            if new_d < limit:
                # allow moves that increase separation (lets overlapping agents part)
                if current is not None and new_d > math.hypot(current[0] - ox, current[1] - oy):
                    continue
                return False
        return True

    def _arrive(self, ped: Pedestrian) -> None:
        if ped.exiting:
            self.pedestrians.remove(ped)
            self._respawn_s = self.rng.uniform(1.0, 3.0)
            return
        ped.state = "dwelling"
        if ped.script:
            ped.dwell_s = ped.script_pause_s
        else:
            ped.dwell_s = self.rng.uniform(4.0, 14.0) if ped.goal_room_id else self.rng.uniform(0.5, 3.0)
        ped.path = []

    def _replan_around(self, ped: Pedestrian, robot: Robot) -> None:
        """Stuck behind someone: replan treating nearby agents as obstacles."""

        if not ped.path:
            self._choose_destination(ped)
            return
        goal = self.costmap.world_to_cell(*ped.path[-1])
        blocked: set[int] = set()
        others = [(o.x, o.y, o.radius) for o in self.pedestrians if o is not ped]
        others.append((robot.x, robot.y, robot.params.radius_m))
        for ox, oy, oradius in others:
            if math.hypot(ox - ped.x, oy - ped.y) > 3.0:
                continue
            reach = oradius + ped.radius + 0.1
            cx, cy = self.costmap.world_to_cell(ox, oy)
            span = int(reach / self.costmap.cell_size_m) + 1
            for gx in range(cx - span, cx + span + 1):
                for gy in range(cy - span, cy + span + 1):
                    wx, wy = self.costmap.cell_to_world(gx, gy)
                    if math.hypot(wx - ox, wy - oy) <= reach and self.costmap.in_bounds(gx, gy):
                        blocked.add(self.costmap.index(gx, gy))
        start = self.costmap.world_to_cell(ped.x, ped.y)
        blocked.discard(self.costmap.index(*start)) if self.costmap.in_bounds(*start) else None
        if not self._plan(ped, goal, frozenset(blocked)):
            self._choose_destination(ped)


def _turn_towards(current: float, target: float, max_step: float) -> float:
    delta = wrap_angle(target - current)
    if abs(delta) <= max_step:
        return target
    return wrap_angle(current + math.copysign(max_step, delta))

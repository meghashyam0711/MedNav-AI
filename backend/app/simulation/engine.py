"""Deterministic, fixed-timestep simulation engine.

``SimulationEngine.step(dt)`` is pure Python and synchronous so it can be unit
tested directly; :mod:`app.simulation.runtime` drives it in real time.

One tick:
 1. scenario events (e.g. an obstacle appears) and moving obstacles;
 2. pedestrians move (route following + local interaction);
 3. the virtual lidar scans (10 Hz); obstacles it hits become *known*;
 4. humans hit by the lidar are tracked; their motion is predicted
    (constant-velocity baseline) and robot/human conflicts are estimated;
 5. human safety zones (``SafetyController``) and replanning triggers
    (route blocked by a known obstacle, or a long stop for people);
 6. the selected local planner (pure pursuit / DWA / ORCA) proposes (v, omega);
 7. the ``SafetyGuard`` validates or overrides the command;
 8. the robot executes it with its dynamic limits;
 9. metrics and mission bookkeeping.
"""

from __future__ import annotations

import math
import random
import time
from collections import Counter, deque

from app.environment.builder import HospitalMap
from app.environment.enums import RoomType
from app.navigation.costmap import ROBOT_PROFILE, CostMap
from app.navigation.local import LocalScene, MovingObstacle, VelocityCommand, create_local_planner
from app.navigation.planner import NoPathError, Route, plan_route
from app.navigation.replanner import route_blockage
from app.navigation.service import NavigationError, room_goal_cell
from app.simulation.metrics import MetricsRecorder
from app.simulation.models import (
    CommandSnapshot,
    ConflictSnapshot,
    DecisionSnapshot,
    DecisionSummary,
    DetectionSnapshot,
    EventSnapshot,
    MissionSnapshot,
    NavigationSnapshot,
    ObstacleSnapshot,
    PedestrianSnapshot,
    PerceptionSnapshot,
    PredictionSnapshot,
    RobotSnapshot,
    SafetySnapshot,
    ScenarioSnapshot,
    SensorSnapshot,
    SimulationInfo,
    SimulationSnapshot,
    Vec2,
)
from app.simulation.obstacles import ObstacleField
from app.simulation.pedestrians import PedestrianManager
from app.simulation.perception import Detection, GroundTruthPerception
from app.simulation.prediction import (
    Conflict,
    ConstantVelocityPredictor,
    create_predictor,
    PredictedTrajectory,
    TrackedHuman,
    find_conflicts,
    robot_timeline,
)
from app.simulation.robot import Robot, RobotParams, wrap_angle
from app.simulation.safety import GuardDecision, SafetyController, SafetyDecision, SafetyGuard
from app.simulation.scenarios import ScenarioEvent, ScenarioParams, ScenarioSpec, get_scenario
from app.simulation.sensors import HIT_FURNITURE, HIT_HUMAN, HIT_OBSTACLE, HIT_WALL, Lidar, LidarConfig, LidarScan

from app.decision.engine import DecisionEngine
from app.decision.priority import DeliveryScheduler
from app.decision.schemas import (
    Action,
    DecisionContext,
    DecisionRecord,
    DeliveryTask,
    HumanObservation,
    Priority,
    RiskLevel,
    RobotStateModel,
)
from app.decision.store import DecisionStore


def _densify(points: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    out = list(points[:1])
    for a, b in zip(points, points[1:]):
        n = max(1, int(math.dist(a, b) / step))
        out.extend((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1))
    return out


TICK_HZ = 20.0
DT = 1.0 / TICK_HZ
# Extra margin around discovered obstacles for the planner. Inflation is tested at
# cell centres, while the robot follows straight lines between waypoints that can
# pass up to about half a cell (0.2 m) off those centres, so the margin covers that.
KNOWN_OBSTACLE_INFLATION = 0.25


class SimulationError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class SimulationEngine:
    def __init__(
        self,
        hospital_map: HospitalMap,
        *,
        costmap: CostMap | None = None,
        pedestrian_count: int = 16,
        seed: int = 7,
        local_planner: str = "pure_pursuit",
        global_planner: str = "astar",
        decision_strategy: str = "fuzzy",
        decision_store: DecisionStore | None = None,
        predictor: str = "cv",
    ) -> None:
        self.hospital_map = hospital_map
        self.costmap = costmap or CostMap(hospital_map)
        self.seed = seed
        self.initial_pedestrians = pedestrian_count
        self.running = True
        self.time_scale = 1.0
        self.metrics = MetricsRecorder()
        self.decision_engine = DecisionEngine(decision_strategy, store=decision_store)
        self.scheduler = DeliveryScheduler()
        self.lidar_config = LidarConfig()
        self.local_planner_name = local_planner
        self.global_planner = global_planner
        self.predictor_name = predictor
        self.scenario: ScenarioSpec | None = None
        self.scenario_params: ScenarioParams | None = None
        self._build(pedestrian_count)

    # ------------------------------------------------------------------ setup
    def _build(self, pedestrian_count: int) -> None:
        self.rng = random.Random(self.seed)
        self.tick = 0
        self.time_s = 0.0
        self.events: deque[EventSnapshot] = deque(maxlen=30)
        self.home_room_id, home = self._home()
        self.home = home
        self.robot = Robot(x=home[0], y=home[1], heading=-math.pi / 2, params=RobotParams())
        self.obstacles = ObstacleField()
        self.pedestrians = PedestrianManager(self.hospital_map, self.costmap, self.rng, self.obstacles)
        self.pedestrians.set_count(pedestrian_count)
        self.lidar = Lidar(self.costmap, self.lidar_config)
        self.scan: LidarScan | None = None
        self.perception = GroundTruthPerception(self.costmap, sensor_range_m=self.lidar_config.range_m)
        self.predictor = create_predictor(self.predictor_name)
        self.tracked: list[MovingObstacle] = []
        self.predictions: list[PredictedTrajectory] = []
        self.conflicts: list[Conflict] = []
        self.local_planner = create_local_planner(self.local_planner_name)
        self.safety = SafetyController()
        self.guard = SafetyGuard()
        self.detections: list[Detection] = []
        self.decision: SafetyDecision = self.safety.last
        self.guard_decision: GuardDecision | None = None
        self.command = VelocityCommand(0.0, 0.0, self.local_planner_name)
        self.mission_status = "none"
        self.destination_id: str | None = None
        self.route: list[tuple[float, float]] = []
        self.alternative_route: list[tuple[float, float]] = []
        self.route_length = 0.0
        self.route_version = 0
        self.replans = 0
        self.last_plan_ms = 0.0
        self.last_plan_nodes = 0
        self.mission_message: str | None = None
        self.replanning_s = 0.0
        self.pending_events: list[ScenarioEvent] = []
        self.events_fired: list[str] = []
        self.scenario_state = "ready"
        self.scenario_started_s: float | None = None
        self._known_version = (-1, -1)
        self._known_cells: frozenset[int] = frozenset()
        self._discovered_count = 0
        self._last_blockage_replan_s = -math.inf
        self._last_safety_state = "clear"
        self._last_behavior = "continue"
        self.decision_record: DecisionRecord | None = None
        self.priority = Priority.NORMAL
        self._decision_factor = 1.0
        self._waiting_s = 0.0
        self._pinned_s = 0.0
        self._stall_s = 0.0
        self.decision_action_counts: Counter[str] = Counter()
        self._route_blocked = False
        self._alt_route: list[tuple[float, float]] | None = None
        self._alt_ratio: float | None = None
        self._alt_checked_s = -math.inf
        self._decision_replan_s = -math.inf
        self._last_safety_key: tuple[str, bool] = ("continue", False)
        self._log("info", f"Simulation ready on '{self.hospital_map.config.name}'")

    def _home(self) -> tuple[str | None, tuple[float, float]]:
        pharmacy = next((r for r in self.hospital_map.rooms if r.type is RoomType.PHARMACY), None)
        if pharmacy is not None:
            try:
                cell = room_goal_cell(self.costmap, self.hospital_map, pharmacy.id, ROBOT_PROFILE)
                return pharmacy.id, self.costmap.cell_to_world(*cell)
            except NavigationError:
                pass
        for cell in self.hospital_map.grid.iter_cells():
            if self.costmap.traversable(cell.x, cell.y, ROBOT_PROFILE):
                return None, self.costmap.cell_to_world(cell.x, cell.y)
        raise SimulationError("no_free_space", "The layout has no space for the robot.", 500)

    def reset(self) -> None:
        if self.scenario is not None and self.scenario_params is not None:
            self.load_scenario(self.scenario.id, self.scenario_params)
        else:
            self._build(self.pedestrians.target_count)

    # -------------------------------------------------------------- scenarios
    def load_scenario(self, scenario_id: str, params: ScenarioParams | None = None) -> None:
        try:
            spec = get_scenario(scenario_id)
        except KeyError as exc:
            raise SimulationError("scenario_not_found", str(exc), 404) from exc
        params = params or ScenarioParams()
        self.scenario, self.scenario_params = spec, params
        self.seed = params.seed
        self.local_planner_name = params.local_planner
        self.global_planner = params.global_planner
        self.predictor_name = params.predictor
        self.lidar_config = LidarConfig(range_m=params.sensor_range_m, fov_deg=params.sensor_fov_deg,
                                        rays=params.sensor_rays)
        self._build(0)
        self.robot.params.max_speed = params.robot_speed
        self.pedestrians.speed_scale = params.pedestrian_speed
        self.pedestrians.set_zone(spec.crowd_zone)

        sx, sy, heading = spec.start
        cell = self.costmap.nearest_traversable(*self.costmap.world_to_cell(sx, sy), ROBOT_PROFILE)
        if cell is not None:
            sx, sy = self.costmap.cell_to_world(*cell)
        self.robot.x, self.robot.y, self.robot.heading = sx, sy, heading

        placements = spec.obstacles if params.obstacle_count is None else spec.obstacles[: params.obstacle_count]
        for p in placements:
            self.obstacles.add(p.type, p.x, p.y, p.yaw, length=p.length, width=p.width)
        if params.include_walkers:
            for walker in spec.walkers:
                self.pedestrians.add_scripted(walker.role, list(walker.waypoints), walker.speed, walker.pause_s)
        ambient = spec.ambient_pedestrians if params.pedestrian_count is None else params.pedestrian_count
        self.pedestrians.set_count(ambient)
        self.pending_events = list(spec.events)
        self.scenario_state = "ready"
        self.set_destination(spec.goal_room_id)
        self._log("info", f"Scenario loaded: {spec.name} ({len(self.obstacles.obstacles)} obstacles, "
                          f"{len(self.pedestrians.pedestrians)} people)")

    def clear_scenario(self) -> None:
        self.scenario = None
        self.scenario_params = None
        self.local_planner_name = "pure_pursuit"
        self.global_planner = "astar"
        self.lidar_config = LidarConfig()
        self.seed = 7
        self._build(self.initial_pedestrians)

    def update_params(self, **changes: object) -> None:
        """Apply parameter changes live (where possible) and remember them for resets."""

        params = self.scenario_params or ScenarioParams()
        for key, value in changes.items():
            if value is not None and hasattr(params, key):
                setattr(params, key, value)
        if self.scenario is not None:
            self.scenario_params = params
        if changes.get("local_planner"):
            try:
                self.local_planner = create_local_planner(str(changes["local_planner"]))
            except (ValueError, ImportError, FileNotFoundError) as exc:
                raise SimulationError("planner_unavailable", str(exc), 409) from exc
            self.local_planner_name = str(changes["local_planner"])
        if changes.get("predictor"):
            try:
                self.predictor = create_predictor(str(changes["predictor"]))
            except (ValueError, ImportError, FileNotFoundError) as exc:
                raise SimulationError("predictor_unavailable", str(exc), 409) from exc
            self.predictor_name = str(changes["predictor"])
        if changes.get("global_planner"):
            self.global_planner = str(changes["global_planner"])
        if changes.get("robot_speed") is not None:
            self.robot.params.max_speed = float(changes["robot_speed"])  # type: ignore[arg-type]
        if changes.get("pedestrian_speed") is not None:
            self.pedestrians.speed_scale = float(changes["pedestrian_speed"])  # type: ignore[arg-type]
        if changes.get("pedestrian_count") is not None:
            self.pedestrians.set_count(int(changes["pedestrian_count"]))  # type: ignore[arg-type]
        for key, attr in (("sensor_range_m", "range_m"), ("sensor_fov_deg", "fov_deg"), ("sensor_rays", "rays")):
            if changes.get(key) is not None:
                setattr(self.lidar_config, attr, changes[key])
        self.perception.sensor_range_m = self.lidar_config.range_m

    def randomise_obstacles(self) -> None:
        """Move every non-fixed obstacle to a random free spot near the robot's route."""

        if not self.route:
            raise SimulationError("no_route", "Select a destination or load a scenario first.", 409)
        fixed = set()
        if self.scenario is not None:
            fixed = {(p.x, p.y) for p in self.scenario.obstacles if p.fixed}
        route = self.route
        start, goal = route[0], route[-1]
        for obstacle in self.obstacles.obstacles:
            if (obstacle.x, obstacle.y) in fixed:
                continue
            for _ in range(60):
                i = self.rng.randrange(len(route) - 1)
                t = self.rng.random()
                (ax, ay), (bx, by) = route[i], route[i + 1]
                px, py = ax + (bx - ax) * t, ay + (by - ay) * t
                seg = math.dist((ax, ay), (bx, by)) or 1.0
                nx, ny = -(by - ay) / seg, (bx - ax) / seg
                offset = self.rng.uniform(-0.8, 0.8)
                x, y = px + nx * offset, py + ny * offset
                if math.dist((x, y), start) < 3.0 or math.dist((x, y), goal) < 3.0:
                    continue
                if self.costmap.clearance_at_point(x, y) < obstacle.width / 2 + 0.05:
                    continue
                others = [o for o in self.obstacles.obstacles if o is not obstacle]
                if any(o.distance_to(x, y) < obstacle.radius + 0.1 for o in others):
                    continue
                obstacle.x, obstacle.y = x, y
                obstacle.yaw = self.rng.choice([0.0, math.pi / 2, self.rng.uniform(-0.6, 0.6)])
                break
            obstacle.discovered = False
        self.obstacles.version += 1
        if self.mission_status == "awaiting_confirmation" and self.destination_id:
            self.set_destination(self.destination_id)
        self._log("info", "Obstacle positions randomised")

    def place_obstacle(self, type_: str, x: float, y: float, yaw: float = 0.0) -> str:
        if self.costmap.clearance_at_point(x, y) < 0.1:
            raise SimulationError("not_free", "Obstacles can only be placed on free floor.", 409)
        if math.dist((x, y), (self.robot.x, self.robot.y)) < 1.0:
            raise SimulationError("too_close", "Too close to the robot.", 409)
        obstacle = self.obstacles.add(type_, x, y, yaw, source="user")
        self._log("info", f"Placed {type_} {obstacle.id}")
        return obstacle.id

    def remove_obstacle(self, obstacle_id: str | None = None, x: float | None = None, y: float | None = None) -> str:
        target = self.obstacles.get(obstacle_id) if obstacle_id else None
        if target is None and x is not None and y is not None:
            distance, nearest = self.obstacles.nearest_distance(x, y)
            target = nearest if nearest is not None and distance < 1.0 else None
        if target is None:
            raise SimulationError("obstacle_not_found", "No obstacle there.", 404)
        self.obstacles.remove(target.id)
        self._log("info", f"Removed {target.type} {target.id}")
        return target.id

    # --------------------------------------------------------------- commands
    def set_destination(self, room_id: str, auto_start: bool = False, priority: Priority | str = Priority.NORMAL) -> None:
        self.priority = Priority(priority)
        room = self.hospital_map.room(room_id)
        if room is None:
            raise SimulationError("room_not_found", f"Unknown room '{room_id}'.", 404)
        if room.restricted:
            raise SimulationError(
                "restricted_area", f"'{room.name}' is a restricted area; the robot may not enter it.", 403
            )
        route = self._plan_to(room_id, self._known_blocked())
        self.destination_id = room_id
        self.alternative_route = []
        self._adopt_route(route)
        self.mission_status = "awaiting_confirmation"
        self.robot.clear_path()  # robot decelerates until the mission is confirmed
        self.mission_message = f"Route to {room.name}: {self.route_length:.1f} m. Confirm to start."
        self._log("info", f"Destination selected: {room.name} ({self.route_length:.1f} m)")
        if auto_start:
            self.start_mission()

    def start_mission(self) -> None:
        if self.mission_status not in ("awaiting_confirmation", "paused"):
            raise SimulationError("no_pending_mission", "There is no route waiting for confirmation.", 409)
        if self.mission_status == "awaiting_confirmation":
            # re-plan from the current pose in case the robot drifted while waiting
            route = self._plan_to(self.destination_id or "", self._known_blocked())
            self._adopt_route(route)
            spec = self.scenario
            self.metrics.start(
                scenario_id=spec.id if spec else "free_roam",
                scenario_name=spec.name if spec else f"Delivery to {self._destination_name()}",
                global_planner=self.global_planner,
                local_planner=self.local_planner_name,
                time_s=self.time_s,
                odometer=self.robot.odometer_m,
                route_length=self.route_length,
            )
            self.scenario_started_s = self.time_s
            self.scenario_state = "running"
            self.guard.overrides = 0
            self.guard.crossing_waits = 0
        self.robot.set_path(self.route)
        self.mission_status = "executing"
        self.mission_message = None
        self.safety.reset()
        self.guard.reset()
        self._log("info", f"Mission started to {self._destination_name()}")

    def pause(self) -> None:
        if self.mission_status != "executing":
            raise SimulationError("not_executing", "No mission is executing.", 409)
        self.mission_status = "paused"
        self._log("info", "Mission paused")

    def resume(self) -> None:
        if self.mission_status != "paused":
            raise SimulationError("not_paused", "The mission is not paused.", 409)
        self.mission_status = "executing"
        self._log("info", "Mission resumed")

    def cancel(self) -> None:
        if self.mission_status in ("none", "cancelled"):
            raise SimulationError("no_mission", "There is no mission to cancel.", 409)
        self.mission_status = "cancelled"
        self.robot.clear_path()
        self.route = []
        self.route_version += 1
        self.mission_message = "Mission cancelled"
        self.metrics.finish("cancelled", self.time_s, "cancelled by user")
        if self.scenario is not None:
            self.scenario_state = "cancelled"
        self._log("info", "Mission cancelled")

    def return_home(self) -> None:
        if self.home_room_id is None:
            raise SimulationError("no_home", "This layout has no robot home room.", 409)
        self.set_destination(self.home_room_id, auto_start=True)

    def set_pedestrian_count(self, count: int) -> None:
        self.pedestrians.set_count(count)
        self._log("info", f"Pedestrian count set to {count}")

    def set_max_speed(self, speed: float) -> None:
        self.robot.params.max_speed = speed

    # ---------------------------------------------------------------- routing
    def _known_blocked(self) -> frozenset[int]:
        """Cells blocked by obstacles the robot has already seen."""

        discovered = sum(1 for o in self.obstacles.obstacles if o.discovered)
        key = (self.obstacles.version, discovered)
        if key != self._known_version:
            self._known_cells = self.obstacles.blocked_cells(
                self.costmap, self.robot.params.radius_m + KNOWN_OBSTACLE_INFLATION, only_discovered=True
            )
            self._known_version = key
        return self._known_cells

    def _plan_to(self, room_id: str, blocked: frozenset[int] = frozenset()) -> Route:
        try:
            goal = room_goal_cell(self.costmap, self.hospital_map, room_id, ROBOT_PROFILE)
        except NavigationError as exc:
            raise SimulationError(exc.code, exc.message, exc.status) from exc
        start = self.costmap.nearest_traversable(*self.costmap.world_to_cell(self.robot.x, self.robot.y), ROBOT_PROFILE)
        if start is None:
            raise SimulationError("start_blocked", "The robot is not on free floor.", 409)
        blocked = blocked - {self.costmap.index(*start), self.costmap.index(*goal)}
        started = time.perf_counter()
        try:
            route = plan_route(self.costmap, start, goal, ROBOT_PROFILE, blocked=frozenset(blocked),
                               algorithm=self.global_planner)
        except NoPathError as exc:
            raise SimulationError("no_path", f"No route to the destination: {exc}", 409) from exc
        finally:
            self.last_plan_ms = (time.perf_counter() - started) * 1000
        self.last_plan_nodes = route.expanded_nodes
        run = self.metrics.current
        if run is not None and run.status == "running":
            run.planning_ms += self.last_plan_ms
            run.expanded_nodes += route.expanded_nodes
        return route

    def _adopt_route(self, route: Route) -> None:
        waypoints = [(self.robot.x, self.robot.y)] + list(route.waypoints[1:])
        if len(waypoints) == 1:
            waypoints.append(route.waypoints[-1])
        escape = self._escape_point(waypoints[1])
        if escape is not None:  # robot is squeezed against a wall: first move back to open floor
            waypoints.insert(1, escape)
        self.route = waypoints
        self.route_length = sum(math.dist(waypoints[i], waypoints[i + 1]) for i in range(len(waypoints) - 1))
        self.route_version += 1

    def _escape_point(self, toward: tuple[float, float]) -> tuple[float, float] | None:
        """Nearby point with comfortable wall clearance when the robot is squeezed, else None."""

        cm, r = self.costmap, self.robot
        need = ROBOT_PROFILE.radius_m + 0.08
        if cm.clearance_at_point(r.x, r.y) >= need:
            return None
        goal_dir = math.atan2(toward[1] - r.y, toward[0] - r.x)
        best, best_score = None, -math.inf
        for k in range(16):
            a = k * math.pi / 8
            for d in (0.3, 0.5):
                px, py = r.x + d * math.cos(a), r.y + d * math.sin(a)
                clear = cm.clearance_at_point(px, py)
                if clear < need:
                    continue
                score = clear + 0.2 * math.cos(a - goal_dir)
                if score > best_score:
                    best, best_score = (px, py), score
        return best

    def _replan(self, reason: str, extra_blocked: frozenset[int] = frozenset()) -> bool:
        previous = list(self.route)
        try:
            route = self._plan_to(self.destination_id or "", self._known_blocked() | extra_blocked)
        except SimulationError:
            self._log("warning", f"{reason} - no alternative route, waiting")
            return False
        self.alternative_route = previous
        self._route_blocked = False  # the new route was planned around everything known
        self._adopt_route(route)
        self.robot.set_path(self.route)
        self.replans += 1
        self.replanning_s = 1.0
        if self.metrics.current is not None and self.metrics.current.status == "running":
            self.metrics.current.replans += 1
        self._log("info", f"{reason} - replanned ({self.route_length:.1f} m)")
        return True

    def _human_cells(self) -> frozenset[int]:
        blocked: set[int] = set()
        cm = self.costmap
        for det in self.detections:
            if det.distance_m > 4.0:
                continue
            reach = det.radius + self.robot.params.radius_m + 0.15
            cx, cy = cm.world_to_cell(det.x, det.y)
            span = int(reach / cm.cell_size_m) + 1
            for gx in range(cx - span, cx + span + 1):
                for gy in range(cy - span, cy + span + 1):
                    if cm.in_bounds(gx, gy) and math.dist(cm.cell_to_world(gx, gy), (det.x, det.y)) <= reach:
                        blocked.add(cm.index(gx, gy))
        return frozenset(blocked)

    # ------------------------------------------------------------------- step
    def step(self, dt: float = DT) -> None:
        self.tick += 1
        self.time_s += dt
        self._fire_events()
        self.obstacles.step(dt)
        self.pedestrians.step(dt, self.robot)
        self._sense()

        executing = self.mission_status == "executing"
        decision = self.safety.evaluate(self.robot, self.detections, dt, moving_intent=executing)
        if not executing:
            # Standing still: keep tracking people (risk levels stay in the detections)
            # but do not report a stop the robot is not actually performing.
            self.safety.reset()
            decision = SafetyDecision(
                "clear", 1.0, False, decision.stop_distance_m, decision.slow_distance_m,
                "Standing by - monitoring nearby people", None, False,
            )
        self.decision = decision

        if executing and self.destination_id:
            self._check_route_blocked()
            if decision.request_replan:
                self._replan("Stopped for people too long", self._human_cells())
            if decision.state == "stop" and decision.blocking_id and self.safety.stopped_for_s > 1.5:
                # people make way for a waiting robot instead of standing in its path forever
                self.pedestrians.request_yield(decision.blocking_id, self.robot)
        self._log_safety_transition(decision)
        if self.replanning_s > 0:
            self.replanning_s -= dt
        if executing and self.robot.has_path:
            self._waiting_s = self._waiting_s + dt if self.robot.speed < 0.05 else 0.0
            self._pinned_s = self._pinned_s + dt if self.robot.blocked_by_wall else 0.0
            if self._pinned_s > 1.5:  # physically stuck (e.g. against a door frame): replan from here
                self._pinned_s = 0.0
                self._replan("Robot blocked by the structure")
            # stalled although the decision layer allows motion (local planner deadlock): replan
            self._stall_s = self._stall_s + dt if (self.robot.speed < 0.05 and self._decision_factor > 0) else 0.0
            if self._stall_s > 4.0:
                self._stall_s = 0.0
                self._replan("No progress for 4 s; replanning")
            if self.tick % 2 == 0:
                self._run_decision()
        else:
            self._decision_factor, self._waiting_s = 1.0, 0.0

        arrived = self.robot.update_progress() if executing else False
        scene = self._scene()
        if executing and not arrived and self.robot.has_path:
            self.command = self.local_planner.compute(self.robot.state(), self.robot.limits(),
                                                      self.robot.local_goal(), scene, dt)
            # decision layer scales the proposal; the SafetyGuard still validates the result
            proposal = VelocityCommand(self.command.v * self._decision_factor, self.command.omega,
                                       self.command.planner, self.command.note, self.command.candidates)
            if proposal.v < 1e-3 and self._decision_factor > 0 and self._waiting_s > 3.0:
                # local planner deadlocked next to a person: propose a slow move along the route;
                # the guard only accepts it if it opens the gap to everyone nearby
                gx, gy = self.robot.lookahead_point()
                err = wrap_angle(math.atan2(gy - self.robot.y, gx - self.robot.x) - self.robot.heading)
                proposal = VelocityCommand(0.2 if abs(err) < 0.6 else 0.0, max(-1.0, min(1.0, 2.0 * err)),
                                           self.command.planner, "deadlock escape", self.command.candidates)
            guard = self.guard.validate(proposal, self.robot, scene, self.conflicts, self.tracked, decision)
            self._record_safety(guard)
        else:
            self.command = VelocityCommand(0.0, 0.0, self.local_planner_name, "idle")
            guard = GuardDecision(0.0, 0.0, "holding", False, "No active mission", decision.emergency, 0.0, 0.0,
                                  self.local_planner_name)
        self.guard_decision = guard
        self._log_behavior(guard, executing)
        self.robot.apply_command(guard.v, guard.omega, dt, self.costmap, guard.emergency, self.obstacles)

        self._update_metrics()
        if arrived and executing:
            self.robot.clear_path()
            self.mission_status = "arrived"
            self.route = []
            self.route_version += 1
            self.mission_message = f"Arrived at {self._destination_name()}"
            self._log("info", self.mission_message)
            self._finish_run("success")
            active = self.scheduler.active()
            if active is not None:
                active.status = "completed"
            self._dispatch_next()
        elif executing and self.scenario is not None and self.scenario_started_s is not None:
            if self.time_s - self.scenario_started_s > self.scenario.time_limit_s:
                self.mission_status = "failed"
                self.robot.clear_path()
                self.mission_message = "Time limit reached"
                self._log("critical", "Scenario failed: time limit reached")
                self._finish_run("failed", "time limit reached")

    # ---------------------------------------------------------------- sensing
    def _sense(self) -> None:
        if self.scan is None or self.tick % max(1, self.lidar_config.update_every_ticks) == 0:
            self.scan = self.lidar.scan(self.robot.x, self.robot.y, self.robot.heading, self.obstacles,
                                        self.pedestrians.pedestrians)
            for obstacle_id in self.scan.ids_of(HIT_OBSTACLE):
                obstacle = self.obstacles.get(obstacle_id)
                if obstacle is not None and not obstacle.discovered:
                    obstacle.discovered = True
                    distance = math.dist((obstacle.x, obstacle.y), (self.robot.x, self.robot.y))
                    self._log("info", f"Lidar detected {obstacle.type} {obstacle.id} at {distance:.1f} m")
        visible = self.scan.ids_of(HIT_HUMAN) if self.scan else None
        self.detections = self.perception.sense(self.robot, self.pedestrians.pedestrians, visible)

        humans = [TrackedHuman(d.pedestrian_id, d.x, d.y, d.vx, d.vy, d.radius) for d in self.detections]
        self.predictions = self.predictor.predict(humans, self.time_s)
        by_id = {p.human_id: p for p in self.predictions}
        self.tracked = [
            MovingObstacle(h.id, h.x, h.y, h.vx, h.vy, h.radius, by_id[h.id].points, self.predictor.dt)
            for h in humans
        ]
        if self.robot.has_path:
            timeline = robot_timeline(self.robot.remaining_polyline(5.0), max(self.robot.speed, 0.6),
                                      self.predictor.dt, self.predictor.horizon_s)
            self.conflicts = find_conflicts(timeline, self.predictions, {h.id: h.radius for h in humans},
                                            self.robot.params.radius_m, self.predictor.dt)
        else:
            self.conflicts = []

    def _scene(self) -> LocalScene:
        points: list[tuple[float, float]] = []
        static_points: list[tuple[float, float]] = []
        if self.scan is not None:
            for x, y, kind in self.scan.hit_points((HIT_OBSTACLE, HIT_WALL, HIT_FURNITURE)):
                (points if kind == HIT_OBSTACLE else static_points).append((x, y))
        scan = self.scan
        return LocalScene(clearance=self.costmap.clearance_at_point, points=points, humans=self.tracked,
                          static_points=static_points, ranges=list(scan.ranges) if scan else [],
                          angle_min=scan.angle_min if scan else 0.0, angle_step=scan.angle_step if scan else 0.0,
                          range_max=scan.range_max if scan else self.lidar_config.range_m)

    def _check_route_blocked(self) -> None:
        discovered = sum(1 for o in self.obstacles.obstacles if o.discovered)
        if discovered == 0 or self.time_s - self._last_blockage_replan_s < 1.5:
            return
        report = route_blockage(self.costmap, self.robot.path, self.robot.path_index, (self.robot.x, self.robot.y),
                                frozenset(), ROBOT_PROFILE, obstacle_distance=self._known_obstacle_distance)
        self._route_blocked = report.blocked
        if report.blocked:
            obstacle = None
            if report.point is not None:
                _, obstacle = self.obstacles.nearest_distance(*report.point)
            label = f"{obstacle.type} {obstacle.id}" if obstacle else "an obstacle"
            self._last_blockage_replan_s = self.time_s
            self._replan(f"Route blocked by {label} {report.distance_ahead_m:.1f} m ahead")

    # --------------------------------------------------------------- decisions
    def _decision_context(self) -> DecisionContext:
        r = self.robot
        ahead = r.remaining_polyline(5.0)
        # skip the first metre: the robot's own surroundings are the SafetyGuard's job
        samples = [p for p in _densify(ahead, 0.5) if math.dist(p, (r.x, r.y)) > 1.0]
        clearance = min((self._known_obstacle_distance(x, y) for x, y in samples), default=10.0)
        hits = 0
        if self.scan is not None:
            hits = sum(1 for rng, h in zip(self.scan.ranges, self.scan.hits) if h in (HIT_OBSTACLE, HIT_HUMAN) and rng < 2.5)
        remaining = r.remaining_distance()
        return DecisionContext(
            time_s=self.time_s,
            robot=RobotStateModel(x=r.x, y=r.y, heading=r.heading, speed=r.speed),
            robot_radius=r.params.radius_m,
            humans=[HumanObservation(id=h.id, x=h.x, y=h.y, vx=h.vx, vy=h.vy, radius=h.radius,
                                     predicted=list(h.predicted), predicted_dt=h.predicted_dt) for h in self.tracked],
            route_ahead=ahead,
            known_obstacle_clearance_m=max(0.0, min(10.0, clearance - r.params.radius_m)),
            obstacle_hits_near=hits,
            lidar_rays=len(self.scan.ranges) if self.scan else 1,
            route_blocked=self._route_blocked,
            alternative_available=self._alt_route is not None,
            alternative_detour_ratio=self._alt_ratio,
            priority=self.priority,
            eta_s=round(remaining / max(0.3, r.params.max_speed * 0.75), 1),
            waiting_s=self._waiting_s,
            stopped=r.speed < 0.05 and self._decision_factor == 0.0,
        )

    def _maybe_alternative(self) -> None:
        """Every 2 s while people are near the route (or it is blocked), plan a route avoiding them."""

        if self.time_s - self._alt_checked_s < 2.0:
            return
        self._alt_checked_s = self.time_s
        near_route = [d for d in self.detections if d.in_path or d.distance_m < 3.0]
        if not near_route and not self._route_blocked:
            self._alt_route, self._alt_ratio = None, None
            return
        try:
            route = self._plan_to(self.destination_id or "", self._known_blocked() | self._human_cells())
        except SimulationError:
            self._alt_route, self._alt_ratio = None, None
            return
        remaining = max(1.0, self.robot.remaining_distance())
        self._alt_route = [(self.robot.x, self.robot.y)] + list(route.waypoints[1:])
        self._alt_ratio = round(route.length_m / remaining, 3)

    def _run_decision(self) -> None:
        self._maybe_alternative()
        record = self.decision_engine.decide(self._decision_context())
        self.decision_record = record
        self.decision_action_counts[record.selected_action.value] += 1
        if record.navigation.speed_factor == 0.0 and self._decision_factor > 0.0:
            self._log("warning", f"Decision: {record.selected_action.value.lower()} - {record.reason}")
        self._decision_factor = record.navigation.speed_factor
        if self._waiting_s > 2.0 and record.risk.critical_human_id:
            # people make way for a waiting robot (avoids robot/person standoffs)
            self.pedestrians.request_yield(record.risk.critical_human_id, self.robot)
        if record.navigation.replan_requested and self.time_s - self._decision_replan_s > 6.0:
            self._decision_replan_s = self.time_s
            if record.selected_action is Action.ALTERNATIVE_ROUTE and self._alt_route:
                self.alternative_route = list(self.route)
                self.route = self._alt_route
                self.route_length = sum(math.dist(a, b) for a, b in zip(self.route, self.route[1:]))
                self.route_version += 1
                self.robot.set_path(self.route)
                self.replans += 1
                self.replanning_s = 1.0
                self._route_blocked = False
                if self.metrics.current is not None and self.metrics.current.status == "running":
                    self.metrics.current.replans += 1
                self._alt_route = None
                record.navigation.note = "alternative route adopted"
                self._log("info", f"Decision: alternative route ({self.route_length:.1f} m)")
            else:
                ok = self._replan(f"Decision {record.selected_action.value}", self._human_cells())
                record.navigation.note = "route recalculated" if ok else "no new route; holding"
        if record.risk.level is RiskLevel.CRITICAL and record.risk.ttc is not None:
            if self.decision_engine.history and self.decision_engine.history[-1] is record:
                self.decision_engine.safety_event(self.time_s, "collision_risk", "critical",
                                                  f"Critical collision risk with {record.risk.ttc.human_id}")

    def _record_safety(self, guard: GuardDecision) -> None:
        key = (guard.behavior, guard.emergency)
        if key == self._last_safety_key:
            return
        self._last_safety_key = key
        if guard.emergency:
            self.decision_engine.safety_event(self.time_s, "emergency_stop", "critical", guard.reason,
                                              guard.proposed_v, guard.v)
        elif guard.overridden and guard.proposed_v - guard.v > 0.05:
            self.decision_engine.safety_event(self.time_s, "command_override", "warning", guard.reason,
                                              guard.proposed_v, guard.v)

    # --------------------------------------------------------------- deliveries
    def add_delivery(self, room_id: str, priority: Priority | str) -> DeliveryTask:
        room = self.hospital_map.room(room_id)
        if room is None:
            raise SimulationError("room_not_found", f"Unknown room '{room_id}'.", 404)
        if room.restricted:
            raise SimulationError("restricted_area", f"'{room.name}' is a restricted area.", 403)
        priority = Priority(priority)
        try:
            route = self._plan_to(room_id, self._known_blocked())
            estimate = route.length_m / max(0.3, self.robot.params.max_speed * 0.75)
            near = sum(1 for p in self.pedestrians.pedestrians
                       if min(math.dist((p.x, p.y), w) for w in route.waypoints) < 1.5)
            risk = min(1.0, near / 6)
        except SimulationError:
            estimate, risk = None, 1.0
        task = self.scheduler.add(room_id, room.name, priority, self.time_s, estimate, risk)
        self._log("info", f"Delivery queued: {room.name} ({priority.value})")
        active = self.scheduler.active()
        if self.scheduler.should_preempt(active, self.time_s) is not None and active is not None:
            active.status = "queued"
            self._log("warning", f"Emergency delivery preempts {active.room_name}")
            self._dispatch_next(force=True)
        elif self.mission_status not in ("executing", "awaiting_confirmation", "paused"):
            self._dispatch_next()
        return task

    def _dispatch_next(self, force: bool = False) -> None:
        if not force and self.scheduler.active() is not None:
            return
        task = self.scheduler.next_task(self.time_s)
        if task is None:
            return
        try:
            self.set_destination(task.room_id, auto_start=True, priority=task.priority)
        except SimulationError as exc:
            task.status = "cancelled"
            self._log("warning", f"Delivery to {task.room_name} cancelled: {exc.message}")
            return
        task.status = "active"

    def _known_obstacle_distance(self, x: float, y: float) -> float:
        best = math.inf
        for obstacle in self.obstacles.obstacles:
            if obstacle.discovered and math.hypot(x - obstacle.x, y - obstacle.y) - obstacle.radius < best:
                best = min(best, obstacle.distance_to(x, y))
        return best

    def _fire_events(self) -> None:
        for event in list(self.pending_events):
            if math.dist(event.trigger, (self.robot.x, self.robot.y)) <= event.trigger_radius:
                p = event.obstacle
                obstacle = self.obstacles.add(p.type, p.x, p.y, p.yaw, length=p.length, width=p.width, source="event")
                obstacle.vx, obstacle.vy = event.velocity
                obstacle.move_time_s = event.move_time_s
                self.pending_events.remove(event)
                self.events_fired.append(event.label)
                self._log("warning", f"Unexpected obstacle: {event.label}")

    # ---------------------------------------------------------------- metrics
    def _update_metrics(self) -> None:
        run = self.metrics.current
        if run is None or run.status != "running":
            return
        r = self.robot.params.radius_m
        obstacle_gap, _ = self.obstacles.nearest_distance(self.robot.x, self.robot.y)
        human_gap = min(
            (math.dist((p.x, p.y), (self.robot.x, self.robot.y)) - p.radius - r for p in self.pedestrians.pedestrians),
            default=math.inf,
        )
        self.metrics.update(
            odometer=self.robot.odometer_m,
            pedestrians=len(self.pedestrians.pedestrians),
            obstacle_gap=obstacle_gap - r,
            human_gap=human_gap,
            wall_gap=self.costmap.clearance_at_point(self.robot.x, self.robot.y) - r,
            detected={o.id for o in self.obstacles.obstacles if o.discovered},
        )
        run.safety_overrides = self.guard.overrides
        run.crossing_waits = self.guard.crossing_waits

    def _finish_run(self, status: str, reason: str | None = None) -> None:
        self.metrics.finish(status, self.time_s, reason)
        if self.scenario is not None:
            self.scenario_state = "completed" if status == "success" else "failed"

    # ---------------------------------------------------------------- logging
    def _log_safety_transition(self, decision: SafetyDecision) -> None:
        if decision.state == self._last_safety_state or self.mission_status != "executing":
            self._last_safety_state = decision.state
            return
        if decision.state == "stop":
            self._log("critical", decision.reason)
            run = self.metrics.current
            if run is not None and run.status == "running":
                run.stops += 1
        elif decision.state == "caution":
            self._log("warning", decision.reason)
        elif self._last_safety_state == "stop":
            self._log("info", "Path confirmed clear - resuming")
        self._last_safety_state = decision.state

    def _log_behavior(self, guard: GuardDecision, executing: bool) -> None:
        if not executing:
            self._last_behavior = guard.behavior
            return
        if guard.behavior != self._last_behavior:
            if guard.behavior == "waiting_for_crossing":
                self._log("warning", guard.reason)
            elif self._last_behavior == "waiting_for_crossing":
                self._log("info", "Crossing complete - continuing")
            elif guard.behavior == "stopping" and guard.reason.startswith("Command limited"):
                self._log("critical", f"Safety override: {guard.reason}")
        self._last_behavior = guard.behavior

    def _log(self, level: str, message: str) -> None:
        self.events.append(EventSnapshot(time_s=round(self.time_s, 2), level=level, message=message))  # type: ignore[arg-type]

    def _destination_name(self) -> str:
        room = self.hospital_map.room(self.destination_id) if self.destination_id else None
        return room.name if room else "destination"

    # --------------------------------------------------------------- snapshot
    def robot_status(self) -> str:
        status = self.mission_status
        if status in ("awaiting_confirmation", "paused", "arrived"):
            return status
        if status != "executing":
            return "idle"
        if self.replanning_s > 0:
            return "replanning"
        behavior = self.guard_decision.behavior if self.guard_decision else "continue"
        if behavior == "waiting_for_crossing":
            return "waiting_for_crossing"
        if self.decision.state == "stop" or behavior == "stopping" or self._decision_factor == 0.0:
            return "stopped_for_safety"
        if self.decision.state == "caution" or behavior == "slowing":
            return "slowing"
        return "moving"

    def snapshot(self) -> SimulationSnapshot:
        robot = self.robot
        remaining = robot.remaining_distance() if self.mission_status in ("executing", "paused") else (
            self.route_length if self.mission_status == "awaiting_confirmation" else 0.0
        )
        cruise = max(0.3, robot.params.max_speed * 0.75)
        progress = 0.0
        if self.route_length > 0:
            progress = max(0.0, min(1.0, 1.0 - remaining / self.route_length))
        if self.mission_status == "arrived":
            progress = 1.0
        route = self.route if self.mission_status in ("awaiting_confirmation", "executing", "paused") else []
        nearest = self.detections[0].distance_m if self.detections else None
        guard = self.guard_decision
        return SimulationSnapshot(
            tick=self.tick,
            time_s=round(self.time_s, 3),
            layout_id=self.hospital_map.layout_id,
            running=self.running,
            time_scale=self.time_scale,
            robot=RobotSnapshot(
                x=round(robot.x, 4),
                y=round(robot.y, 4),
                heading=round(robot.heading, 4),
                speed=round(robot.speed, 3),
                angular_speed=round(robot.angular_speed, 3),
                target_speed=round(robot.target_speed, 3),
                speed_factor=round(self.decision.speed_factor, 3),
                max_speed=robot.params.max_speed,
                radius=robot.params.radius_m,
                status=self.robot_status(),  # type: ignore[arg-type]
                odometer_m=round(robot.odometer_m, 2),
            ),
            pedestrians=[
                PedestrianSnapshot(
                    id=p.id, role=p.role, x=round(p.x, 3), y=round(p.y, 3), heading=round(p.heading, 3),  # type: ignore[arg-type]
                    speed=round(p.speed, 3), radius=p.radius, state=p.state, appearance=p.appearance,  # type: ignore[arg-type]
                )
                for p in self.pedestrians.pedestrians
            ],
            perception=PerceptionSnapshot(
                sensor_range_m=self.perception.sensor_range_m,
                detections=[
                    DetectionSnapshot(
                        pedestrian_id=d.pedestrian_id,
                        distance_m=round(d.distance_m, 2),
                        gap_m=round(d.gap_m, 2),
                        bearing_deg=round(math.degrees(d.bearing_rad), 1),
                        closing_speed=round(d.closing_speed, 2),
                        ttc_s=round(d.ttc_s, 2) if d.ttc_s is not None else None,
                        in_path=d.in_path,
                        in_front=d.in_front,
                        risk=d.risk,  # type: ignore[arg-type]
                    )
                    for d in self.detections
                ],
                nearest_distance_m=round(nearest, 2) if nearest is not None else None,
            ),
            safety=SafetySnapshot(
                state=self.decision.state,  # type: ignore[arg-type]
                speed_factor=round(self.decision.speed_factor, 3),
                stop_distance_m=round(self.decision.stop_distance_m, 2),
                slow_distance_m=round(self.decision.slow_distance_m, 2),
                reason=guard.reason if guard and guard.behavior == "waiting_for_crossing" else self.decision.reason,
                blocking_pedestrian_id=self.decision.blocking_id,
                stopped_for_s=round(self.safety.stopped_for_s, 2),
                replans=self.replans,
            ),
            mission=MissionSnapshot(
                status=self.mission_status,  # type: ignore[arg-type]
                destination_room_id=self.destination_id,
                destination_name=self._destination_name() if self.destination_id else None,
                route=[Vec2(x=round(x, 3), y=round(y, 3)) for x, y in route],
                route_version=self.route_version,
                route_length_m=round(self.route_length, 2),
                remaining_m=round(remaining, 2),
                eta_s=round(remaining / cruise, 1) if remaining > 0 else None,
                progress=round(progress, 3),
                message=self.mission_message,
            ),
            events=list(self.events)[-12:],
            obstacles=[
                ObstacleSnapshot(
                    id=o.id, type=o.type, x=round(o.x, 3), y=round(o.y, 3), length=o.length, width=o.width,
                    yaw=round(o.yaw, 3), discovered=o.discovered, moving=o.move_time_s > 0, source=o.source,
                )
                for o in self.obstacles.obstacles
            ],
            sensor=self._sensor_snapshot(),
            predictions=[
                PredictionSnapshot(human_id=p.human_id,
                                   points=[Vec2(x=round(x, 2), y=round(y, 2)) for x, y in p.points[::2]])
                for p in self.predictions[:16]
            ],
            conflicts=[
                ConflictSnapshot(human_id=c.human_id, time_s=round(c.time_s, 2), x=round(c.x, 2), y=round(c.y, 2))
                for c in self.conflicts[:8]
            ],
            navigation=NavigationSnapshot(
                global_planner=self.global_planner,
                local_planner=self.local_planner_name,
                predictor=self.predictor.name,
                behavior=guard.behavior if guard else "holding",
                proposed=CommandSnapshot(v=round(self.command.v, 3), omega=round(self.command.omega, 3)),
                executed=CommandSnapshot(v=round(guard.v, 3) if guard else 0.0,
                                         omega=round(guard.omega, 3) if guard else 0.0),
                overridden=bool(guard and guard.overridden),
                reason=guard.reason if guard else "",
                alternative_route=[Vec2(x=round(x, 3), y=round(y, 3)) for x, y in self.alternative_route]
                if self.mission_status == "executing" else [],
                replans=self.replans,
                safety_overrides=self.guard.overrides,
                last_plan_ms=round(self.last_plan_ms, 2),
                last_plan_nodes=self.last_plan_nodes,
            ),
            scenario=self._scenario_snapshot(),
            decision=self._decision_snapshot(),
        )

    def _decision_snapshot(self) -> DecisionSnapshot:
        de = self.decision_engine
        latencies = list(de.latencies_ms)
        return DecisionSnapshot(
            strategy=de.strategy,
            priority=self.priority.value,
            latest=self.decision_record if self.mission_status == "executing" else None,
            history=[DecisionSummary(decision_id=r.decision_id, time_s=r.time_s, action=r.selected_action.value,
                                     risk_level=r.risk_level.value, risk_score=r.risk.score, reason=r.reason)
                     for r in list(de.history)[-8:][::-1]],
            safety_events=list(de.safety_events)[-5:][::-1],
            queue=self.scheduler.queued(self.time_s),
            active_task=self.scheduler.active(),
            alternative_route=[Vec2(x=round(x, 2), y=round(y, 2)) for x, y in (self._alt_route or [])]
            if self.mission_status == "executing" else [],
            mean_latency_ms=round(sum(latencies) / len(latencies), 3) if latencies else None,
        )

    def _sensor_snapshot(self) -> SensorSnapshot | None:
        scan = self.scan
        if scan is None:
            return None
        return SensorSnapshot(
            origin=Vec2(x=round(scan.origin_x, 3), y=round(scan.origin_y, 3)),
            heading=round(scan.heading, 4),
            angle_min=round(scan.angle_min, 5),
            angle_step=round(scan.angle_step, 6),
            range_max=scan.range_max,
            fov_deg=self.lidar_config.fov_deg,
            ranges=[round(r, 2) for r in scan.ranges],
            hits="".join(str(h) for h in scan.hits),
            update_hz=TICK_HZ / max(1, self.lidar_config.update_every_ticks),
        )

    def _scenario_snapshot(self) -> ScenarioSnapshot | None:
        spec = self.scenario
        if spec is None:
            return None
        params = self.scenario_params or ScenarioParams()
        run = self.metrics.current
        return ScenarioSnapshot(
            id=spec.id,
            name=spec.name,
            category=spec.category,
            state=self.scenario_state,  # type: ignore[arg-type]
            elapsed_s=round(self.time_s - self.scenario_started_s, 2) if self.scenario_started_s is not None else 0.0,
            params={
                "pedestrian_count": self.pedestrians.target_count,
                "walkers": len([p for p in self.pedestrians.pedestrians if p.script]),
                "obstacle_count": len(self.obstacles.obstacles),
                "pedestrian_speed": self.pedestrians.speed_scale,
                "sensor_range_m": self.lidar_config.range_m,
                "sensor_fov_deg": self.lidar_config.fov_deg,
                "sensor_rays": self.lidar_config.rays,
                "robot_speed": self.robot.params.max_speed,
                "local_planner": self.local_planner_name,
                "global_planner": self.global_planner,
                "include_walkers": params.include_walkers,
                "seed": params.seed,
            },
            events_fired=list(self.events_fired),
            metrics=run.to_dict() if run is not None and run.scenario_id == spec.id else None,
        )

    def info(self) -> SimulationInfo:
        return SimulationInfo(
            layout_id=self.hospital_map.layout_id,
            tick_hz=TICK_HZ,
            robot_radius_m=self.robot.params.radius_m,
            robot_max_speed_m_s=self.robot.params.max_speed,
            home=Vec2(x=self.home[0], y=self.home[1]),
            home_room_id=self.home_room_id,
            pedestrian_count=self.pedestrians.target_count,
            sensor_range_m=self.lidar_config.range_m,
        )

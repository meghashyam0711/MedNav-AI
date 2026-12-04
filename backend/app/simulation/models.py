"""Wire models of the simulation (REST responses and WebSocket snapshots)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.decision.schemas import DecisionRecord, DeliveryTask, Priority, SafetyEvent

RobotStatus = Literal[
    "idle",
    "awaiting_confirmation",
    "moving",
    "slowing",
    "stopped_for_safety",
    "waiting_for_crossing",
    "replanning",
    "paused",
    "arrived",
]
MissionStatus = Literal[
    "none", "awaiting_confirmation", "executing", "paused", "arrived", "cancelled", "failed"
]
SafetyState = Literal["clear", "caution", "stop"]
RiskLevel = Literal["none", "low", "medium", "high", "critical"]
PedestrianRole = Literal["doctor", "nurse", "patient", "visitor", "child"]


class Vec2(BaseModel):
    x: float
    y: float


class RobotSnapshot(BaseModel):
    x: float
    y: float
    heading: float = Field(description="radians, 0 = +x (east), positive towards +y (south)")
    speed: float
    angular_speed: float
    target_speed: float
    speed_factor: float = Field(ge=0.0, le=1.0, description="safety-imposed speed limit factor")
    max_speed: float
    radius: float
    status: RobotStatus
    odometer_m: float


class PedestrianSnapshot(BaseModel):
    id: str
    role: PedestrianRole
    x: float
    y: float
    heading: float
    speed: float
    radius: float
    state: Literal["walking", "waiting", "dwelling"]
    appearance: int = Field(description="stable seed for clothing/skin variation in renderers")


class DetectionSnapshot(BaseModel):
    pedestrian_id: str
    distance_m: float = Field(description="centre-to-centre distance")
    gap_m: float = Field(description="distance between the two footprints")
    bearing_deg: float = Field(description="relative to robot heading, + = clockwise on the plan")
    closing_speed: float = Field(description="m/s, positive when approaching")
    ttc_s: float | None = Field(description="time to closest approach if it is a near miss")
    in_path: bool
    in_front: bool
    risk: RiskLevel


class PerceptionSnapshot(BaseModel):
    source: Literal["simulated_ground_truth"] = "simulated_ground_truth"
    note: str = (
        "Detections come from the simulator's known pedestrian positions with range, "
        "field-of-view and wall-occlusion checks. This is not a trained vision model."
    )
    sensor_range_m: float
    detections: list[DetectionSnapshot]
    nearest_distance_m: float | None


class SafetySnapshot(BaseModel):
    state: SafetyState
    speed_factor: float
    stop_distance_m: float
    slow_distance_m: float
    reason: str
    blocking_pedestrian_id: str | None
    stopped_for_s: float
    replans: int


class MissionSnapshot(BaseModel):
    status: MissionStatus
    destination_room_id: str | None
    destination_name: str | None
    route: list[Vec2]
    route_version: int
    route_length_m: float
    remaining_m: float
    eta_s: float | None
    progress: float = Field(ge=0.0, le=1.0)
    message: str | None = None


class EventSnapshot(BaseModel):
    time_s: float
    level: Literal["info", "warning", "critical"]
    message: str


class ObstacleSnapshot(BaseModel):
    id: str
    type: str
    x: float
    y: float
    length: float
    width: float
    yaw: float
    discovered: bool = Field(description="True once the robot's lidar has seen it")
    moving: bool
    source: str


class SensorSnapshot(BaseModel):
    """One lidar scan: ray i points at heading + angle_min + i * angle_step."""

    origin: Vec2
    heading: float
    angle_min: float
    angle_step: float
    range_max: float
    fov_deg: float
    ranges: list[float]
    hits: str = Field(description="one digit per ray: 0 none, 1 wall, 2 furniture, 3 obstacle, 4 human")
    update_hz: float


class PredictionSnapshot(BaseModel):
    human_id: str
    points: list[Vec2]


class ConflictSnapshot(BaseModel):
    human_id: str
    time_s: float
    x: float
    y: float


class CommandSnapshot(BaseModel):
    v: float
    omega: float


class NavigationSnapshot(BaseModel):
    global_planner: str
    local_planner: str
    predictor: str
    behavior: str
    proposed: CommandSnapshot
    executed: CommandSnapshot
    overridden: bool
    reason: str
    alternative_route: list[Vec2] = Field(description="the route that was abandoned at the last replan")
    replans: int
    safety_overrides: int
    last_plan_ms: float
    last_plan_nodes: int


class ScenarioSnapshot(BaseModel):
    id: str
    name: str
    category: str
    state: Literal["ready", "running", "completed", "failed", "cancelled"]
    elapsed_s: float
    params: dict[str, float | int | str | bool | None]
    events_fired: list[str]
    metrics: dict | None


class DecisionSummary(BaseModel):
    decision_id: int
    time_s: float
    action: str
    risk_level: str
    risk_score: float
    reason: str


class DecisionSnapshot(BaseModel):
    strategy: str
    priority: str
    latest: DecisionRecord | None
    history: list[DecisionSummary]
    safety_events: list[SafetyEvent]
    queue: list[DeliveryTask]
    active_task: DeliveryTask | None
    alternative_route: list[Vec2]
    mean_latency_ms: float | None


class SimulationSnapshot(BaseModel):
    type: Literal["snapshot"] = "snapshot"
    tick: int
    time_s: float
    layout_id: str
    running: bool
    time_scale: float
    robot: RobotSnapshot
    pedestrians: list[PedestrianSnapshot]
    perception: PerceptionSnapshot
    safety: SafetySnapshot
    mission: MissionSnapshot
    events: list[EventSnapshot]
    obstacles: list[ObstacleSnapshot] = Field(default_factory=list)
    sensor: SensorSnapshot | None = None
    predictions: list[PredictionSnapshot] = Field(default_factory=list)
    conflicts: list[ConflictSnapshot] = Field(default_factory=list)
    navigation: NavigationSnapshot | None = None
    scenario: ScenarioSnapshot | None = None
    decision: DecisionSnapshot | None = None


class SimulationInfo(BaseModel):
    layout_id: str
    tick_hz: float
    robot_radius_m: float
    robot_max_speed_m_s: float
    home: Vec2
    home_room_id: str | None
    pedestrian_count: int
    sensor_range_m: float
    coordinate_frame: str = (
        "metres from the grid's top-left corner; x east, y south; heading 0 = east, "
        "positive towards south"
    )


# ------------------------------------------------------------------ commands
class DestinationRequest(BaseModel):
    room_id: str = Field(min_length=1)
    auto_start: bool = False
    priority: Priority = Priority.NORMAL


class SettingsRequest(BaseModel):
    pedestrian_count: int | None = Field(default=None, ge=0, le=60)
    time_scale: float | None = Field(default=None, ge=0.25, le=8.0)
    max_speed: float | None = Field(default=None, ge=0.2, le=2.0)
    running: bool | None = None


GlobalPlanner = Literal["astar", "dijkstra"]
LocalPlannerName = Literal["pure_pursuit", "pid", "dwa", "orca", "ppo"]


class ScenarioParamsRequest(BaseModel):
    pedestrian_count: int | None = Field(default=None, ge=0, le=60)
    obstacle_count: int | None = Field(default=None, ge=0, le=60)
    pedestrian_speed: float | None = Field(default=None, ge=0.3, le=2.0)
    sensor_range_m: float | None = Field(default=None, ge=1.0, le=12.0)
    sensor_fov_deg: float | None = Field(default=None, ge=60.0, le=360.0)
    sensor_rays: int | None = Field(default=None, ge=11, le=361)
    robot_speed: float | None = Field(default=None, ge=0.2, le=2.0)
    local_planner: LocalPlannerName | None = None
    global_planner: GlobalPlanner | None = None
    predictor: Literal["cv", "kalman", "lstm"] | None = None
    include_walkers: bool | None = None
    seed: int | None = Field(default=None, ge=0, le=1_000_000)


class ObstaclePlaceRequest(BaseModel):
    type: Literal["trolley", "bed", "box", "chair", "table", "cabinet", "wheelchair", "equipment"]
    x: float
    y: float
    yaw: float = 0.0


class ObstacleRemoveRequest(BaseModel):
    id: str | None = None
    x: float | None = None
    y: float | None = None


class ScenarioSummary(BaseModel):
    id: str
    name: str
    category: str
    description: str
    goal_room_id: str
    walkers: int
    ambient_pedestrians: int
    obstacles: int
    events: int
    highlights: list[str]


class BenchmarkRequest(BaseModel):
    scenarios: list[str] | None = None
    local_planners: list[LocalPlannerName] = Field(default_factory=lambda: ["pure_pursuit", "dwa", "orca"])
    global_planner: GlobalPlanner = "astar"
    time_limit_s: float = Field(default=240.0, ge=20.0, le=900.0)
    seed: int = 7


class PlanRequest(BaseModel):
    layout: str | None = None
    start: Vec2
    goal_room_id: str | None = None
    goal: Vec2 | None = None
    agent: Literal["robot", "pedestrian"] = "robot"
    algorithm: GlobalPlanner = "astar"


class PlanResponse(BaseModel):
    layout_id: str
    agent: str
    waypoints: list[Vec2]
    cells: int
    length_m: float
    expanded_nodes: int

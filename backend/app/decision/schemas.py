"""Validated data contracts of the decision layer."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Action(str, Enum):
    CONTINUE = "CONTINUE"
    REDUCE_SPEED = "REDUCE_SPEED"
    STOP = "STOP"
    WAIT = "WAIT"
    RECALCULATE_ROUTE = "RECALCULATE_ROUTE"
    ALTERNATIVE_ROUTE = "ALTERNATIVE_ROUTE"
    RESUME = "RESUME"


class DecisionKind(str, Enum):
    MAINTAIN = "MAINTAIN"
    SLOW_DOWN = "SLOW_DOWN"
    HALT = "HALT"
    HOLD = "HOLD"
    REPLAN_ROUTE = "REPLAN_ROUTE"
    RESUME = "RESUME"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Priority(str, Enum):
    NORMAL = "normal"
    HIGH = "high"
    EMERGENCY = "emergency"


class RobotStateModel(BaseModel):
    x: float
    y: float
    heading: float
    speed: float


class HumanObservation(BaseModel):
    id: str
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    predicted: list[tuple[float, float]] = Field(default_factory=list)
    predicted_dt: float = 0.25


class DecisionContext(BaseModel):
    """Inputs gathered from the existing modules each decision cycle."""

    time_s: float
    robot: RobotStateModel
    robot_radius: float = 0.35
    humans: list[HumanObservation] = Field(default_factory=list)
    route_ahead: list[tuple[float, float]] = Field(default_factory=list)
    known_obstacle_clearance_m: float = 10.0
    obstacle_hits_near: int = 0
    lidar_rays: int = 1
    route_blocked: bool = False
    alternative_available: bool = False
    alternative_detour_ratio: float | None = None
    priority: Priority = Priority.NORMAL
    eta_s: float | None = None
    waiting_s: float = 0.0
    stopped: bool = False
    mission_active: bool = True


class TTCEstimate(BaseModel):
    human_id: str
    ttc_s: float | None
    method: str = Field(description="analytic | predicted")
    closest_distance_m: float
    closing_speed: float


class RiskAssessment(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    level: RiskLevel
    factors: dict[str, float]
    weights: dict[str, float]
    nearest_human_m: float | None
    congestion: float
    route_clearance_m: float
    critical_human_id: str | None
    ttc: TTCEstimate | None
    floor_applied: str | None = None
    note: str = "Simulation heuristic - not a validated real-world safety measure."


class FuzzyOutput(BaseModel):
    speed_factor: float
    urgency: float
    avoidance: float
    fired_rules: list[str] = Field(default_factory=list)


class CandidateAction(BaseModel):
    action: Action
    allowed: bool
    safety: float
    progress: float
    total: float
    reason: str


class NavigationResponse(BaseModel):
    speed_factor: float
    replan_requested: bool
    note: str = ""


class DecisionRecord(BaseModel):
    decision_id: int
    time_s: float
    wall_time: str
    strategy: str
    robot: RobotStateModel
    observations: dict[str, float | int | str | bool | None]
    risk: RiskAssessment
    fuzzy: FuzzyOutput | None
    candidates: list[CandidateAction]
    decision: DecisionKind
    selected_action: Action
    risk_level: RiskLevel
    reason: str
    navigation: NavigationResponse
    priority: Priority
    latency_ms: float


class SafetyEvent(BaseModel):
    event_id: int
    time_s: float
    kind: str = Field(description="command_override | emergency_stop | speed_limit | route_rejected")
    severity: str
    message: str
    proposed_v: float | None = None
    executed_v: float | None = None


class DeliveryTask(BaseModel):
    task_id: int
    room_id: str
    room_name: str
    priority: Priority
    created_s: float
    status: str = "queued"
    score: float | None = None
    estimated_time_s: float | None = None
    route_risk: float | None = None


class DeliveryRequest(BaseModel):
    room_id: str = Field(min_length=1)
    priority: Priority = Priority.NORMAL


class DecisionConfigRequest(BaseModel):
    strategy: str | None = Field(default=None, pattern="^(weighted|fuzzy)$")
    moderate: float | None = Field(default=None, ge=0.0, le=1.0)
    high: float | None = Field(default=None, ge=0.0, le=1.0)
    critical: float | None = Field(default=None, ge=0.0, le=1.0)

/**
 * TypeScript mirror of the backend simulation models
 * (`backend/app/simulation/models.py`). Keep both in sync.
 *
 * World frame: metres from the grid's top-left corner, x east, y south,
 * heading 0 = east, positive towards south.
 */

export type RobotStatus =
  | "idle"
  | "awaiting_confirmation"
  | "moving"
  | "slowing"
  | "stopped_for_safety"
  | "replanning"
  | "paused"
  | "arrived";

export type MissionStatus =
  | "none"
  | "awaiting_confirmation"
  | "executing"
  | "paused"
  | "arrived"
  | "cancelled"
  | "failed";

export type SafetyState = "clear" | "caution" | "stop";
export type RiskLevel = "none" | "low" | "medium" | "high" | "critical";
export type PedestrianRole = "doctor" | "nurse" | "patient" | "visitor" | "child";

export interface Vec2 {
  x: number;
  y: number;
}

export interface RobotSnapshot {
  x: number;
  y: number;
  heading: number;
  speed: number;
  angular_speed: number;
  target_speed: number;
  speed_factor: number;
  max_speed: number;
  radius: number;
  status: RobotStatus;
  odometer_m: number;
}

export interface PedestrianSnapshot {
  id: string;
  role: PedestrianRole;
  x: number;
  y: number;
  heading: number;
  speed: number;
  radius: number;
  state: "walking" | "waiting" | "dwelling";
  appearance: number;
}

export interface DetectionSnapshot {
  pedestrian_id: string;
  distance_m: number;
  gap_m: number;
  bearing_deg: number;
  closing_speed: number;
  ttc_s: number | null;
  in_path: boolean;
  in_front: boolean;
  risk: RiskLevel;
}

export interface PerceptionSnapshot {
  source: "simulated_ground_truth";
  note: string;
  sensor_range_m: number;
  detections: DetectionSnapshot[];
  nearest_distance_m: number | null;
}

export interface SafetySnapshot {
  state: SafetyState;
  speed_factor: number;
  stop_distance_m: number;
  slow_distance_m: number;
  reason: string;
  blocking_pedestrian_id: string | null;
  stopped_for_s: number;
  replans: number;
}

export interface MissionSnapshot {
  status: MissionStatus;
  destination_room_id: string | null;
  destination_name: string | null;
  route: Vec2[];
  route_version: number;
  route_length_m: number;
  remaining_m: number;
  eta_s: number | null;
  progress: number;
  message: string | null;
}

export interface SimulationEvent {
  time_s: number;
  level: "info" | "warning" | "critical";
  message: string;
}

// ------------------------------------------------------------ Phase 7 decisions
export type DecisionRiskLevel = "LOW" | "MODERATE" | "HIGH" | "CRITICAL";
export type DeliveryPriority = "normal" | "high" | "emergency";
export type DecisionAction =
  | "CONTINUE" | "REDUCE_SPEED" | "STOP" | "WAIT" | "RECALCULATE_ROUTE" | "ALTERNATIVE_ROUTE" | "RESUME";

export interface TTCEstimate {
  human_id: string;
  ttc_s: number | null;
  method: string;
  closest_distance_m: number;
  closing_speed: number;
}

export interface RiskAssessment {
  score: number;
  level: DecisionRiskLevel;
  factors: Record<string, number>;
  weights: Record<string, number>;
  nearest_human_m: number | null;
  congestion: number;
  route_clearance_m: number;
  critical_human_id: string | null;
  ttc: TTCEstimate | null;
  floor_applied: string | null;
  note: string;
}

export interface CandidateAction {
  action: DecisionAction;
  allowed: boolean;
  safety: number;
  progress: number;
  total: number;
  reason: string;
}

export interface DecisionRecord {
  decision_id: number;
  time_s: number;
  strategy: "fuzzy" | "weighted";
  risk: RiskAssessment;
  fuzzy: { speed_factor: number; urgency: number; avoidance: number; fired_rules: string[] } | null;
  candidates: CandidateAction[];
  decision: string;
  selected_action: DecisionAction;
  risk_level: DecisionRiskLevel;
  reason: string;
  navigation: { speed_factor: number; replan_requested: boolean; note: string };
  priority: DeliveryPriority;
  latency_ms: number;
}

export interface DecisionSummary {
  decision_id: number;
  time_s: number;
  action: DecisionAction;
  risk_level: DecisionRiskLevel;
  risk_score: number;
  reason: string;
}

export interface SafetyEvent {
  event_id: number;
  time_s: number;
  kind: string;
  severity: string;
  message: string;
}

export interface DeliveryTask {
  task_id: number;
  room_id: string;
  room_name: string;
  priority: DeliveryPriority;
  status: string;
  score: number | null;
}

export interface DecisionSnapshot {
  strategy: "fuzzy" | "weighted";
  priority: DeliveryPriority;
  latest: DecisionRecord | null;
  history: DecisionSummary[];
  safety_events: SafetyEvent[];
  queue: DeliveryTask[];
  active_task: DeliveryTask | null;
  alternative_route: Vec2[];
  mean_latency_ms: number | null;
}

export interface ObstacleSnapshot {
  id: string;
  type: string;
  x: number;
  y: number;
  length: number;
  width: number;
  yaw: number;
  discovered: boolean;
  moving: boolean;
}

export interface SensorSnapshot {
  origin: Vec2;
  heading: number;
  angle_min: number;
  angle_step: number;
  range_max: number;
  fov_deg: number;
  ranges: number[];
  /** one digit per ray: 0 none, 1 wall, 2 furniture, 3 obstacle, 4 human */
  hits: string;
  update_hz: number;
}

export interface PredictionSnapshot {
  human_id: string;
  points: Vec2[];
}

export interface NavigationSnapshot {
  global_planner: string;
  local_planner: string;
  predictor: string;
  behavior: string;
  overridden: boolean;
  reason: string;
  replans: number;
  safety_overrides: number;
  last_plan_ms: number;
  last_plan_nodes: number;
}

export interface ScenarioSnapshot {
  id: string;
  name: string;
  category: string;
  state: "ready" | "running" | "completed" | "failed" | "cancelled";
  elapsed_s: number;
  params: Record<string, number | string | boolean | null>;
  events_fired: string[];
  metrics: Record<string, unknown> | null;
}

export interface VisionDetection {
  label: string;
  confidence: number;
  box: [number, number, number, number];
  track_id: number | null;
}

export interface SimulationSnapshot {
  type: "snapshot";
  tick: number;
  time_s: number;
  layout_id: string;
  running: boolean;
  time_scale: number;
  robot: RobotSnapshot;
  pedestrians: PedestrianSnapshot[];
  perception: PerceptionSnapshot;
  safety: SafetySnapshot;
  mission: MissionSnapshot;
  events: SimulationEvent[];
  obstacles?: ObstacleSnapshot[];
  sensor?: SensorSnapshot | null;
  predictions?: PredictionSnapshot[];
  navigation?: NavigationSnapshot | null;
  scenario?: ScenarioSnapshot | null;
  decision?: DecisionSnapshot | null;
}

export interface SimulationInfo {
  layout_id: string;
  tick_hz: number;
  robot_radius_m: number;
  robot_max_speed_m_s: number;
  home: Vec2;
  home_room_id: string | null;
  pedestrian_count: number;
  sensor_range_m: number;
  coordinate_frame: string;
}

export interface HelloMessage {
  type: "hello";
  info: SimulationInfo;
}

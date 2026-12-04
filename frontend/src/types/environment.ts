/**
 * TypeScript mirror of the backend environment schemas
 * (`backend/app/environment/schemas.py`). Keep both in sync.
 */

export type RoomType =
  | "emergency"
  | "ward"
  | "pharmacy"
  | "laboratory"
  | "reception"
  | "storage"
  | "utility"
  // Phase 3 (architectural reconstruction)
  | "radiology"
  | "clinic"
  | "waiting"
  | "nurse_station"
  | "office"
  | "staff"
  | "entrance"
  | "retail"
  | "circulation";

export type CorridorKind = "main" | "secondary";

export type DoorKind = "interior" | "exterior";

export type Facing = "north" | "south" | "east" | "west";

export type OutdoorAreaKind = "courtyard" | "garden" | "plaza" | "parking" | "road";

export interface OutdoorArea {
  id: string;
  name: string;
  kind: OutdoorAreaKind;
  bounds: Rect;
}

export interface Architecture {
  wall_height_m: number;
  door_height_m: number;
  window_sill_m: number;
  window_head_m: number;
  wall_thickness_m: number;
}

export type ObstacleKind = "wall" | "door" | "furniture" | "medical_equipment" | "storage";

export type CellKind = "void" | "room" | "corridor" | "door" | "wall" | "obstacle";

export type IssueSeverity = "error" | "warning";

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Point {
  x: number;
  y: number;
}

export interface DoorRecord {
  id: string;
  room_id: string;
  bounds: Rect;
  cell_count: number;
  kind?: DoorKind;
}

export interface RoomRecord {
  id: string;
  name: string;
  type: RoomType;
  bounds: Rect;
  interior_bounds: Rect | null;
  center: Point;
  access_point: Point | null;
  doors: DoorRecord[];
  area_cells: number;
  walkable_cells: number;
  blocked_cells: number;
  area_m2: number;
  department?: string | null;
  restricted?: boolean;
}

export interface CorridorRecord {
  id: string;
  name: string;
  kind: CorridorKind;
  bounds: Rect;
  cell_count: number;
  walkable_cells: number;
}

export interface ObstacleRecord {
  id: string;
  name: string;
  type: ObstacleKind;
  bounds: Rect;
  cell_count: number;
  blocking: boolean;
  room_id: string | null;
  source: "config" | "derived";
  asset?: string | null;
  facing?: Facing | null;
}

export interface GridInfo {
  width: number;
  height: number;
  cell_size_m: number;
  width_m: number;
  height_m: number;
  origin: string;
  axes: string;
}

export interface EnvironmentStats {
  total_cells: number;
  walkable_cells: number;
  blocked_cells: number;
  walkable_ratio: number;
  reachable_cells: number;
  room_count: number;
  corridor_count: number;
  obstacle_count: number;
  door_count: number;
}

export interface CellLegendEntry {
  kind: CellKind;
  walkable: boolean;
  label: string;
}

export interface MapResponse {
  layout_id: string;
  layout_name: string;
  description: string;
  version: string;
  grid: GridInfo;
  legend: Record<string, CellLegendEntry>;
  rows: string[];
  rooms: RoomRecord[];
  corridors: CorridorRecord[];
  obstacles: ObstacleRecord[];
  stats: EnvironmentStats;
  outdoor_areas?: OutdoorArea[];
  architecture?: Architecture;
}

export interface LayoutSummary {
  id: string;
  name: string;
  description: string;
  version: string;
  width: number;
  height: number;
  cell_size_m: number;
  room_count: number;
  is_default: boolean;
}

export interface ValidationIssue {
  code: string;
  severity: IssueSeverity;
  message: string;
  entity_id: string | null;
  related_id: string | null;
  location: Point | null;
}

export interface ValidationReport {
  valid: boolean;
  layout_id: string;
  error_count: number;
  warning_count: number;
  issues: ValidationIssue[];
  stats: EnvironmentStats | null;
}

export interface GridCellDetail {
  x: number;
  y: number;
  kind: CellKind;
  walkable: boolean;
  blocked: boolean;
  room_id: string | null;
  corridor_id: string | null;
  corridor_kind: CorridorKind | null;
  obstacle_id: string | null;
  world_x_m: number;
  world_y_m: number;
}

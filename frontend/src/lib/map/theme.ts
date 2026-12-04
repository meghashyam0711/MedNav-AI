/** Visual language of the hospital map (single source of truth for colours). */

import type { CorridorKind, ObstacleKind, RoomType } from "@/types/environment";

export interface DepartmentStyle {
  label: string;
  /** Floor fill of the department. */
  fill: string;
  /** Room boundary / legend swatch colour. */
  stroke: string;
}

export const DEPARTMENT_STYLES: Record<RoomType, DepartmentStyle> = {
  emergency: { label: "Emergency", fill: "#4c1d24", stroke: "#f87171" },
  ward: { label: "Patient Ward", fill: "#17314f", stroke: "#60a5fa" },
  pharmacy: { label: "Pharmacy", fill: "#10362c", stroke: "#34d399" },
  laboratory: { label: "Laboratory", fill: "#301b4d", stroke: "#c084fc" },
  reception: { label: "Reception", fill: "#412c12", stroke: "#fbbf24" },
  storage: { label: "Storage", fill: "#1f2937", stroke: "#94a3b8" },
  utility: { label: "Utility", fill: "#113b3b", stroke: "#2dd4bf" },
  radiology: { label: "Radiology", fill: "#1d2f45", stroke: "#93c5fd" },
  clinic: { label: "Clinic", fill: "#26324a", stroke: "#a5b4fc" },
  waiting: { label: "Waiting", fill: "#3a3420", stroke: "#fde68a" },
  nurse_station: { label: "Nurse Station", fill: "#173a3a", stroke: "#5eead4" },
  office: { label: "Office", fill: "#2a2a35", stroke: "#cbd5e1" },
  staff: { label: "Staff", fill: "#2b2633", stroke: "#d8b4fe" },
  entrance: { label: "Entrance", fill: "#3b2f1e", stroke: "#fcd34d" },
  retail: { label: "Retail", fill: "#33261f", stroke: "#fdba74" },
  circulation: { label: "Circulation", fill: "#252b33", stroke: "#94a3b8" },
};

export const CORRIDOR_STYLES: Record<CorridorKind, { label: string; fill: string }> = {
  main: { label: "Main corridor", fill: "#27354a" },
  secondary: { label: "Secondary corridor", fill: "#1d2838" },
};

export const OBSTACLE_LABELS: Record<ObstacleKind, string> = {
  wall: "Wall",
  door: "Door",
  furniture: "Furniture",
  medical_equipment: "Medical equipment",
  storage: "Storage obstacle",
};

export const CANVAS_COLORS = {
  background: "#070b14",
  void: "#0b1220",
  wall: "#3f4d63",
  door: "#22d3ee",
  obstacle: "#b45309",
  obstacleEdge: "#f59e0b",
  gridLine: "rgba(148, 163, 184, 0.12)",
  roomLabel: "#e2e8f0",
  roomLabelShadow: "rgba(3, 7, 18, 0.85)",
  selection: "#ffffff",
  hover: "#67e8f9",
  walkableOverlay: "rgba(52, 211, 153, 0.16)",
  blockedOverlay: "rgba(248, 113, 113, 0.16)",
} as const;

export function departmentStyle(type: RoomType): DepartmentStyle {
  return DEPARTMENT_STYLES[type] ?? DEPARTMENT_STYLES.utility;
}

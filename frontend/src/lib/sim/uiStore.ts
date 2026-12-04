/** UI state of the 3D simulation view (camera, selection, overlays). */

import { createStore } from "@/lib/sim/store";
import type { DeliveryPriority } from "@/types/simulation";

export type CameraMode = "orbit" | "track" | "follow" | "pov" | "top";

export interface UiState {
  cameraMode: CameraMode;
  /** room the user is inspecting (click in 3D / map / selector) */
  selectedRoomId: string | null;
  hoveredRoomId: string | null;
  mapExpanded: boolean;
  showLabels: boolean;
  cutaway: boolean;
  showSafety: boolean;
  /** monotonically increasing request to re-frame the camera */
  cameraNonce: number;
  /** delivery priority used for the next destination / queued task */
  priority: DeliveryPriority;
  showSensor: boolean;
  showPredictions: boolean;
  showDetections: boolean;
  showMap: boolean;
  quality: GraphicsQuality;
}

export type GraphicsQuality = "auto" | "low" | "medium" | "high" | "ultra";

export interface QualityPreset {
  dpr: [number, number];
  shadows: boolean;
  shadowMapSize: number;
  antialias: boolean;
}

export const QUALITY_PRESETS: Record<Exclude<GraphicsQuality, "auto">, QualityPreset> = {
  low: { dpr: [0.75, 1], shadows: false, shadowMapSize: 1024, antialias: false },
  medium: { dpr: [1, 1.25], shadows: true, shadowMapSize: 2048, antialias: false },
  high: { dpr: [1, 1.5], shadows: true, shadowMapSize: 4096, antialias: true },
  ultra: { dpr: [1, 2], shadows: true, shadowMapSize: 4096, antialias: true },
};

function initialQuality(): GraphicsQuality {
  try {
    const saved = typeof window !== "undefined" ? window.localStorage.getItem("mednav.quality") : null;
    if (saved && ["auto", "low", "medium", "high", "ultra"].includes(saved)) return saved as GraphicsQuality;
  } catch {
    /* storage unavailable */
  }
  return "auto";
}

export function setQuality(quality: GraphicsQuality): void {
  uiStore.set({ quality });
  try {
    window.localStorage.setItem("mednav.quality", quality);
  } catch {
    /* storage unavailable */
  }
}

export const uiStore = createStore<UiState>({
  cameraMode: "orbit",
  selectedRoomId: null,
  hoveredRoomId: null,
  mapExpanded: true,
  showLabels: true,
  cutaway: false,
  showSafety: true,
  cameraNonce: 0,
  priority: "normal",
  showSensor: true,
  showPredictions: true,
  showDetections: true,
  showMap: true,
  quality: initialQuality(),
});

/** Rendering statistics, written ~2x per second by the scene (outside React rendering). */
export const renderStats = { fps: 0, frameMs: 0, dpr: 1, drawCalls: 0, triangles: 0 };

export const CAMERA_MODES: { id: CameraMode; label: string; hint: string }[] = [
  { id: "orbit", label: "Orbit", hint: "Free orbit: drag to rotate, right-drag to pan, scroll to zoom" },
  { id: "track", label: "Track", hint: "Orbit around the robot while it moves" },
  { id: "follow", label: "Follow", hint: "Third-person camera behind the robot" },
  { id: "pov", label: "Robot view", hint: "First-person view from the robot's sensor mast" },
  { id: "top", label: "Top", hint: "Top-down plan view" },
];

/**
 * Camera-based perception client. The 3D scene renders the robot's front camera
 * into an off-screen target a few times per second; the JPEG frame goes to the
 * backend YOLO service together with the projected ground-truth boxes of people
 * the robot can actually see (for precision/recall). This is kept separate from
 * the simulator's ground-truth perception, which the planners use.
 */

import { API_BASE_URL } from "@/lib/api/client";
import { createStore } from "@/lib/sim/store";
import type { VisionDetection } from "@/types/simulation";

export interface GroundTruthBox {
  id: string;
  label: string;
  box: [number, number, number, number];
}

export interface VisionState {
  status: "off" | "starting" | "running" | "unavailable";
  message: string | null;
  frameUrl: string | null;
  width: number;
  height: number;
  detections: VisionDetection[];
  groundTruth: GroundTruthBox[];
  latencyMs: number | null;
  model: string | null;
  frames: number;
}

export const visionStore = createStore<VisionState>({
  status: "off",
  message: null,
  frameUrl: null,
  width: 640,
  height: 360,
  detections: [],
  groundTruth: [],
  latencyMs: null,
  model: null,
  frames: 0,
});

let inFlight = false;

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

let lastFailure = 0;

/** False while the detector is busy, or for 5 s after it reported being unavailable. */
export function readyForFrame(now: number = Date.now()): boolean {
  return !inFlight && !(visionStore.get().status === "unavailable" && now - lastFailure < 5000);
}

export async function sendFrame(blob: Blob, width: number, height: number, groundTruth: GroundTruthBox[]): Promise<void> {
  if (!readyForFrame()) return; // never queue frames: drop while the detector is busy
  inFlight = true;
  try {
    const image = await blobToDataUrl(blob);
    const response = await fetch(`${API_BASE_URL}/api/perception/detect`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image, ground_truth: groundTruth }),
    });
    const body = await response.json();
    if (!response.ok) {
      const detail = body?.error?.message ?? (typeof body?.detail === "string" ? body.detail : null);
      lastFailure = Date.now();
      visionStore.set({ status: "unavailable", message: detail ?? `HTTP ${response.status}` });
      return;
    }
    const previous = visionStore.get().frameUrl;
    if (previous) URL.revokeObjectURL(previous);
    visionStore.set((s) => ({
      status: "running",
      message: null,
      frameUrl: URL.createObjectURL(blob),
      width,
      height,
      detections: body.detections,
      groundTruth,
      latencyMs: body.latency_ms,
      model: body.model,
      frames: s.frames + 1,
    }));
  } catch {
    lastFailure = Date.now();
    visionStore.set({ status: "unavailable", message: "Perception service not reachable" });
  } finally {
    inFlight = false;
  }
}

/**
 * Interpolated state for the frame being rendered. Written once per frame by
 * `FrameSampler` (render priority -1) and read by every animated 3D object and
 * the minimap, so all views show exactly the same instant.
 */

import type { PedestrianPose, Pose } from "@/lib/sim/interpolation";
import { interpolatePedestrians, interpolateRobot } from "@/lib/sim/interpolation";
import { snapshotBuffer } from "@/lib/sim/simulationClient";
import type { SimulationSnapshot } from "@/types/simulation";

export interface LiveFrame {
  ready: boolean;
  robot: Pose;
  pedestrians: Map<string, PedestrianPose>;
  snapshot: SimulationSnapshot | null;
}

export const liveFrame: LiveFrame = {
  ready: false,
  robot: { x: 0, y: 0, heading: 0, speed: 0 },
  pedestrians: new Map(),
  snapshot: null,
};

export function sampleLiveFrame(now: number): LiveFrame {
  const sample = snapshotBuffer.sample(now);
  if (!sample) return liveFrame;
  liveFrame.robot = interpolateRobot(sample.a, sample.b, sample.t);
  liveFrame.pedestrians = new Map(interpolatePedestrians(sample.a, sample.b, sample.t).map((p) => [p.id, p]));
  liveFrame.snapshot = sample.b;
  liveFrame.ready = true;
  return liveFrame;
}

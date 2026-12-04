/**
 * Snapshot buffer + interpolation.
 *
 * The backend streams snapshots at 20 Hz. The renderer runs at display rate, so
 * it draws the world slightly in the past (one tick) and interpolates between the
 * two snapshots that bracket that render time. Motion therefore stays smooth and
 * always lies on what the simulation actually computed.
 */

import { lerp, lerpAngle } from "@/lib/sim/coords";
import type { PedestrianSnapshot, SimulationSnapshot } from "@/types/simulation";

export interface TimedSnapshot {
  receivedAt: number;
  snapshot: SimulationSnapshot;
}

export interface Pose {
  x: number;
  y: number;
  heading: number;
  speed: number;
}

export class SnapshotBuffer {
  private frames: TimedSnapshot[] = [];

  constructor(
    private readonly capacity = 6,
    readonly delayMs = 60,
  ) {}

  push(snapshot: SimulationSnapshot, receivedAt: number): void {
    const last = this.frames[this.frames.length - 1];
    if (last && snapshot.tick < last.snapshot.tick) {
      this.frames = []; // simulation was reset
    }
    this.frames.push({ receivedAt, snapshot });
    if (this.frames.length > this.capacity) this.frames.shift();
  }

  clear(): void {
    this.frames = [];
  }

  get latest(): SimulationSnapshot | null {
    return this.frames.length ? this.frames[this.frames.length - 1]!.snapshot : null;
  }

  /** The two frames around `now - delay` and the blend factor between them. */
  sample(now: number): { a: SimulationSnapshot; b: SimulationSnapshot; t: number } | null {
    const frames = this.frames;
    if (!frames.length) return null;
    if (frames.length === 1) return { a: frames[0]!.snapshot, b: frames[0]!.snapshot, t: 1 };
    const renderTime = now - this.delayMs;
    for (let i = frames.length - 1; i > 0; i -= 1) {
      const prev = frames[i - 1]!;
      const next = frames[i]!;
      if (renderTime >= prev.receivedAt) {
        const span = Math.max(1, next.receivedAt - prev.receivedAt);
        const t = Math.min(1, Math.max(0, (renderTime - prev.receivedAt) / span));
        return { a: prev.snapshot, b: next.snapshot, t };
      }
    }
    return { a: frames[0]!.snapshot, b: frames[0]!.snapshot, t: 1 };
  }
}

export function interpolateRobot(a: SimulationSnapshot, b: SimulationSnapshot, t: number): Pose {
  return {
    x: lerp(a.robot.x, b.robot.x, t),
    y: lerp(a.robot.y, b.robot.y, t),
    heading: lerpAngle(a.robot.heading, b.robot.heading, t),
    speed: lerp(a.robot.speed, b.robot.speed, t),
  };
}

export interface PedestrianPose extends Pose {
  id: string;
  role: PedestrianSnapshot["role"];
  appearance: number;
  radius: number;
}

/** Interpolated pedestrians; new ones appear at their position, removed ones vanish. */
export function interpolatePedestrians(a: SimulationSnapshot, b: SimulationSnapshot, t: number): PedestrianPose[] {
  const previous = new Map(a.pedestrians.map((p) => [p.id, p]));
  return b.pedestrians.map((next) => {
    const prev = previous.get(next.id) ?? next;
    return {
      id: next.id,
      role: next.role,
      appearance: next.appearance,
      radius: next.radius,
      x: lerp(prev.x, next.x, t),
      y: lerp(prev.y, next.y, t),
      heading: lerpAngle(prev.heading, next.heading, t),
      speed: lerp(prev.speed, next.speed, t),
    };
  });
}

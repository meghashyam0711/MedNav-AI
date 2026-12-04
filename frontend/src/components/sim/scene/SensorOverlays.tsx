"use client";

import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { BufferAttribute, BufferGeometry, LineBasicMaterial, LineSegments } from "three";

import { worldToScene, type WorldFrame } from "@/lib/sim/coords";
import { liveFrame } from "@/lib/sim/liveFrame";

/** hit kind -> colour (none, wall, furniture, obstacle, human) */
const HIT_RGB: [number, number, number][] = [
  [0.55, 0.62, 0.55],
  [0.55, 0.62, 0.55],
  [0.6, 0.55, 0.45],
  [0.78, 0.55, 0.38],
  [0.71, 0.33, 0.24],
];
const MAX_RAYS = 361;
const MAX_PRED_SEGMENTS = 60 * 12;

/**
 * Lidar rays exactly as measured by the backend sensor (origin, angles, ranges, hit kinds).
 * One LineSegments object; positions/colours are rewritten in place each frame (no React state).
 */
export function SensorFan({ frame }: { frame: WorldFrame }) {
  const lines = useMemo(() => {
    const g = new BufferGeometry();
    g.setAttribute("position", new BufferAttribute(new Float32Array(MAX_RAYS * 6), 3));
    g.setAttribute("color", new BufferAttribute(new Float32Array(MAX_RAYS * 6), 3));
    g.setDrawRange(0, 0);
    const m = new LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.55, depthWrite: false });
    const ls = new LineSegments(g, m);
    ls.layers.set(1); // overlay: not seen by the robot camera
    return ls;
  }, []);
  useEffect(() => () => {
    lines.geometry.dispose();
    (lines.material as LineBasicMaterial).dispose();
  }, [lines]);

  useFrame(() => {
    const sensor = liveFrame.snapshot?.sensor;
    const g = lines.geometry;
    if (!sensor || !sensor.ranges.length) {
      g.setDrawRange(0, 0);
      return;
    }
    const pos = g.getAttribute("position") as BufferAttribute;
    const col = g.getAttribute("color") as BufferAttribute;
    const n = Math.min(MAX_RAYS, sensor.ranges.length);
    const [ox, , oz] = worldToScene(frame, sensor.origin.x, sensor.origin.y, 0.45);
    for (let i = 0; i < n; i++) {
      const a = sensor.heading + sensor.angle_min + i * sensor.angle_step;
      const r = sensor.ranges[i]!;
      const [ex, , ez] = worldToScene(frame, sensor.origin.x + Math.cos(a) * r, sensor.origin.y + Math.sin(a) * r, 0.45);
      pos.setXYZ(2 * i, ox, 0.45, oz);
      pos.setXYZ(2 * i + 1, ex, 0.45, ez);
      const kind = Number(sensor.hits[i] ?? 0);
      const [cr, cg, cb] = HIT_RGB[kind] ?? HIT_RGB[0]!;
      const fade = kind === 0 ? 0.35 : 1;
      col.setXYZ(2 * i, cr * fade, cg * fade, cb * fade);
      col.setXYZ(2 * i + 1, cr, cg, cb);
    }
    pos.needsUpdate = true;
    col.needsUpdate = true;
    g.setDrawRange(0, n * 2);
    g.computeBoundingSphere();
  });
  return <primitive object={lines} />;
}

/** Predicted pedestrian trajectories (current predictor: constant velocity, Kalman or LSTM). */
export function PredictedPaths({ frame }: { frame: WorldFrame }) {
  const lines = useMemo(() => {
    const g = new BufferGeometry();
    g.setAttribute("position", new BufferAttribute(new Float32Array(MAX_PRED_SEGMENTS * 6), 3));
    g.setDrawRange(0, 0);
    const ls = new LineSegments(g, new LineBasicMaterial({ color: "#7d6aa8", transparent: true, opacity: 0.85 }));
    ls.layers.set(1);
    return ls;
  }, []);
  useEffect(() => () => {
    lines.geometry.dispose();
    (lines.material as LineBasicMaterial).dispose();
  }, [lines]);

  useFrame(() => {
    const preds = liveFrame.snapshot?.predictions ?? [];
    const g = lines.geometry;
    const pos = g.getAttribute("position") as BufferAttribute;
    let k = 0;
    for (const p of preds) {
      const person = liveFrame.pedestrians.get(p.human_id);
      let prev = person ? { x: person.x, y: person.y } : p.points[0];
      if (!prev) continue;
      for (const q of p.points) {
        if (k >= MAX_PRED_SEGMENTS) break;
        const [ax, , az] = worldToScene(frame, prev.x, prev.y, 0.08);
        const [bx, , bz] = worldToScene(frame, q.x, q.y, 0.08);
        pos.setXYZ(2 * k, ax, 0.08, az);
        pos.setXYZ(2 * k + 1, bx, 0.08, bz);
        prev = q;
        k++;
      }
    }
    pos.needsUpdate = true;
    g.setDrawRange(0, k * 2);
    g.computeBoundingSphere();
  });
  return <primitive object={lines} />;
}

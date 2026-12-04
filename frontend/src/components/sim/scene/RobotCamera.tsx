"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { PerspectiveCamera, Vector3, WebGLRenderTarget } from "three";

import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { worldToCell, worldToScene, type WorldFrame } from "@/lib/sim/coords";
import { liveFrame } from "@/lib/sim/liveFrame";
import { type GroundTruthBox, readyForFrame, sendFrame } from "@/lib/sim/vision";

const W = 640;
const H = 360;
const PERIOD_MS = 250; // 4 Hz; frames are dropped while the detector is busy

/**
 * The robot's forward camera (mast height 1.1 m, 70 deg vertical FOV). Renders the
 * scene (layer 0 only: overlays such as lidar rays live on layer 1) into an
 * off-screen target, reads the pixels, encodes JPEG and sends it to the YOLO service.
 */
export function RobotCamera({ frame, environment }: { frame: WorldFrame; environment: EnvironmentModel }) {
  const gl = useThree((s) => s.gl);
  const scene = useThree((s) => s.scene);
  const mainCamera = useThree((s) => s.camera);
  const last = useRef(0);
  const { camera, target, canvas, pixels } = useMemo(() => {
    const cam = new PerspectiveCamera(70, W / H, 0.1, 60);
    cam.layers.set(0);
    const c = typeof document !== "undefined" ? document.createElement("canvas") : null;
    if (c) {
      c.width = W;
      c.height = H;
    }
    return { camera: cam, target: new WebGLRenderTarget(W, H), canvas: c, pixels: new Uint8Array(W * H * 4) };
  }, []);
  useEffect(() => {
    mainCamera.layers.enable(1); // the user's view still shows the overlays
    return () => target.dispose();
  }, [mainCamera, target]);

  useFrame(() => {
    const now = performance.now();
    // skip the off-screen render + readback entirely while the detector cannot take a frame
    if (!liveFrame.ready || !canvas || now - last.current < PERIOD_MS || !readyForFrame()) return;
    last.current = now;
    const { robot } = liveFrame;
    const [x, , z] = worldToScene(frame, robot.x, robot.y);
    const fx = Math.cos(robot.heading);
    const fz = Math.sin(robot.heading);
    camera.position.set(x + fx * 0.42, 1.1, z + fz * 0.42);
    camera.lookAt(x + fx * 6, 0.9, z + fz * 6);
    camera.updateMatrixWorld();

    const previous = gl.getRenderTarget();
    gl.setRenderTarget(target);
    gl.render(scene, camera);
    gl.readRenderTargetPixels(target, 0, 0, W, H, pixels);
    gl.setRenderTarget(previous);

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const image = ctx.createImageData(W, H);
    for (let row = 0; row < H; row++) {
      // WebGL rows are bottom-up
      image.data.set(pixels.subarray((H - 1 - row) * W * 4, (H - row) * W * 4), row * W * 4);
    }
    ctx.putImageData(image, 0, 0);
    const truth = groundTruth(frame, camera, environment);
    canvas.toBlob((blob) => blob && void sendFrame(blob, W, H, truth), "image/jpeg", 0.85);
  });
  return null;
}

const v = new Vector3();

/** True when no wall cell lies on the straight line between the camera and the person (2D grid test). */
function lineOfSight(env: EnvironmentModel, frame: WorldFrame, ax: number, ay: number, bx: number, by: number): boolean {
  const d = Math.hypot(bx - ax, by - ay);
  const steps = Math.ceil(d / (frame.cellSize * 0.5));
  for (let i = 1; i < steps; i++) {
    const t = i / steps;
    const { cx, cy } = worldToCell(frame, ax + (bx - ax) * t, ay + (by - ay) * t);
    if (env.inBounds(cx, cy) && env.legendFor(env.charAt(cx, cy)).kind === "wall") return false;
  }
  return true;
}

/**
 * Image-space boxes of every person inside the camera frustum, within 20 m and not
 * hidden behind a wall (for precision / recall). Furniture occlusion is not modelled.
 */
function groundTruth(frame: WorldFrame, camera: PerspectiveCamera, env: EnvironmentModel): GroundTruthBox[] {
  const { x: rx, y: ry } = liveFrame.robot;
  const out: GroundTruthBox[] = [];
  for (const [id, p] of liveFrame.pedestrians) {
    if (Math.hypot(p.x - rx, p.y - ry) > 20 || !lineOfSight(env, frame, rx, ry, p.x, p.y)) continue;
    const height = p.role === "child" ? 1.18 : 1.78; // top of the head of the procedural figures (Humans.tsx)
    const [px, , pz] = worldToScene(frame, p.x, p.y);
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity, ok = true;
    for (const [dx, dz] of [[-p.radius, 0], [p.radius, 0], [0, -p.radius], [0, p.radius]] as const) {
      for (const y of [0, height]) {
        v.set(px + dx, y, pz + dz).project(camera);
        if (v.z > 1 || v.z < -1) ok = false;
        const sx = (v.x * 0.5 + 0.5) * W;
        const sy = (-v.y * 0.5 + 0.5) * H;
        minX = Math.min(minX, sx); maxX = Math.max(maxX, sx); minY = Math.min(minY, sy); maxY = Math.max(maxY, sy);
      }
    }
    if (!ok) continue;
    const box: [number, number, number, number] = [Math.max(0, minX), Math.max(0, minY), Math.min(W, maxX), Math.min(H, maxY)];
    const area = (box[2] - box[0]) * (box[3] - box[1]);
    if (area < 120 || box[2] <= box[0] || box[3] <= box[1]) continue; // off-screen or tiny
    out.push({ id, label: "person", box });
  }
  return out;
}

/**
 * The single coordinate contract shared by the 3D scene, the 2D minimap and the
 * backend.
 *
 *   grid cell (cx, cy)  ->  world metres (x, y)      x = (cx + 0.5) * cell, x east, y south
 *   world (x, y)        ->  scene (X, Y, Z)          X = x - ox, Y = height, Z = y - oz
 *   world (x, y)        ->  minimap pixels (px, py)  px = x * scale + left, py = y * scale + top
 *
 * The scene is centred on the building (ox, oz = half the grid size) so orbiting
 * and shadow cameras behave. Heading theta (0 = east, + towards south) maps to a
 * Three.js Y rotation of -theta for models whose forward axis is +X.
 */

import type { GridInfo } from "@/types/environment";

export interface WorldFrame {
  cellSize: number;
  widthM: number;
  heightM: number;
  originX: number;
  originZ: number;
}

export function createWorldFrame(grid: Pick<GridInfo, "width" | "height" | "cell_size_m">): WorldFrame {
  const widthM = grid.width * grid.cell_size_m;
  const heightM = grid.height * grid.cell_size_m;
  return { cellSize: grid.cell_size_m, widthM, heightM, originX: widthM / 2, originZ: heightM / 2 };
}

export function cellToWorld(frame: WorldFrame, cx: number, cy: number): { x: number; y: number } {
  return { x: (cx + 0.5) * frame.cellSize, y: (cy + 0.5) * frame.cellSize };
}

export function worldToCell(frame: WorldFrame, x: number, y: number): { cx: number; cy: number } {
  return { cx: Math.floor(x / frame.cellSize), cy: Math.floor(y / frame.cellSize) };
}

/** Cell-edge coordinate (not centre): cell index `c` starts at c * cellSize. */
export function edge(frame: WorldFrame, c: number): number {
  return c * frame.cellSize;
}

export function worldToScene(frame: WorldFrame, x: number, y: number, height = 0): [number, number, number] {
  return [x - frame.originX, height, y - frame.originZ];
}

export function sceneToWorld(frame: WorldFrame, sx: number, sz: number): { x: number; y: number } {
  return { x: sx + frame.originX, y: sz + frame.originZ };
}

export function headingToRotationY(heading: number): number {
  return -heading;
}

export function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/** Shortest-path angular interpolation. */
export function lerpAngle(a: number, b: number, t: number): number {
  let delta = (b - a) % (Math.PI * 2);
  if (delta > Math.PI) delta -= Math.PI * 2;
  if (delta < -Math.PI) delta += Math.PI * 2;
  return a + delta * t;
}

export interface MinimapTransform {
  scale: number;
  left: number;
  top: number;
}

/** Fit the world into a minimap canvas, preserving aspect ratio. */
export function fitMinimap(frame: WorldFrame, width: number, height: number, padding = 6): MinimapTransform {
  const scale = Math.min((width - padding * 2) / frame.widthM, (height - padding * 2) / frame.heightM);
  return {
    scale,
    left: (width - frame.widthM * scale) / 2,
    top: (height - frame.heightM * scale) / 2,
  };
}

export function worldToMinimap(t: MinimapTransform, x: number, y: number): { px: number; py: number } {
  return { px: t.left + x * t.scale, py: t.top + y * t.scale };
}

export function minimapToWorld(t: MinimapTransform, px: number, py: number): { x: number; y: number } {
  return { x: (px - t.left) / t.scale, y: (py - t.top) / t.scale };
}

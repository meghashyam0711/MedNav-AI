import { describe, expect, it } from "vitest";

import {
  cellToWorld,
  createWorldFrame,
  fitMinimap,
  headingToRotationY,
  lerpAngle,
  minimapToWorld,
  sceneToWorld,
  worldToCell,
  worldToMinimap,
  worldToScene,
} from "@/lib/sim/coords";

const frame = createWorldFrame({ width: 208, height: 112, cell_size_m: 0.4 });

describe("shared coordinate system", () => {
  it("maps cells to world centres and back", () => {
    const world = cellToWorld(frame, 10, 20);
    expect(world.x).toBeCloseTo(4.2, 9);
    expect(world.y).toBeCloseTo(8.2, 9);
    expect(worldToCell(frame, world.x, world.y)).toEqual({ cx: 10, cy: 20 });
  });

  it("centres the scene on the building and round-trips", () => {
    expect(worldToScene(frame, frame.widthM / 2, frame.heightM / 2)).toEqual([0, 0, 0]);
    const [sx, sy, sz] = worldToScene(frame, 12.5, 30.25, 1.1);
    expect(sy).toBe(1.1);
    const back = sceneToWorld(frame, sx, sz);
    expect(back.x).toBeCloseTo(12.5, 9);
    expect(back.y).toBeCloseTo(30.25, 9);
  });

  it("world south (+y) is scene +Z, world east (+x) is scene +X", () => {
    const origin = worldToScene(frame, 10, 10);
    const east = worldToScene(frame, 11, 10);
    const south = worldToScene(frame, 10, 11);
    expect(east[0] - origin[0]).toBe(1);
    expect(south[2] - origin[2]).toBe(1);
  });

  it("heading rotation points a +X model along the world heading", () => {
    for (const heading of [0, Math.PI / 2, Math.PI, -Math.PI / 2, 0.7]) {
      const r = headingToRotationY(heading);
      // Three.js Y rotation of the +X axis: (cos r, 0, -sin r)
      const forward = { x: Math.cos(r), z: -Math.sin(r) };
      expect(forward.x).toBeCloseTo(Math.cos(heading), 9);
      expect(forward.z).toBeCloseTo(Math.sin(heading), 9);
    }
  });

  it("fits the minimap and inverts it exactly", () => {
    const t = fitMinimap(frame, 340, 183, 4);
    expect(frame.widthM * t.scale).toBeLessThanOrEqual(332 + 1e-6);
    const p = worldToMinimap(t, 40, 20);
    const w = minimapToWorld(t, p.px, p.py);
    expect(w.x).toBeCloseTo(40, 9);
    expect(w.y).toBeCloseTo(20, 9);
  });

  it("interpolates angles along the short way round", () => {
    expect(lerpAngle(Math.PI - 0.1, -Math.PI + 0.1, 0.5)).toBeCloseTo(Math.PI, 6);
    expect(lerpAngle(0, 1, 0.25)).toBeCloseTo(0.25, 9);
  });
});

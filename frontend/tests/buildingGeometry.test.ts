import { Box3, Vector3 } from "three";
import { describe, expect, it } from "vitest";

import { buildBuildingModel } from "@/lib/building/buildingModel";
import { buildBuildingGeometry, facingYaw } from "@/lib/three/buildingGeometry";
import { knownAssets } from "@/lib/three/furnitureAssets";

import { loadMapFixture } from "./helpers/fixture";

const map = loadMapFixture("general_hospital");
const model = buildBuildingModel(map);
const geometry = buildBuildingGeometry(model);

describe("buildBuildingGeometry", () => {
  it("produces every layer as real 3D geometry", () => {
    for (const layer of [geometry.ground, geometry.walls, geometry.furniture, geometry.ceiling]) {
      expect(layer.size).toBeGreaterThan(0);
      for (const g of layer.values()) expect(g.getAttribute("position").count).toBeGreaterThan(0);
    }
  });

  it("merges static scenery into a small number of draw calls", () => {
    const drawCalls = geometry.ground.size + geometry.walls.size + geometry.furniture.size;
    // one mesh per (material, 24 m chunk): a few hundred draw calls in the overview, but
    // close-up cameras (robot view, follow) frustum-cull most chunks
    expect(drawCalls).toBeLessThan(400);
    expect([...geometry.walls.keys()].every((k) => k.includes("@"))).toBe(true);
    expect(geometry.stats.furniture).toBe(model.furniture.length);
  });

  it("builds windows, doors and trees", () => {
    expect(geometry.stats.windows).toBeGreaterThan(30);
    expect(geometry.stats.doors).toBe(model.doors.length);
    expect(geometry.stats.trees).toBeGreaterThan(5);
  });

  it("keeps walls inside the building footprint and at the configured height", () => {
    const box = new Box3();
    for (const g of geometry.walls.values()) {
      g.computeBoundingBox();
      box.union(g.boundingBox!);
    }
    const size = box.getSize(new Vector3());
    const H = model.architecture.wall_height_m;
    expect(box.max.y).toBeLessThanOrEqual(H + 0.25); // canopies sit just below the parapet
    expect(box.min.y).toBeGreaterThanOrEqual(-1e-6);
    expect(size.x).toBeLessThanOrEqual(model.frame.widthM + 2.5);
    expect(size.z).toBeLessThanOrEqual(model.frame.heightM + 2.5);
  });

  it("has a procedural model for every asset used by the layout", () => {
    const used = new Set(model.furniture.map((f) => f.asset));
    const known = new Set(knownAssets());
    for (const asset of used) expect(known.has(asset), asset).toBe(true);
  });

  it("rotates assets so their front faces the configured direction", () => {
    const front = (facing: "north" | "south" | "east" | "west") => {
      const r = facingYaw(facing);
      return { x: Math.sin(r), z: Math.cos(r) }; // local +Z after a Y rotation
    };
    expect(front("south").z).toBeCloseTo(1);
    expect(front("north").z).toBeCloseTo(-1);
    expect(front("east").x).toBeCloseTo(1);
    expect(front("west").x).toBeCloseTo(-1);
  });
});

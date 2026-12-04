import { describe, expect, it } from "vitest";

import { buildBuildingModel } from "@/lib/building/buildingModel";

import { loadMapFixture } from "./helpers/fixture";

const map = loadMapFixture("general_hospital");
const model = buildBuildingModel(map);
const cell = map.grid.cell_size_m;

describe("buildBuildingModel (reconstructed hospital)", () => {
  it("uses the shared world frame and the configured architecture", () => {
    expect(model.frame.widthM).toBeCloseTo(map.grid.width * cell, 6);
    expect(model.frame.heightM).toBeCloseTo(map.grid.height * cell, 6);
    expect(model.architecture.wall_height_m).toBe(map.architecture?.wall_height_m);
    expect(model.walls.every((w) => w.thickness <= cell)).toBe(true);
  });

  it("covers every wall cell of the grid with a wall segment", () => {
    const covers = (cx: number, cy: number) => {
      const x = (cx + 0.5) * cell;
      const y = (cy + 0.5) * cell;
      return model.walls.some((w) =>
        w.axis === "x"
          ? Math.abs(w.across - y) < 1e-6 && x >= w.start - 1e-6 && x <= w.end + 1e-6
          : w.axis === "y"
            ? Math.abs(w.across - x) < 1e-6 && y >= w.start - 1e-6 && y <= w.end + 1e-6
            : Math.abs(w.across - y) < 1e-6 && Math.abs((w.start + w.end) / 2 - x) < 1e-6,
      );
    };
    map.rows.forEach((row, cy) => {
      for (let cx = 0; cx < row.length; cx += 1) {
        if (row.charAt(cx) === "#") expect(covers(cx, cy), `wall cell ${cx},${cy}`).toBe(true);
      }
    });
  });

  it("marks envelope and courtyard walls as exterior (window walls)", () => {
    const exterior = model.walls.filter((w) => w.exterior);
    expect(exterior.length).toBeGreaterThan(20);
    expect(exterior.length).toBeLessThan(model.walls.length);
  });

  it("finds handrail sides along corridors", () => {
    expect(model.walls.some((w) => w.corridorBefore || w.corridorAfter)).toBe(true);
  });

  it("derives every door, with wide openings and exterior entrances", () => {
    const expected = map.rooms.reduce((n, r) => n + r.doors.length, 0);
    expect(model.doors).toHaveLength(expected);
    expect(model.doors.some((d) => d.isOpening)).toBe(true);
    expect(model.doors.filter((d) => d.kind === "exterior").length).toBeGreaterThanOrEqual(5);
    for (const door of model.doors) {
      expect(Math.abs(door.inward.x) + Math.abs(door.inward.y)).toBe(1);
    }
  });

  it("creates one floor patch per room and corridor", () => {
    expect(model.floors).toHaveLength(map.rooms.length + map.corridors.length);
  });

  it("footprint runs cover exactly the non-void cells", () => {
    const area = model.footprintRuns.reduce((sum, r) => sum + r.w * r.h, 0);
    const cells = map.rows.reduce((n, row) => n + [...row].filter((c) => c !== "X").length, 0);
    expect(area).toBeCloseTo(cells * cell * cell, 3);
  });

  it("places furniture from configured assets and labels departments", () => {
    const withAsset = map.obstacles.filter((o) => o.source === "config" && o.asset).length;
    expect(model.furniture).toHaveLength(withAsset);
    expect(model.furniture.some((f) => f.asset === "mri_scanner")).toBe(true);
    const names = model.departments.map((d) => d.name);
    expect(names).toEqual(expect.arrayContaining(["Emergency Department", "Radiology Department", "Labs Department"]));
  });

  it("passes outdoor areas (courtyards, plaza) through", () => {
    expect(model.outdoor.filter((a) => a.kind === "courtyard")).toHaveLength(2);
  });
});

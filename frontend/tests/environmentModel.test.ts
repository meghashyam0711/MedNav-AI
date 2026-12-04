import { describe, expect, it } from "vitest";

import { EnvironmentModel } from "@/lib/map/environmentModel";

import { loadMapFixture } from "./helpers/fixture";

const payload = loadMapFixture();
const model = new EnvironmentModel(payload);

describe("EnvironmentModel", () => {
  it("decodes the grid dimensions reported by the backend", () => {
    expect(model.width).toBe(40);
    expect(model.height).toBe(30);
    expect(model.payload.rows).toHaveLength(30);
    expect(model.rooms).toHaveLength(8);
    expect(model.corridors).toHaveLength(2);
  });

  it("maps every grid character to a legend entry", () => {
    for (const row of payload.rows) {
      for (const char of row) {
        expect(payload.legend[char]).toBeDefined();
      }
    }
  });

  it("resolves room, corridor and obstacle ownership per cell", () => {
    const corridorCell = model.cellAt(0, 13);
    expect(corridorCell?.kind).toBe("corridor");
    expect(corridorCell?.walkable).toBe(true);
    expect(corridorCell?.corridor?.id).toBe("corr_main_h");

    const wall = model.cellAt(0, 0);
    expect(wall?.kind).toBe("wall");
    expect(wall?.walkable).toBe(false);
    expect(wall?.room?.id).toBe("ed_main");

    const floor = model.cellAt(6, 6);
    expect(floor?.kind).toBe("room");
    expect(floor?.walkable).toBe(true);
    expect(floor?.room?.name).toBe("Emergency Department");
  });

  it("reports doors as walkable cells that belong to their room", () => {
    const room = model.rooms.find((entry) => entry.id === "ed_main");
    expect(room?.doors.length).toBeGreaterThan(0);
    const door = room!.doors[0]!;
    for (let x = door.bounds.x; x < door.bounds.x + door.bounds.width; x += 1) {
      const cell = model.cellAt(x, door.bounds.y);
      expect(cell?.kind).toBe("door");
      expect(cell?.walkable).toBe(true);
      expect(cell?.room?.id).toBe("ed_main");
    }
  });

  it("marks configured obstacle cells as blocked", () => {
    const obstacle = model.configuredObstacles[0]!;
    const cell = model.cellAt(obstacle.bounds.x, obstacle.bounds.y);
    expect(cell?.kind).toBe("obstacle");
    expect(cell?.walkable).toBe(false);
    expect(cell?.obstacle?.id).toBe(obstacle.id);
  });

  it("converts cell indexes into world coordinates", () => {
    const cell = model.cellAt(4, 4);
    expect(cell?.worldX).toBeCloseTo(2.25, 5);
    expect(cell?.worldY).toBeCloseTo(2.25, 5);
  });

  it("returns null outside the grid", () => {
    expect(model.inBounds(-1, 0)).toBe(false);
    expect(model.cellAt(40, 0)).toBeNull();
    expect(model.roomAt(999, 999)).toBeNull();
    expect(model.roomById("does_not_exist")).toBeNull();
  });

  it("covers every cell exactly once when walking run-lengths", () => {
    let covered = 0;
    const perRow = new Map<number, number>();
    model.forEachRun({ x0: 0, y0: 0, x1: model.width - 1, y1: model.height - 1 }, (_char, _x, y, length) => {
      covered += length;
      perRow.set(y, (perRow.get(y) ?? 0) + length);
    });
    expect(covered).toBe(model.width * model.height);
    expect([...perRow.values()].every((value) => value === model.width)).toBe(true);
  });

  it("clips run-length traversal to the requested range", () => {
    let covered = 0;
    model.forEachRun({ x0: -5, y0: -5, x1: 4, y1: 2 }, (_char, _x, _y, length) => {
      covered += length;
    });
    expect(covered).toBe(5 * 3);
  });

  it("decodes the larger standard hospital layout as well", () => {
    const standard = new EnvironmentModel(loadMapFixture("standard_hospital"));
    expect(standard.width).toBe(80);
    expect(standard.height).toBe(60);
    expect(standard.rooms).toHaveLength(16);
    expect(standard.corridors.some((corridor) => corridor.kind === "secondary")).toBe(true);
    expect(Object.keys(standard.payload.legend)).toContain("~");
  });

  it("keeps walkable statistics consistent with the decoded grid", () => {
    let walkable = 0;
    for (const row of payload.rows) {
      for (const char of row) {
        if (payload.legend[char]!.walkable) walkable += 1;
      }
    }
    expect(walkable).toBe(payload.stats.walkable_cells);
    expect(payload.stats.walkable_cells + payload.stats.blocked_cells).toBe(
      payload.stats.total_cells,
    );
  });
});

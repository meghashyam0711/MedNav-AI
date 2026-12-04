/**
 * Turns a {@link BuildingModel} into merged Three.js geometry.
 *
 * Output layers (each: one BufferGeometry per material):
 *  - ground    : footprint slab, floors, site (courtyards, plaza, roads, trees)
 *  - walls     : walls, window glazing, doors, handrails
 *  - furniture : procedural furniture and medical equipment
 *  - ceiling   : ceiling panels and light fittings (shown in first-person views)
 *
 * All positions use the shared scene transform from `lib/sim/coords`.
 */

import type { BufferGeometry } from "three";

import type { BuildingModel, DoorOpening, WallSegment } from "@/lib/building/buildingModel";
import { worldToScene } from "@/lib/sim/coords";
import { buildAsset } from "@/lib/three/furnitureAssets";
import { PartBuilder } from "@/lib/three/partBuilder";
import type { Facing } from "@/types/environment";

export interface BuildingGeometry {
  /** footprint slab, floors and the site (also the picking surface) */
  ground: Map<string, BufferGeometry>;
  /** walls, windows and doors (scaled down in cutaway mode) */
  walls: Map<string, BufferGeometry>;
  furniture: Map<string, BufferGeometry>;
  ceiling: Map<string, BufferGeometry>;
  stats: { walls: number; doors: number; windows: number; furniture: number; trees: number };
}

const FLOOR_Y = { slab: 0.0, outdoor: 0.002, corridor_main: 0.004, corridor_secondary: 0.005, room: 0.006 };

export function buildBuildingGeometry(model: BuildingModel): BuildingGeometry {
  const stats = { walls: 0, doors: 0, windows: 0, furniture: 0, trees: 0 };
  const ground = new PartBuilder();
  addSite(ground, model, stats);
  addFloors(ground, model);
  const walls = new PartBuilder();
  for (const wall of model.walls) {
    addWall(walls, model, wall, stats);
  }
  for (const door of model.doors) {
    addDoor(walls, model, door);
    stats.doors += 1;
  }

  const furniture = new PartBuilder();
  for (const item of model.furniture) {
    const facing = item.facing;
    const alongX = facing === "north" || facing === "south";
    const L = alongX ? item.sizeX : item.sizeY;
    const D = alongX ? item.sizeY : item.sizeX;
    const [x, , z] = worldToScene(model.frame, item.center.x, item.center.y);
    furniture.setPlacement({ x, y: 0, z, yaw: facingYaw(facing) });
    buildAsset(furniture, item.asset, L, D, model.architecture.wall_height_m);
    stats.furniture += 1;
  }

  const ceiling = new PartBuilder();
  addCeiling(ceiling, model);

  return {
    ground: ground.build(),
    walls: walls.build(),
    furniture: furniture.build(),
    ceiling: ceiling.build(),
    stats,
  };
}

/** Yaw that turns the asset's local +Z (front) towards the facing direction. */
export function facingYaw(facing: Facing): number {
  switch (facing) {
    case "south":
      return 0;
    case "north":
      return Math.PI;
    case "east":
      return Math.PI / 2;
    case "west":
      return -Math.PI / 2;
  }
}

// --------------------------------------------------------------------- site
function addSite(b: PartBuilder, model: BuildingModel, stats: BuildingGeometry["stats"]): void {
  const { frame } = model;
  // footprint slab under every non-void cell
  for (const run of model.footprintRuns) {
    const [x, , z] = worldToScene(frame, run.x + run.w / 2, run.y + run.h / 2);
    b.plane("footprint", [x, FLOOR_Y.slab, z], run.w, run.h);
  }
  for (const area of model.outdoor) {
    const { rect } = area;
    const [x, , z] = worldToScene(frame, rect.x + rect.w / 2, rect.y + rect.h / 2);
    const material =
      area.kind === "courtyard" ? "grass" : area.kind === "garden" ? "garden" : area.kind === "plaza" ? "paving" : "asphalt";
    b.plane(material, [x, FLOOR_Y.outdoor, z], rect.w, rect.h);
    if (area.kind === "road") {
      const horizontal = rect.w >= rect.h;
      const length = horizontal ? rect.w : rect.h;
      for (let s = 1.5; s < length - 1.5; s += 4) {
        const cx = horizontal ? rect.x + s : rect.x + rect.w / 2;
        const cy = horizontal ? rect.y + rect.h / 2 : rect.y + s;
        const [lx, , lz] = worldToScene(frame, cx, cy);
        b.plane("road_line", [lx, FLOOR_Y.outdoor + 0.001, lz], horizontal ? 2 : 0.12, horizontal ? 0.12 : 2);
      }
    }
    if (area.kind === "parking") {
      for (let s = 0; s < rect.h; s += 3.2) {
        const [lx, , lz] = worldToScene(frame, rect.x + rect.w / 2, rect.y + s);
        b.plane("road_line", [lx, FLOOR_Y.outdoor + 0.001, lz], rect.w * 0.7, 0.1);
      }
    }
    if (area.kind === "courtyard" || area.kind === "garden") {
      const spacing = area.kind === "courtyard" ? 4.2 : 5;
      for (let ty = rect.y + spacing / 2; ty < rect.y + rect.h - 1; ty += spacing) {
        for (let tx = rect.x + spacing / 2; tx < rect.x + rect.w - 1; tx += spacing) {
          const jitter = Math.sin(tx * 12.9898 + ty * 78.233) * 0.6;
          addTree(b, worldToScene(frame, tx + jitter, ty - jitter * 0.5), 0.8 + Math.abs(jitter) * 0.4);
          stats.trees += 1;
        }
      }
    }
    if (area.kind === "plaza") {
      // planters with trees along the plaza edge
      for (let tx = rect.x + 3; tx < rect.x + rect.w - 2; tx += 7) {
        addTree(b, worldToScene(frame, tx, rect.y + 1.2), 0.9);
        stats.trees += 1;
      }
    }
  }
}

function addTree(b: PartBuilder, at: [number, number, number], scale: number): void {
  const [x, , z] = at;
  b.cylinder("trunk", [x, 1.0 * scale, z], 0.12 * scale, 2.0 * scale, undefined, true);
  b.sphere("foliage", [x, 2.6 * scale, z], [1.3 * scale, 1.1 * scale, 1.3 * scale], true);
  b.sphere("foliage_light", [x + 0.5 * scale, 3.1 * scale, z - 0.3 * scale], 0.8 * scale, true);
}

// ------------------------------------------------------------------- floors
function addFloors(b: PartBuilder, model: BuildingModel): void {
  const { frame } = model;
  for (const floor of model.floors) {
    const { rect } = floor;
    const [x, , z] = worldToScene(frame, rect.x + rect.w / 2, rect.y + rect.h / 2);
    if (floor.kind === "room") {
      b.plane(`floor_${floor.subtype}`, [x, FLOOR_Y.room, z], rect.w, rect.h);
    } else {
      const key = floor.subtype === "main" ? "corridor_main" : "corridor_secondary";
      b.plane(`floor_${key}`, [x, FLOOR_Y[key], z], rect.w, rect.h);
      // guidance stripes along long corridors (as in the interior references)
      const horizontal = rect.w >= rect.h;
      const length = horizontal ? rect.w : rect.h;
      const breadth = horizontal ? rect.h : rect.w;
      if (length > 6 && breadth > 2) {
        for (const offset of [-breadth / 2 + 0.55, breadth / 2 - 0.55]) {
          const sx = horizontal ? x : x + offset;
          const sz = horizontal ? z + offset : z;
          b.plane("floor_stripe", [sx, FLOOR_Y[key] + 0.001, sz], horizontal ? length - 1 : 0.06, horizontal ? 0.06 : length - 1);
        }
      }
    }
  }
}

// -------------------------------------------------------------------- walls
function addWall(b: PartBuilder, model: BuildingModel, wall: WallSegment, stats: BuildingGeometry["stats"]): void {
  const { frame, architecture } = model;
  const H = architecture.wall_height_m;
  const t = wall.thickness;
  stats.walls += 1;

  if (wall.axis === "post") {
    const [x, , z] = worldToScene(frame, (wall.start + wall.end) / 2, wall.across);
    b.box(wall.exterior ? "wall_exterior" : "wall", [x, H / 2, z], [t, H, t]);
    b.box("wall_top", [x, H + 0.01, z], [t + 0.01, 0.02, t + 0.01]);
    return;
  }

  const length = wall.end - wall.start;
  const mid = (wall.start + wall.end) / 2;
  const centre = (along: number, y: number): [number, number, number] => {
    const [x, , z] = wall.axis === "x" ? worldToScene(frame, along, wall.across) : worldToScene(frame, wall.across, along);
    return [x, y, z];
  };
  const size = (along: number, height: number, across = t): [number, number, number] =>
    wall.axis === "x" ? [along, height, across] : [across, height, along];

  const material = wall.exterior ? "wall_exterior" : "wall";
  const sill = architecture.window_sill_m;
  const head = architecture.window_head_m;

  if (wall.exterior && length >= 1.6) {
    // ribbon of windows: sill wall, head wall, piers and glazing
    b.box(material, centre(mid, sill / 2), size(length, sill));
    b.box(material, centre(mid, (head + H) / 2), size(length, H - head));
    const pier = 0.35;
    const bays = Math.max(1, Math.round(length / 2.6));
    const span = (length - pier * (bays + 1)) / bays;
    for (let i = 0; i <= bays; i += 1) {
      const at = wall.start + pier / 2 + i * (pier + span);
      b.box(material, centre(at, (sill + head) / 2), size(pier, head - sill));
    }
    for (let i = 0; i < bays; i += 1) {
      const at = wall.start + pier + span / 2 + i * (pier + span);
      b.box("glass", centre(at, (sill + head) / 2), size(span, head - sill, 0.03));
      b.box("frame", centre(at, sill + 0.02), size(span, 0.04, t + 0.04));
      b.box("frame", centre(at, head - 0.02), size(span, 0.04, t * 0.6));
      if (span > 1.4) b.box("frame", centre(at, (sill + head) / 2), size(0.04, head - sill, t * 0.6));
      stats.windows += 1;
    }
  } else {
    b.box(material, centre(mid, H / 2), size(length, H));
  }
  b.box("wall_top", centre(mid, H + 0.01), size(length, 0.02, t + 0.01));

  // corridor handrails (wood, 0.9 m) as in the interior references
  if (!wall.exterior && length > 1.2) {
    for (const [present, sign] of [[wall.corridorBefore, -1], [wall.corridorAfter, 1]] as const) {
      if (!present) continue;
      const offset = sign * (t / 2 + 0.04);
      const [x, , z] = wall.axis === "x"
        ? worldToScene(frame, mid, wall.across + offset)
        : worldToScene(frame, wall.across + offset, mid);
      b.box("handrail", [x, 0.9, z], size(Math.max(0.2, length - 0.3), 0.06, 0.05));
      // protective skirting
      const [sx, , sz] = wall.axis === "x"
        ? worldToScene(frame, mid, wall.across + sign * (t / 2 + 0.006))
        : worldToScene(frame, wall.across + sign * (t / 2 + 0.006), mid);
      b.box("floor_stripe", [sx, 0.06, sz], size(length, 0.12, 0.012));
    }
  }
}

// -------------------------------------------------------------------- doors
function addDoor(b: PartBuilder, model: BuildingModel, door: DoorOpening): void {
  const { frame, architecture } = model;
  const H = architecture.wall_height_m;
  const dh = Math.min(architecture.door_height_m, H - 0.2);
  const t = Math.min(architecture.wall_thickness_m, frame.cellSize);
  const [cx, , cz] = worldToScene(frame, door.center.x, door.center.y);
  const yaw = door.axis === "x" ? 0 : Math.PI / 2; // local X runs along the wall
  b.setPlacement({ x: cx, y: 0, z: cz, yaw });
  const w = door.width;
  // In the local frame +Z points into the room for x-axis doors; for y-axis doors
  // the yaw maps local +Z to world +X.
  const inward = door.axis === "x" ? door.inward.y : door.inward.x;

  b.box(door.kind === "exterior" ? "wall_exterior" : "wall", [0, (dh + H) / 2, 0], [w, H - dh, t]); // lintel
  if (door.isOpening) {
    b.box("wood_dark", [0, dh + 0.04, 0], [w, 0.08, t + 0.04]);
    b.setPlacement(null);
    return;
  }
  // frame
  for (const sx of [-1, 1]) b.box("wood_dark", [sx * (w / 2 - 0.03), dh / 2, 0], [0.06, dh, t + 0.06]);
  b.box("wood_dark", [0, dh + 0.03, 0], [w, 0.06, t + 0.06]);

  if (door.kind === "exterior") {
    // automatic glass sliding doors, parked open, plus a canopy outside
    const leaf = w / 2;
    for (const sx of [-1, 1]) {
      b.box("glass", [sx * (w / 2 - leaf * 0.15), dh / 2, -inward * (t / 2 + 0.05)], [leaf * 0.9, dh - 0.05, 0.03]);
      b.box("frame", [sx * (w / 2 - leaf * 0.15), dh - 0.05, -inward * (t / 2 + 0.05)], [leaf * 0.9, 0.06, 0.05]);
    }
    if (door.cells >= 4) b.box("wall_top", [0, H - 0.1, -inward * 1.2], [w + 1.2, 0.15, 2.2]);
  } else {
    // swing door(s) open ~80 degrees into the room
    // Local frame: X along the wall, +Z towards side `inward` (+1/-1) is the room.
    // A leaf hinged at a jamb rotates by `open` radians into the room.
    const leaves = door.cells >= 4 ? 2 : 1;
    const leafWidth = (w - 0.12) / leaves;
    const open = 1.4; // ~80 degrees
    for (let i = 0; i < leaves; i += 1) {
      const fromLeft = i === 0;
      const hingeX = fromLeft ? -w / 2 + 0.06 : w / 2 - 0.06;
      const along = fromLeft ? 1 : -1;
      const centreX = hingeX + along * Math.cos(open) * (leafWidth / 2);
      const centreZ = inward * (t / 2 + Math.sin(open) * (leafWidth / 2));
      const leafYaw = fromLeft ? -inward * open : inward * open;
      b.box("door_leaf", [centreX, (dh - 0.02) / 2, centreZ], [leafWidth, dh - 0.04, 0.045], [0, leafYaw, 0]);
    }
  }
  b.setPlacement(null);
}

// ------------------------------------------------------------------ ceiling
function addCeiling(b: PartBuilder, model: BuildingModel): void {
  const { frame, architecture } = model;
  const H = architecture.wall_height_m - 0.005;
  for (const floor of model.floors) {
    const { rect } = floor;
    const [x, , z] = worldToScene(frame, rect.x + rect.w / 2, rect.y + rect.h / 2);
    b.box("ceiling", [x, H + 0.01, z], [rect.w, 0.02, rect.h]);
    if (floor.kind === "corridor") {
      const horizontal = rect.w >= rect.h;
      const length = horizontal ? rect.w : rect.h;
      for (let s = 1.2; s < length - 0.6; s += 2.4) {
        const lx = horizontal ? x - rect.w / 2 + s : x;
        const lz = horizontal ? z : z - rect.h / 2 + s;
        b.box("light_panel", [lx, H - 0.01, lz], horizontal ? [1.6, 0.02, 0.12] : [0.12, 0.02, 1.6]);
      }
    } else {
      for (let ix = 1.6; ix < rect.w - 0.8; ix += 3.2) {
        for (let iz = 1.6; iz < rect.h - 0.8; iz += 3.2) {
          b.box("light_panel", [x - rect.w / 2 + ix, H - 0.01, z - rect.h / 2 + iz], [0.6, 0.02, 0.6]);
        }
      }
    }
  }
}

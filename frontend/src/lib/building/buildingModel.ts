/**
 * Derives architectural elements (walls, windows, doors, floors, furniture,
 * labels) from the backend map payload. Pure data, no Three.js: the same model
 * feeds the 3D geometry builder and is unit-testable in Node.
 *
 * Walls are reconstructed from the grid's wall cells ('#'):
 *  - maximal horizontal runs (>= 2 cells) become X-aligned wall segments,
 *  - maximal vertical runs (>= 2 cells) become Y-aligned segments,
 *  - isolated wall cells become square posts.
 * Segments are drawn on the cell centre line with the configured architectural
 * thickness, extended by half the thickness so corners close, and extended to
 * the cell edge where they meet a door so the door frame closes the gap.
 * A wall is "exterior" when most of its cells touch the outside (void), which is
 * where windows are placed.
 */

import { cellToWorld, createWorldFrame, type WorldFrame } from "@/lib/sim/coords";
import type {
  Architecture,
  DoorKind,
  Facing,
  MapResponse,
  OutdoorArea,
  Rect,
  RoomRecord,
  RoomType,
} from "@/types/environment";

export const DEFAULT_ARCHITECTURE: Architecture = {
  wall_height_m: 3.0,
  door_height_m: 2.2,
  window_sill_m: 0.9,
  window_head_m: 2.4,
  wall_thickness_m: 0.2,
};

export interface WallSegment {
  axis: "x" | "y" | "post";
  /** world metres; along-axis extent [start, end], across-axis centre line */
  start: number;
  end: number;
  across: number;
  thickness: number;
  exterior: boolean;
  cells: number;
  /** corridor on the side with the smaller / larger across coordinate (for handrails) */
  corridorBefore: boolean;
  corridorAfter: boolean;
}

export interface DoorOpening {
  id: string;
  roomId: string;
  kind: DoorKind;
  /** axis of the wall the door sits in */
  axis: "x" | "y";
  center: { x: number; y: number };
  width: number;
  cells: number;
  /** very wide openings are rendered as archways without door leaves */
  isOpening: boolean;
  /** direction (unit, world) pointing into the owning room */
  inward: { x: number; y: number };
}

export interface FloorPatch {
  id: string;
  kind: "room" | "corridor";
  subtype: string;
  rect: { x: number; y: number; w: number; h: number };
  roomId?: string;
}

export interface FurnitureItem {
  id: string;
  asset: string;
  roomId: string | null;
  center: { x: number; y: number };
  /** footprint size in world metres along x and y */
  sizeX: number;
  sizeY: number;
  facing: Facing;
}

export interface DepartmentLabel {
  name: string;
  center: { x: number; y: number };
}

export interface BuildingModel {
  frame: WorldFrame;
  architecture: Architecture;
  walls: WallSegment[];
  doors: DoorOpening[];
  floors: FloorPatch[];
  footprintRuns: { x: number; y: number; w: number; h: number }[];
  outdoor: (OutdoorArea & { rect: { x: number; y: number; w: number; h: number } })[];
  furniture: FurnitureItem[];
  departments: DepartmentLabel[];
  rooms: RoomRecord[];
}

const OPENING_MIN_CELLS = 7;

export function buildBuildingModel(map: MapResponse): BuildingModel {
  const frame = createWorldFrame(map.grid);
  const architecture = { ...DEFAULT_ARCHITECTURE, ...(map.architecture ?? {}) };
  const thickness = Math.min(architecture.wall_thickness_m, frame.cellSize);
  const rows = map.rows;
  const height = rows.length;
  const width = map.grid.width;

  const at = (cx: number, cy: number): string =>
    cx < 0 || cy < 0 || cx >= width || cy >= height ? "X" : rows[cy]!.charAt(cx);
  const isWall = (cx: number, cy: number) => at(cx, cy) === "#";
  const isDoor = (cx: number, cy: number) => at(cx, cy) === "D";
  const touchesOutside = (cx: number, cy: number) =>
    at(cx + 1, cy) === "X" || at(cx - 1, cy) === "X" || at(cx, cy + 1) === "X" || at(cx, cy - 1) === "X";
  const isCorridor = (cx: number, cy: number) => {
    const c = at(cx, cy);
    return c === "C" || c === "~";
  };
  /** majority of the run's neighbours on one side are corridor floor */
  const corridorSide = (cells: [number, number][], dx: number, dy: number) =>
    cells.filter(([x, y]) => isCorridor(x + dx, y + dy)).length * 2 > cells.length;

  const walls: WallSegment[] = [];
  const covered = new Uint8Array(width * height);
  const half = frame.cellSize / 2;

  // horizontal runs
  for (let cy = 0; cy < height; cy += 1) {
    let cx = 0;
    while (cx < width) {
      if (!isWall(cx, cy)) {
        cx += 1;
        continue;
      }
      const startCx = cx;
      while (isWall(cx, cy)) cx += 1;
      const endCx = cx - 1;
      if (endCx > startCx) {
        let exteriorCells = 0;
        for (let i = startCx; i <= endCx; i += 1) {
          covered[cy * width + i] = 1;
          if (touchesOutside(i, cy)) exteriorCells += 1;
        }
        const startExtend = isDoor(startCx - 1, cy) ? half : thickness / 2;
        const endExtend = isDoor(endCx + 1, cy) ? half : thickness / 2;
        const runCells: [number, number][] = [];
        for (let i = startCx; i <= endCx; i += 1) runCells.push([i, cy]);
        walls.push({
          axis: "x",
          start: cellToWorld(frame, startCx, cy).x - startExtend,
          end: cellToWorld(frame, endCx, cy).x + endExtend,
          across: cellToWorld(frame, startCx, cy).y,
          thickness,
          exterior: exteriorCells * 2 >= endCx - startCx + 1,
          cells: endCx - startCx + 1,
          corridorBefore: corridorSide(runCells, 0, -1),
          corridorAfter: corridorSide(runCells, 0, 1),
        });
      }
    }
  }
  // vertical runs
  for (let cx = 0; cx < width; cx += 1) {
    let cy = 0;
    while (cy < height) {
      if (!isWall(cx, cy)) {
        cy += 1;
        continue;
      }
      const startCy = cy;
      while (isWall(cx, cy)) cy += 1;
      const endCy = cy - 1;
      if (endCy > startCy) {
        let exteriorCells = 0;
        for (let i = startCy; i <= endCy; i += 1) {
          covered[i * width + cx] = 1;
          if (touchesOutside(cx, i)) exteriorCells += 1;
        }
        const startExtend = isDoor(cx, startCy - 1) ? half : thickness / 2;
        const endExtend = isDoor(cx, endCy + 1) ? half : thickness / 2;
        const runCells: [number, number][] = [];
        for (let i = startCy; i <= endCy; i += 1) runCells.push([cx, i]);
        walls.push({
          axis: "y",
          start: cellToWorld(frame, cx, startCy).y - startExtend,
          end: cellToWorld(frame, cx, endCy).y + endExtend,
          across: cellToWorld(frame, cx, startCy).x,
          thickness,
          exterior: exteriorCells * 2 >= endCy - startCy + 1,
          cells: endCy - startCy + 1,
          corridorBefore: corridorSide(runCells, -1, 0),
          corridorAfter: corridorSide(runCells, 1, 0),
        });
      }
    }
  }
  // isolated posts
  for (let cy = 0; cy < height; cy += 1) {
    for (let cx = 0; cx < width; cx += 1) {
      if (isWall(cx, cy) && !covered[cy * width + cx]) {
        const c = cellToWorld(frame, cx, cy);
        walls.push({
          axis: "post",
          start: c.x - thickness / 2,
          end: c.x + thickness / 2,
          across: c.y,
          thickness,
          exterior: touchesOutside(cx, cy),
          cells: 1,
          corridorBefore: false,
          corridorAfter: false,
        });
      }
    }
  }

  return {
    frame,
    architecture,
    walls,
    doors: extractDoors(map, frame),
    floors: extractFloors(map, frame),
    footprintRuns: extractFootprint(map, frame),
    outdoor: (map.outdoor_areas ?? []).map((area) => ({ ...area, rect: rectToWorld(frame, area.bounds, 0) })),
    furniture: extractFurniture(map, frame),
    departments: extractDepartments(map, frame),
    rooms: map.rooms,
  };
}

export function rectToWorld(frame: WorldFrame, rect: Rect, inset: number): { x: number; y: number; w: number; h: number } {
  return {
    x: (rect.x + inset) * frame.cellSize,
    y: (rect.y + inset) * frame.cellSize,
    w: (rect.width - 2 * inset) * frame.cellSize,
    h: (rect.height - 2 * inset) * frame.cellSize,
  };
}

function extractDoors(map: MapResponse, frame: WorldFrame): DoorOpening[] {
  const doors: DoorOpening[] = [];
  for (const room of map.rooms) {
    for (const door of room.doors) {
      const horizontal = door.bounds.height === 1;
      const cells = horizontal ? door.bounds.width : door.bounds.height;
      const center = {
        x: (door.bounds.x + door.bounds.width / 2) * frame.cellSize,
        y: (door.bounds.y + door.bounds.height / 2) * frame.cellSize,
      };
      const roomCenter = {
        x: (room.bounds.x + room.bounds.width / 2) * frame.cellSize,
        y: (room.bounds.y + room.bounds.height / 2) * frame.cellSize,
      };
      const inward = horizontal
        ? { x: 0, y: Math.sign(roomCenter.y - center.y) || 1 }
        : { x: Math.sign(roomCenter.x - center.x) || 1, y: 0 };
      doors.push({
        id: door.id,
        roomId: room.id,
        kind: door.kind ?? "interior",
        axis: horizontal ? "x" : "y",
        center,
        width: cells * frame.cellSize,
        cells,
        isOpening: cells >= OPENING_MIN_CELLS,
        inward,
      });
    }
  }
  return doors;
}

function extractFloors(map: MapResponse, frame: WorldFrame): FloorPatch[] {
  const floors: FloorPatch[] = map.rooms.map((room) => ({
    id: room.id,
    kind: "room",
    subtype: room.type,
    // to the wall centre lines, so neighbouring rooms meet without overlap
    rect: rectToWorld(frame, room.bounds, 0.5),
    roomId: room.id,
  }));
  for (const corridor of map.corridors) {
    floors.push({
      id: corridor.id,
      kind: "corridor",
      subtype: corridor.kind,
      rect: rectToWorld(frame, corridor.bounds, -0.5),
    });
  }
  return floors;
}

function extractFootprint(map: MapResponse, frame: WorldFrame) {
  const runs: { x: number; y: number; w: number; h: number }[] = [];
  map.rows.forEach((row, cy) => {
    let cx = 0;
    while (cx < row.length) {
      if (row.charAt(cx) === "X") {
        cx += 1;
        continue;
      }
      const start = cx;
      while (cx < row.length && row.charAt(cx) !== "X") cx += 1;
      runs.push({ x: start * frame.cellSize, y: cy * frame.cellSize, w: (cx - start) * frame.cellSize, h: frame.cellSize });
    }
  });
  return runs;
}

function extractFurniture(map: MapResponse, frame: WorldFrame): FurnitureItem[] {
  return map.obstacles
    .filter((obstacle) => obstacle.source === "config" && obstacle.asset)
    .map((obstacle) => {
      const rect = rectToWorld(frame, obstacle.bounds, 0);
      return {
        id: obstacle.id,
        asset: obstacle.asset as string,
        roomId: obstacle.room_id,
        center: { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 },
        sizeX: rect.w,
        sizeY: rect.h,
        facing: obstacle.facing ?? "south",
      };
    });
}

function extractDepartments(map: MapResponse, frame: WorldFrame): DepartmentLabel[] {
  const totals = new Map<string, { x: number; y: number; area: number }>();
  for (const room of map.rooms) {
    if (!room.department) continue;
    const area = room.bounds.width * room.bounds.height;
    const cx = (room.bounds.x + room.bounds.width / 2) * frame.cellSize;
    const cy = (room.bounds.y + room.bounds.height / 2) * frame.cellSize;
    const entry = totals.get(room.department) ?? { x: 0, y: 0, area: 0 };
    entry.x += cx * area;
    entry.y += cy * area;
    entry.area += area;
    totals.set(room.department, entry);
  }
  return [...totals.entries()].map(([name, t]) => ({ name, center: { x: t.x / t.area, y: t.y / t.area } }));
}

/** Natural, architectural floor finishes per room type (no saturated colours). */
export const FLOOR_FINISH: Record<RoomType | "corridor_main" | "corridor_secondary", string> = {
  corridor_main: "#e7e2d8",
  corridor_secondary: "#e2ddd2",
  entrance: "#e9e4da",
  waiting: "#e6e0d3",
  reception: "#e4ddcf",
  retail: "#e3dccf",
  pharmacy: "#dfe3dc",
  emergency: "#dde2df",
  ward: "#e3dfd6",
  clinic: "#e1e3de",
  laboratory: "#dde1df",
  radiology: "#dcdfdf",
  nurse_station: "#e2ded4",
  office: "#ddd2c2",
  staff: "#d9cfbf",
  storage: "#d6d3cc",
  utility: "#d8dcdb",
  circulation: "#d7d3ca",
};

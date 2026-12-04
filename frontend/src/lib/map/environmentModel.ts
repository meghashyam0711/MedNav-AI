/**
 * Read-only view model over a `/api/environment/map` response.
 *
 * The backend transports the grid as one string per row. This class decodes it
 * once and builds per-cell indexes so that hit-testing and rendering are O(1)
 * per cell instead of scanning room/obstacle lists.
 */

import type {
  CellKind,
  CellLegendEntry,
  CorridorRecord,
  MapResponse,
  ObstacleRecord,
  RoomRecord,
} from "@/types/environment";

const NO_INDEX = -1;

export interface CellInfo {
  x: number;
  y: number;
  char: string;
  kind: CellKind;
  walkable: boolean;
  label: string;
  room: RoomRecord | null;
  corridor: CorridorRecord | null;
  obstacle: ObstacleRecord | null;
  worldX: number;
  worldY: number;
}

export class EnvironmentModel {
  readonly payload: MapResponse;
  readonly width: number;
  readonly height: number;

  private readonly roomIndex: Int32Array;
  private readonly corridorIndex: Int32Array;
  private readonly obstacleIndex: Int32Array;

  constructor(payload: MapResponse) {
    this.payload = payload;
    this.width = payload.grid.width;
    this.height = payload.grid.height;

    const size = this.width * this.height;
    this.roomIndex = new Int32Array(size).fill(NO_INDEX);
    this.corridorIndex = new Int32Array(size).fill(NO_INDEX);
    this.obstacleIndex = new Int32Array(size).fill(NO_INDEX);

    payload.corridors.forEach((corridor, index) => this.stamp(this.corridorIndex, corridor.bounds, index));
    payload.rooms.forEach((room, index) => this.stamp(this.roomIndex, room.bounds, index));

    // Derived entries first so that explicitly configured obstacles win.
    payload.obstacles.forEach((obstacle, index) => {
      if (obstacle.source === "derived") this.stamp(this.obstacleIndex, obstacle.bounds, index);
    });
    payload.obstacles.forEach((obstacle, index) => {
      if (obstacle.source === "config") this.stamp(this.obstacleIndex, obstacle.bounds, index);
    });
  }

  private stamp(target: Int32Array, bounds: RoomRecord["bounds"], index: number): void {
    const maxX = Math.min(bounds.x + bounds.width - 1, this.width - 1);
    const maxY = Math.min(bounds.y + bounds.height - 1, this.height - 1);
    for (let y = Math.max(0, bounds.y); y <= maxY; y += 1) {
      const offset = y * this.width;
      for (let x = Math.max(0, bounds.x); x <= maxX; x += 1) {
        target[offset + x] = index;
      }
    }
  }

  inBounds(x: number, y: number): boolean {
    return x >= 0 && y >= 0 && x < this.width && y < this.height;
  }

  charAt(x: number, y: number): string {
    return this.inBounds(x, y) ? this.payload.rows[y]!.charAt(x) : "X";
  }

  legendFor(char: string): CellLegendEntry {
    return (
      this.payload.legend[char] ?? { kind: "void", walkable: false, label: "Unknown cell" }
    );
  }

  roomAt(x: number, y: number): RoomRecord | null {
    if (!this.inBounds(x, y)) return null;
    const index = this.roomIndex[y * this.width + x]!;
    return index === NO_INDEX ? null : this.payload.rooms[index]!;
  }

  corridorAt(x: number, y: number): CorridorRecord | null {
    if (!this.inBounds(x, y)) return null;
    const index = this.corridorIndex[y * this.width + x]!;
    return index === NO_INDEX ? null : this.payload.corridors[index]!;
  }

  obstacleAt(x: number, y: number): ObstacleRecord | null {
    if (!this.inBounds(x, y)) return null;
    const index = this.obstacleIndex[y * this.width + x]!;
    return index === NO_INDEX ? null : this.payload.obstacles[index]!;
  }

  roomById(roomId: string | null | undefined): RoomRecord | null {
    if (!roomId) return null;
    return this.payload.rooms.find((room) => room.id === roomId) ?? null;
  }

  cellAt(x: number, y: number): CellInfo | null {
    if (!this.inBounds(x, y)) return null;
    const char = this.charAt(x, y);
    const legend = this.legendFor(char);
    const cellSize = this.payload.grid.cell_size_m;
    const isObstacleCell = legend.kind === "obstacle" || legend.kind === "door";
    return {
      x,
      y,
      char,
      kind: legend.kind,
      walkable: legend.walkable,
      label: legend.label,
      room: this.roomAt(x, y),
      corridor: legend.kind === "corridor" ? this.corridorAt(x, y) : null,
      obstacle: isObstacleCell ? this.obstacleAt(x, y) : null,
      worldX: Number(((x + 0.5) * cellSize).toFixed(2)),
      worldY: Number(((y + 0.5) * cellSize).toFixed(2)),
    };
  }

  /** Rooms that actually appear in the current grid, in layout order. */
  get rooms(): RoomRecord[] {
    return this.payload.rooms;
  }

  get corridors(): CorridorRecord[] {
    return this.payload.corridors;
  }

  /** Only the obstacles declared in the layout configuration. */
  get configuredObstacles(): ObstacleRecord[] {
    return this.payload.obstacles.filter((obstacle) => obstacle.source === "config");
  }

  /**
   * Walks the visible cells row by row and reports horizontal runs of identical
   * characters. Run-length traversal keeps the number of canvas rectangles low
   * even on large grids.
   */
  forEachRun(
    range: { x0: number; y0: number; x1: number; y1: number },
    visit: (char: string, x: number, y: number, length: number) => void,
  ): void {
    const x0 = Math.max(0, range.x0);
    const x1 = Math.min(this.width - 1, range.x1);
    const y0 = Math.max(0, range.y0);
    const y1 = Math.min(this.height - 1, range.y1);

    for (let y = y0; y <= y1; y += 1) {
      const row = this.payload.rows[y]!;
      let runChar = row.charAt(x0);
      let runStart = x0;
      for (let x = x0 + 1; x <= x1; x += 1) {
        const char = row.charAt(x);
        if (char !== runChar) {
          visit(runChar, runStart, y, x - runStart);
          runChar = char;
          runStart = x;
        }
      }
      visit(runChar, runStart, y, x1 - runStart + 1);
    }
  }
}

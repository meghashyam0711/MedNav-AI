/**
 * Canvas renderer for the hospital environment.
 *
 * The renderer is a pure function of (model, viewport, display options); all
 * interaction state lives in React. Cells are painted as run-length merged
 * rectangles grouped by colour, which keeps even a 120x90 grid at interactive
 * frame rates.
 */

import { EnvironmentModel } from "@/lib/map/environmentModel";
import { CANVAS_COLORS, CORRIDOR_STYLES, departmentStyle } from "@/lib/map/theme";
import type { CanvasSize, Viewport } from "@/lib/map/viewport";
import { cellToScreen, visibleCellRange } from "@/lib/map/viewport";
import type { Rect, RoomRecord } from "@/types/environment";

export interface DisplayOptions {
  showObstacles: boolean;
  showWalkability: boolean;
  showGrid: boolean;
  showLabels: boolean;
}

export interface RenderInput {
  model: EnvironmentModel;
  viewport: Viewport;
  canvas: CanvasSize;
  options: DisplayOptions;
  selectedRoomId: string | null;
  hoveredCell: { x: number; y: number } | null;
}

const LABEL_MIN_WIDTH_PX = 74;
const LABEL_MIN_HEIGHT_PX = 26;
const GRID_LINE_MIN_SCALE = 7;

export function renderHospitalMap(ctx: CanvasRenderingContext2D, input: RenderInput): void {
  const { model, viewport, canvas, options } = input;

  ctx.save();
  ctx.fillStyle = CANVAS_COLORS.background;
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  drawFloorPlate(ctx, model, viewport);

  const range = visibleCellRange(viewport, canvas, model);
  paintCells(ctx, input, range);

  if (options.showWalkability) {
    paintWalkabilityOverlay(ctx, input, range);
  }
  if (options.showGrid && viewport.scale >= GRID_LINE_MIN_SCALE) {
    drawGridLines(ctx, viewport, range);
  }

  drawRoomBoundaries(ctx, input);
  if (options.showLabels) {
    drawRoomLabels(ctx, input);
  }
  drawSelection(ctx, input);
  drawHover(ctx, input);
  ctx.restore();
}

/** The hospital footprint, so the building reads as a solid object. */
function drawFloorPlate(
  ctx: CanvasRenderingContext2D,
  model: EnvironmentModel,
  viewport: Viewport,
): void {
  const { px, py } = cellToScreen(viewport, 0, 0);
  ctx.fillStyle = CANVAS_COLORS.void;
  ctx.fillRect(px, py, model.width * viewport.scale, model.height * viewport.scale);
}

function paintCells(
  ctx: CanvasRenderingContext2D,
  input: RenderInput,
  range: { x0: number; y0: number; x1: number; y1: number },
): void {
  const { model, viewport, options } = input;
  const scale = viewport.scale;

  // One path per colour; rooms get one path per department colour.
  const paths = new Map<string, Path2D>();
  const pathFor = (colour: string): Path2D => {
    let path = paths.get(colour);
    if (!path) {
      path = new Path2D();
      paths.set(colour, path);
    }
    return path;
  };

  const addRun = (colour: string, x: number, y: number, length: number): void => {
    const { px, py } = cellToScreen(viewport, x, y);
    // +0.5px bleed avoids hairline seams between adjacent runs on fractional scales
    pathFor(colour).rect(px, py, length * scale + 0.5, scale + 0.5);
  };

  const surfaceColour = (x: number, y: number): string => {
    const room = model.roomAt(x, y);
    if (room) return departmentStyle(room.type).fill;
    const corridor = model.corridorAt(x, y);
    if (corridor) return CORRIDOR_STYLES[corridor.kind].fill;
    return CANVAS_COLORS.void;
  };

  model.forEachRun(range, (char, x, y, length) => {
    switch (char) {
      case "R": {
        const room = model.roomAt(x, y);
        addRun(room ? departmentStyle(room.type).fill : CANVAS_COLORS.void, x, y, length);
        break;
      }
      case "C":
        addRun(CORRIDOR_STYLES.main.fill, x, y, length);
        break;
      case "~":
        addRun(CORRIDOR_STYLES.secondary.fill, x, y, length);
        break;
      case "#":
        addRun(CANVAS_COLORS.wall, x, y, length);
        break;
      case "D":
        addRun(CANVAS_COLORS.door, x, y, length);
        break;
      case "O":
        if (options.showObstacles) {
          addRun(CANVAS_COLORS.obstacle, x, y, length);
        } else {
          // Obstacles hidden: show the surface they stand on instead.
          addRun(surfaceColour(x, y), x, y, length);
        }
        break;
      default:
        break; // 'X' (void) is already covered by the floor plate
    }
  });

  for (const [colour, path] of paths) {
    ctx.fillStyle = colour;
    ctx.fill(path);
  }

  if (options.showObstacles && scale >= 5) {
    drawObstacleEdges(ctx, input);
  }
}

function drawObstacleEdges(ctx: CanvasRenderingContext2D, input: RenderInput): void {
  const { model, viewport } = input;
  ctx.save();
  ctx.strokeStyle = CANVAS_COLORS.obstacleEdge;
  ctx.lineWidth = 1;
  ctx.globalAlpha = 0.85;
  const path = new Path2D();
  for (const obstacle of model.configuredObstacles) {
    if (!obstacle.blocking) continue;
    const { px, py } = cellToScreen(viewport, obstacle.bounds.x, obstacle.bounds.y);
    path.rect(
      px + 0.5,
      py + 0.5,
      obstacle.bounds.width * viewport.scale - 1,
      obstacle.bounds.height * viewport.scale - 1,
    );
  }
  ctx.stroke(path);
  ctx.restore();
}

function paintWalkabilityOverlay(
  ctx: CanvasRenderingContext2D,
  input: RenderInput,
  range: { x0: number; y0: number; x1: number; y1: number },
): void {
  const { model, viewport } = input;
  const walkable = new Path2D();
  const blocked = new Path2D();

  model.forEachRun(range, (char, x, y, length) => {
    if (char === "X") return;
    const { px, py } = cellToScreen(viewport, x, y);
    const target = model.legendFor(char).walkable ? walkable : blocked;
    target.rect(px, py, length * viewport.scale + 0.5, viewport.scale + 0.5);
  });

  ctx.fillStyle = CANVAS_COLORS.walkableOverlay;
  ctx.fill(walkable);
  ctx.fillStyle = CANVAS_COLORS.blockedOverlay;
  ctx.fill(blocked);
}

function drawGridLines(
  ctx: CanvasRenderingContext2D,
  viewport: Viewport,
  range: { x0: number; y0: number; x1: number; y1: number },
): void {
  ctx.save();
  ctx.strokeStyle = CANVAS_COLORS.gridLine;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = range.x0; x <= range.x1 + 1; x += 1) {
    const { px } = cellToScreen(viewport, x, 0);
    const top = cellToScreen(viewport, x, range.y0).py;
    const bottom = cellToScreen(viewport, x, range.y1 + 1).py;
    ctx.moveTo(Math.round(px) + 0.5, top);
    ctx.lineTo(Math.round(px) + 0.5, bottom);
  }
  for (let y = range.y0; y <= range.y1 + 1; y += 1) {
    const { py } = cellToScreen(viewport, 0, y);
    const left = cellToScreen(viewport, range.x0, y).px;
    const right = cellToScreen(viewport, range.x1 + 1, y).px;
    ctx.moveTo(left, Math.round(py) + 0.5);
    ctx.lineTo(right, Math.round(py) + 0.5);
  }
  ctx.stroke();
  ctx.restore();
}

function rectOnScreen(viewport: Viewport, bounds: Rect): { x: number; y: number; w: number; h: number } {
  const { px, py } = cellToScreen(viewport, bounds.x, bounds.y);
  return { x: px, y: py, w: bounds.width * viewport.scale, h: bounds.height * viewport.scale };
}

function drawRoomBoundaries(ctx: CanvasRenderingContext2D, input: RenderInput): void {
  const { model, viewport } = input;
  ctx.save();
  ctx.lineWidth = viewport.scale >= 8 ? 1.5 : 1;
  for (const room of model.rooms) {
    const { x, y, w, h } = rectOnScreen(viewport, room.bounds);
    if (!isVisible(x, y, w, h, input.canvas)) continue;
    ctx.strokeStyle = departmentStyle(room.type).stroke;
    ctx.globalAlpha = 0.75;
    ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
  }
  ctx.restore();
}

function drawRoomLabels(ctx: CanvasRenderingContext2D, input: RenderInput): void {
  const { model, viewport } = input;
  ctx.save();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";

  for (const room of model.rooms) {
    const { x, y, w, h } = rectOnScreen(viewport, room.bounds);
    if (!isVisible(x, y, w, h, input.canvas)) continue;
    if (w < LABEL_MIN_WIDTH_PX || h < LABEL_MIN_HEIGHT_PX) continue;

    const centreX = x + w / 2;
    const centreY = y + h / 2;
    const style = departmentStyle(room.type);
    const titleSize = Math.max(11, Math.min(16, Math.round(viewport.scale * 1.6)));

    ctx.font = `600 ${titleSize}px ui-sans-serif, system-ui, sans-serif`;
    const title = truncate(ctx, room.name, w - 12);
    const showSubtitle = h >= LABEL_MIN_HEIGHT_PX + 16 && w >= LABEL_MIN_WIDTH_PX + 20;

    const metrics = ctx.measureText(title);
    const boxHeight = showSubtitle ? titleSize + 18 : titleSize + 8;
    ctx.fillStyle = CANVAS_COLORS.roomLabelShadow;
    roundRect(
      ctx,
      centreX - metrics.width / 2 - 6,
      centreY - boxHeight / 2,
      metrics.width + 12,
      boxHeight,
      4,
    );
    ctx.fill();

    ctx.fillStyle = CANVAS_COLORS.roomLabel;
    ctx.fillText(title, centreX, showSubtitle ? centreY - 6 : centreY);

    if (showSubtitle) {
      ctx.font = `500 ${Math.max(9, titleSize - 4)}px ui-sans-serif, system-ui, sans-serif`;
      ctx.fillStyle = style.stroke;
      ctx.fillText(style.label.toUpperCase(), centreX, centreY + titleSize - 3);
    }
  }
  ctx.restore();
}

function drawSelection(ctx: CanvasRenderingContext2D, input: RenderInput): void {
  const room: RoomRecord | null = input.model.roomById(input.selectedRoomId);
  if (!room) return;
  const { x, y, w, h } = rectOnScreen(input.viewport, room.bounds);

  ctx.save();
  ctx.fillStyle = "rgba(255, 255, 255, 0.07)";
  ctx.fillRect(x, y, w, h);
  ctx.strokeStyle = CANVAS_COLORS.selection;
  ctx.lineWidth = 2;
  ctx.setLineDash([6, 4]);
  ctx.strokeRect(x + 1, y + 1, w - 2, h - 2);
  ctx.setLineDash([]);

  // Mark the door(s) and the access point the robot will use in Phase 2.
  for (const door of room.doors) {
    const door2d = rectOnScreen(input.viewport, door.bounds);
    ctx.strokeStyle = CANVAS_COLORS.door;
    ctx.lineWidth = 2;
    ctx.strokeRect(door2d.x - 1, door2d.y - 1, door2d.w + 2, door2d.h + 2);
  }
  if (room.access_point) {
    const { px, py } = cellToScreen(input.viewport, room.access_point.x, room.access_point.y);
    const size = input.viewport.scale;
    ctx.fillStyle = CANVAS_COLORS.hover;
    ctx.beginPath();
    ctx.arc(px + size / 2, py + size / 2, Math.max(2.5, size / 2.4), 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

function drawHover(ctx: CanvasRenderingContext2D, input: RenderInput): void {
  const cell = input.hoveredCell;
  if (!cell || !input.model.inBounds(cell.x, cell.y)) return;
  const { px, py } = cellToScreen(input.viewport, cell.x, cell.y);
  ctx.save();
  ctx.strokeStyle = CANVAS_COLORS.hover;
  ctx.lineWidth = 1.5;
  ctx.strokeRect(px + 0.5, py + 0.5, input.viewport.scale - 1, input.viewport.scale - 1);
  ctx.restore();
}

// --------------------------------------------------------------------- helpers
function isVisible(x: number, y: number, w: number, h: number, canvas: CanvasSize): boolean {
  return x + w >= 0 && y + h >= 0 && x <= canvas.width && y <= canvas.height;
}

function truncate(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string {
  if (ctx.measureText(text).width <= maxWidth) return text;
  let result = text;
  while (result.length > 1 && ctx.measureText(`${result}...`).width > maxWidth) {
    result = result.slice(0, -1);
  }
  return `${result}...`;
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  width: number,
  height: number,
  radius: number,
): void {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

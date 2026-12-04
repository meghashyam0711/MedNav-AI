/**
 * Camera maths for the hospital canvas.
 *
 * A viewport maps grid cells to CSS pixels:
 *   screenX = cellX * scale + offsetX
 * ``scale`` is the on-screen size of one grid cell in pixels.
 */

export interface Viewport {
  scale: number;
  offsetX: number;
  offsetY: number;
}

export interface CanvasSize {
  width: number;
  height: number;
}

export interface GridSize {
  width: number;
  height: number;
}

export const MIN_SCALE = 2;
export const MAX_SCALE = 36;
export const ZOOM_STEP = 1.2;
const PADDING = 20;

export function clampScale(scale: number): number {
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, scale));
}

/** Scale/offset that fits the whole hospital into the canvas, centred. */
export function fitViewport(grid: GridSize, canvas: CanvasSize): Viewport {
  if (canvas.width <= 0 || canvas.height <= 0) {
    return { scale: MIN_SCALE, offsetX: 0, offsetY: 0 };
  }
  const scale = clampScale(
    Math.min(
      (canvas.width - PADDING * 2) / grid.width,
      (canvas.height - PADDING * 2) / grid.height,
    ),
  );
  return centerViewport(scale, grid, canvas);
}

export function centerViewport(scale: number, grid: GridSize, canvas: CanvasSize): Viewport {
  return {
    scale,
    offsetX: (canvas.width - grid.width * scale) / 2,
    offsetY: (canvas.height - grid.height * scale) / 2,
  };
}

/**
 * Keeps the map anchored to the canvas: when it is smaller than the canvas it
 * stays centred, otherwise panning stops at the map edges.
 */
export function clampViewport(viewport: Viewport, grid: GridSize, canvas: CanvasSize): Viewport {
  const mapWidth = grid.width * viewport.scale;
  const mapHeight = grid.height * viewport.scale;

  const clampAxis = (offset: number, mapSize: number, canvasSize: number): number => {
    if (mapSize <= canvasSize) {
      return (canvasSize - mapSize) / 2;
    }
    return Math.min(0, Math.max(canvasSize - mapSize, offset));
  };

  return {
    scale: viewport.scale,
    offsetX: clampAxis(viewport.offsetX, mapWidth, canvas.width),
    offsetY: clampAxis(viewport.offsetY, mapHeight, canvas.height),
  };
}

/** Zooms by ``factor`` keeping the grid position under (pivotX, pivotY) fixed. */
export function zoomAtPoint(
  viewport: Viewport,
  factor: number,
  pivotX: number,
  pivotY: number,
  grid: GridSize,
  canvas: CanvasSize,
): Viewport {
  const scale = clampScale(viewport.scale * factor);
  const ratio = scale / viewport.scale;
  return clampViewport(
    {
      scale,
      offsetX: pivotX - (pivotX - viewport.offsetX) * ratio,
      offsetY: pivotY - (pivotY - viewport.offsetY) * ratio,
    },
    grid,
    canvas,
  );
}

/** Centres the viewport on a grid cell without changing the zoom level. */
export function centerOnCell(
  viewport: Viewport,
  cell: { x: number; y: number },
  grid: GridSize,
  canvas: CanvasSize,
): Viewport {
  return clampViewport(
    {
      scale: viewport.scale,
      offsetX: canvas.width / 2 - (cell.x + 0.5) * viewport.scale,
      offsetY: canvas.height / 2 - (cell.y + 0.5) * viewport.scale,
    },
    grid,
    canvas,
  );
}

export function screenToCell(viewport: Viewport, px: number, py: number): { x: number; y: number } {
  return {
    x: Math.floor((px - viewport.offsetX) / viewport.scale),
    y: Math.floor((py - viewport.offsetY) / viewport.scale),
  };
}

export function cellToScreen(viewport: Viewport, x: number, y: number): { px: number; py: number } {
  return { px: x * viewport.scale + viewport.offsetX, py: y * viewport.scale + viewport.offsetY };
}

/** Inclusive range of cells currently visible (used for render culling). */
export function visibleCellRange(
  viewport: Viewport,
  canvas: CanvasSize,
  grid: GridSize,
): { x0: number; y0: number; x1: number; y1: number } {
  const topLeft = screenToCell(viewport, 0, 0);
  const bottomRight = screenToCell(viewport, canvas.width, canvas.height);
  return {
    x0: Math.max(0, topLeft.x - 1),
    y0: Math.max(0, topLeft.y - 1),
    x1: Math.min(grid.width - 1, bottomRight.x + 1),
    y1: Math.min(grid.height - 1, bottomRight.y + 1),
  };
}

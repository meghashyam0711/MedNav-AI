import { describe, expect, it } from "vitest";

import {
  MAX_SCALE,
  MIN_SCALE,
  cellToScreen,
  centerOnCell,
  clampScale,
  clampViewport,
  fitViewport,
  screenToCell,
  visibleCellRange,
  zoomAtPoint,
} from "@/lib/map/viewport";

const grid = { width: 80, height: 60 };
const canvas = { width: 900, height: 600 };

describe("viewport", () => {
  it("clamps the zoom level to the supported range", () => {
    expect(clampScale(0.1)).toBe(MIN_SCALE);
    expect(clampScale(1000)).toBe(MAX_SCALE);
    expect(clampScale(12)).toBe(12);
  });

  it("fits the whole hospital into the canvas and centres it", () => {
    const viewport = fitViewport(grid, canvas);
    expect(viewport.scale).toBeGreaterThan(MIN_SCALE);
    expect(grid.width * viewport.scale).toBeLessThanOrEqual(canvas.width);
    expect(grid.height * viewport.scale).toBeLessThanOrEqual(canvas.height);
    expect(viewport.offsetX).toBeCloseTo((canvas.width - grid.width * viewport.scale) / 2, 5);
  });

  it("round-trips between screen pixels and grid cells", () => {
    const viewport = fitViewport(grid, canvas);
    const { px, py } = cellToScreen(viewport, 12, 7);
    expect(screenToCell(viewport, px + 1, py + 1)).toEqual({ x: 12, y: 7 });
  });

  it("keeps a map smaller than the canvas centred when panning", () => {
    const viewport = clampViewport({ scale: 4, offsetX: -500, offsetY: 900 }, grid, canvas);
    expect(viewport.offsetX).toBeCloseTo((canvas.width - grid.width * 4) / 2, 5);
    expect(viewport.offsetY).toBeCloseTo((canvas.height - grid.height * 4) / 2, 5);
  });

  it("stops panning at the map edges when zoomed in", () => {
    const viewport = clampViewport({ scale: 30, offsetX: 400, offsetY: 400 }, grid, canvas);
    expect(viewport.offsetX).toBe(0);
    expect(viewport.offsetY).toBe(0);

    const far = clampViewport({ scale: 30, offsetX: -99999, offsetY: -99999 }, grid, canvas);
    expect(far.offsetX).toBe(canvas.width - grid.width * 30);
    expect(far.offsetY).toBe(canvas.height - grid.height * 30);
  });

  it("zooms around the pointer so the pivot cell stays put", () => {
    // zoomed in far enough that the map is larger than the canvas, so edge
    // clamping does not interfere with the pivot
    const start = { scale: 20, offsetX: -300, offsetY: -200 };
    const pivot = { x: 320, y: 240 };
    const cellBefore = screenToCell(start, pivot.x, pivot.y);
    const zoomed = zoomAtPoint(start, 1.5, pivot.x, pivot.y, grid, canvas);
    expect(zoomed.scale).toBeCloseTo(30, 5);
    expect(screenToCell(zoomed, pivot.x, pivot.y)).toEqual(cellBefore);
  });

  it("re-centres the map when zooming out past the canvas size", () => {
    const zoomed = zoomAtPoint({ scale: 20, offsetX: -300, offsetY: -200 }, 0.25, 0, 0, grid, canvas);
    expect(zoomed.scale).toBeCloseTo(5, 5);
    expect(zoomed.offsetX).toBeCloseTo((canvas.width - grid.width * 5) / 2, 5);
  });

  it("never zooms beyond the configured limits", () => {
    let viewport = { scale: MAX_SCALE, offsetX: 0, offsetY: 0 };
    viewport = zoomAtPoint(viewport, 4, 10, 10, grid, canvas);
    expect(viewport.scale).toBe(MAX_SCALE);
    viewport = zoomAtPoint({ scale: MIN_SCALE, offsetX: 0, offsetY: 0 }, 0.1, 10, 10, grid, canvas);
    expect(viewport.scale).toBe(MIN_SCALE);
  });

  it("centres the view on a selected cell", () => {
    const viewport = centerOnCell({ scale: 20, offsetX: 0, offsetY: 0 }, { x: 40, y: 30 }, grid, canvas);
    const { px, py } = cellToScreen(viewport, 40, 30);
    expect(px + 10).toBeCloseTo(canvas.width / 2, 0);
    expect(py + 10).toBeCloseTo(canvas.height / 2, 0);
  });

  it("culls cells outside the canvas", () => {
    const zoomed = { scale: 30, offsetX: 0, offsetY: 0 };
    const range = visibleCellRange(zoomed, canvas, grid);
    expect(range.x0).toBe(0);
    expect(range.x1).toBeLessThan(grid.width - 1);
    expect(range.y1).toBeLessThan(grid.height - 1);

    const fitted = visibleCellRange(fitViewport(grid, canvas), canvas, grid);
    expect(fitted).toEqual({ x0: 0, y0: 0, x1: grid.width - 1, y1: grid.height - 1 });
  });
});

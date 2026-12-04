import { beforeEach, describe, expect, it } from "vitest";

import { EnvironmentModel } from "@/lib/map/environmentModel";
import { renderHospitalMap, type DisplayOptions, type RenderInput } from "@/lib/map/renderer";
import { CANVAS_COLORS, CORRIDOR_STYLES, departmentStyle } from "@/lib/map/theme";
import { fitViewport } from "@/lib/map/viewport";

import { createFakeContext, type FakeCanvasContext } from "./helpers/fakeCanvas";
import { loadMapFixture } from "./helpers/fixture";

const model = new EnvironmentModel(loadMapFixture());
const standardModel = new EnvironmentModel(loadMapFixture("standard_hospital"));
const canvas = { width: 960, height: 640 };

const ALL_ON: DisplayOptions = {
  showObstacles: true,
  showWalkability: true,
  showGrid: true,
  showLabels: true,
};

function render(
  context: FakeCanvasContext,
  overrides: Partial<RenderInput> = {},
  options: Partial<DisplayOptions> = {},
): void {
  renderHospitalMap(context as unknown as CanvasRenderingContext2D, {
    model,
    viewport: fitViewport(model, canvas),
    canvas,
    options: { ...ALL_ON, ...options },
    selectedRoomId: null,
    hoveredCell: null,
    ...overrides,
  });
}

describe("renderHospitalMap", () => {
  let context: FakeCanvasContext;

  beforeEach(() => {
    context = createFakeContext();
  });

  it("paints the canvas background and the hospital footprint", () => {
    render(context, {}, { showWalkability: false });
    const styles = context.filledStyles();
    expect(styles.has(CANVAS_COLORS.background)).toBe(true);
    expect(styles.has(CANVAS_COLORS.void)).toBe(true);
  });

  it("uses a distinct colour for every department present in the map", () => {
    render(context, {}, { showWalkability: false });
    const styles = context.filledStyles();
    const departmentTypes = new Set(model.rooms.map((room) => room.type));
    for (const type of departmentTypes) {
      expect(styles.has(departmentStyle(type).fill)).toBe(true);
    }
    expect(new Set([...departmentTypes].map((type) => departmentStyle(type).fill)).size).toBe(
      departmentTypes.size,
    );
  });

  it("paints corridors, walls and doors", () => {
    render(context, {}, { showWalkability: false });
    const styles = context.filledStyles();
    expect(styles.has(CORRIDOR_STYLES.main.fill)).toBe(true);
    expect(styles.has(CANVAS_COLORS.wall)).toBe(true);
    expect(styles.has(CANVAS_COLORS.door)).toBe(true);
  });

  it("distinguishes main from secondary corridors", () => {
    renderHospitalMap(context as unknown as CanvasRenderingContext2D, {
      model: standardModel,
      viewport: fitViewport(standardModel, canvas),
      canvas,
      options: { ...ALL_ON, showWalkability: false },
      selectedRoomId: null,
      hoveredCell: null,
    });
    const styles = context.filledStyles();
    expect(styles.has(CORRIDOR_STYLES.main.fill)).toBe(true);
    expect(styles.has(CORRIDOR_STYLES.secondary.fill)).toBe(true);
    expect(CORRIDOR_STYLES.main.fill).not.toBe(CORRIDOR_STYLES.secondary.fill);
  });

  it("hides obstacles when the obstacle layer is toggled off", () => {
    render(context, {}, { showObstacles: true, showWalkability: false });
    expect(context.filledStyles().has(CANVAS_COLORS.obstacle)).toBe(true);

    const withoutObstacles = createFakeContext();
    render(withoutObstacles, {}, { showObstacles: false, showWalkability: false });
    expect(withoutObstacles.filledStyles().has(CANVAS_COLORS.obstacle)).toBe(false);
    // the surface underneath is painted instead, so cell coverage stays the same
    expect(withoutObstacles.rectCount()).toBeGreaterThan(0);
  });

  it("tints walkable and blocked cells when the walkability overlay is on", () => {
    render(context, {}, { showWalkability: true });
    const styles = context.filledStyles();
    expect(styles.has(CANVAS_COLORS.walkableOverlay)).toBe(true);
    expect(styles.has(CANVAS_COLORS.blockedOverlay)).toBe(true);

    const noOverlay = createFakeContext();
    render(noOverlay, {}, { showWalkability: false });
    expect(noOverlay.filledStyles().has(CANVAS_COLORS.walkableOverlay)).toBe(false);
  });

  it("draws department labels only when labels are enabled", () => {
    render(context, { viewport: { scale: 16, offsetX: 0, offsetY: 0 } }, { showLabels: true });
    const labels = context.texts.map((entry) => entry.text);
    expect(labels.some((label) => label.startsWith("Emergency"))).toBe(true);

    const noLabels = createFakeContext();
    render(noLabels, { viewport: { scale: 16, offsetX: 0, offsetY: 0 } }, { showLabels: false });
    expect(noLabels.texts).toHaveLength(0);
  });

  it("truncates labels that do not fit inside the room", () => {
    render(context, { viewport: { scale: 6, offsetX: 0, offsetY: 0 } });
    for (const entry of context.texts) {
      expect(entry.text.length).toBeLessThanOrEqual("Emergency Department".length + 3);
    }
  });

  it("outlines every room boundary with its department colour", () => {
    render(context);
    const strokes = context.strokedStyles();
    for (const type of new Set(model.rooms.map((room) => room.type))) {
      expect(strokes.has(departmentStyle(type).stroke)).toBe(true);
    }
  });

  it("highlights the selected room and its doors", () => {
    render(context, { selectedRoomId: "ed_main" });
    expect(context.strokedStyles().has(CANVAS_COLORS.selection)).toBe(true);
    expect(context.strokedStyles().has(CANVAS_COLORS.door)).toBe(true);
  });

  it("highlights the hovered cell", () => {
    render(context, { hoveredCell: { x: 10, y: 10 } });
    expect(context.strokedStyles().has(CANVAS_COLORS.hover)).toBe(true);

    const noHover = createFakeContext();
    render(noHover, { hoveredCell: { x: 999, y: 999 } });
    expect(noHover.strokedStyles().has(CANVAS_COLORS.hover)).toBe(false);
  });

  it("only draws grid lines when zoomed in far enough", () => {
    render(context, { viewport: { scale: 14, offsetX: 0, offsetY: 0 } }, { showGrid: true });
    expect(context.lineSegments).toBeGreaterThan(0);

    const zoomedOut = createFakeContext();
    render(zoomedOut, { viewport: { scale: 3, offsetX: 0, offsetY: 0 } }, { showGrid: true });
    expect(zoomedOut.lineSegments).toBe(0);
  });

  it("merges cell runs instead of drawing one rectangle per cell", () => {
    render(context, {}, { showWalkability: false, showGrid: false });
    expect(context.rectCount()).toBeLessThan(model.width * model.height);
  });

  it("culls cells outside the viewport", () => {
    const zoomed = createFakeContext();
    render(zoomed, { viewport: { scale: 30, offsetX: 0, offsetY: 0 } }, { showWalkability: false });
    const fitted = createFakeContext();
    render(fitted, {}, { showWalkability: false });
    expect(zoomed.rectCount()).toBeLessThan(fitted.rectCount());
  });
});

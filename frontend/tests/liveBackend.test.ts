/**
 * End-to-end contract test against a *running* backend.
 *
 * Skipped by default so the unit suite needs no services. Run it with:
 *
 *   # terminal 1
 *   cd backend && uvicorn app.main:app --port 8000
 *   # terminal 2
 *   cd frontend && set MEDNAV_E2E=1 && npm test
 */

import { describe, expect, it } from "vitest";

import { EnvironmentModel } from "@/lib/map/environmentModel";
import { fetchLayouts, fetchMap, validateLayout } from "@/lib/api/environment";

const enabled = process.env.MEDNAV_E2E === "1";

describe.skipIf(!enabled)("live backend integration", () => {
  it("serves a renderable default environment", async () => {
    const payload = await fetchMap();
    const model = new EnvironmentModel(payload);
    expect(model.width).toBe(payload.grid.width);
    expect(model.rooms.length).toBeGreaterThan(0);
    expect(model.cellAt(0, 0)).not.toBeNull();
  });

  it("serves the layout catalogue and validates every layout", async () => {
    const layouts = await fetchLayouts();
    expect(layouts.length).toBeGreaterThan(0);
    for (const layout of layouts) {
      const report = await validateLayout(layout.id);
      expect(report.valid, `${layout.id}: ${JSON.stringify(report.issues)}`).toBe(true);
    }
  });

  it("serves every advertised layout as a renderable map", async () => {
    for (const layout of await fetchLayouts()) {
      const payload = await fetchMap(layout.id);
      expect(payload.layout_id).toBe(layout.id);
      expect(payload.rows).toHaveLength(layout.height);
    }
  });
});

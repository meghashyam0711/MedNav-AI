import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import type { MapResponse } from "@/types/environment";

/**
 * The fixture is a verbatim `/api/environment/map` response produced by the
 * backend (`python tools/export_map_fixture.py small_clinic`), so the frontend
 * tests run against the real API contract.
 */
export function loadMapFixture(layoutId = "small_clinic"): MapResponse {
  const path = fileURLToPath(new URL(`../fixtures/${layoutId}_map.json`, import.meta.url));
  return JSON.parse(readFileSync(path, "utf-8")) as MapResponse;
}

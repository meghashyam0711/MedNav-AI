/** Typed access to the `/api/environment/*` endpoints. */

import { EnvironmentDataError, apiClient } from "@/lib/api/client";
import type {
  GridCellDetail,
  LayoutSummary,
  MapResponse,
  ValidationReport,
} from "@/types/environment";

const ENVIRONMENT = "/api/environment";

/**
 * Guards against malformed/invalid environment payloads before they reach the
 * renderer: the row encoding must match the advertised grid dimensions and every
 * character must be described by the legend.
 */
export function assertValidMapResponse(payload: MapResponse): MapResponse {
  if (!payload?.grid || !Array.isArray(payload.rows) || !payload.legend) {
    throw new EnvironmentDataError("Environment payload is missing grid, rows or legend.");
  }
  const { width, height } = payload.grid;
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1) {
    throw new EnvironmentDataError(`Environment reports invalid grid dimensions ${width}x${height}.`);
  }
  if (payload.rows.length !== height) {
    throw new EnvironmentDataError(
      `Environment returned ${payload.rows.length} rows but declares a height of ${height}.`,
    );
  }
  const badRow = payload.rows.findIndex((row) => row.length !== width);
  if (badRow !== -1) {
    throw new EnvironmentDataError(
      `Row ${badRow} has ${payload.rows[badRow].length} cells but the grid is ${width} wide.`,
    );
  }
  for (const row of payload.rows) {
    for (const char of row) {
      if (!(char in payload.legend)) {
        throw new EnvironmentDataError(`Grid uses character '${char}' which is not in the legend.`);
      }
    }
  }
  if (!Array.isArray(payload.rooms) || payload.rooms.length === 0) {
    throw new EnvironmentDataError("Environment contains no rooms.");
  }
  return payload;
}

export async function fetchMap(layout?: string, signal?: AbortSignal): Promise<MapResponse> {
  const payload = await apiClient.request<MapResponse>(`${ENVIRONMENT}/map`, {
    query: { layout },
    signal,
  });
  return assertValidMapResponse(payload);
}

export function fetchLayouts(signal?: AbortSignal): Promise<LayoutSummary[]> {
  return apiClient.request<LayoutSummary[]>(`${ENVIRONMENT}/layouts`, { signal });
}

export function fetchCell(
  x: number,
  y: number,
  layout?: string,
  signal?: AbortSignal,
): Promise<{ layout_id: string; cell: GridCellDetail }> {
  return apiClient.request(`${ENVIRONMENT}/cell/${x}/${y}`, { query: { layout }, signal });
}

export function validateLayout(layoutId: string, signal?: AbortSignal): Promise<ValidationReport> {
  return apiClient.post<ValidationReport>(
    `${ENVIRONMENT}/validate`,
    { layout_id: layoutId },
    { signal },
  );
}

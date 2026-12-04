import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, EnvironmentDataError } from "@/lib/api/client";
import { assertValidMapResponse, fetchLayouts, fetchMap, validateLayout } from "@/lib/api/environment";
import type { MapResponse } from "@/types/environment";

import { loadMapFixture } from "./helpers/fixture";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("environment API client", () => {
  it("requests the map endpoint and returns the validated payload", async () => {
    const fixture = loadMapFixture();
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(fixture));
    vi.stubGlobal("fetch", fetchMock);

    const result = await fetchMap("small_clinic");
    expect(result.layout_id).toBe("small_clinic");
    const requestedUrl = String(fetchMock.mock.calls[0]![0]);
    expect(requestedUrl).toContain("/api/environment/map");
    expect(requestedUrl).toContain("layout=small_clinic");
  });

  it("omits the layout query parameter when no layout is selected", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(loadMapFixture()));
    vi.stubGlobal("fetch", fetchMock);

    await fetchMap();
    expect(String(fetchMock.mock.calls[0]![0])).not.toContain("layout=");
  });

  it("maps backend errors onto ApiError with the backend error code", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error: "layout_not_found",
            message: "Unknown hospital layout 'mars_base'.",
            available_layouts: ["small_clinic"],
          },
          404,
        ),
      ),
    );

    await expect(fetchMap("mars_base")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      code: "layout_not_found",
    });
  });

  it("reports an unreachable backend as a network error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const error = await fetchMap().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("network_error");
  });

  it("fetches the layout catalogue", async () => {
    const layouts = [
      {
        id: "small_clinic",
        name: "Small Clinic",
        description: "",
        version: "1.0",
        width: 40,
        height: 30,
        cell_size_m: 0.5,
        room_count: 8,
        is_default: false,
      },
    ];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(layouts)));
    await expect(fetchLayouts()).resolves.toHaveLength(1);
  });

  it("posts validation requests", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        valid: true,
        layout_id: "small_clinic",
        error_count: 0,
        warning_count: 0,
        issues: [],
        stats: null,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const report = await validateLayout("small_clinic");
    expect(report.valid).toBe(true);
    const [, init] = fetchMock.mock.calls[0]!;
    expect((init as RequestInit).method).toBe("POST");
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ layout_id: "small_clinic" });
  });
});

describe("assertValidMapResponse", () => {
  const fixture = loadMapFixture();

  const corrupt = (mutate: (payload: MapResponse) => void): MapResponse => {
    const clone = JSON.parse(JSON.stringify(fixture)) as MapResponse;
    mutate(clone);
    return clone;
  };

  it("accepts a consistent payload", () => {
    expect(assertValidMapResponse(fixture)).toBe(fixture);
  });

  it("rejects a row count that contradicts the grid height", () => {
    const payload = corrupt((clone) => clone.rows.pop());
    expect(() => assertValidMapResponse(payload)).toThrow(EnvironmentDataError);
  });

  it("rejects a row whose length contradicts the grid width", () => {
    const payload = corrupt((clone) => {
      clone.rows[3] = clone.rows[3]!.slice(0, -2);
    });
    expect(() => assertValidMapResponse(payload)).toThrow(/is 40 wide/);
  });

  it("rejects characters that are missing from the legend", () => {
    const payload = corrupt((clone) => {
      clone.rows[0] = `?${clone.rows[0]!.slice(1)}`;
    });
    expect(() => assertValidMapResponse(payload)).toThrow(/not in the legend/);
  });

  it("rejects invalid grid dimensions", () => {
    const payload = corrupt((clone) => {
      clone.grid.width = 0;
    });
    expect(() => assertValidMapResponse(payload)).toThrow(/invalid grid dimensions/);
  });

  it("rejects an environment without rooms", () => {
    const payload = corrupt((clone) => {
      clone.rooms = [];
    });
    expect(() => assertValidMapResponse(payload)).toThrow(/no rooms/);
  });
});

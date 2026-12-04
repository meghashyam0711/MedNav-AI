"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { ApiError, API_BASE_URL, EnvironmentDataError } from "@/lib/api/client";
import { fetchLayouts, fetchMap } from "@/lib/api/environment";
import { EnvironmentModel } from "@/lib/map/environmentModel";
import type { LayoutSummary, MapResponse } from "@/types/environment";

export type EnvironmentStatus = "loading" | "ready" | "error";

export interface EnvironmentError {
  title: string;
  message: string;
  hint?: string;
}

export interface UseEnvironmentResult {
  status: EnvironmentStatus;
  error: EnvironmentError | null;
  map: MapResponse | null;
  model: EnvironmentModel | null;
  layouts: LayoutSummary[];
  reload: () => void;
}

function toEnvironmentError(error: unknown): EnvironmentError {
  if (error instanceof EnvironmentDataError) {
    return {
      title: "Invalid environment data",
      message: error.message,
      hint: "The backend answered, but the map payload is inconsistent. Run POST /api/environment/validate to inspect the layout.",
    };
  }
  if (error instanceof ApiError) {
    if (error.code === "network_error") {
      return {
        title: "Backend unreachable",
        message: error.message,
        hint: `Start the API with "uvicorn app.main:app --reload" and make sure it is served at ${API_BASE_URL}.`,
      };
    }
    if (error.code === "layout_not_found") {
      return { title: "Layout not found", message: error.message, hint: "Pick another layout." };
    }
    if (error.code === "invalid_layout") {
      return {
        title: "Layout rejected by validation",
        message: error.message,
        hint: "Fix the reported issues in the layout JSON file and reload.",
      };
    }
    return { title: `Request failed (${error.status})`, message: error.message };
  }
  return {
    title: "Unexpected error",
    message: error instanceof Error ? error.message : String(error),
  };
}

/** Loads the hospital environment (map + layout catalogue) from the backend. */
export function useEnvironment(layoutId: string | null): UseEnvironmentResult {
  const [status, setStatus] = useState<EnvironmentStatus>("loading");
  const [error, setError] = useState<EnvironmentError | null>(null);
  const [map, setMap] = useState<MapResponse | null>(null);
  const [layouts, setLayouts] = useState<LayoutSummary[]>([]);
  const [reloadToken, setReloadToken] = useState(0);

  const reload = useCallback(() => setReloadToken((token) => token + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    setStatus("loading");
    setError(null);

    void (async () => {
      try {
        const [mapResponse, layoutList] = await Promise.all([
          fetchMap(layoutId ?? undefined, controller.signal),
          fetchLayouts(controller.signal),
        ]);
        if (cancelled) return;
        setMap(mapResponse);
        setLayouts(layoutList);
        setStatus("ready");
      } catch (caught) {
        if (cancelled || (caught instanceof DOMException && caught.name === "AbortError")) return;
        setError(toEnvironmentError(caught));
        setStatus("error");
      }
    })();

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [layoutId, reloadToken]);

  const model = useMemo(() => (map ? new EnvironmentModel(map) : null), [map]);

  return { status, error, map, model, layouts, reload };
}

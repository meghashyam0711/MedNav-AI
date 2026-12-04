"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { AppNav } from "@/components/AppNav";
import { HospitalScene } from "@/components/sim/scene/HospitalScene";
import { CameraFeed } from "@/components/sim/ui/CameraFeed";
import { FpsMeter } from "@/components/sim/ui/FpsMeter";
import { ControlPanel } from "@/components/sim/ui/ControlPanel";
import { PipelineBar } from "@/components/sim/ui/PipelineBar";
import { DecisionPanel } from "@/components/sim/ui/DecisionPanel";
import { LabelLayer } from "@/components/sim/ui/LabelLayer";
import { MiniMap } from "@/components/sim/ui/MiniMap";
import { MissionPanel } from "@/components/sim/ui/MissionPanel";
import { StatusPanel } from "@/components/sim/ui/StatusPanel";
import { CameraBar, Notice } from "@/components/sim/ui/Toolbar";
import { ApiError, API_BASE_URL } from "@/lib/api/client";
import { fetchMap } from "@/lib/api/environment";
import { buildBuildingModel } from "@/lib/building/buildingModel";
import { EnvironmentModel } from "@/lib/map/environmentModel";
import { SimulationSocket, simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";
import type { MapResponse } from "@/types/environment";

/**
 * Full-screen 3D simulation. Geometry comes from `/api/environment/map` for the
 * simulation layout; robot, people, route and destination come from the
 * simulation WebSocket. Both the 3D scene and the minimap read the same stores.
 */
export default function SimulationApp() {
  const [map, setMap] = useState<MapResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [sceneReady, setSceneReady] = useState(false);
  const showMap = useStore(uiStore, (s) => s.showMap);
  const [drawer, setDrawer] = useState<"none" | "left" | "right">("none");

  useEffect(() => {
    let cancelled = false;
    setError(null);
    (async () => {
      try {
        const info = await simulationCommands.fetchInfo();
        simulationStore.set({ info });
        const payload = await fetchMap(info.layout_id);
        if (!cancelled) setMap(payload);
      } catch (caught) {
        if (cancelled) return;
        setError(
          caught instanceof ApiError && caught.code === "network_error"
            ? `The MedNav AI backend is not reachable at ${API_BASE_URL}. Start it with "uvicorn app.main:app --port 8000".`
            : caught instanceof Error
              ? caught.message
              : String(caught),
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  useEffect(() => {
    const socket = new SimulationSocket();
    socket.connect();
    return () => socket.close();
  }, []);

  const environment = useMemo(() => (map ? new EnvironmentModel(map) : null), [map]);
  const building = useMemo(() => (map ? buildBuildingModel(map) : null), [map]);

  const selectRoom = useCallback((roomId: string) => {
    uiStore.set({ selectedRoomId: roomId });
    const { priority } = uiStore.get();
    const status = simulationStore.get().snapshot?.mission.status;
    // while delivering, another room is queued (the scheduler orders the queue by priority)
    void (status === "executing" || status === "paused"
      ? simulationCommands.queueDelivery(roomId, priority)
      : simulationCommands.setDestination(roomId, priority));
  }, []);

  if (error) {
    return (
      <Screen>
        <p className="text-[15px] font-semibold text-mn-charcoal">The simulation could not start</p>
        <p className="mt-2 max-w-md text-[13px] text-mn-charcoal/70">{error}</p>
        <button
          type="button"
          onClick={() => setAttempt((n) => n + 1)}
          className="mt-4 rounded-lg bg-mn-teal px-4 py-2 text-[13px] text-white"
        >
          Try again
        </button>
      </Screen>
    );
  }
  if (!map || !environment || !building) {
    return (
      <Screen>
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-mn-stone border-t-mn-teal" />
        <p className="mt-3 text-[13px] text-mn-charcoal/70">Building the hospital…</p>
      </Screen>
    );
  }

  return (
    <main className="fixed inset-0 flex flex-col overflow-hidden bg-mn-ivory font-[system-ui] text-mn-charcoal">
      <AppNav />
      <div className="relative min-h-0 flex-1">
        <div className="absolute inset-0">
          <HospitalScene
            building={building}
            environment={environment}
            onSelectRoom={selectRoom}
            onReady={() => setSceneReady(true)}
          />
        </div>
        <LabelLayer building={building} />
        {!sceneReady ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center bg-mn-ivory">
            <div className="h-8 w-8 animate-spin rounded-full border-2 border-mn-stone border-t-mn-teal" />
            <p className="mt-3 text-[13px] text-mn-charcoal/70">Preparing the 3D hospital…</p>
          </div>
        ) : null}
        <div className="pointer-events-none absolute inset-0">
          {/* below 1100 px the side columns become drawers so the 3D view stays visible */}
          <div className="pointer-events-auto absolute left-3 top-3 z-10 flex gap-1 rounded-lg border border-mn-stone bg-mn-paper/95 p-1 text-[12px] shadow-sm min-[1100px]:hidden">
            {(["left", "right"] as const).map((side) => (
              <button
                key={side}
                type="button"
                aria-expanded={drawer === side}
                onClick={() => setDrawer(drawer === side ? "none" : side)}
                className={`rounded-md px-2.5 py-1 ${drawer === side ? "bg-mn-teal text-white" : "text-mn-charcoal/75"}`}
              >
                {side === "left" ? "Delivery & controls" : "Map & status"}
              </button>
            ))}
          </div>
          <div
            className={`scroll-thin absolute bottom-3 left-3 top-14 w-[min(330px,calc(100%-24px))] flex-col gap-3 overflow-y-auto min-[1100px]:top-3 min-[1100px]:flex [&>*]:shrink-0 ${
              drawer === "left" ? "z-20 flex" : "hidden"
            }`}
          >
            <MissionPanel rooms={map.rooms} onSelectRoom={selectRoom} />
            <ControlPanel />
          </div>
          <div
            className={`scroll-thin absolute bottom-3 right-3 top-14 max-w-[calc(100%-24px)] flex-col items-end gap-3 overflow-y-auto min-[1100px]:top-3 min-[1100px]:flex [&>*]:max-w-full [&>*]:shrink-0 ${
              drawer === "right" ? "z-20 flex" : "hidden"
            }`}
          >
            {showMap ? <MiniMap map={map} building={building} environment={environment} onSelectRoom={selectRoom} /> : null}
            <DecisionPanel />
            <CameraFeed />
            <StatusPanel />
          </div>
          <div className="absolute left-1/2 top-3 -translate-x-1/2">
            <Notice />
          </div>
          <div className="absolute bottom-3 left-1/2 flex max-w-[calc(100%-24px)] -translate-x-1/2 flex-col items-center gap-2">
            <div className="hidden min-[1100px]:block">
              <FpsMeter />
            </div>
            <div className="max-w-full overflow-x-auto">
              <CameraBar />
            </div>
            <div className="hidden min-[1400px]:block">
              <PipelineBar />
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}

function Screen({ children }: { children: React.ReactNode }) {
  return (
    <main className="fixed inset-0 flex flex-col items-center justify-center bg-mn-ivory p-6 text-center">{children}</main>
  );
}

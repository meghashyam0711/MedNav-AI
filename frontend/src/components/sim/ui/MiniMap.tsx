"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import type { BuildingModel } from "@/lib/building/buildingModel";
import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { fitMinimap, minimapToWorld, worldToCell } from "@/lib/sim/coords";
import { liveFrame, sampleLiveFrame } from "@/lib/sim/liveFrame";
import { drawDynamicLayer, drawStaticPlan } from "@/lib/sim/minimapRenderer";
import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";
import type { MapResponse } from "@/types/environment";

export interface MiniMapProps {
  map: MapResponse;
  building: BuildingModel;
  environment: EnvironmentModel;
  onSelectRoom: (roomId: string) => void;
}

const SIZES = { compact: 340, large: 600 } as const;

/** Floating top-right plan: same geometry, coordinates and state as the 3D view. */
export function MiniMap({ map, building, environment, onSelectRoom }: MiniMapProps) {
  const expanded = useStore(uiStore, (s) => s.mapExpanded);
  const [large, setLarge] = useState(false);
  const width = large ? SIZES.large : SIZES.compact;
  const height = Math.round((width * building.frame.heightM) / building.frame.widthM);
  const transform = useMemo(() => fitMinimap(building.frame, width, height, 4), [building.frame, width, height]);

  const staticRef = useRef<HTMLCanvasElement>(null);
  const dynamicRef = useRef<HTMLCanvasElement>(null);
  const [hoverName, setHoverName] = useState<string | null>(null);

  // static plan
  useEffect(() => {
    const canvas = staticRef.current;
    if (!canvas || !expanded) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    drawStaticPlan(ctx, map, building, transform, true);
  }, [map, building, transform, width, height, expanded]);

  // dynamic layer at display rate
  useEffect(() => {
    const canvas = dynamicRef.current;
    if (!canvas || !expanded) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    let frame = 0;
    const draw = () => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (!liveFrame.ready) sampleLiveFrame(performance.now());
      const ui = uiStore.get();
      const destinationId = simulationStore.get().snapshot?.mission.destination_room_id ?? null;
      const missionStatus = simulationStore.get().snapshot?.mission.status;
      const find = (id: string | null) => (id ? environment.roomById(id) : null);
      drawDynamicLayer(ctx, {
        building,
        t: transform,
        live: liveFrame,
        hovered: find(ui.hoveredRoomId),
        selected: find(ui.selectedRoomId),
        destination: missionStatus === "cancelled" ? null : find(destinationId),
      });
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [building, environment, transform, width, height, expanded]);

  const roomAtEvent = (event: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const world = minimapToWorld(transform, event.clientX - rect.left, event.clientY - rect.top);
    const { cx, cy } = worldToCell(building.frame, world.x, world.y);
    return environment.roomAt(cx, cy);
  };

  return (
    <section className="pointer-events-auto overflow-hidden rounded-xl border border-mn-stone bg-mn-paper/95 shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <header className="flex items-center justify-between gap-3 px-3 py-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Floor plan</p>
          <p className="text-[11px] text-mn-charcoal/70">{hoverName ?? "Click a room to send the robot"}</p>
        </div>
        <div className="flex items-center gap-1">
          {expanded ? (
            <button
              type="button"
              onClick={() => setLarge((v) => !v)}
              className="rounded-md px-2 py-1 text-[11px] text-mn-charcoal/80 hover:bg-mn-stone/60"
              title={large ? "Smaller map" : "Larger map with more room names"}
            >
              {large ? "Smaller" : "Larger"}
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => uiStore.set({ mapExpanded: !expanded })}
            className="rounded-md px-2 py-1 text-[11px] font-medium text-mn-teal hover:bg-mn-stone/60"
            aria-expanded={expanded}
          >
            {expanded ? "Collapse" : "Show map"}
          </button>
        </div>
      </header>
      {expanded ? (
        <div className="relative border-t border-mn-stone/80" style={{ width, height }}>
          <canvas ref={staticRef} className="absolute inset-0" style={{ width, height }} />
          <canvas
            ref={dynamicRef}
            className="absolute inset-0 cursor-pointer"
            style={{ width, height }}
            onMouseMove={(event) => {
              const room = roomAtEvent(event);
              setHoverName(room ? `${room.name}${room.restricted ? " · restricted" : ""}` : null);
              const id = room?.id ?? null;
              if (uiStore.get().hoveredRoomId !== id) uiStore.set({ hoveredRoomId: id });
            }}
            onMouseLeave={() => {
              setHoverName(null);
              uiStore.set({ hoveredRoomId: null });
            }}
            onClick={(event) => {
              const room = roomAtEvent(event);
              if (room) onSelectRoom(room.id);
            }}
          />
          <Legend />
        </div>
      ) : null}
    </section>
  );
}

function Legend() {
  return (
    <div className="pointer-events-none absolute bottom-1.5 left-1.5 flex gap-2 rounded bg-mn-paper/85 px-1.5 py-0.5 text-[9px] text-mn-charcoal/80">
      <span className="flex items-center gap-1">
        <i className="inline-block h-2 w-2 rotate-45 bg-mn-teal" /> Robot
      </span>
      <span className="flex items-center gap-1">
        <i className="inline-block h-[3px] w-3 bg-mn-teal" /> Route
      </span>
      <span className="flex items-center gap-1">
        <i className="inline-block h-2 w-2 rounded-full border border-mn-charcoal/60 bg-[#8d7a68]" /> People
      </span>
      <span className="flex items-center gap-1">
        <i className="inline-block h-2 w-2 bg-[repeating-linear-gradient(45deg,#C68D62_0_1px,transparent_1px_3px)]" /> Restricted
      </span>
      <span className="flex items-center gap-1">
        <i className="inline-block h-2 w-2 bg-[#7a6a58]" /> Obstacle
      </span>
      <span className="flex items-center gap-1">
        <i className="inline-block h-0.5 w-3 bg-[#7d6aa8]" /> Predicted
      </span>
    </div>
  );
}

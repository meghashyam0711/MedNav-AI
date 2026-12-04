"use client";

import type { BuildingModel } from "@/lib/building/buildingModel";
import { rectToWorld } from "@/lib/building/buildingModel";
import { worldToScene } from "@/lib/sim/coords";
import { registerLabel } from "@/lib/sim/labelRegistry";
import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";

/** Department names plus hovered / selected / destination room labels (DOM overlay). */
export function LabelLayer({ building }: { building: BuildingModel }) {
  const show = useStore(uiStore, (s) => s.showLabels);
  const mode = useStore(uiStore, (s) => s.cameraMode);
  const hovered = useStore(uiStore, (s) => s.hoveredRoomId);
  const selected = useStore(uiStore, (s) => s.selectedRoomId);
  const destination = useStore(simulationStore, (s) =>
    s.snapshot && s.snapshot.mission.status !== "cancelled" ? s.snapshot.mission.destination_room_id : null,
  );
  const firstPerson = mode === "pov" || mode === "follow";

  const slots = [
    { key: "destination", id: destination },
    { key: "selected", id: selected !== destination ? selected : null },
    { key: "hovered", id: hovered !== selected && hovered !== destination ? hovered : null },
  ];

  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden">
      {building.departments.map((dept) => {
        const anchor = show && !firstPerson ? worldToScene(building.frame, dept.center.x, dept.center.y, 3.6) : null;
        return (
          <div
            key={dept.name}
            ref={(el) => registerLabel(`dept-${dept.name}`, el, anchor)}
            className="absolute left-0 top-0 whitespace-nowrap rounded-full bg-mn-ivory/90 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-charcoal shadow-sm ring-1 ring-mn-stone"
            style={{ display: "none" }}
          >
            {dept.name}
          </div>
        );
      })}
      {slots.map(({ key, id }) => {
        const room = id ? building.rooms.find((r) => r.id === id) ?? null : null;
        const rect = room ? rectToWorld(building.frame, room.bounds, 0) : null;
        const anchor = rect ? worldToScene(building.frame, rect.x + rect.w / 2, rect.y + rect.h / 2, 2.6) : null;
        return (
          <div
            key={key}
            ref={(el) => registerLabel(`room-${key}`, el, anchor)}
            className="absolute left-0 top-0 whitespace-nowrap rounded-md bg-white/95 px-2.5 py-1.5 text-center shadow-md ring-1 ring-mn-stone"
            style={{ display: "none" }}
          >
            {room ? (
              <>
                <div className="text-[12px] font-semibold text-mn-charcoal">{room.name}</div>
                <div className="text-[10px] text-mn-teal">
                  {room.department ?? "Hospital"}
                  {room.restricted ? " · Restricted area" : key === "destination" ? " · Destination" : ""}
                </div>
              </>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

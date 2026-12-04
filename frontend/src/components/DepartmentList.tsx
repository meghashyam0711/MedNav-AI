"use client";

import { Panel } from "@/components/Panel";
import { departmentStyle } from "@/lib/map/theme";
import type { RoomRecord } from "@/types/environment";

export interface DepartmentListProps {
  rooms: RoomRecord[];
  selectedRoomId: string | null;
  onSelect: (roomId: string | null) => void;
}

export function DepartmentList({
  rooms,
  selectedRoomId,
  onSelect,
}: DepartmentListProps): React.JSX.Element {
  return (
    <Panel title="Departments" subtitle={`${rooms.length} rooms in this layout`}>
      <ul className="max-h-64 space-y-1 overflow-y-auto pr-1">
        {rooms.map((room) => {
          const style = departmentStyle(room.type);
          const selected = room.id === selectedRoomId;
          return (
            <li key={room.id}>
              <button
                type="button"
                onClick={() => onSelect(selected ? null : room.id)}
                className={`flex w-full items-center gap-2 rounded-md border px-2 py-1.5 text-left text-xs transition ${
                  selected
                    ? "border-accent/60 bg-accent/10 text-slate-100"
                    : "border-transparent bg-surface-850 text-slate-300 hover:border-surface-600"
                }`}
              >
                <span
                  aria-hidden
                  className="inline-block h-3 w-3 shrink-0 rounded-sm border"
                  style={{ backgroundColor: style.fill, borderColor: style.stroke }}
                />
                <span className="flex-1 truncate">{room.name}</span>
                <span className="font-mono text-[10px] text-slate-500">{room.area_m2} m&sup2;</span>
              </button>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

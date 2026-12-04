"use client";

import { Panel } from "@/components/Panel";
import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { OBSTACLE_LABELS, departmentStyle } from "@/lib/map/theme";
import type { RoomRecord } from "@/types/environment";

export interface RoomInspectorProps {
  model: EnvironmentModel;
  roomId: string | null;
  onClear: () => void;
}

export function RoomInspector({ model, roomId, onClear }: RoomInspectorProps): React.JSX.Element {
  const room = model.roomById(roomId);

  if (!room) {
    return (
      <Panel title="Room information">
        <p className="text-xs leading-relaxed text-slate-400">
          Select a department on the map or in the list to inspect its coordinates, floor area, doors
          and obstacles.
        </p>
      </Panel>
    );
  }

  const style = departmentStyle(room.type);
  const obstacles = model.configuredObstacles.filter((obstacle) => obstacle.room_id === room.id);

  return (
    <Panel
      title="Room information"
      subtitle={style.label}
      actions={
        <button
          type="button"
          onClick={onClear}
          className="rounded-md border border-surface-600 px-2 py-1 text-[11px] text-slate-400 transition hover:border-accent hover:text-accent"
        >
          Clear
        </button>
      }
    >
      <div className="space-y-3">
        <div className="flex items-center gap-2">
          <span
            aria-hidden
            className="inline-block h-4 w-4 rounded border"
            style={{ backgroundColor: style.fill, borderColor: style.stroke }}
          />
          <p className="text-sm font-semibold text-slate-100">{room.name}</p>
        </div>

        <dl className="space-y-1.5 text-xs">
          <Row label="Identifier" value={<code className="text-slate-200">{room.id}</code>} />
          <Row label="Footprint" value={formatBounds(room)} />
          <Row
            label="Floor (interior)"
            value={room.interior_bounds ? formatRect(room.interior_bounds) : "-"}
          />
          <Row label="Centre cell" value={`(${room.center.x}, ${room.center.y})`} />
          <Row
            label="Access point"
            value={room.access_point ? `(${room.access_point.x}, ${room.access_point.y})` : "-"}
          />
          <Row label="Area" value={`${room.area_cells} cells / ${room.area_m2} m²`} />
          <Row
            label="Walkable"
            value={`${room.walkable_cells} cells (${room.blocked_cells} blocked)`}
          />
        </dl>

        <div>
          <p className="mb-1 text-[11px] uppercase tracking-wide text-slate-500">
            Doors ({room.doors.length})
          </p>
          <ul className="space-y-1">
            {room.doors.map((door) => (
              <li key={door.id} className="rounded-md bg-surface-850 px-2 py-1 font-mono text-[11px] text-slate-300">
                {door.id} · {formatRect(door.bounds)} · {door.cell_count} cells
              </li>
            ))}
          </ul>
        </div>

        <div>
          <p className="mb-1 text-[11px] uppercase tracking-wide text-slate-500">
            Obstacles ({obstacles.length})
          </p>
          {obstacles.length === 0 ? (
            <p className="text-xs text-slate-500">No configured obstacles in this room.</p>
          ) : (
            <ul className="max-h-40 space-y-1 overflow-y-auto pr-1">
              {obstacles.map((obstacle) => (
                <li
                  key={obstacle.id}
                  className="rounded-md bg-surface-850 px-2 py-1 text-[11px] text-slate-300"
                >
                  <span className="text-slate-200">{obstacle.name}</span>
                  <span className="text-slate-500"> · {OBSTACLE_LABELS[obstacle.type]} · </span>
                  <span className="font-mono">{formatRect(obstacle.bounds)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Panel>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }): React.JSX.Element {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right font-mono text-[11px] text-slate-200">{value}</dd>
    </div>
  );
}

function formatBounds(room: RoomRecord): string {
  return formatRect(room.bounds);
}

function formatRect(rect: { x: number; y: number; width: number; height: number }): string {
  return `x ${rect.x}-${rect.x + rect.width - 1}, y ${rect.y}-${rect.y + rect.height - 1}`;
}

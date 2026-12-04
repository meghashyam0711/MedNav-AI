"use client";

import type { CellInfo } from "@/lib/map/environmentModel";

/** Bottom strip of the canvas card: live read-out of the hovered grid cell. */
export function CellStatusStrip({ cell }: { cell: CellInfo | null }): React.JSX.Element {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-surface-700 bg-surface-850 px-3 py-2 font-mono text-[11px] text-slate-400">
      {cell ? (
        <>
          <Field label="cell">
            ({cell.x}, {cell.y})
          </Field>
          <Field label="world">
            {cell.worldX.toFixed(2)} m, {cell.worldY.toFixed(2)} m
          </Field>
          <Field label="type">{cell.label}</Field>
          <Field label="state">
            <span className={cell.walkable ? "text-emerald-400" : "text-rose-400"}>
              {cell.walkable ? "walkable" : "blocked"}
            </span>
          </Field>
          {cell.room ? <Field label="room">{cell.room.name}</Field> : null}
          {cell.corridor ? <Field label="corridor">{cell.corridor.name}</Field> : null}
          {cell.obstacle ? <Field label="obstacle">{cell.obstacle.name}</Field> : null}
        </>
      ) : (
        <span>
          Hover the map for cell details &middot; drag to pan &middot; scroll to zoom &middot; click a
          department to inspect it
        </span>
      )}
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }): React.JSX.Element {
  return (
    <span className="flex items-center gap-1.5">
      <span className="uppercase tracking-wide text-slate-500">{label}</span>
      <span className="text-slate-200">{children}</span>
    </span>
  );
}

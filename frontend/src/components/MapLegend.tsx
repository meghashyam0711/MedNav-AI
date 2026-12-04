"use client";

import { Panel } from "@/components/Panel";
import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { CANVAS_COLORS, CORRIDOR_STYLES, departmentStyle } from "@/lib/map/theme";
import type { RoomType } from "@/types/environment";

/** Legend derived from the data that is actually present in the loaded map. */
export function MapLegend({ model }: { model: EnvironmentModel }): React.JSX.Element {
  const presentTypes = Array.from(new Set(model.rooms.map((room) => room.type))) as RoomType[];
  const corridorKinds = Array.from(new Set(model.corridors.map((corridor) => corridor.kind)));

  return (
    <Panel title="Legend" subtitle="Rendered directly from the backend grid encoding">
      <div className="space-y-3">
        <div>
          <p className="mb-1.5 text-[11px] uppercase tracking-wide text-slate-500">Departments</p>
          <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 xl:grid-cols-1">
            {presentTypes.map((type) => {
              const style = departmentStyle(type);
              return (
                <li key={type} className="flex items-center gap-2 text-xs text-slate-300">
                  <Swatch fill={style.fill} stroke={style.stroke} />
                  {style.label}
                </li>
              );
            })}
          </ul>
        </div>

        <div>
          <p className="mb-1.5 text-[11px] uppercase tracking-wide text-slate-500">Structure</p>
          <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 xl:grid-cols-1">
            {corridorKinds.map((kind) => (
              <li key={kind} className="flex items-center gap-2 text-xs text-slate-300">
                <Swatch fill={CORRIDOR_STYLES[kind].fill} stroke="#475569" />
                {CORRIDOR_STYLES[kind].label}
              </li>
            ))}
            <li className="flex items-center gap-2 text-xs text-slate-300">
              <Swatch fill={CANVAS_COLORS.wall} stroke={CANVAS_COLORS.wall} />
              Wall (blocked)
            </li>
            <li className="flex items-center gap-2 text-xs text-slate-300">
              <Swatch fill={CANVAS_COLORS.door} stroke={CANVAS_COLORS.door} />
              Door (walkable)
            </li>
            <li className="flex items-center gap-2 text-xs text-slate-300">
              <Swatch fill={CANVAS_COLORS.obstacle} stroke={CANVAS_COLORS.obstacleEdge} />
              Static obstacle
            </li>
          </ul>
        </div>
      </div>
    </Panel>
  );
}

function Swatch({ fill, stroke }: { fill: string; stroke: string }): React.JSX.Element {
  return (
    <span
      aria-hidden
      className="inline-block h-3.5 w-3.5 shrink-0 rounded-sm border"
      style={{ backgroundColor: fill, borderColor: stroke }}
    />
  );
}

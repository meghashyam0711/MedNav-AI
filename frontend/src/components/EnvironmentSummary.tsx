"use client";

import { Panel } from "@/components/Panel";
import type { EnvironmentStats, GridInfo } from "@/types/environment";

export interface EnvironmentSummaryProps {
  grid: GridInfo;
  stats: EnvironmentStats;
  layoutName: string;
  description: string;
}

export function EnvironmentSummary({
  grid,
  stats,
  layoutName,
  description,
}: EnvironmentSummaryProps): React.JSX.Element {
  const fullyConnected = stats.reachable_cells === stats.walkable_cells;

  return (
    <Panel title="Environment" subtitle={layoutName}>
      <p className="mb-3 text-xs leading-relaxed text-slate-400">{description}</p>
      <dl className="grid grid-cols-2 gap-2 text-xs">
        <Metric label="Grid" value={`${grid.width} x ${grid.height}`} hint="cells" />
        <Metric
          label="Footprint"
          value={`${grid.width_m} x ${grid.height_m}`}
          hint={`m (${grid.cell_size_m} m/cell)`}
        />
        <Metric label="Departments" value={String(stats.room_count)} hint="rooms" />
        <Metric label="Corridors" value={String(stats.corridor_count)} hint="segments" />
        <Metric label="Doors" value={String(stats.door_count)} hint="openings" />
        <Metric label="Obstacles" value={String(stats.obstacle_count)} hint="incl. walls/doors" />
        <Metric
          label="Walkable"
          value={`${(stats.walkable_ratio * 100).toFixed(1)}%`}
          hint={`${stats.walkable_cells} of ${stats.total_cells} cells`}
        />
        <Metric
          label="Reachable"
          value={fullyConnected ? "100%" : `${((stats.reachable_cells / stats.walkable_cells) * 100).toFixed(1)}%`}
          hint={fullyConnected ? "single connected region" : "isolated areas present"}
          tone={fullyConnected ? "ok" : "warn"}
        />
      </dl>
    </Panel>
  );
}

function Metric({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "default" | "ok" | "warn";
}): React.JSX.Element {
  const toneClass =
    tone === "ok" ? "text-emerald-400" : tone === "warn" ? "text-amber-400" : "text-slate-100";
  return (
    <div className="rounded-lg border border-surface-700 bg-surface-850 px-2.5 py-2">
      <dt className="text-[10px] uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className={`font-mono text-sm ${toneClass}`}>{value}</dd>
      {hint ? <dd className="text-[10px] text-slate-500">{hint}</dd> : null}
    </div>
  );
}

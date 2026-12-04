"use client";

import type { DisplayOptions } from "@/lib/map/renderer";
import type { LayoutSummary } from "@/types/environment";

export interface MapToolbarProps {
  layouts: LayoutSummary[];
  activeLayoutId: string;
  onLayoutChange: (layoutId: string) => void;
  options: DisplayOptions;
  onOptionsChange: (options: DisplayOptions) => void;
  onReload: () => void;
  busy: boolean;
}

const TOGGLES: { key: keyof DisplayOptions; label: string; hint: string }[] = [
  { key: "showObstacles", label: "Obstacles", hint: "Show static obstacles (furniture, equipment, racks)" },
  { key: "showWalkability", label: "Walkability", hint: "Tint walkable cells green and blocked cells red" },
  { key: "showGrid", label: "Grid", hint: "Show grid cell lines (visible when zoomed in)" },
  { key: "showLabels", label: "Labels", hint: "Show department names on the map" },
];

export function MapToolbar({
  layouts,
  activeLayoutId,
  onLayoutChange,
  options,
  onOptionsChange,
  onReload,
  busy,
}: MapToolbarProps): React.JSX.Element {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-surface-700 bg-surface-900 px-3 py-2">
      <div className="flex items-center gap-2">
        <label htmlFor="layout-select" className="text-xs uppercase tracking-wide text-slate-500">
          Layout
        </label>
        <select
          id="layout-select"
          value={activeLayoutId}
          onChange={(event) => onLayoutChange(event.target.value)}
          className="rounded-md border border-surface-600 bg-surface-850 px-2 py-1.5 text-sm text-slate-100 outline-none focus:border-accent"
        >
          {layouts.length === 0 ? <option value={activeLayoutId}>{activeLayoutId}</option> : null}
          {layouts.map((layout) => (
            <option key={layout.id} value={layout.id}>
              {layout.name} ({layout.width}x{layout.height}, {layout.room_count} rooms)
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={onReload}
          disabled={busy}
          className="rounded-md border border-surface-600 bg-surface-850 px-2.5 py-1.5 text-sm text-slate-200 transition hover:border-accent hover:text-accent disabled:opacity-50"
        >
          {busy ? "Loading..." : "Reload"}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {TOGGLES.map((toggle) => {
          const active = options[toggle.key];
          return (
            <button
              key={toggle.key}
              type="button"
              title={toggle.hint}
              aria-pressed={active}
              onClick={() => onOptionsChange({ ...options, [toggle.key]: !active })}
              className={`rounded-md border px-2.5 py-1.5 text-xs font-medium transition ${
                active
                  ? "border-accent/60 bg-accent/15 text-accent"
                  : "border-surface-600 bg-surface-850 text-slate-400 hover:text-slate-200"
              }`}
            >
              {toggle.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

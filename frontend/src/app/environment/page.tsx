"use client";

import Link from "next/link";
import { useState } from "react";

import { DepartmentList } from "@/components/DepartmentList";
import { EnvironmentSummary } from "@/components/EnvironmentSummary";
import { HospitalMapCanvas } from "@/components/HospitalMapCanvas";
import { MapLegend } from "@/components/MapLegend";
import { MapToolbar } from "@/components/MapToolbar";
import { RoomInspector } from "@/components/RoomInspector";
import { ErrorView, LoadingView } from "@/components/StatusView";
import { useEnvironment } from "@/hooks/useEnvironment";
import { API_BASE_URL } from "@/lib/api/client";
import type { DisplayOptions } from "@/lib/map/renderer";

const DEFAULT_OPTIONS: DisplayOptions = {
  showObstacles: true,
  showWalkability: false,
  showGrid: true,
  showLabels: true,
};

export default function HomePage(): React.JSX.Element {
  const [layoutId, setLayoutId] = useState<string | null>(null);
  const [selectedRoomId, setSelectedRoomId] = useState<string | null>(null);
  const [options, setOptions] = useState<DisplayOptions>(DEFAULT_OPTIONS);

  const { status, error, map, model, layouts, reload } = useEnvironment(layoutId);

  const handleLayoutChange = (nextLayoutId: string): void => {
    setSelectedRoomId(null);
    setLayoutId(nextLayoutId);
  };

  return (
    <main className="flex min-h-screen flex-col gap-4 p-4 xl:h-screen xl:overflow-hidden">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-accent">
            Phase 1 · Hospital Environment
          </p>
          <h1 className="text-xl font-semibold text-slate-50">MedNav AI</h1>
          <p className="text-xs text-slate-500">
            Autonomous hospital delivery robot · custom 2D simulation environment
          </p>
        </div>
        <div className="text-right text-[11px] text-slate-500">
          <p>
            <Link href="/" className="text-accent underline-offset-2 hover:underline">
              Open 3D simulation
            </Link>
          </p>
          <p>
            Backend <code className="text-slate-300">{API_BASE_URL}</code>
          </p>
          {map ? (
            <p>
              Layout <code className="text-slate-300">{map.layout_id}</code> v{map.version}
            </p>
          ) : null}
        </div>
      </header>

      <MapToolbar
        layouts={layouts}
        activeLayoutId={map?.layout_id ?? layoutId ?? ""}
        onLayoutChange={handleLayoutChange}
        options={options}
        onOptionsChange={setOptions}
        onReload={reload}
        busy={status === "loading"}
      />

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 xl:grid-cols-[17rem_minmax(0,1fr)_20rem]">
        <aside className="order-2 space-y-4 xl:order-1 xl:overflow-y-auto xl:pr-1">
          {map ? (
            <EnvironmentSummary
              grid={map.grid}
              stats={map.stats}
              layoutName={map.layout_name}
              description={map.description}
            />
          ) : null}
          {model ? <MapLegend model={model} /> : null}
        </aside>

        <section className="order-1 h-[62vh] min-h-[360px] xl:order-2 xl:h-auto">
          {status === "error" && error ? (
            <ErrorView error={error} onRetry={reload} />
          ) : model ? (
            <HospitalMapCanvas
              model={model}
              options={options}
              selectedRoomId={selectedRoomId}
              onSelectRoom={setSelectedRoomId}
            />
          ) : (
            <LoadingView />
          )}
        </section>

        <aside className="order-3 space-y-4 xl:overflow-y-auto xl:pr-1">
          {model ? (
            <>
              <RoomInspector
                model={model}
                roomId={selectedRoomId}
                onClear={() => setSelectedRoomId(null)}
              />
              <DepartmentList
                rooms={model.rooms}
                selectedRoomId={selectedRoomId}
                onSelect={setSelectedRoomId}
              />
            </>
          ) : null}
        </aside>
      </div>
    </main>
  );
}

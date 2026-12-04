"use client";

import Link from "next/link";
import { useState } from "react";

import { Card, PageShell } from "@/components/AppNav";
import { useLiveSimulation } from "@/components/charts";
import { apiClient } from "@/lib/api/client";
import { simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { type GraphicsQuality, QUALITY_PRESETS, setQuality, uiStore } from "@/lib/sim/uiStore";

const QUALITIES: { id: GraphicsQuality; text: string }[] = [
  { id: "auto", text: "Adaptive: lowers / raises the pixel ratio with the measured frame rate (target 50-58 FPS)" },
  { id: "low", text: "Pixel ratio ≤ 1, no shadows, no MSAA" },
  { id: "medium", text: "Pixel ratio ≤ 1.25, 2048 shadow map" },
  { id: "high", text: "Pixel ratio ≤ 1.5, 4096 shadow map, MSAA" },
  { id: "ultra", text: "Pixel ratio ≤ 2, 4096 shadow map, MSAA" },
];

export default function SettingsPage() {
  useLiveSimulation();
  const quality = useStore(uiStore, (s) => s.quality);
  const snapshot = useStore(simulationStore, (s) => s.snapshot);
  const [thresholds, setThresholds] = useState({ moderate: 0.3, high: 0.55, critical: 0.75 });
  const [msg, setMsg] = useState<string | null>(null);

  const saveThresholds = async () => {
    try {
      await apiClient.put("/api/decision/config", thresholds);
      setMsg("Thresholds saved");
    } catch (e) {
      setMsg(String(e));
    }
  };

  return (
    <PageShell title="Settings">
      <Card title="Graphics quality">
        <div className="space-y-1.5">
          {QUALITIES.map((q) => (
            <label key={q.id} className="flex cursor-pointer items-start gap-2">
              <input type="radio" name="quality" checked={quality === q.id} onChange={() => setQuality(q.id)} className="mt-1" />
              <span>
                <span className="font-medium capitalize">{q.id}</span>
                <span className="ml-2 text-mn-charcoal/60">{q.text}</span>
              </span>
            </label>
          ))}
        </div>
        <p className="mt-2 text-[12px] text-mn-charcoal/55">
          Applied the next time the 3D view renders. Presets: {Object.keys(QUALITY_PRESETS).join(", ")}. Stored in this browser only.
        </p>
      </Card>

      <Card title="Simulation">
        {snapshot ? (
          <div className="flex flex-wrap items-center gap-4 text-[12.5px]">
            <label className="flex items-center gap-2">Roaming people
              <input type="number" min={0} max={60} defaultValue={snapshot.pedestrians.length}
                onBlur={(e) => simulationCommands.settings({ pedestrian_count: Number(e.target.value) })}
                className="w-20 rounded-md border border-mn-stone bg-white px-2 py-1" />
            </label>
            <label className="flex items-center gap-2">Time scale
              <select defaultValue={snapshot.time_scale} onChange={(e) => simulationCommands.settings({ time_scale: Number(e.target.value) })} className="rounded-md border border-mn-stone bg-white px-2 py-1">
                {[0.5, 1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}×</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2">Robot max speed (m/s)
              <input type="number" step={0.1} min={0.2} max={2} defaultValue={snapshot.robot.max_speed}
                onBlur={(e) => simulationCommands.settings({ max_speed: Number(e.target.value) })}
                className="w-20 rounded-md border border-mn-stone bg-white px-2 py-1" />
            </label>
          </div>
        ) : (
          <p className="text-mn-charcoal/60">Connecting…</p>
        )}
      </Card>

      <Card title="Decision risk thresholds" actions={<button type="button" onClick={saveThresholds} className="rounded-md bg-mn-teal px-3 py-1.5 text-[12px] text-white">Save</button>}>
        <div className="flex flex-wrap gap-4 text-[12.5px]">
          {(["moderate", "high", "critical"] as const).map((k) => (
            <label key={k} className="flex items-center gap-2 capitalize">{k}
              <input type="number" step={0.05} min={0} max={1} value={thresholds[k]}
                onChange={(e) => setThresholds((t) => ({ ...t, [k]: Number(e.target.value) }))}
                className="w-20 rounded-md border border-mn-stone bg-white px-2 py-1" />
            </label>
          ))}
        </div>
        <p className="mt-2 text-[12px] text-mn-charcoal/55">Must satisfy moderate &lt; high &lt; critical. The imminent-collision floor and the SafetyGuard are not configurable here.</p>
        {msg ? <p className="mt-1 text-[12px] text-mn-teal">{msg}</p> : null}
      </Card>

      <Card title="Other views">
        <Link href="/environment" className="text-mn-teal underline-offset-2 hover:underline">2D grid environment (layout inspector)</Link>
      </Card>
    </PageShell>
  );
}

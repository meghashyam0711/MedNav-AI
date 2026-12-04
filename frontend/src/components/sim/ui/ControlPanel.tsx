"use client";

import { useEffect, useState } from "react";

import { type ScenarioSummary, simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";

export const LOCAL_PLANNERS = [
  { id: "pure_pursuit", label: "Pure Pursuit" },
  { id: "pid", label: "PID tracking" },
  { id: "dwa", label: "DWA" },
  { id: "orca", label: "ORCA" },
  { id: "ppo", label: "PPO (learned)" },
];
export const PREDICTORS = [
  { id: "cv", label: "Constant velocity" },
  { id: "kalman", label: "Kalman" },
  { id: "lstm", label: "LSTM" },
];
const PREDICTOR_ID: Record<string, string> = { constant_velocity_baseline: "cv", kalman_cv: "kalman", lstm: "lstm" };

/** Simulation controls, scenario selection, overlay toggles and algorithm selection. */
export function ControlPanel() {
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const snapshot = useStore(simulationStore, (s) => s.snapshot);
  const busy = useStore(simulationStore, (s) => s.busy);
  const ui = useStore(uiStore, (s) => s);
  useEffect(() => {
    simulationCommands.listScenarios().then(setScenarios).catch(() => setScenarios([]));
  }, []);
  if (!snapshot) return null;
  const running = snapshot.running;
  const scenario = snapshot.scenario;
  const nav = snapshot.navigation;
  const planner = nav?.local_planner ?? "pure_pursuit";
  const predictor = PREDICTOR_ID[nav?.predictor ?? ""] ?? "cv";
  const strategy = snapshot.decision?.strategy ?? "fuzzy";

  return (
    <section className="pointer-events-auto w-[330px] rounded-xl border border-mn-stone bg-mn-paper/95 p-4 text-[12px] shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Simulation controls</p>
      <div className="mt-2 flex items-center gap-1.5">
        <IconButton label={running ? "Pause simulation" : "Run simulation"} onClick={() => simulationCommands.settings({ running: !running })}>
          {running ? <path d="M7 5h3v14H7zM14 5h3v14h-3z" /> : <path d="M7 4l12 8-12 8z" />}
        </IconButton>
        <IconButton label="Reset" onClick={() => (scenario ? simulationCommands.resetScenario() : simulationCommands.reset())}>
          <path d="M12 5a7 7 0 1 1-6.6 4.7l1.9.6A5 5 0 1 0 12 7v3L7.5 6 12 2z" />
        </IconButton>
        <span className="ml-auto text-mn-charcoal/60">Speed</span>
        {[0.5, 1, 2, 4].map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => simulationCommands.settings({ time_scale: s })}
            className={`rounded-md px-1.5 py-0.5 text-[11px] ${snapshot.time_scale === s ? "bg-mn-teal text-white" : "border border-mn-stone text-mn-charcoal/75"}`}
          >
            {s}×
          </button>
        ))}
      </div>

      <label htmlFor="scenario" className="mt-3 block text-mn-charcoal/70">Scenario</label>
      <select
        id="scenario"
        value={scenario?.id ?? ""}
        disabled={busy}
        onChange={(e) => (e.target.value ? simulationCommands.loadScenario(e.target.value, { local_planner: planner, predictor }) : simulationCommands.clearScenario())}
        className="mt-1 w-full rounded-lg border border-mn-stone bg-white px-2 py-1.5 text-[12.5px] outline-none focus:border-mn-teal"
      >
        <option value="">Free delivery (no scenario)</option>
        {scenarios.map((s) => (
          <option key={s.id} value={s.id}>{s.name}</option>
        ))}
      </select>
      {scenario ? (
        <div className="mt-1.5 flex items-center gap-2">
          <span className="text-mn-charcoal/60">State: {scenario.state} · {scenario.elapsed_s.toFixed(0)} s</span>
          {scenario.state === "ready" ? (
            <button type="button" disabled={busy} onClick={() => simulationCommands.startScenario()} className="ml-auto rounded-md bg-mn-teal px-2.5 py-1 text-white">
              Start
            </button>
          ) : null}
          <button type="button" disabled={busy} onClick={() => simulationCommands.randomiseObstacles()} className="rounded-md border border-mn-stone px-2 py-1 text-mn-charcoal/80">
            Shuffle obstacles
          </button>
        </div>
      ) : null}

      <div className="mt-3 space-y-1.5">
        <Switch label="Lidar rays" checked={ui.showSensor} onChange={(v) => uiStore.set({ showSensor: v })} />
        <Switch label="Camera detections" checked={ui.showDetections} onChange={(v) => uiStore.set({ showDetections: v })} />
        <Switch label="Predicted paths" checked={ui.showPredictions} onChange={(v) => uiStore.set({ showPredictions: v })} />
        <Switch label="2D map" checked={ui.showMap} onChange={(v) => uiStore.set({ showMap: v })} />
      </div>

      <p className="mt-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Algorithms</p>
      <AlgoSelect id="planner" label="Local planner" value={planner} options={LOCAL_PLANNERS} onChange={(v) => simulationCommands.setAlgorithms({ local_planner: v })} />
      <AlgoSelect id="predictor" label="Prediction" value={predictor} options={PREDICTORS} onChange={(v) => simulationCommands.setAlgorithms({ predictor: v })} />
      <AlgoSelect
        id="global"
        label="Global planner"
        value={nav?.global_planner ?? "astar"}
        options={[{ id: "astar", label: "A*" }, { id: "dijkstra", label: "Dijkstra" }]}
        onChange={(v) => simulationCommands.setAlgorithms({ global_planner: v })}
      />
      <AlgoSelect
        id="strategy"
        label="Decision"
        value={strategy}
        options={[{ id: "fuzzy", label: "Risk + fuzzy" }, { id: "weighted", label: "Weighted risk" }]}
        onChange={(v) => simulationCommands.setStrategy(v as "fuzzy" | "weighted")}
      />
    </section>
  );
}

function AlgoSelect({ id, label, value, options, onChange }: {
  id: string; label: string; value: string; options: { id: string; label: string }[]; onChange: (v: string) => void;
}) {
  return (
    <div className="mt-1.5 grid grid-cols-[96px_1fr] items-center gap-2">
      <label htmlFor={id} className="text-mn-charcoal/70">{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className="rounded-md border border-mn-stone bg-white px-1.5 py-1 text-[12px] outline-none focus:border-mn-teal">
        {options.map((o) => (
          <option key={o.id} value={o.id}>{o.label}</option>
        ))}
      </select>
    </div>
  );
}

function Switch({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-center justify-between">
      <span className="text-mn-charcoal/80">{label}</span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative h-[18px] w-8 rounded-full transition-colors ${checked ? "bg-mn-teal" : "bg-mn-stone"}`}
      >
        <span className={`absolute top-[2px] h-[14px] w-[14px] rounded-full bg-white transition-[left] ${checked ? "left-[16px]" : "left-[2px]"}`} />
      </button>
    </label>
  );
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} className="grid h-8 w-10 place-items-center rounded-md border border-mn-stone bg-white text-mn-charcoal hover:border-mn-sage">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden>{children}</svg>
    </button>
  );
}

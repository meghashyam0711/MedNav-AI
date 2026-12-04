"use client";

import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { visionStore } from "@/lib/sim/vision";

const PREDICTOR_TEXT: Record<string, string> = { constant_velocity_baseline: "Const. velocity", kalman_cv: "Kalman", lstm: "LSTM" };
const PLANNER_TEXT: Record<string, string> = { pure_pursuit: "Pure Pursuit", pid: "PID", dwa: "DWA", orca: "ORCA", ppo: "PPO policy" };

/** The live autonomy pipeline: each stage shows the module actually running right now. */
export function PipelineBar() {
  const nav = useStore(simulationStore, (s) => s.snapshot?.navigation ?? null);
  const strategy = useStore(simulationStore, (s) => s.snapshot?.decision?.strategy ?? null);
  const level = useStore(simulationStore, (s) => s.snapshot?.decision?.latest?.risk_level ?? null);
  const guard = useStore(simulationStore, (s) => s.snapshot?.navigation?.overridden ?? false);
  const vision = useStore(visionStore, (s) => s.status);
  const visionMs = useStore(visionStore, (s) => s.latencyMs);
  const stages = [
    { name: "Perception", detail: vision === "running" ? `Lidar + YOLO ${visionMs ? `${visionMs.toFixed(0)} ms` : ""}` : "Lidar (ground truth)", ok: true },
    { name: "Prediction", detail: nav ? PREDICTOR_TEXT[nav.predictor] ?? nav.predictor : "–", ok: !!nav },
    { name: "Planning", detail: nav ? (nav.global_planner === "astar" ? "A*" : "Dijkstra") : "–", ok: !!nav },
    { name: "Decision", detail: strategy ? `${strategy === "fuzzy" ? "Risk + fuzzy" : "Weighted risk"}${level ? ` · ${level.toLowerCase()}` : ""}` : "–", ok: !!strategy },
    { name: "Control", detail: nav ? PLANNER_TEXT[nav.local_planner] ?? nav.local_planner : "–", ok: !!nav },
    { name: "Safety guard", detail: guard ? "Overriding" : "Monitoring", ok: true, warn: guard },
  ];
  return (
    <div className="pointer-events-auto flex items-center gap-1 rounded-xl border border-mn-stone bg-mn-paper/95 p-1.5 shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur" aria-label="Autonomy pipeline">
      {stages.map((s, i) => (
        <div key={s.name} className="flex items-center gap-1">
          {i > 0 ? <span className="text-mn-charcoal/35" aria-hidden>›</span> : null}
          <div className="rounded-lg bg-mn-ivory px-2.5 py-1">
            <p className="flex items-center gap-1.5 text-[11.5px] font-medium text-mn-charcoal">
              <i className={`inline-block h-1.5 w-1.5 rounded-full ${s.warn ? "bg-[#9b4a33]" : s.ok ? "bg-mn-teal" : "bg-mn-stone"}`} />
              {s.name}
            </p>
            <p className="text-[10.5px] text-mn-charcoal/60">{s.detail}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

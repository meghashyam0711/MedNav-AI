"use client";

import { useCallback, useEffect, useState } from "react";

import { Card, PageShell } from "@/components/AppNav";
import { Table } from "@/components/charts";
import { type BenchmarkState } from "@/lib/api/analytics";
import { apiClient } from "@/lib/api/client";

const ALGORITHMS = [
  { stage: "Global planning", name: "A*", text: "Clearance-aware grid search with an octile heuristic and line-of-sight smoothing; routes keep to corridor centres." },
  { stage: "Global planning", name: "Dijkstra", text: "Same cost map with a zero heuristic - the optimality baseline (expands far more nodes)." },
  { stage: "Replanning", name: "Event-driven", text: "Replans when the lidar discovers an obstacle on the route, when blocked by people too long, or when no progress is made." },
  { stage: "Local control", name: "Pure Pursuit", text: "Steers towards a look-ahead point; no obstacle reasoning of its own (baseline)." },
  { stage: "Local control", name: "PID tracking", text: "PID on cross-track error plus heading error to the active segment, with anti-windup." },
  { stage: "Local control", name: "DWA", text: "Samples (v, w) in the dynamic window, rolls out arcs against lidar points, walls and predicted people." },
  { stage: "Local control", name: "ORCA", text: "Velocity obstacles with half-plane constraints; people treated as non-reciprocating agents." },
  { stage: "Local control", name: "PPO", text: "Learned policy (Gymnasium env on this simulator); still validated by the SafetyGuard." },
  { stage: "Prediction", name: "Constant velocity / Kalman / LSTM", text: "Baseline extrapolation, a CV Kalman filter, and an LSTM trained on simulator trajectories." },
  { stage: "Decision", name: "Weighted risk + fuzzy", text: "Seven risk factors, TTC, a 14-rule Mamdani controller and a priority-independent safety gate." },
  { stage: "Kinematics", name: "Differential drive", text: "Unicycle model with acceleration / angular limits; the body can never intersect walls or obstacles." },
];

export default function AlgorithmsPage() {
  const [bench, setBench] = useState<BenchmarkState | null>(null);
  const [planners, setPlanners] = useState<string[]>(["pure_pursuit", "pid", "dwa", "orca"]);
  const refresh = useCallback(() => apiClient.request<BenchmarkState>("/api/scenarios/benchmark").then(setBench).catch(() => undefined), []);
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 3000);
    return () => clearInterval(id);
  }, [refresh]);
  const start = async () => {
    await apiClient.post("/api/scenarios/benchmark", { local_planners: planners, global_planner: "astar", time_limit_s: 300 });
    refresh();
  };
  const running = bench?.status === "running";

  return (
    <PageShell title="Algorithms" subtitle="Controlled comparison of the navigation stack. Each benchmark run uses a fresh simulator with the same seed, so every planner faces the same people, obstacles and events.">
      <Card
        title="Navigation benchmark (scenario × local planner)"
        actions={
          <div className="flex items-center gap-2 text-[12px]">
            {["pure_pursuit", "pid", "dwa", "orca", "ppo"].map((p) => (
              <label key={p} className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={planners.includes(p)}
                  onChange={(e) => setPlanners((cur) => (e.target.checked ? [...cur, p] : cur.filter((x) => x !== p)))}
                />
                {p}
              </label>
            ))}
            <button type="button" disabled={running || !planners.length} onClick={start} className="rounded-md bg-mn-teal px-3 py-1.5 text-white disabled:opacity-50">
              {running ? "Running…" : "Run benchmark"}
            </button>
          </div>
        }
      >
        {bench?.status === "failed" ? <p className="text-[#8a4630]">Benchmark failed: {bench.error}</p> : null}
        {bench?.runs?.length ? (
          <>
            <Table
              head={["Scenario", "Planner", "Status", "Time (s)", "Driven (m)", "Collisions", "Min human gap (m)", "Replans", "Guard overrides", "Decision ms", "Sim ms/step"]}
              rows={bench.runs.map((r) => [r.scenario_id, r.local_planner, r.status, r.duration_s, r.path_length_m, r.collisions, r.min_human_distance_m, r.replans, r.safety_overrides, r.decision_latency_ms, r.ms_per_step])}
            />
            <p className="mt-2 text-[11px] text-mn-charcoal/55">Wall time {bench.wall_time_s} s.</p>
          </>
        ) : (
          <p className="text-mn-charcoal/60">{running ? "Running - this takes a few minutes." : "No benchmark has been run in this backend session."}</p>
        )}
      </Card>

      <Card title="Global planners: A* vs Dijkstra">
        {bench?.global_planners?.length ? (
          <Table
            head={["Scenario", "Algorithm", "Plan time (ms)", "Expanded nodes", "Path length (m)"]}
            rows={bench.global_planners.map((g) => [g.scenario_id, g.algorithm, g.time_ms, g.expanded_nodes, g.path_length_m])}
          />
        ) : (
          <p className="text-mn-charcoal/60">Included in the benchmark run.</p>
        )}
      </Card>

      <Card title="Implemented algorithms">
        <Table head={["Stage", "Algorithm", "How it works here"]} rows={ALGORITHMS.map((a) => [a.stage, a.name, a.text])} />
        <p className="mt-2 text-[12px] text-mn-charcoal/60">Prediction, detection and PPO results are on the Analytics page.</p>
      </Card>
    </PageShell>
  );
}

"use client";

import { useEffect, useState } from "react";

import { Card, PageShell } from "@/components/AppNav";
import { Bars, LineChart, Stat, Table, fmt } from "@/components/charts";
import { type AnalyticsSummary, analyticsApi } from "@/lib/api/analytics";

const PCT = (v: number | null | undefined) => (v == null ? "–" : `${(v * 100).toFixed(1)} %`);

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const load = () => analyticsApi.summary().then(setData).catch((e) => setError(String(e)));
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);

  return (
    <PageShell title="Analytics" subtitle="Every number on this page comes from a recorded run, a training log or an evaluation file. Sources that have not been produced yet are shown as empty.">
      {error ? <p className="text-[13px] text-[#8a4630]">{error}</p> : null}
      {!data ? <p className="text-[13px] text-mn-charcoal/60">Loading…</p> : <Content d={data} />}
    </PageShell>
  );
}

function Content({ d }: { d: AnalyticsSummary }) {
  const ppoLog = d.ppo.training_log ?? [];
  const ppoEval = d.ppo.evaluation;
  const pred = d.prediction;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-6">
        <Stat label="Delivery runs" value={String(d.deliveries.runs)} hint="this backend session" />
        <Stat label="Success rate" value={PCT(d.deliveries.success_rate)} />
        <Stat label="Mean delivery time" value={fmt(d.deliveries.mean_time_s, 1, " s")} />
        <Stat label="Collision rate" value={PCT(d.deliveries.collision_rate)} />
        <Stat label="Path efficiency" value={fmt(d.deliveries.path_efficiency, 3)} hint="planned / driven length" />
        <Stat label="Replans / run" value={fmt(d.deliveries.mean_replans, 2)} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Human detection (YOLOv8n on robot camera)">
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Precision" value={fmt(d.detection.precision)} />
            <Stat label="Recall" value={fmt(d.detection.recall)} />
            <Stat label="Latency" value={fmt(d.detection.latency_ms_mean, 1, " ms")} hint={`p95 ${fmt(d.detection.latency_ms_p95, 1)} ms`} />
          </div>
          <p className="mt-2 text-[12px] text-mn-charcoal/60">
            {d.detection.frames} frames · TP {d.detection.true_positives} · FP {d.detection.false_positives} · FN {d.detection.false_negatives} ·
            IoU ≥ 0.5 against the simulator&apos;s projected ground truth (people in line of sight).
          </p>
        </Card>

        <Card title="Trajectory prediction error (3 s horizon)">
          {pred ? (
            <>
              <Table
                head={["Split", "Model", "ADE (m)", "FDE (m)", "RMSE (m)", "Windows"]}
                rows={Object.entries(pred.evaluation).flatMap(([split, by]) =>
                  Object.entries(by).map(([model, m]) => [split, model, m.ade_m, m.fde_m, m.rmse_m, m.samples]))}
              />
              <div className="mt-3">
                <LineChart
                  series={[{ name: "validation ADE (m)", color: "#476B68", points: pred.history.map((h) => [h.epoch, h.val_ade_m]) }]}
                  xLabel="epoch"
                  height={140}
                />
              </div>
            </>
          ) : (
            <p className="text-[12px] text-mn-charcoal/60">Not trained yet: <code>python -m app.prediction.lstm</code></p>
          )}
        </Card>
      </div>

      <Card title="PPO training">
        {ppoLog.length ? (
          <div className="grid gap-5 lg:grid-cols-2">
            <LineChart
              series={[{ name: "mean episode return (last 100)", color: "#476B68", points: ppoLog.map((r) => [r.env_steps ?? 0, r.mean_return ?? 0]) }]}
              xLabel="env steps"
            />
            <LineChart
              series={[
                { name: "success rate", color: "#476B68", points: ppoLog.map((r) => [r.env_steps ?? 0, r.success_rate ?? 0]) },
                { name: "collision rate", color: "#9b4a33", points: ppoLog.map((r) => [r.env_steps ?? 0, r.collision_rate ?? 0]) },
                { name: "guard override rate", color: "#C68D62", points: ppoLog.map((r) => [r.env_steps ?? 0, r.override_rate ?? 0]) },
              ]}
              xLabel="env steps"
              yMin={0}
            />
          </div>
        ) : (
          <p className="text-[12px] text-mn-charcoal/60">No training log yet: <code>python -m app.rl.ppo</code></p>
        )}
      </Card>

      <Card title="PPO vs classical planners (identical seeded episodes)">
        {ppoEval ? (
          <Table
            head={["Split", "Controller", "Success", "Collisions", "Mean time (s)", "Path efficiency", "Guard overrides", "Episodes"]}
            rows={Object.entries(ppoEval).flatMap(([split, by]) =>
              Object.entries(by).map(([name, r]) => [split, name, r.success_rate, r.collision_rate, r.mean_time_s, r.path_efficiency, r.override_rate, r.episodes]))}
          />
        ) : (
          <p className="text-[12px] text-mn-charcoal/60">Not evaluated yet: <code>python -m app.rl.evaluate</code></p>
        )}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Navigation benchmark (last run)">
          {d.benchmark?.runs?.length ? (
            <Bars
              rows={d.benchmark.runs.map((r) => ({
                label: `${r.scenario_id.replace("_", " ")} · ${r.local_planner}`,
                value: r.duration_s,
                color: r.status === "success" ? "#476B68" : "#9b4a33",
              }))}
              unit=" s"
            />
          ) : (
            <p className="text-[12px] text-mn-charcoal/60">Run the benchmark from the Algorithms page.</p>
          )}
        </Card>
        <Card title="Decision engine">
          <p className="text-[12px] text-mn-charcoal/75">
            Strategy {d.decision.strategy} · mean latency {fmt(d.decision.latency_ms_mean, 3, " ms")} · persisted decisions{" "}
            {d.decision.persisted?.decisions ?? "–"} · safety events {d.decision.persisted?.safety_events ?? "–"}
          </p>
        </Card>
      </div>

      <Card title="Recorded runs">
        {d.deliveries.history.length ? (
          <Table
            head={["#", "Scenario", "Planner", "Status", "Time (s)", "Route (m)", "Driven (m)", "Collisions", "Replans", "Min human gap (m)"]}
            rows={d.deliveries.history.map((r) => [r.run_id, r.scenario_id, r.local_planner, r.status, r.duration_s, r.route_length_m, r.path_length_m, r.collisions, r.replans, r.min_human_distance_m])}
          />
        ) : (
          <p className="text-[12px] text-mn-charcoal/60">No runs recorded yet in this session.</p>
        )}
      </Card>
    </>
  );
}

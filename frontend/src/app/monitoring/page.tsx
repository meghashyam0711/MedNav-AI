"use client";

import { useEffect, useRef, useState } from "react";

import { Card, PageShell } from "@/components/AppNav";
import { LineChart, Stat, Table, fmt, useLiveSimulation } from "@/components/charts";
import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";

interface Sample {
  t: number;
  speed: number;
  risk: number;
  nearest: number | null;
  minRange: number | null;
}

/** Live robot telemetry streamed over the WebSocket (kept while this page is open). */
export default function MonitoringPage() {
  useLiveSimulation();
  const snapshot = useStore(simulationStore, (s) => s.snapshot);
  const samples = useRef<Sample[]>([]);
  const [, force] = useState(0);
  useEffect(() => {
    if (!snapshot) return;
    const last = samples.current[samples.current.length - 1];
    if (last && snapshot.time_s <= last.t) {
      if (snapshot.time_s < last.t - 1) samples.current = []; // simulation was reset
      return;
    }
    const ranges = snapshot.sensor?.ranges ?? [];
    samples.current.push({
      t: snapshot.time_s,
      speed: snapshot.robot.speed,
      risk: snapshot.decision?.latest?.risk.score ?? 0,
      nearest: snapshot.perception.nearest_distance_m,
      minRange: ranges.length ? Math.min(...ranges) : null,
    });
    if (samples.current.length > 1200) samples.current.shift();
    force((n) => n + 1);
  }, [snapshot]);

  if (!snapshot) return <PageShell title="Robot monitoring"><p className="text-[13px] text-mn-charcoal/60">Connecting to the simulation…</p></PageShell>;
  const s = samples.current;
  const r = snapshot.robot;
  return (
    <PageShell title="Robot monitoring" subtitle="Telemetry of the simulated robot, streamed live from the backend at ~10 Hz.">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-6">
        <Stat label="Status" value={r.status.replaceAll("_", " ")} />
        <Stat label="Speed" value={fmt(r.speed, 2, " m/s")} hint={`limit ${(r.speed_factor * 100).toFixed(0)} %`} />
        <Stat label="Odometer" value={fmt(r.odometer_m, 1, " m")} />
        <Stat label="Mission" value={snapshot.mission.status.replaceAll("_", " ")} hint={snapshot.mission.destination_name ?? undefined} />
        <Stat label="Nearest person" value={fmt(snapshot.perception.nearest_distance_m, 1, " m")} />
        <Stat label="Safety" value={snapshot.safety.state} hint={`${snapshot.navigation?.safety_overrides ?? 0} guard overrides`} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Speed (m/s)">
          <LineChart series={[{ name: "speed", color: "#476B68", points: s.map((x) => [x.t, x.speed]) }]} xLabel="s" yMin={0} />
        </Card>
        <Card title="Decision risk score">
          <LineChart series={[{ name: "risk", color: "#C68D62", points: s.map((x) => [x.t, x.risk]) }]} xLabel="s" yMin={0} />
        </Card>
        <Card title="Proximity (m)">
          <LineChart
            series={[
              { name: "nearest person", color: "#9b4a33", points: s.filter((x) => x.nearest != null).map((x) => [x.t, x.nearest!]) },
              { name: "min lidar range", color: "#476B68", points: s.filter((x) => x.minRange != null).map((x) => [x.t, x.minRange!]) },
            ]}
            xLabel="s"
            yMin={0}
          />
        </Card>
        <Card title="Navigation stack">
          <Table
            head={["Item", "Value"]}
            rows={[
              ["Global planner", snapshot.navigation?.global_planner],
              ["Local planner", snapshot.navigation?.local_planner],
              ["Predictor", snapshot.navigation?.predictor],
              ["Guard behaviour", snapshot.navigation?.behavior],
              ["Replans", snapshot.navigation?.replans],
              ["Last plan (ms / nodes)", snapshot.navigation ? `${snapshot.navigation.last_plan_ms.toFixed(1)} / ${snapshot.navigation.last_plan_nodes}` : null],
              ["Lidar", snapshot.sensor ? `${snapshot.sensor.ranges.length} rays · ${snapshot.sensor.fov_deg}° · ${snapshot.sensor.range_max} m · ${snapshot.sensor.update_hz} Hz` : null],
              ["People tracked", snapshot.perception.detections.length],
            ]}
          />
        </Card>
      </div>
      <Card title="Event log">
        <ul className="max-h-64 space-y-1 overflow-y-auto text-[12px]">
          {[...snapshot.events].reverse().map((e, i) => (
            <li key={`${e.time_s}-${i}`} className="flex gap-3">
              <span className="w-12 tabular-nums text-mn-charcoal/50">{e.time_s.toFixed(1)}s</span>
              <span className={e.level === "critical" ? "text-[#9b4a33]" : e.level === "warning" ? "text-[#8a5d36]" : "text-mn-charcoal/80"}>{e.message}</span>
            </li>
          ))}
        </ul>
      </Card>
    </PageShell>
  );
}

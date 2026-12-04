"use client";

import { useState } from "react";

import { STATUS_LIGHT } from "@/components/sim/scene/Robot3D";
import { simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import type { RobotStatus } from "@/types/simulation";

const ROBOT_TEXT: Record<RobotStatus, string> = {
  idle: "Idle",
  awaiting_confirmation: "Awaiting confirmation",
  moving: "Moving",
  slowing: "Slowing for people",
  stopped_for_safety: "Stopped – person too close",
  replanning: "Replanning",
  paused: "Paused",
  arrived: "Arrived",
};

const SAFETY_STYLE = {
  clear: { label: "Clear", className: "bg-[#e3ebe6] text-mn-teal" },
  caution: { label: "Caution", className: "bg-[#f3e6d6] text-[#8a5d36]" },
  stop: { label: "Stop", className: "bg-[#f1ddd5] text-[#9b4a33]" },
} as const;

const RISK_CLASS: Record<string, string> = {
  none: "text-mn-charcoal/50",
  low: "text-mn-charcoal/70",
  medium: "text-[#8a5d36]",
  high: "text-[#9b4a33]",
  critical: "font-semibold text-[#9b4a33]",
};

export function StatusPanel() {
  const snapshot = useStore(simulationStore, (s) => s.snapshot);
  const [open, setOpen] = useState(false);
  if (!snapshot) return null;
  const { robot, safety, perception, events } = snapshot;
  const safetyStyle = SAFETY_STYLE[safety.state];
  const relevant = perception.detections.filter((d) => d.risk !== "none").slice(0, 3);

  return (
    <section className="pointer-events-auto w-[300px] rounded-xl border border-mn-stone bg-mn-paper/95 p-4 text-[12px] shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <div className="flex items-center justify-between">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Robot</p>
        <span className="flex items-center gap-1.5 text-mn-charcoal">
          <i className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: STATUS_LIGHT[robot.status] }} />
          {ROBOT_TEXT[robot.status]}
        </span>
      </div>
      <div className="mt-2 grid grid-cols-3 gap-2">
        <Metric label="Speed" value={`${robot.speed.toFixed(2)} m/s`} />
        <Metric label="Limit" value={`${Math.round(robot.speed_factor * 100)}%`} />
        <Metric label="Travelled" value={`${robot.odometer_m.toFixed(0)} m`} />
      </div>

      <div className="mt-3 flex items-center justify-between">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Safety</p>
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${safetyStyle.className}`}>{safetyStyle.label}</span>
      </div>
      <p className="mt-1 text-mn-charcoal/80">{safety.reason}</p>
      <p className="mt-1 text-[11px] text-mn-charcoal/60">
        Stop zone {safety.stop_distance_m.toFixed(2)} m · slow zone {safety.slow_distance_m.toFixed(2)} m
        {safety.replans ? ` · ${safety.replans} replan${safety.replans > 1 ? "s" : ""}` : ""}
      </p>

      <div className="mt-3 flex items-center justify-between">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">People nearby</p>
        <span className="text-mn-charcoal/70">
          {perception.nearest_distance_m != null ? `nearest ${perception.nearest_distance_m.toFixed(1)} m` : "none in range"}
        </span>
      </div>
      <ul className="mt-1 space-y-0.5">
        {relevant.length === 0 ? <li className="text-mn-charcoal/50">No one near the route</li> : null}
        {relevant.map((d) => (
          <li key={d.pedestrian_id} className="flex justify-between tabular-nums">
            <span className="text-mn-charcoal/80">
              {d.pedestrian_id} {d.in_path ? "· on route" : d.in_front ? "· ahead" : ""}
            </span>
            <span className={RISK_CLASS[d.risk]}>
              {d.distance_m.toFixed(1)} m · {d.risk}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-[10px] leading-snug text-mn-charcoal/50" title={perception.note}>
        Simulated ground-truth perception (range {perception.sensor_range_m} m, wall occlusion) – not a vision model.
      </p>

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="mt-3 w-full rounded-md border border-mn-stone py-1 text-[11px] text-mn-charcoal/80 hover:bg-mn-ivory"
      >
        {open ? "Hide activity & settings" : "Activity & settings"}
      </button>
      {open ? (
        <div className="mt-2 space-y-3">
          <ul className="max-h-32 space-y-1 overflow-y-auto pr-1">
            {[...events].reverse().map((e, i) => (
              <li key={`${e.time_s}-${i}`} className="flex gap-2">
                <span className="w-10 shrink-0 tabular-nums text-mn-charcoal/50">{e.time_s.toFixed(0)}s</span>
                <span className={e.level === "critical" ? "text-[#9b4a33]" : e.level === "warning" ? "text-[#8a5d36]" : "text-mn-charcoal/80"}>
                  {e.message}
                </span>
              </li>
            ))}
          </ul>
          <SimulationSettings people={snapshot.pedestrians.length} timeScale={snapshot.time_scale} />
        </div>
      ) : null}
    </section>
  );
}

function SimulationSettings({ people, timeScale }: { people: number; timeScale: number }) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-mn-charcoal/70">People</span>
        <div className="flex items-center gap-1">
          <Step onClick={() => simulationCommands.settings({ pedestrian_count: Math.max(0, people - 4) })}>−</Step>
          <span className="w-6 text-center tabular-nums">{people}</span>
          <Step onClick={() => simulationCommands.settings({ pedestrian_count: Math.min(60, people + 4) })}>+</Step>
        </div>
      </div>
      <div className="flex items-center justify-between">
        <span className="text-mn-charcoal/70">Time</span>
        <div className="flex gap-1">
          {[1, 2, 4].map((scale) => (
            <button
              key={scale}
              type="button"
              onClick={() => simulationCommands.settings({ time_scale: scale })}
              className={`rounded-md px-2 py-0.5 text-[11px] ${timeScale === scale ? "bg-mn-teal text-white" : "border border-mn-stone text-mn-charcoal/80"}`}
            >
              {scale}×
            </button>
          ))}
        </div>
      </div>
      <button
        type="button"
        onClick={() => simulationCommands.reset()}
        className="w-full rounded-md border border-mn-stone py-1 text-[11px] text-mn-charcoal/80 hover:bg-mn-ivory"
      >
        Reset simulation
      </button>
    </div>
  );
}

function Step(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...props} className="h-6 w-6 rounded-md border border-mn-stone text-mn-charcoal hover:bg-mn-ivory" />;
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-mn-ivory px-2 py-1.5">
      <p className="text-[10px] uppercase tracking-wide text-mn-charcoal/55">{label}</p>
      <p className="font-medium tabular-nums text-mn-charcoal">{value}</p>
    </div>
  );
}

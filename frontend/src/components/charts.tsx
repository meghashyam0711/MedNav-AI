"use client";

import { useEffect } from "react";

import { SimulationSocket } from "@/lib/sim/simulationClient";

export interface Series {
  name: string;
  color: string;
  points: [number, number][];
}

/** Minimal responsive SVG line chart (no chart library). */
export function LineChart({ series, height = 180, xLabel, yLabel, yMin }: {
  series: Series[]; height?: number; xLabel?: string; yLabel?: string; yMin?: number;
}) {
  const all = series.flatMap((s) => s.points);
  if (all.length < 2) return <p className="text-[12px] text-mn-charcoal/55">Not enough data yet.</p>;
  const W = 640;
  const pad = { l: 46, r: 12, t: 10, b: 28 };
  const xs = all.map((p) => p[0]);
  const ys = all.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs) || 1;
  const y0 = yMin ?? Math.min(...ys), y1 = Math.max(...ys);
  const yr = y1 - y0 || 1;
  const sx = (x: number) => pad.l + ((x - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r);
  const sy = (y: number) => height - pad.b - ((y - y0) / yr) * (height - pad.t - pad.b);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => y0 + t * yr);
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${height}`} className="w-full" role="img" aria-label={yLabel ?? "chart"}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={sy(t)} y2={sy(t)} stroke="#DDD8CE" strokeWidth={1} />
            <text x={pad.l - 6} y={sy(t) + 4} fontSize={10} textAnchor="end" fill="#333C3A" opacity={0.6}>
              {Math.abs(t) >= 100 ? t.toFixed(0) : t.toFixed(2)}
            </text>
          </g>
        ))}
        <text x={pad.l} y={height - 6} fontSize={10} fill="#333C3A" opacity={0.6}>{x0.toFixed(0)}</text>
        <text x={W - pad.r} y={height - 6} fontSize={10} textAnchor="end" fill="#333C3A" opacity={0.6}>
          {x1.toFixed(0)} {xLabel ?? ""}
        </text>
        {series.map((s) => (
          <polyline
            key={s.name}
            fill="none"
            stroke={s.color}
            strokeWidth={2}
            strokeLinejoin="round"
            points={s.points.map((p) => `${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join(" ")}
          />
        ))}
      </svg>
      <figcaption className="mt-1 flex flex-wrap gap-3 text-[11px] text-mn-charcoal/70">
        {yLabel ? <span>{yLabel}</span> : null}
        {series.map((s) => (
          <span key={s.name} className="flex items-center gap-1">
            <i className="inline-block h-0.5 w-3" style={{ backgroundColor: s.color }} />
            {s.name}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

/** Horizontal bars for comparing a metric across algorithms. */
export function Bars({ rows, unit = "", max }: { rows: { label: string; value: number | null; color?: string }[]; unit?: string; max?: number }) {
  const top = max ?? Math.max(1e-9, ...rows.map((r) => r.value ?? 0));
  return (
    <ul className="space-y-1.5">
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[140px_1fr_70px] items-center gap-2 text-[12px]">
          <span className="truncate text-mn-charcoal/80">{r.label}</span>
          <span className="h-2 overflow-hidden rounded-full bg-mn-stone">
            <span className="block h-full rounded-full" style={{ width: `${((r.value ?? 0) / top) * 100}%`, backgroundColor: r.color ?? "#476B68" }} />
          </span>
          <span className="text-right tabular-nums text-mn-charcoal/70">{r.value == null ? "–" : `${r.value.toFixed(3)}${unit}`}</span>
        </li>
      ))}
    </ul>
  );
}

export function Table({ head, rows }: { head: string[]; rows: (string | number | null | undefined)[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[12px]">
        <thead>
          <tr className="border-b border-mn-stone text-mn-charcoal/60">
            {head.map((h) => <th key={h} className="py-1.5 pr-3 font-medium">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-mn-stone/60 last:border-0">
              {r.map((c, j) => (
                <td key={j} className="py-1.5 pr-3 tabular-nums text-mn-charcoal/85">
                  {c == null ? "–" : typeof c === "number" ? (Number.isInteger(c) ? c : c.toFixed(3)) : c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-mn-stone bg-mn-paper px-3 py-2.5">
      <p className="text-[10.5px] uppercase tracking-wide text-mn-charcoal/55">{label}</p>
      <p className="mt-0.5 text-[18px] font-semibold tabular-nums text-mn-charcoal">{value}</p>
      {hint ? <p className="text-[11px] text-mn-charcoal/55">{hint}</p> : null}
    </div>
  );
}

/** Keeps the live simulation socket open while a page is mounted. */
export function useLiveSimulation(): void {
  useEffect(() => {
    const socket = new SimulationSocket();
    socket.connect();
    return () => socket.close();
  }, []);
}

export function fmt(v: number | null | undefined, digits = 3, unit = ""): string {
  return v == null ? "–" : `${v.toFixed(digits)}${unit}`;
}

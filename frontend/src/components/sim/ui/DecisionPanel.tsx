"use client";

import { useState } from "react";

import { simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import type { DecisionRiskLevel, DecisionSnapshot } from "@/types/simulation";

export const RISK_COLOR: Record<DecisionRiskLevel, string> = {
  LOW: "#476B68",
  MODERATE: "#B08A3E",
  HIGH: "#C68D62",
  CRITICAL: "#9b4a33",
};

const ACTION_TEXT: Record<string, string> = {
  CONTINUE: "Continue",
  REDUCE_SPEED: "Reduce speed",
  STOP: "Stop",
  WAIT: "Wait",
  RECALCULATE_ROUTE: "Recalculate route",
  ALTERNATIVE_ROUTE: "Alternative route",
  RESUME: "Resume",
};

const FACTOR_TEXT: Record<string, string> = {
  distance: "Human distance",
  relative_velocity: "Relative velocity",
  collision_probability: "Path conflict",
  ttc: "Time to collision",
  obstacle_density: "Obstacle density",
  congestion: "Congestion",
  route_clearance: "Route blockage",
};

const PRIORITY_CLASS = {
  normal: "bg-[#e3ebe6] text-mn-teal",
  high: "bg-[#f3e6d6] text-[#8a5d36]",
  emergency: "bg-[#f1ddd5] text-[#9b4a33]",
} as const;

/** Phase 7: risk level, chosen action, explanation, priority and decision history. */
export function DecisionPanel() {
  const decision = useStore(simulationStore, (s) => s.snapshot?.decision ?? null);
  const [tab, setTab] = useState<"none" | "why" | "history">("none");
  if (!decision) return null;
  const latest = decision.latest;
  const risk = latest?.risk;
  const level = risk?.level ?? "LOW";
  const score = risk?.score ?? 0;
  const ttc = risk?.ttc?.ttc_s;

  return (
    <section
      aria-label="Decision engine"
      className="pointer-events-auto w-[330px] rounded-xl border border-mn-stone bg-mn-paper/95 p-4 text-[12px] shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur"
    >
      <div className="flex items-center justify-between">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Decision</p>
        <div className="flex items-center gap-1.5">
          <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium uppercase ${PRIORITY_CLASS[decision.priority]}`}>
            {decision.priority}
          </span>
          <StrategyToggle strategy={decision.strategy} />
        </div>
      </div>

      <div className="mt-2 flex items-center gap-3">
        <RiskGauge score={score} level={level} />
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold" style={{ color: RISK_COLOR[level] }}>
            {latest ? ACTION_TEXT[latest.selected_action] : "Idle"}
          </p>
          <p className="text-[11px] text-mn-charcoal/70">
            {level.toLowerCase()} risk · speed {Math.round((latest?.navigation.speed_factor ?? 1) * 100)}%
          </p>
        </div>
      </div>

      <div className="mt-2 grid grid-cols-3 gap-2">
        <Metric label="Nearest" value={risk?.nearest_human_m != null ? `${Math.max(0, risk.nearest_human_m).toFixed(1)} m` : "–"} />
        <Metric label="TTC" value={ttc != null ? `${ttc.toFixed(1)} s` : "–"} warn={ttc != null && ttc < 2.5} />
        <Metric label="Latency" value={decision.mean_latency_ms != null ? `${decision.mean_latency_ms.toFixed(2)} ms` : "–"} />
      </div>

      {latest ? <p className="mt-2 leading-snug text-mn-charcoal/80">{latest.reason}</p> : null}
      {decision.alternative_route.length > 1 ? (
        <p className="mt-1 text-[11px] text-[#8a5d36]">Alternative route available (dashed on map)</p>
      ) : null}

      <div className="mt-2 flex gap-1">
        {(["why", "history"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(tab === t ? "none" : t)}
            className={`flex-1 rounded-md py-1 text-[11px] ${tab === t ? "bg-mn-teal text-white" : "border border-mn-stone text-mn-charcoal/80 hover:bg-mn-ivory"}`}
          >
            {t === "why" ? "Why this action?" : `History (${decision.history.length})`}
          </button>
        ))}
      </div>
      {tab === "why" && latest ? <Explanation decision={decision} /> : null}
      {tab === "history" ? <History decision={decision} /> : null}
    </section>
  );
}

function RiskGauge({ score, level }: { score: number; level: DecisionRiskLevel }) {
  const r = 22;
  const c = 2 * Math.PI * r;
  return (
    <svg width="56" height="56" viewBox="0 0 56 56" role="img" aria-label={`Risk ${score.toFixed(2)} ${level}`}>
      <circle cx="28" cy="28" r={r} fill="none" stroke="#e6e1d6" strokeWidth="6" />
      <circle
        cx="28" cy="28" r={r} fill="none" stroke={RISK_COLOR[level]} strokeWidth="6" strokeLinecap="round"
        strokeDasharray={`${c * Math.min(1, score)} ${c}`} transform="rotate(-90 28 28)"
        style={{ transition: "stroke-dasharray 200ms" }}
      />
      <text x="28" y="32" textAnchor="middle" fontSize="12" fontWeight="600" fill="#333C3A">
        {score.toFixed(2)}
      </text>
    </svg>
  );
}

function StrategyToggle({ strategy }: { strategy: "fuzzy" | "weighted" }) {
  return (
    <div className="flex overflow-hidden rounded-md border border-mn-stone" role="radiogroup" aria-label="Decision strategy">
      {(["fuzzy", "weighted"] as const).map((s) => (
        <button
          key={s}
          type="button"
          role="radio"
          aria-checked={strategy === s}
          onClick={() => strategy !== s && simulationCommands.setStrategy(s)}
          className={`px-1.5 py-0.5 text-[10px] ${strategy === s ? "bg-mn-teal text-white" : "text-mn-charcoal/70"}`}
        >
          {s}
        </button>
      ))}
    </div>
  );
}

function Explanation({ decision }: { decision: DecisionSnapshot }) {
  const latest = decision.latest!;
  const { factors, weights } = latest.risk;
  return (
    <div className="mt-2 space-y-2">
      <ul className="space-y-1">
        {Object.entries(factors).map(([k, v]) => (
          <li key={k} className="grid grid-cols-[110px_1fr_34px] items-center gap-2">
            <span className="text-mn-charcoal/75">{FACTOR_TEXT[k] ?? k}</span>
            <span className="h-1.5 overflow-hidden rounded-full bg-mn-stone">
              <span className="block h-full rounded-full bg-mn-teal" style={{ width: `${v * 100}%`, opacity: 0.35 + (weights[k] ?? 0) * 2.6 }} />
            </span>
            <span className="text-right tabular-nums text-mn-charcoal/60">{v.toFixed(2)}</span>
          </li>
        ))}
      </ul>
      {latest.risk.floor_applied ? <p className="text-[11px] text-[#9b4a33]">{latest.risk.floor_applied}</p> : null}
      <table className="w-full text-[11px]">
        <thead>
          <tr className="text-left text-mn-charcoal/55">
            <th className="font-normal">Action</th>
            <th className="font-normal">Safety</th>
            <th className="font-normal">Progress</th>
            <th className="font-normal">Score</th>
          </tr>
        </thead>
        <tbody>
          {latest.candidates.map((c) => (
            <tr
              key={c.action}
              title={c.reason}
              className={c.action === latest.selected_action ? "font-semibold text-mn-charcoal" : c.allowed ? "text-mn-charcoal/75" : "text-mn-charcoal/35 line-through"}
            >
              <td>{ACTION_TEXT[c.action]}</td>
              <td className="tabular-nums">{c.safety.toFixed(2)}</td>
              <td className="tabular-nums">{c.progress.toFixed(2)}</td>
              <td className="tabular-nums">{c.allowed ? c.total.toFixed(2) : "blocked"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {latest.fuzzy ? (
        <p className="text-[11px] leading-snug text-mn-charcoal/60">
          Fuzzy speed {latest.fuzzy.speed_factor.toFixed(2)} · rules: {latest.fuzzy.fired_rules.slice(0, 4).join("; ") || "none"}
        </p>
      ) : null}
      <p className="text-[10px] text-mn-charcoal/45">{latest.risk.note}</p>
    </div>
  );
}

function History({ decision }: { decision: DecisionSnapshot }) {
  return (
    <div className="mt-2 space-y-2">
      <ul className="max-h-36 space-y-1 overflow-y-auto pr-1">
        {[...decision.history].reverse().map((h) => (
          <li key={h.decision_id} className="flex gap-2">
            <span className="w-10 shrink-0 tabular-nums text-mn-charcoal/50">{h.time_s.toFixed(0)}s</span>
            <span className="w-2 shrink-0 self-center rounded-full" style={{ height: 8, backgroundColor: RISK_COLOR[h.risk_level] }} />
            <span className="text-mn-charcoal/80">
              {ACTION_TEXT[h.action]} <span className="text-mn-charcoal/50">({h.risk_score.toFixed(2)})</span>
            </span>
          </li>
        ))}
      </ul>
      {decision.safety_events.length ? (
        <div>
          <p className="text-[10px] uppercase tracking-wide text-mn-charcoal/55">Safety overrides</p>
          <ul className="mt-1 space-y-0.5">
            {[...decision.safety_events].reverse().map((e) => (
              <li key={e.event_id} className={e.severity === "critical" ? "text-[#9b4a33]" : "text-[#8a5d36]"}>
                {e.time_s.toFixed(0)}s · {e.message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function Metric({ label, value, warn = false }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="rounded-lg bg-mn-ivory px-2 py-1.5">
      <p className="text-[10px] uppercase tracking-wide text-mn-charcoal/55">{label}</p>
      <p className={`font-medium tabular-nums ${warn ? "text-[#9b4a33]" : "text-mn-charcoal"}`}>{value}</p>
    </div>
  );
}

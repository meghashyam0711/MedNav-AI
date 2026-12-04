"use client";

import { useMemo } from "react";

import { simulationCommands, simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";
import type { RoomRecord } from "@/types/environment";
import type { DeliveryPriority, DeliveryTask } from "@/types/simulation";

const EMPTY: DeliveryTask[] = [];
const PRIORITIES: { id: DeliveryPriority; label: string; on: string }[] = [
  { id: "normal", label: "Normal", on: "bg-mn-teal text-white" },
  { id: "high", label: "High", on: "bg-[#C68D62] text-white" },
  { id: "emergency", label: "Emergency", on: "bg-[#9b4a33] text-white" },
];

const STATUS_TEXT: Record<string, string> = {
  none: "No active delivery",
  awaiting_confirmation: "Route ready – confirm to start",
  executing: "Delivering",
  paused: "Paused",
  arrived: "Delivered",
  cancelled: "Cancelled",
  failed: "Failed",
};

export function MissionPanel({ rooms, onSelectRoom }: { rooms: RoomRecord[]; onSelectRoom: (id: string) => void }) {
  const mission = useStore(simulationStore, (s) => s.snapshot?.mission ?? null);
  const busy = useStore(simulationStore, (s) => s.busy);
  const homeRoom = useStore(simulationStore, (s) => s.info?.home_room_id ?? null);
  const priority = useStore(uiStore, (s) => s.priority);
  const queue = useStore(simulationStore, (s) => s.snapshot?.decision?.queue ?? EMPTY);

  const groups = useMemo(() => {
    const byDept = new Map<string, RoomRecord[]>();
    for (const room of rooms) {
      if (room.type === "circulation" || room.type === "utility") continue;
      const key = room.department ?? "Other";
      byDept.set(key, [...(byDept.get(key) ?? []), room]);
    }
    return [...byDept.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [rooms]);

  const status = mission?.status ?? "none";
  const active = status === "awaiting_confirmation" || status === "executing" || status === "paused";
  const selectedValue = active || status === "arrived" ? mission?.destination_room_id ?? "" : "";

  return (
    <section className="pointer-events-auto w-[330px] rounded-xl border border-mn-stone bg-mn-paper/95 p-4 shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">Delivery</p>
      <label htmlFor="destination" className="mt-2 block text-[12px] text-mn-charcoal/70">
        Destination
      </label>
      <select
        id="destination"
        value={selectedValue}
        onChange={(event) => event.target.value && onSelectRoom(event.target.value)}
        className="mt-1 w-full rounded-lg border border-mn-stone bg-white px-2.5 py-2 text-[13px] text-mn-charcoal outline-none focus:border-mn-teal"
      >
        <option value="">Choose a department or room…</option>
        {groups.map(([dept, list]) => (
          <optgroup key={dept} label={dept}>
            {list.map((room) => (
              <option key={room.id} value={room.id} disabled={room.restricted}>
                {room.name}
                {room.restricted ? " — restricted" : ""}
              </option>
            ))}
          </optgroup>
        ))}
      </select>

      <div className="mt-2 flex items-center justify-between gap-2">
        <span className="text-[12px] text-mn-charcoal/70">Priority</span>
        <div className="flex gap-1" role="radiogroup" aria-label="Delivery priority">
          {PRIORITIES.map((p) => (
            <button
              key={p.id}
              type="button"
              role="radio"
              aria-checked={priority === p.id}
              onClick={() => uiStore.set({ priority: p.id })}
              className={`rounded-md px-2 py-0.5 text-[11px] ${priority === p.id ? p.on : "border border-mn-stone text-mn-charcoal/80"}`}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>
      {status === "executing" || status === "paused" ? (
        <p className="mt-1 text-[11px] text-mn-charcoal/60">Choosing another room now queues it.</p>
      ) : null}
      {queue.length ? (
        <p className="mt-1 text-[11px] text-mn-charcoal/60">
          Queue: {queue.map((t) => `${t.room_name} (${t.priority})`).join(" → ")}
        </p>
      ) : null}

      <div className="mt-3 flex items-baseline justify-between">
        <p className="text-[14px] font-semibold text-mn-charcoal">{STATUS_TEXT[status]}</p>
        {mission?.destination_name && status !== "none" ? (
          <p className="max-w-[150px] truncate text-[12px] text-mn-teal">{mission.destination_name}</p>
        ) : null}
      </div>

      {mission && active ? (
        <>
          <div className="mt-2 grid grid-cols-3 gap-2 text-[12px]">
            <Stat label="Route" value={`${mission.route_length_m.toFixed(1)} m`} />
            <Stat label="Remaining" value={`${mission.remaining_m.toFixed(1)} m`} />
            <Stat label="ETA" value={mission.eta_s != null ? `${Math.round(mission.eta_s)} s` : "–"} />
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-mn-stone">
            <div className="h-full rounded-full bg-mn-teal transition-[width] duration-300" style={{ width: `${mission.progress * 100}%` }} />
          </div>
        </>
      ) : null}
      {mission?.message ? <p className="mt-2 text-[12px] text-mn-charcoal/70">{mission.message}</p> : null}

      <div className="mt-3 flex flex-wrap gap-2">
        {status === "awaiting_confirmation" ? (
          <Primary disabled={busy} onClick={() => simulationCommands.start()}>
            Start delivery
          </Primary>
        ) : null}
        {status === "executing" ? <Secondary disabled={busy} onClick={() => simulationCommands.pause()}>Pause</Secondary> : null}
        {status === "paused" ? <Primary disabled={busy} onClick={() => simulationCommands.resume()}>Resume</Primary> : null}
        {active ? <Secondary disabled={busy} onClick={() => simulationCommands.cancel()}>Cancel</Secondary> : null}
        {!active && homeRoom ? (
          <Secondary disabled={busy} onClick={() => simulationCommands.returnHome()}>
            Return to pharmacy
          </Secondary>
        ) : null}
      </div>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-mn-ivory px-2 py-1.5">
      <p className="text-[10px] uppercase tracking-wide text-mn-charcoal/55">{label}</p>
      <p className="font-medium tabular-nums text-mn-charcoal">{value}</p>
    </div>
  );
}

export function Primary(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className="rounded-lg bg-mn-teal px-3.5 py-2 text-[13px] font-medium text-white transition-colors hover:bg-[#3c5c59] disabled:opacity-50"
    />
  );
}

export function Secondary(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className="rounded-lg border border-mn-stone bg-white px-3.5 py-2 text-[13px] text-mn-charcoal transition-colors hover:border-mn-sage disabled:opacity-50"
    />
  );
}

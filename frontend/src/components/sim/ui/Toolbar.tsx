"use client";

import Link from "next/link";
import { useEffect } from "react";

import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { CAMERA_MODES, uiStore } from "@/lib/sim/uiStore";

export function TopBar({ layoutName }: { layoutName: string }) {
  const connection = useStore(simulationStore, (s) => s.connection);
  const time = useStore(simulationStore, (s) => s.snapshot?.time_s ?? 0);
  const dot =
    connection === "open" ? "bg-mn-teal" : connection === "closed" ? "bg-mn-charcoal/40" : "bg-mn-terracotta animate-pulse";
  return (
    <div className="pointer-events-auto rounded-xl border border-mn-stone bg-mn-paper/95 px-4 py-2.5 shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <div className="flex items-baseline gap-2">
        <h1 className="text-[16px] font-semibold tracking-tight text-mn-charcoal">MedNav AI</h1>
        <span className="text-[12px] text-mn-charcoal/60">{layoutName}</span>
      </div>
      <div className="mt-0.5 flex items-center gap-3 text-[11px] text-mn-charcoal/60">
        <span className="flex items-center gap-1.5">
          <i className={`inline-block h-2 w-2 rounded-full ${dot}`} />
          {connection === "open" ? `Live · ${time.toFixed(0)} s` : connection === "closed" ? "Offline" : "Connecting…"}
        </span>
        <Link href="/environment" className="text-mn-teal underline-offset-2 hover:underline">
          2D environment
        </Link>
      </div>
    </div>
  );
}

export function CameraBar() {
  const mode = useStore(uiStore, (s) => s.cameraMode);
  const labels = useStore(uiStore, (s) => s.showLabels);
  const cutaway = useStore(uiStore, (s) => s.cutaway);
  const safety = useStore(uiStore, (s) => s.showSafety);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLSelectElement) return;
      const index = Number(event.key) - 1;
      if (index >= 0 && index < CAMERA_MODES.length) uiStore.set({ cameraMode: CAMERA_MODES[index]!.id });
      if (event.key === "Escape") uiStore.set({ selectedRoomId: null });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="pointer-events-auto flex items-center gap-2 rounded-xl border border-mn-stone bg-mn-paper/95 p-1.5 shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <div className="flex rounded-lg bg-mn-ivory p-0.5" role="radiogroup" aria-label="Camera">
        {CAMERA_MODES.map((m, i) => (
          <button
            key={m.id}
            type="button"
            role="radio"
            aria-checked={mode === m.id}
            title={`${m.hint} (${i + 1})`}
            onClick={() => uiStore.set((s) => ({ cameraMode: m.id, cameraNonce: s.cameraNonce + 1 }))}
            className={`rounded-md px-3 py-1.5 text-[12px] transition-colors ${
              mode === m.id ? "bg-white font-medium text-mn-teal shadow-sm" : "text-mn-charcoal/70 hover:text-mn-charcoal"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>
      <span className="h-5 w-px bg-mn-stone" />
      <Toggle active={labels} onClick={() => uiStore.set({ showLabels: !labels })}>Labels</Toggle>
      <Toggle active={cutaway} onClick={() => uiStore.set({ cutaway: !cutaway })}>Cutaway</Toggle>
      <Toggle active={safety} onClick={() => uiStore.set({ showSafety: !safety })}>Safety zones</Toggle>
    </div>
  );
}

function Toggle({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`rounded-md px-2.5 py-1.5 text-[12px] transition-colors ${
        active ? "bg-mn-sage/35 text-mn-charcoal" : "text-mn-charcoal/60 hover:text-mn-charcoal"
      }`}
    >
      {children}
    </button>
  );
}

export function Notice() {
  const notice = useStore(simulationStore, (s) => s.notice);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => {
      if (simulationStore.get().notice === notice) simulationStore.set({ notice: null });
    }, 4500);
    return () => clearTimeout(timer);
  }, [notice]);
  if (!notice) return null;
  return (
    <div
      role="status"
      className={`pointer-events-auto rounded-lg border px-4 py-2 text-[13px] shadow-md ${
        notice.level === "error" ? "border-[#e2b9a6] bg-[#f8ebe4] text-[#8a4630]" : "border-mn-stone bg-mn-paper text-mn-charcoal"
      }`}
    >
      {notice.message}
    </div>
  );
}

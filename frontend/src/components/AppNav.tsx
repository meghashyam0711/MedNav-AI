"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";

export const SECTIONS = [
  { href: "/", label: "Simulation" },
  { href: "/algorithms", label: "Algorithms" },
  { href: "/scenarios", label: "Scenarios" },
  { href: "/monitoring", label: "Robot monitoring" },
  { href: "/analytics", label: "Analytics" },
  { href: "/reports", label: "Reports" },
  { href: "/settings", label: "Settings" },
] as const;

/** Top application bar shared by every section. */
export function AppNav({ floating = false }: { floating?: boolean }) {
  const path = usePathname();
  const connection = useStore(simulationStore, (s) => s.connection);
  const simTime = useStore(simulationStore, (s) => s.snapshot?.time_s ?? null);
  const [clock, setClock] = useState("");
  useEffect(() => {
    const tick = () => setClock(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }));
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, []);
  const live = connection === "open";

  return (
    <header
      className={`pointer-events-auto flex h-12 items-center gap-4 border-b border-mn-stone bg-mn-paper/95 px-4 backdrop-blur ${
        floating ? "rounded-xl border shadow-[0_6px_24px_rgba(51,60,58,0.12)]" : ""
      }`}
    >
      <Link href="/" className="flex shrink-0 items-center gap-2">
        <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden>
          <rect x="8.5" y="2" width="7" height="20" rx="1.5" fill="#476B68" />
          <rect x="2" y="8.5" width="20" height="7" rx="1.5" fill="#A6B1A6" />
        </svg>
        <span className="leading-tight">
          <span className="block text-[14px] font-semibold text-mn-charcoal">MedNav AI</span>
          <span className="block text-[10px] text-mn-charcoal/55">Autonomous hospital delivery robot</span>
        </span>
      </Link>
      <nav className="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto" aria-label="Sections">
        {SECTIONS.map((s) => {
          const active = s.href === "/" ? path === "/" : path.startsWith(s.href);
          return (
            <Link
              key={s.href}
              href={s.href}
              aria-current={active ? "page" : undefined}
              className={`whitespace-nowrap rounded-md px-2.5 py-1.5 text-[12.5px] transition-colors ${
                active ? "bg-mn-teal text-white" : "text-mn-charcoal/70 hover:bg-mn-ivory hover:text-mn-charcoal"
              }`}
            >
              {s.label}
            </Link>
          );
        })}
      </nav>
      <div className="flex shrink-0 items-center gap-3 text-[12px] text-mn-charcoal/70">
        <span className="flex items-center gap-1.5">
          <i className={`inline-block h-2 w-2 rounded-full ${live ? "bg-mn-teal" : "animate-pulse bg-mn-terracotta"}`} />
          {live ? `Live${simTime != null ? ` · ${simTime.toFixed(0)} s` : ""}` : connection === "closed" ? "Offline" : "Connecting…"}
        </span>
        <span className="tabular-nums">{clock}</span>
      </div>
    </header>
  );
}

/** Standard page shell for the non-3D sections. */
export function PageShell({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-mn-ivory text-mn-charcoal">
      <AppNav />
      <main className="mx-auto max-w-[1280px] px-4 py-6 sm:px-6">
        <h1 className="text-[22px] font-semibold tracking-tight">{title}</h1>
        {subtitle ? <p className="mt-1 max-w-3xl text-[13px] text-mn-charcoal/65">{subtitle}</p> : null}
        <div className="mt-5 space-y-5">{children}</div>
      </main>
    </div>
  );
}

export function Card({ title, actions, children }: { title: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-mn-stone bg-mn-paper p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-mn-teal">{title}</h2>
        {actions}
      </div>
      <div className="mt-3 text-[13px]">{children}</div>
    </section>
  );
}

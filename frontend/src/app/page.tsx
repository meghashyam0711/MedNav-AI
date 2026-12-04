"use client";

import dynamic from "next/dynamic";

// WebGL needs the browser: the 3D app is rendered on the client only.
const SimulationApp = dynamic(() => import("@/components/sim/SimulationApp"), {
  ssr: false,
  loading: () => (
    <main className="fixed inset-0 flex items-center justify-center bg-mn-ivory text-[13px] text-mn-charcoal/70">
      Loading the 3D hospital…
    </main>
  ),
});

export default function SimulationPage() {
  return <SimulationApp />;
}

"use client";

import { useEffect, useRef } from "react";

import { useStore } from "@/lib/sim/store";
import { renderStats, uiStore } from "@/lib/sim/uiStore";

/** FPS / frame time / draw calls; updates a DOM node directly (no React re-render per frame). */
export function FpsMeter() {
  const ref = useRef<HTMLSpanElement>(null);
  const quality = useStore(uiStore, (s) => s.quality);
  useEffect(() => {
    const id = setInterval(() => {
      if (ref.current) {
        ref.current.textContent = `${renderStats.fps.toFixed(0)} FPS · ${renderStats.frameMs.toFixed(1)} ms · ${renderStats.drawCalls} draws · dpr ${renderStats.dpr.toFixed(2)}`;
      }
    }, 500);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="pointer-events-none rounded-md bg-mn-paper/85 px-2 py-0.5 text-[10.5px] tabular-nums text-mn-charcoal/70">
      <span ref={ref}>– FPS</span> · {quality}
    </div>
  );
}

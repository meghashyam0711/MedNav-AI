"use client";

import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";
import { visionStore } from "@/lib/sim/vision";

const LABEL_COLOUR: Record<string, string> = { person: "#476B68", wheelchair: "#C68D62", bed: "#8a7a68", chair: "#8a7a68" };

/** The robot camera frame actually sent to YOLO, with the boxes YOLO returned. */
export function CameraFeed() {
  const enabled = useStore(uiStore, (s) => s.showDetections);
  const v = useStore(visionStore, (s) => s);
  if (!enabled) return null;
  return (
    <section className="pointer-events-auto w-[330px] overflow-hidden rounded-xl border border-mn-stone bg-mn-paper/95 shadow-[0_6px_24px_rgba(51,60,58,0.12)] backdrop-blur">
      <div className="flex items-center justify-between px-3 py-2 text-[11px]">
        <span className="font-semibold uppercase tracking-[0.14em] text-mn-teal">Robot camera · YOLO</span>
        <span className="text-mn-charcoal/60">
          {v.status === "running" ? `${v.latencyMs?.toFixed(0) ?? "–"} ms · ${v.detections.length} objects` : v.status === "unavailable" ? "unavailable" : "starting…"}
        </span>
      </div>
      <div className="relative bg-mn-charcoal/10" style={{ aspectRatio: `${v.width} / ${v.height}` }}>
        {v.frameUrl ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={v.frameUrl} alt="Robot camera frame" className="absolute inset-0 h-full w-full" />
        ) : null}
        <svg className="absolute inset-0 h-full w-full" viewBox={`0 0 ${v.width} ${v.height}`} preserveAspectRatio="none" aria-hidden>
          {v.groundTruth.map((g) => (
            <rect key={`gt-${g.id}`} x={g.box[0]} y={g.box[1]} width={g.box[2] - g.box[0]} height={g.box[3] - g.box[1]}
              fill="none" stroke="#ffffff" strokeOpacity={0.6} strokeDasharray="6 5" strokeWidth={1.5} />
          ))}
          {v.detections.map((d, i) => {
            const colour = LABEL_COLOUR[d.label] ?? "#9b4a33";
            const [x1, y1, x2, y2] = d.box;
            return (
              <g key={`${d.track_id ?? "d"}-${i}`}>
                <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={colour} strokeWidth={3} />
                <rect x={x1} y={Math.max(0, y1 - 20)} width={Math.max(70, d.label.length * 9 + 50)} height={20} fill={colour} />
                <text x={x1 + 4} y={Math.max(14, y1 - 5)} fontSize={14} fill="#fff">
                  {d.label} {d.confidence.toFixed(2)}{d.track_id != null ? ` #${d.track_id}` : ""}
                </text>
              </g>
            );
          })}
        </svg>
        {v.status === "unavailable" ? (
          <p className="absolute inset-x-0 bottom-0 bg-mn-paper/90 px-3 py-1.5 text-[11px] text-[#8a4630]">{v.message}</p>
        ) : null}
      </div>
      <p className="px-3 py-1.5 text-[10px] text-mn-charcoal/50">
        Solid boxes: YOLO detections on the rendered camera image. Dashed: simulator ground truth (for evaluation only).
      </p>
    </section>
  );
}

"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useElementSize } from "@/hooks/useElementSize";
import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { renderHospitalMap, type DisplayOptions } from "@/lib/map/renderer";
import {
  MAX_SCALE,
  MIN_SCALE,
  ZOOM_STEP,
  centerOnCell,
  clampViewport,
  fitViewport,
  screenToCell,
  zoomAtPoint,
  type Viewport,
} from "@/lib/map/viewport";
import { CellStatusStrip } from "@/components/CellStatusStrip";

export interface HospitalMapCanvasProps {
  model: EnvironmentModel;
  options: DisplayOptions;
  selectedRoomId: string | null;
  onSelectRoom: (roomId: string | null) => void;
}

const PAN_KEY_STEP = 48;
const CLICK_TOLERANCE_PX = 4;

export function HospitalMapCanvas({
  model,
  options,
  selectedRoomId,
  onSelectRoom,
}: HospitalMapCanvasProps): React.JSX.Element {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const size = useElementSize(containerRef);

  const [viewport, setViewport] = useState<Viewport | null>(null);
  const [hoveredCell, setHoveredCell] = useState<{ x: number; y: number } | null>(null);
  const [isPanning, setIsPanning] = useState(false);

  const panState = useRef<{ startX: number; startY: number; viewport: Viewport; moved: boolean } | null>(
    null,
  );
  const selectionOrigin = useRef<string | null>(null);
  const layoutId = model.payload.layout_id;

  // Fit the map whenever a different hospital layout is loaded.
  useEffect(() => {
    if (size.width > 0 && size.height > 0) {
      setViewport(fitViewport(model, size));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layoutId]);

  // Keep the view valid while the container resizes.
  useEffect(() => {
    if (size.width <= 0 || size.height <= 0) return;
    setViewport((current) => (current ? clampViewport(current, model, size) : fitViewport(model, size)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [size.width, size.height]);

  // Centre on a room that was selected outside the canvas (e.g. department list).
  useEffect(() => {
    if (!selectedRoomId || selectedRoomId === selectionOrigin.current) return;
    const room = model.roomById(selectedRoomId);
    if (!room || size.width <= 0) return;
    setViewport((current) => (current ? centerOnCell(current, room.center, model, size) : current));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRoomId]);

  // ---------------------------------------------------------------- rendering
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !viewport || size.width <= 0 || size.height <= 0) return;
    const context = canvas.getContext("2d");
    if (!context) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(size.width * dpr);
    canvas.height = Math.round(size.height * dpr);
    context.setTransform(dpr, 0, 0, dpr, 0, 0);

    renderHospitalMap(context, {
      model,
      viewport,
      canvas: size,
      options,
      selectedRoomId,
      hoveredCell,
    });
  }, [model, viewport, size, options, selectedRoomId, hoveredCell]);

  // ------------------------------------------------------------- interactions
  const zoomBy = useCallback(
    (factor: number, pivot?: { x: number; y: number }) => {
      setViewport((current) => {
        if (!current) return current;
        const pivotX = pivot?.x ?? size.width / 2;
        const pivotY = pivot?.y ?? size.height / 2;
        return zoomAtPoint(current, factor, pivotX, pivotY, model, size);
      });
    },
    [model, size],
  );

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const onWheel = (event: WheelEvent): void => {
      event.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const factor = event.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
      zoomBy(factor, { x: event.clientX - rect.left, y: event.clientY - rect.top });
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [zoomBy]);

  const pointerToCell = useCallback(
    (clientX: number, clientY: number): { x: number; y: number } | null => {
      const canvas = canvasRef.current;
      if (!canvas || !viewport) return null;
      const rect = canvas.getBoundingClientRect();
      const cell = screenToCell(viewport, clientX - rect.left, clientY - rect.top);
      return model.inBounds(cell.x, cell.y) ? cell : null;
    },
    [model, viewport],
  );

  const handlePointerDown = (event: React.PointerEvent<HTMLCanvasElement>): void => {
    if (!viewport || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    panState.current = {
      startX: event.clientX,
      startY: event.clientY,
      viewport,
      moved: false,
    };
    setIsPanning(true);
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLCanvasElement>): void => {
    const pan = panState.current;
    if (pan) {
      const dx = event.clientX - pan.startX;
      const dy = event.clientY - pan.startY;
      if (Math.abs(dx) > CLICK_TOLERANCE_PX || Math.abs(dy) > CLICK_TOLERANCE_PX) {
        pan.moved = true;
      }
      setViewport(
        clampViewport(
          { scale: pan.viewport.scale, offsetX: pan.viewport.offsetX + dx, offsetY: pan.viewport.offsetY + dy },
          model,
          size,
        ),
      );
      return;
    }
    setHoveredCell(pointerToCell(event.clientX, event.clientY));
  };

  const handlePointerUp = (event: React.PointerEvent<HTMLCanvasElement>): void => {
    const pan = panState.current;
    panState.current = null;
    setIsPanning(false);
    if (!pan || pan.moved) return;

    const cell = pointerToCell(event.clientX, event.clientY);
    const room = cell ? model.roomAt(cell.x, cell.y) : null;
    const nextSelection = room?.id ?? null;
    selectionOrigin.current = nextSelection;
    onSelectRoom(nextSelection);
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>): void => {
    const pan = (dx: number, dy: number): void =>
      setViewport((current) =>
        current
          ? clampViewport(
              { scale: current.scale, offsetX: current.offsetX + dx, offsetY: current.offsetY + dy },
              model,
              size,
            )
          : current,
      );

    switch (event.key) {
      case "+":
      case "=":
        zoomBy(ZOOM_STEP);
        break;
      case "-":
      case "_":
        zoomBy(1 / ZOOM_STEP);
        break;
      case "0":
        setViewport(fitViewport(model, size));
        break;
      case "ArrowLeft":
        pan(PAN_KEY_STEP, 0);
        break;
      case "ArrowRight":
        pan(-PAN_KEY_STEP, 0);
        break;
      case "ArrowUp":
        pan(0, PAN_KEY_STEP);
        break;
      case "ArrowDown":
        pan(0, -PAN_KEY_STEP);
        break;
      case "Escape":
        selectionOrigin.current = null;
        onSelectRoom(null);
        break;
      default:
        return;
    }
    event.preventDefault();
  };

  const hoveredInfo = useMemo(
    () => (hoveredCell ? model.cellAt(hoveredCell.x, hoveredCell.y) : null),
    [hoveredCell, model],
  );

  const zoomPercent = viewport ? Math.round((viewport.scale / MAX_SCALE) * 100) : 0;

  return (
    <div
      className="flex h-full flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900 shadow-xl outline-none focus-visible:border-accent"
      tabIndex={0}
      onKeyDown={handleKeyDown}
      aria-label="Interactive hospital map. Use plus and minus to zoom, arrow keys to pan."
    >
      <div className="relative flex-1" ref={containerRef}>
        <canvas
          ref={canvasRef}
          className={`block h-full w-full touch-none ${isPanning ? "cursor-grabbing" : "cursor-crosshair"}`}
          style={{ width: "100%", height: "100%" }}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={() => setHoveredCell(null)}
        />

        <div className="pointer-events-none absolute left-3 top-3 rounded-lg border border-surface-700 bg-surface-950/85 px-3 py-2 text-xs">
          <p className="font-semibold text-slate-100">{model.payload.layout_name}</p>
          <p className="font-mono text-[11px] text-slate-400">
            {model.width} x {model.height} cells &middot; {model.payload.grid.cell_size_m} m/cell &middot;{" "}
            {model.payload.grid.width_m} x {model.payload.grid.height_m} m
          </p>
        </div>

        <div className="absolute right-3 top-3 flex flex-col gap-1">
          <ZoomButton label="Zoom in" symbol="+" onClick={() => zoomBy(ZOOM_STEP)} />
          <ZoomButton label="Zoom out" symbol="−" onClick={() => zoomBy(1 / ZOOM_STEP)} />
          <ZoomButton
            label="Fit hospital to view"
            symbol="⤢"
            onClick={() => setViewport(fitViewport(model, size))}
          />
        </div>

        <div className="pointer-events-none absolute bottom-3 right-3 rounded-md border border-surface-700 bg-surface-950/85 px-2 py-1 font-mono text-[11px] text-slate-400">
          zoom {zoomPercent}% &middot; {viewport ? viewport.scale.toFixed(1) : "0.0"} px/cell (
          {MIN_SCALE}-{MAX_SCALE})
        </div>
      </div>

      <CellStatusStrip cell={hoveredInfo} />
    </div>
  );
}

function ZoomButton({
  label,
  symbol,
  onClick,
}: {
  label: string;
  symbol: string;
  onClick: () => void;
}): React.JSX.Element {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={onClick}
      className="h-8 w-8 rounded-md border border-surface-700 bg-surface-950/85 text-sm text-slate-200 transition hover:border-accent hover:text-accent"
    >
      {symbol}
    </button>
  );
}

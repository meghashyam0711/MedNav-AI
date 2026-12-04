/**
 * 2D minimap drawing. The static plan (rooms, corridors, walls, restricted
 * hatching, labels) is drawn once into an offscreen canvas; the dynamic layer
 * (route, robot, pedestrians, highlights) is redrawn every animation frame from
 * the same interpolated state as the 3D scene.
 */

import type { BuildingModel } from "@/lib/building/buildingModel";
import { rectToWorld } from "@/lib/building/buildingModel";
import { type MinimapTransform, worldToMinimap } from "@/lib/sim/coords";
import { departmentColour, ROLE_COLOURS } from "@/lib/sim/departments";
import type { LiveFrame } from "@/lib/sim/liveFrame";
import type { MapResponse, RoomRecord } from "@/types/environment";

const C = {
  paper: "#F5F2EB",
  footprint: "#ece7dd",
  corridor: "#f8f6f0",
  wall: "#3d4644",
  teal: "#476B68",
  terracotta: "#C68D62",
  sage: "#A6B1A6",
  grass: "#bcc6b0",
  paving: "#e2dccf",
  asphalt: "#c5c1b8",
  label: "#333C3A",
};

export function drawStaticPlan(
  ctx: CanvasRenderingContext2D,
  map: MapResponse,
  building: BuildingModel,
  t: MinimapTransform,
  showLabels: boolean,
): void {
  const { frame } = building;
  const cell = frame.cellSize * t.scale;
  ctx.fillStyle = C.paper;
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);

  const fillRect = (r: { x: number; y: number; w: number; h: number }, colour: string) => {
    const p = worldToMinimap(t, r.x, r.y);
    ctx.fillStyle = colour;
    ctx.fillRect(p.px, p.py, r.w * t.scale, r.h * t.scale);
  };

  for (const area of building.outdoor) {
    fillRect(area.rect, area.kind === "courtyard" || area.kind === "garden" ? C.grass : area.kind === "plaza" ? C.paving : C.asphalt);
  }
  for (const run of building.footprintRuns) fillRect(run, C.footprint);
  for (const room of map.rooms) fillRect(rectToWorld(frame, room.bounds, 0), departmentColour(room.department));
  for (const corridor of map.corridors) fillRect(rectToWorld(frame, corridor.bounds, 0), C.corridor);

  // restricted hatching
  ctx.save();
  for (const room of map.rooms.filter((r) => r.restricted)) {
    const r = rectToWorld(frame, room.bounds, 0.5);
    const p = worldToMinimap(t, r.x, r.y);
    const w = r.w * t.scale;
    const h = r.h * t.scale;
    ctx.save();
    ctx.beginPath();
    ctx.rect(p.px, p.py, w, h);
    ctx.clip();
    ctx.strokeStyle = "rgba(198,141,98,0.75)";
    ctx.lineWidth = 1;
    for (let i = -h; i < w; i += 4) {
      ctx.beginPath();
      ctx.moveTo(p.px + i, p.py + h);
      ctx.lineTo(p.px + i + h, p.py);
      ctx.stroke();
    }
    ctx.restore();
  }
  ctx.restore();

  // walls straight from the grid encoding
  ctx.fillStyle = C.wall;
  map.rows.forEach((row, cy) => {
    let cx = 0;
    while (cx < row.length) {
      if (row.charAt(cx) !== "#") {
        cx += 1;
        continue;
      }
      const start = cx;
      while (cx < row.length && row.charAt(cx) === "#") cx += 1;
      const p = worldToMinimap(t, start * frame.cellSize, cy * frame.cellSize);
      ctx.fillRect(p.px, p.py, (cx - start) * cell, Math.max(1, cell));
    }
  });

  if (showLabels) {
    ctx.fillStyle = C.label;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const fontSize = Math.max(7, Math.min(11, cell * 2.6));
    ctx.font = `500 ${fontSize}px "Segoe UI", system-ui, sans-serif`;
    for (const room of map.rooms) {
      const r = rectToWorld(frame, room.bounds, 0);
      const w = r.w * t.scale;
      const h = r.h * t.scale;
      if (h < fontSize + 3) continue;
      const name = fitText(ctx, room.name, w - 4);
      if (!name) continue;
      const c = worldToMinimap(t, r.x + r.w / 2, r.y + r.h / 2);
      ctx.fillText(name, c.px, c.py);
    }
  }
}

function fitText(ctx: CanvasRenderingContext2D, text: string, max: number): string | null {
  if (ctx.measureText(text).width <= max) return text;
  const words = text.split(" ");
  // try a shorter form: first word, or initials
  if (words.length > 1 && ctx.measureText(words[0]!).width <= max) return words[0]!;
  return null;
}

export interface DynamicLayerInput {
  building: BuildingModel;
  t: MinimapTransform;
  live: LiveFrame;
  hovered: RoomRecord | null;
  selected: RoomRecord | null;
  destination: RoomRecord | null;
}

export function drawDynamicLayer(ctx: CanvasRenderingContext2D, input: DynamicLayerInput): void {
  const { building, t, live } = input;
  const { frame } = building;
  ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);

  const outline = (room: RoomRecord | null, colour: string, width: number, fill?: string, dash?: number[]) => {
    if (!room) return;
    const r = rectToWorld(frame, room.bounds, 0.5);
    const p = worldToMinimap(t, r.x, r.y);
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fillRect(p.px, p.py, r.w * t.scale, r.h * t.scale);
    }
    ctx.save();
    ctx.setLineDash(dash ?? []);
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.strokeRect(p.px, p.py, r.w * t.scale, r.h * t.scale);
    ctx.restore();
  };
  outline(input.hovered, "rgba(51,60,58,0.55)", 1, "rgba(255,255,255,0.45)");
  outline(input.selected, C.teal, 1.5, "rgba(71,107,104,0.16)", [3, 2]);
  outline(input.destination, C.terracotta, 2, "rgba(198,141,98,0.18)");

  const snapshot = live.snapshot;
  if (!live.ready || !snapshot) return;

  const route = snapshot.mission.route;
  if (route.length > 1) {
    ctx.save();
    ctx.strokeStyle = snapshot.mission.status === "awaiting_confirmation" ? C.terracotta : C.teal;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    if (snapshot.mission.status === "awaiting_confirmation") ctx.setLineDash([4, 3]);
    ctx.beginPath();
    route.forEach((point, index) => {
      const p = worldToMinimap(t, point.x, point.y);
      if (index === 0) ctx.moveTo(p.px, p.py);
      else ctx.lineTo(p.px, p.py);
    });
    ctx.stroke();
    ctx.restore();
    const goal = worldToMinimap(t, route[route.length - 1]!.x, route[route.length - 1]!.y);
    ctx.fillStyle = C.terracotta;
    ctx.beginPath();
    ctx.arc(goal.px, goal.py, 3.5, 0, Math.PI * 2);
    ctx.fill();
  }

  // decision engine's alternative route (dashed) and runtime obstacles
  const alt = snapshot.decision?.alternative_route ?? [];
  if (alt.length > 1) {
    ctx.save();
    ctx.strokeStyle = C.terracotta;
    ctx.globalAlpha = 0.85;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    alt.forEach((point, index) => {
      const p = worldToMinimap(t, point.x, point.y);
      if (index === 0) ctx.moveTo(p.px, p.py);
      else ctx.lineTo(p.px, p.py);
    });
    ctx.stroke();
    ctx.restore();
  }
  for (const o of snapshot.obstacles ?? []) {
    const p = worldToMinimap(t, o.x, o.y);
    ctx.save();
    ctx.translate(p.px, p.py);
    ctx.rotate(o.yaw);
    ctx.fillStyle = o.discovered ? "#7a6a58" : "rgba(122,106,88,0.3)";
    ctx.fillRect((-o.length / 2) * t.scale, (-o.width / 2) * t.scale, o.length * t.scale, o.width * t.scale);
    ctx.restore();
  }

  // predicted pedestrian trajectories
  ctx.save();
  ctx.strokeStyle = "rgba(125,106,168,0.85)";
  ctx.lineWidth = 1;
  for (const p of snapshot.predictions ?? []) {
    const person = live.pedestrians.get(p.human_id);
    if (!person || !p.points.length) continue;
    ctx.beginPath();
    const a = worldToMinimap(t, person.x, person.y);
    ctx.moveTo(a.px, a.py);
    for (const q of p.points) {
      const b = worldToMinimap(t, q.x, q.y);
      ctx.lineTo(b.px, b.py);
    }
    ctx.stroke();
  }
  ctx.restore();

  for (const person of live.pedestrians.values()) {
    const p = worldToMinimap(t, person.x, person.y);
    ctx.fillStyle = ROLE_COLOURS[person.role] ?? "#8d7a68";
    ctx.strokeStyle = "rgba(51,60,58,0.7)";
    ctx.lineWidth = 0.8;
    ctx.beginPath();
    ctx.arc(p.px, p.py, Math.max(1.8, person.radius * t.scale * 1.4), 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  // robot: safety ring + oriented arrow
  const robot = worldToMinimap(t, live.robot.x, live.robot.y);
  const status = snapshot.robot.status;
  ctx.save();
  const level = snapshot.decision?.latest?.risk_level;
  ctx.strokeStyle =
    level === "CRITICAL" || level === "HIGH" || status === "stopped_for_safety"
      ? C.terracotta
      : level === "MODERATE"
        ? "#B08A3E"
        : "rgba(71,107,104,0.35)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(robot.px, robot.py, snapshot.safety.slow_distance_m * t.scale, 0, Math.PI * 2);
  ctx.stroke();
  ctx.translate(robot.px, robot.py);
  ctx.rotate(live.robot.heading);
  const size = Math.max(5, 0.7 * t.scale * 1.3);
  ctx.fillStyle = status === "stopped_for_safety" ? C.terracotta : C.teal;
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(size, 0);
  ctx.lineTo(-size * 0.7, size * 0.65);
  ctx.lineTo(-size * 0.35, 0);
  ctx.lineTo(-size * 0.7, -size * 0.65);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

/**
 * Procedural furniture and medical equipment.
 *
 * Every asset is built in a local frame: origin at the centre of its footprint,
 * width `L` along local X (parallel to the wall it stands against), depth `D`
 * along local Z with the wall at -D/2 and the front facing +Z. The caller rotates
 * the frame so +Z points in the obstacle's `facing` direction.
 */

import type { PartBuilder } from "@/lib/three/partBuilder";

type AssetFn = (b: PartBuilder, L: number, D: number, H: number) => void;

const bed: AssetFn = (b, L, D) => {
  const w = Math.min(1.0, L * 0.82);
  const len = Math.min(2.1, D * 0.95);
  const z0 = -D / 2 + len / 2 + 0.02;
  b.box("metal", [0, 0.22, z0], [w * 0.9, 0.1, len * 0.95]);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
    b.cylinder("steel", [sx * w * 0.4, 0.12, z0 + sz * len * 0.42], 0.03, 0.24, undefined, true);
  }
  b.box("plastic", [0, 0.36, z0], [w, 0.14, len]);
  b.box("mattress", [0, 0.5, z0], [w * 0.96, 0.16, len * 0.98]);
  b.box("blanket", [0, 0.6, z0 + len * 0.15], [w * 0.98, 0.05, len * 0.62]);
  b.box("white", [0, 0.62, -D / 2 + 0.3], [w * 0.6, 0.1, 0.35]); // pillow
  b.box("wood", [0, 0.6, -D / 2 + 0.05], [w, 0.95, 0.06]); // headboard
  b.box("wood", [0, 0.45, z0 + len / 2], [w, 0.5, 0.05]); // footboard
  b.box("steel", [w / 2 + 0.02, 0.62, z0 - 0.1], [0.03, 0.05, len * 0.5]); // side rail
  b.cylinder("steel", [w / 2 + 0.12, 0.95, -D / 2 + 0.2], 0.015, 1.9, undefined, true); // IV pole
  b.box("glass", [w / 2 + 0.12, 1.65, -D / 2 + 0.2], [0.12, 0.2, 0.05]);
};

const examBed: AssetFn = (b, L, D) => {
  const len = Math.min(1.9, L * 0.95);
  const w = Math.min(0.7, D * 0.85);
  b.box("metal", [0, 0.3, 0], [len * 0.9, 0.5, w * 0.8]);
  b.box("fabric_teal", [0, 0.62, 0], [len, 0.12, w]);
  b.box("fabric_teal", [-len / 2 + 0.3, 0.75, 0], [0.55, 0.12, w], [0, 0, 0.35]);
  b.box("white", [len * 0.1, 0.69, 0], [len * 0.65, 0.01, w * 0.9]); // paper roll
};

const desk: AssetFn = (b, L, D) => {
  const w = L * 0.92;
  const d = Math.min(0.75, D * 0.9);
  const z = -D / 2 + d / 2 + 0.02;
  b.box("wood", [0, 0.74, z], [w, 0.04, d]);
  b.box("wood", [-w / 2 + 0.03, 0.37, z], [0.04, 0.72, d]);
  b.box("wood", [w / 2 - 0.03, 0.37, z], [0.04, 0.72, d]);
  b.box("white", [w / 4, 0.4, z], [w * 0.3, 0.6, d * 0.9]); // drawer unit
  b.box("charcoal", [0, 0.97, z - d * 0.25], [0.55, 0.34, 0.03]); // monitor
  b.box("screen", [0, 0.98, z - d * 0.25 + 0.02], [0.5, 0.29, 0.005]);
  b.box("charcoal", [0, 0.79, z - d * 0.25], [0.05, 0.1, 0.05]);
  chair(b, 0, z + d / 2 + 0.25, Math.PI);
};

export function chair(b: PartBuilder, x: number, z: number, yaw = 0): void {
  const s = Math.sin(yaw);
  const c = Math.cos(yaw);
  const at = (dx: number, dz: number): [number, number] => [x + dx * c + dz * s, z - dx * s + dz * c];
  b.box("charcoal", [x, 0.46, z], [0.46, 0.07, 0.46]);
  const [bx, bz] = at(0, -0.21);
  b.box("charcoal", [bx, 0.75, bz], [0.44, 0.48, 0.05], [0, yaw, 0]);
  b.cylinder("steel", [x, 0.23, z], 0.025, 0.42, undefined, true);
  b.box("steel", [x, 0.03, z], [0.5, 0.03, 0.06], [0, yaw + 0.6, 0]);
  b.box("steel", [x, 0.03, z], [0.5, 0.03, 0.06], [0, yaw - 0.6, 0]);
}

const cabinet = (tall: number, material = "white", items = true): AssetFn => (b, L, D) => {
  const d = Math.min(0.45, D * 0.95);
  const z = -D / 2 + d / 2;
  b.box(material, [0, tall / 2, z], [L * 0.95, tall, d]);
  if (items) {
    const levels = Math.max(2, Math.round(tall / 0.45));
    for (let i = 1; i < levels; i += 1) {
      const y = (tall / levels) * i;
      b.box("countertop", [0, y, z + d / 2 + 0.005], [L * 0.93, 0.02, 0.012]);
      b.box(i % 2 ? "shelf_items" : "shelf_items_2", [-L * 0.15, y + 0.12, z + d / 2 + 0.005], [L * 0.45, 0.2, 0.01]);
    }
  }
};

const lockers: AssetFn = (b, L, D) => {
  const d = Math.min(0.45, D * 0.95);
  const z = -D / 2 + d / 2;
  b.box("partition", [0, 0.95, z], [L * 0.96, 1.9, d]);
  const n = Math.max(2, Math.round(L / 0.4));
  for (let i = 1; i < n; i += 1) {
    b.box("frame", [-L * 0.48 + (L * 0.96 * i) / n, 0.95, z + d / 2 + 0.003], [0.012, 1.85, 0.005]);
  }
};

const storageShelf: AssetFn = (b, L, D) => {
  const d = Math.min(0.6, D * 0.9);
  const z = -D / 2 + d / 2 + 0.02;
  for (const sx of [-1, 1]) b.box("steel", [sx * (L * 0.46), 1.0, z], [0.04, 2.0, d]);
  for (let i = 0; i < 5; i += 1) {
    const y = 0.15 + i * 0.45;
    b.box("steel", [0, y, z], [L * 0.94, 0.03, d]);
    b.box(i % 2 ? "shelf_items" : "shelf_items_2", [(i % 3 - 1) * L * 0.15, y + 0.15, z], [L * 0.55, 0.26, d * 0.7]);
  }
};

const waitingBench: AssetFn = (b, L, D) => {
  const z = -D / 2 + 0.3;
  const seats = Math.max(2, Math.floor((L - 0.1) / 0.55));
  const span = seats * 0.55;
  b.box("steel", [0, 0.38, z], [span, 0.05, 0.08]);
  for (const sx of [-1, 1]) b.box("steel", [sx * (span / 2 - 0.1), 0.19, z], [0.05, 0.38, 0.45]);
  for (let i = 0; i < seats; i += 1) {
    const x = -span / 2 + 0.275 + i * 0.55;
    const fabric = i % 4 === 3 ? "fabric_terracotta" : "fabric_teal";
    b.box(fabric, [x, 0.45, z], [0.5, 0.07, 0.46]);
    b.box(fabric, [x, 0.72, z - 0.21], [0.5, 0.45, 0.06]);
  }
};

const plant: AssetFn = (b) => {
  b.cylinder("pot", [0, 0.22, 0], 0.17, 0.44);
  b.sphere("foliage", [0, 0.75, 0], [0.28, 0.38, 0.28], true);
  b.sphere("foliage_light", [0.1, 0.95, 0.05], 0.18, true);
};

const counter = (withChairs: boolean, ledge: boolean): AssetFn => (b, L, D) => {
  const d = Math.min(0.8, D * 0.9);
  const z = 0;
  b.box("wood", [0, 0.53, z + d / 2 - 0.04], [L * 0.96, 1.06, 0.06]); // front panel
  b.box("white", [0, 0.45, z], [L * 0.94, 0.9, d * 0.9]);
  b.box("countertop", [0, 0.76, z - 0.05], [L * 0.96, 0.04, d * 0.8]);
  if (ledge) b.box("countertop", [0, 1.08, z + d / 2 - 0.08], [L * 0.96, 0.04, 0.3]);
  const monitors = Math.max(1, Math.floor(L / 1.6));
  for (let i = 0; i < monitors; i += 1) {
    const x = -L / 2 + (L / monitors) * (i + 0.5);
    b.box("charcoal", [x, 0.98, z + 0.05], [0.5, 0.32, 0.03]);
    b.box("screen", [x, 0.98, z + 0.03], [0.46, 0.28, 0.005]);
    if (withChairs) chair(b, x, z - d / 2 - 0.35, 0);
  }
};

const labBench: AssetFn = (b, L, D) => {
  const d = Math.min(0.75, D * 0.9);
  const z = -D / 2 + d / 2;
  b.box("white", [0, 0.43, z], [L * 0.96, 0.86, d]);
  b.box("worktop", [0, 0.89, z], [L * 0.98, 0.04, d + 0.02]);
  b.box("white", [0, 1.55, -D / 2 + 0.17], [L * 0.96, 0.03, 0.32]);
  for (let i = 0; i < Math.floor(L / 0.9); i += 1) {
    const x = -L / 2 + 0.45 + i * 0.9;
    b.box(i % 2 ? "medical" : "plastic", [x, 1.05, z - 0.05], [0.35, 0.28, 0.3]);
    b.cylinder("glass", [x + 0.25, 0.98, z + 0.1], 0.04, 0.14, undefined, true);
  }
};

const fumeHood: AssetFn = (b, L, D) => {
  const d = Math.min(0.8, D * 0.95);
  const z = -D / 2 + d / 2;
  b.box("white", [0, 0.45, z], [L * 0.95, 0.9, d]);
  b.box("white", [0, 1.95, z], [L * 0.95, 0.5, d]);
  for (const sx of [-1, 1]) b.box("white", [sx * L * 0.45, 1.45, z], [0.06, 1.0, d]);
  b.box("glass", [0, 1.4, z + d / 2 - 0.02], [L * 0.85, 0.85, 0.02]);
  b.box("worktop", [0, 0.92, z], [L * 0.9, 0.04, d]);
};

const mri: AssetFn = (b, L, D) => {
  // gantry at the back, patient table extending forwards
  const gz = -D / 2 + 1.0;
  b.box("medical", [0, 1.05, gz], [Math.min(2.2, L * 0.95), 2.1, 1.6]);
  b.torus("medical_accent", [0, 1.05, gz + 0.81], 0.42, 0.06);
  b.cylinder("bore", [0, 1.05, gz + 0.02], 0.36, 1.66, [Math.PI / 2, 0, 0]);
  b.box("medical", [0, 0.45, gz + 1.6], [0.6, 0.9, 1.9]);
  b.box("mattress", [0, 0.93, gz + 1.3], [0.55, 0.08, 2.5]);
  b.box("medical_accent", [0, 0.25, gz + 2.4], [0.5, 0.5, 0.3]);
};

const ct: AssetFn = (b, L, D) => {
  const gz = -D / 2 + 0.5;
  b.box("medical", [0, 0.95, gz], [Math.min(2.0, L * 1.1), 1.9, 0.8]);
  b.torus("medical_accent", [0, 1.0, gz + 0.41], 0.38, 0.05);
  b.cylinder("bore", [0, 1.0, gz], 0.33, 0.84, [Math.PI / 2, 0, 0]);
  b.box("medical", [0, 0.4, gz + 1.4], [0.5, 0.8, 1.8]);
  b.box("mattress", [0, 0.84, gz + 1.2], [0.48, 0.07, 2.4]);
};

const xrayTable: AssetFn = (b, L, D) => {
  b.box("medical", [0, 0.38, 0], [0.5, 0.76, Math.min(1.4, D * 0.5)]);
  b.box("medical", [0, 0.8, 0], [Math.min(0.8, L * 0.7), 0.08, D * 0.85]);
  b.box("mattress", [0, 0.86, 0], [Math.min(0.7, L * 0.6), 0.04, D * 0.8]);
};

const xrayUnit: AssetFn = (b, L) => {
  b.cylinder("steel", [0, 1.1, 0], 0.08, 2.2);
  b.box("medical", [0, 2.0, 0.35], [0.2, 0.15, 0.8]);
  b.box("medical_accent", [0, 1.8, 0.7], [0.35, 0.3, 0.35]);
  b.box("medical", [0, 0.05, 0], [L * 0.7, 0.1, 0.5]);
};

const elevator: AssetFn = (b, L, D, H) => {
  b.box("wall_exterior", [0, H / 2, -0.05], [L * 0.98, H, D * 0.95]);
  b.box("steel", [-L * 0.12, 1.05, D * 0.43], [L * 0.24, 2.1, 0.03]);
  b.box("steel", [L * 0.12, 1.05, D * 0.43], [L * 0.24, 2.1, 0.03]);
  b.box("frame", [0, 2.2, D * 0.43], [L * 0.55, 0.12, 0.05]);
};

const stairs: AssetFn = (b, L, D) => {
  const steps = 12;
  for (let i = 0; i < steps; i += 1) {
    const h = 0.17 * (i + 1);
    b.box("wall_top", [0, h / 2, D / 2 - (i + 0.5) * (D / steps)], [L * 0.9, h, D / steps]);
  }
  for (const sx of [-1, 1]) b.box("handrail", [sx * L * 0.46, 1.4, 0], [0.05, 0.05, D * 0.95], [-Math.atan2(2.0, D), 0, 0]);
};

const wcCubicles: AssetFn = (b, L, D) => {
  const n = Math.max(2, Math.floor(L / 0.95));
  const w = L / n;
  for (let i = 0; i <= n; i += 1) b.box("partition", [-L / 2 + i * w, 1.0, 0], [0.04, 2.0, D * 0.95]);
  for (let i = 0; i < n; i += 1) {
    const x = -L / 2 + (i + 0.5) * w;
    b.box("partition", [x, 1.0, D * 0.47], [w * 0.9, 1.8, 0.04]);
    b.box("white", [x, 0.22, -D / 2 + 0.35], [0.38, 0.44, 0.55]);
  }
};

const sinkCounter: AssetFn = (b, L, D) => {
  const d = Math.min(0.55, D);
  b.box("white", [0, 0.42, -D / 2 + d / 2], [L * 0.95, 0.84, d]);
  b.box("countertop", [0, 0.86, -D / 2 + d / 2], [L * 0.97, 0.04, d]);
  b.box("steel", [0, 0.86, -D / 2 + d / 2], [Math.min(0.5, L * 0.4), 0.05, d * 0.6]);
};

const sofa: AssetFn = (b, L, D) => {
  const d = Math.min(0.85, D);
  const z = -D / 2 + d / 2;
  b.box("fabric_sage", [0, 0.22, z], [L * 0.95, 0.44, d]);
  b.box("fabric_sage", [0, 0.6, z - d / 2 + 0.1], [L * 0.95, 0.5, 0.2]);
  for (const sx of [-1, 1]) b.box("fabric_sage", [sx * (L * 0.475 - 0.08), 0.35, z], [0.16, 0.6, d]);
  b.box("fabric_stone", [0, 0.47, z + 0.05], [L * 0.8, 0.08, d * 0.75]);
};

const table: AssetFn = (b, L, D) => {
  b.box("wood", [0, 0.74, 0], [L * 0.8, 0.04, D * 0.7]);
  b.cylinder("steel", [0, 0.37, 0], 0.04, 0.72);
  b.box("steel", [0, 0.02, 0], [L * 0.5, 0.03, D * 0.4]);
  chair(b, -L * 0.25, D * 0.55, Math.PI);
  chair(b, L * 0.25, D * 0.55, Math.PI);
};

const medicalCart: AssetFn = (b, L, D) => {
  b.box("medical", [0, 0.5, 0], [L * 0.85, 0.8, D * 0.85]);
  b.box("medical_accent", [0, 0.92, 0], [L * 0.9, 0.04, D * 0.9]);
  for (let i = 0; i < 3; i += 1) b.box("frame", [0, 0.25 + i * 0.22, D * 0.43], [L * 0.6, 0.02, 0.01]);
};

const stretcher: AssetFn = (b, L, D) => {
  b.box("steel", [0, 0.45, 0], [L * 0.9, 0.06, D * 0.7]);
  b.box("mattress", [0, 0.53, 0], [L * 0.88, 0.1, D * 0.65]);
  for (const sx of [-1, 1]) b.cylinder("steel", [sx * L * 0.4, 0.22, 0], 0.03, 0.44, undefined, true);
};

const column: AssetFn = (b, L, D, H) => {
  b.box("wall_top", [0, H / 2, 0], [Math.max(0.4, L), H, Math.max(0.4, D)]);
};

const ASSETS: Record<string, AssetFn> = {
  hospital_bed: bed,
  treatment_bed: bed,
  exam_bed: examBed,
  desk,
  cabinet: cabinet(1.9),
  shelf: cabinet(1.8),
  pharmacy_shelf: cabinet(2.1, "white"),
  shop_shelf: cabinet(1.6, "wood"),
  storage_shelf: storageShelf,
  lockers,
  sofa,
  table,
  waiting_bench: waitingBench,
  plant,
  reception_desk: counter(true, true),
  information_desk: counter(true, true),
  nurse_counter: counter(true, true),
  counter: counter(true, false),
  shop_counter: counter(false, true),
  control_desk: counter(true, false),
  lab_bench: labBench,
  fume_hood: fumeHood,
  mri_scanner: mri,
  ct_scanner: ct,
  xray_table: xrayTable,
  xray_unit: xrayUnit,
  elevator,
  stairs,
  wc_cubicles: wcCubicles,
  sink_counter: sinkCounter,
  sink_unit: sinkCounter,
  medical_cart: medicalCart,
  stretcher,
  column,
};

const fallback: AssetFn = (b, L, D) => {
  b.box("fabric_stone", [0, 0.4, 0], [L * 0.9, 0.8, D * 0.9]);
};

export function buildAsset(b: PartBuilder, asset: string, L: number, D: number, wallHeight: number): void {
  (ASSETS[asset] ?? fallback)(b, L, D, wallHeight);
}

export function knownAssets(): string[] {
  return Object.keys(ASSETS);
}

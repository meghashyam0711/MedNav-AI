/**
 * Shared material library: one instance per finish, reused by every mesh so the
 * GPU sees a small, stable set of materials. Natural architectural palette based
 * on ivory, stone, sage, deep teal, charcoal and muted terracotta.
 */

import { Color, DoubleSide, MeshStandardMaterial } from "three";

import { FLOOR_FINISH } from "@/lib/building/buildingModel";

export const PALETTE = {
  ivory: "#F5F2EB",
  stone: "#DDD8CE",
  sage: "#A6B1A6",
  teal: "#476B68",
  charcoal: "#333C3A",
  terracotta: "#C68D62",
} as const;

type Spec = {
  color: string;
  roughness?: number;
  metalness?: number;
  emissive?: string;
  emissiveIntensity?: number;
  transparent?: boolean;
  opacity?: number;
  doubleSide?: boolean;
};

const SPECS: Record<string, Spec> = {
  wall: { color: "#f3efe7", roughness: 0.92 },
  wall_exterior: { color: "#ebe5da", roughness: 0.9 },
  wall_top: { color: PALETTE.stone, roughness: 0.95 },
  footprint: { color: "#e2ddd3", roughness: 0.95 },
  floor_stripe: { color: "#c9c2b5", roughness: 0.9 },
  wood: { color: "#b58a62", roughness: 0.7 },
  wood_dark: { color: "#8f6a4a", roughness: 0.7 },
  handrail: { color: "#a77d55", roughness: 0.6 },
  frame: { color: "#9aa09d", roughness: 0.5, metalness: 0.5 },
  glass: { color: "#cfdedd", roughness: 0.08, metalness: 0.1, transparent: true, opacity: 0.32, doubleSide: true },
  metal: { color: "#c3c7c6", roughness: 0.4, metalness: 0.6 },
  steel: { color: "#aeb3b2", roughness: 0.35, metalness: 0.7 },
  white: { color: "#f6f5f1", roughness: 0.6 },
  plastic: { color: "#e9ebe8", roughness: 0.5 },
  mattress: { color: "#e6ebea", roughness: 0.85 },
  blanket: { color: "#b9c4ba", roughness: 0.95 },
  fabric_teal: { color: PALETTE.teal, roughness: 0.95 },
  fabric_sage: { color: PALETTE.sage, roughness: 0.95 },
  fabric_terracotta: { color: PALETTE.terracotta, roughness: 0.95 },
  fabric_stone: { color: "#cbc4b6", roughness: 0.95 },
  charcoal: { color: PALETTE.charcoal, roughness: 0.6 },
  worktop: { color: "#4a5250", roughness: 0.5 },
  countertop: { color: "#e8e3d9", roughness: 0.4 },
  screen: { color: "#1d2322", roughness: 0.3, emissive: "#2e4644", emissiveIntensity: 0.6 },
  medical: { color: "#f2f3f0", roughness: 0.35 },
  medical_accent: { color: "#6f8f8b", roughness: 0.5 },
  bore: { color: "#2f3735", roughness: 0.6 },
  shelf_items: { color: "#bfb6a5", roughness: 0.8 },
  shelf_items_2: { color: "#9fb0aa", roughness: 0.8 },
  pot: { color: PALETTE.terracotta, roughness: 0.85 },
  foliage: { color: "#6f8668", roughness: 0.95 },
  foliage_light: { color: "#8a9d7f", roughness: 0.95 },
  trunk: { color: "#7b6450", roughness: 0.95 },
  grass: { color: "#aab59c", roughness: 1 },
  garden: { color: "#a1ae94", roughness: 1 },
  paving: { color: "#d9d2c5", roughness: 0.95 },
  asphalt: { color: "#a9a69f", roughness: 1 },
  road_line: { color: "#f1eee6", roughness: 0.9 },
  ground: { color: "#cfcabd", roughness: 1 },
  ceiling: { color: "#f7f5f0", roughness: 0.95, doubleSide: true },
  light_panel: { color: "#ffffff", roughness: 0.4, emissive: "#fffaf0", emissiveIntensity: 1.1 },
  door_leaf: { color: "#c4a27f", roughness: 0.65 },
  partition: { color: PALETTE.sage, roughness: 0.8 },
};

for (const [key, color] of Object.entries(FLOOR_FINISH)) {
  SPECS[`floor_${key}`] = { color, roughness: 0.85 };
}

export type MaterialKey = string;

let cache: Map<MaterialKey, MeshStandardMaterial> | null = null;

export function getMaterial(key: MaterialKey): MeshStandardMaterial {
  if (!cache) cache = new Map();
  let material = cache.get(key);
  if (!material) {
    const spec = SPECS[key] ?? { color: "#d0cbc1" };
    material = new MeshStandardMaterial({
      color: new Color(spec.color),
      roughness: spec.roughness ?? 0.8,
      metalness: spec.metalness ?? 0,
      transparent: spec.transparent ?? false,
      opacity: spec.opacity ?? 1,
      depthWrite: spec.transparent ? false : true,
    });
    if (spec.doubleSide) material.side = DoubleSide;
    if (spec.emissive) {
      material.emissive = new Color(spec.emissive);
      material.emissiveIntensity = spec.emissiveIntensity ?? 1;
    }
    material.name = key;
    cache.set(key, material);
  }
  return material;
}

export function materialKeys(): string[] {
  return Object.keys(SPECS);
}

/** Release GPU resources (called when the 3D view unmounts). */
export function disposeMaterials(): void {
  cache?.forEach((material) => material.dispose());
  cache = null;
}

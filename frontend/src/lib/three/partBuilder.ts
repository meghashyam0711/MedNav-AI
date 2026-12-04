/**
 * Collects primitive parts (box, cylinder, sphere, torus, plane) and merges them
 * into one BufferGeometry per material. Static scenery therefore costs one draw
 * call per material instead of one per object. Parts are additionally grouped into
 * square spatial chunks (default 24 m) so the renderer can frustum-cull whole
 * chunks in close-up views (robot camera, follow camera) - key format "material@i,j".
 */

import {
  BoxGeometry,
  BufferGeometry,
  CylinderGeometry,
  Euler,
  Matrix4,
  PlaneGeometry,
  Quaternion,
  SphereGeometry,
  TorusGeometry,
  Vector3,
} from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import type { MaterialKey } from "@/lib/three/materials";

const UNIT = {
  box: new BoxGeometry(1, 1, 1),
  cylinder: new CylinderGeometry(1, 1, 1, 18, 1),
  cylinderLow: new CylinderGeometry(1, 1, 1, 10, 1),
  sphere: new SphereGeometry(1, 16, 12),
  sphereLow: new SphereGeometry(1, 10, 8),
  plane: new PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
};

export type Vec3 = [number, number, number];

/** A local coordinate frame (translation + yaw) parts can be placed in. */
export interface Placement {
  x: number;
  y: number;
  z: number;
  yaw: number;
}

/** Material of a chunked layer key ("material@i,j"). */
export function materialOf(key: string): MaterialKey {
  return key.split("@")[0] as MaterialKey;
}

export class PartBuilder {
  private readonly parts = new Map<string, BufferGeometry[]>();
  private readonly matrix = new Matrix4();
  private readonly quaternion = new Quaternion();
  private readonly euler = new Euler();
  private readonly position = new Vector3();
  private readonly scale = new Vector3();
  private placement: Placement = { x: 0, y: 0, z: 0, yaw: 0 };

  constructor(private readonly chunkM = 24) {}

  /** Subsequent parts are given in this local frame. */
  setPlacement(placement: Placement | null): void {
    this.placement = placement ?? { x: 0, y: 0, z: 0, yaw: 0 };
  }

  private push(key: MaterialKey, unit: BufferGeometry, center: Vec3, size: Vec3, rotation: Vec3 = [0, 0, 0]): void {
    const { x, y, z, yaw } = this.placement;
    const cos = Math.cos(yaw);
    const sin = Math.sin(yaw);
    // rotate the local centre by yaw (Three.js Y rotation convention), then translate
    const wx = x + center[0] * cos + center[2] * sin;
    const wz = z - center[0] * sin + center[2] * cos;
    this.position.set(wx, y + center[1], wz);
    this.euler.set(rotation[0], rotation[1] + yaw, rotation[2], "YXZ");
    this.quaternion.setFromEuler(this.euler);
    this.scale.set(size[0], size[1], size[2]);
    this.matrix.compose(this.position, this.quaternion, this.scale);
    const geometry = unit.clone().applyMatrix4(this.matrix);
    const chunk = `${key}@${Math.floor(wx / this.chunkM)},${Math.floor(wz / this.chunkM)}`;
    const list = this.parts.get(chunk);
    if (list) list.push(geometry);
    else this.parts.set(chunk, [geometry]);
  }

  /** Axis-aligned (in the local frame) box given by its centre and size. */
  box(key: MaterialKey, center: Vec3, size: Vec3, rotation?: Vec3): void {
    this.push(key, UNIT.box, center, size, rotation);
  }

  /** Vertical cylinder (radius r, height h) centred at `center`. */
  cylinder(key: MaterialKey, center: Vec3, r: number, h: number, rotation?: Vec3, low = false): void {
    this.push(key, low ? UNIT.cylinderLow : UNIT.cylinder, center, [r, h, r], rotation);
  }

  sphere(key: MaterialKey, center: Vec3, radius: Vec3 | number, low = false): void {
    const r: Vec3 = typeof radius === "number" ? [radius, radius, radius] : radius;
    this.push(key, low ? UNIT.sphereLow : UNIT.sphere, center, r);
  }

  torus(key: MaterialKey, center: Vec3, radius: number, tube: number, rotation?: Vec3): void {
    const geometry = new TorusGeometry(radius, tube, 10, 32);
    this.push(key, geometry, center, [1, 1, 1], rotation);
    geometry.dispose();
  }

  /** Horizontal plane (facing up) centred at `center`. */
  plane(key: MaterialKey, center: Vec3, sizeX: number, sizeZ: number): void {
    this.push(key, UNIT.plane, center, [sizeX, 1, sizeZ]);
  }

  /** Merge everything into one geometry per (material, chunk). */
  build(): Map<string, BufferGeometry> {
    const merged = new Map<string, BufferGeometry>();
    for (const [key, geometries] of this.parts) {
      const geometry = mergeGeometries(geometries, false);
      geometries.forEach((g) => g.dispose());
      if (geometry) {
        geometry.computeBoundingSphere();
        merged.set(key, geometry);
      }
    }
    this.parts.clear();
    return merged;
  }

  get partCount(): number {
    let count = 0;
    this.parts.forEach((list) => (count += list.length));
    return count;
  }
}

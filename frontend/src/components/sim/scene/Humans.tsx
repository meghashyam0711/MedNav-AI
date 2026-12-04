"use client";

import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import {
  BoxGeometry,
  CapsuleGeometry,
  Color,
  type Group,
  MeshStandardMaterial,
  SphereGeometry,
} from "three";

import { headingToRotationY, worldToScene, type WorldFrame } from "@/lib/sim/coords";
import { liveFrame } from "@/lib/sim/liveFrame";
import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import type { PedestrianRole } from "@/types/simulation";

/*
 * Procedural people. The supplied corridor reference shows visitors in casual
 * clothes, doctors in white coats, nurses in blue scrubs, a patient in a gown and
 * a child; each role below reproduces that look with simple, natural materials.
 * Characters are articulated (hips, shoulders) and animated with a walk cycle
 * driven by their actual simulated speed.
 */

const GEOMETRY = {
  limb: new CapsuleGeometry(1, 1, 4, 8),
  box: new BoxGeometry(1, 1, 1),
  sphere: new SphereGeometry(1, 16, 12),
};

const materialCache = new Map<string, MeshStandardMaterial>();
function mat(color: string, roughness = 0.85): MeshStandardMaterial {
  const key = `${color}-${roughness}`;
  let material = materialCache.get(key);
  if (!material) {
    material = new MeshStandardMaterial({ color: new Color(color), roughness });
    materialCache.set(key, material);
  }
  return material;
}

const SKIN = ["#f1d3bd", "#e3b796", "#c99472", "#a87150", "#7d5137", "#5c3b28"];
const HAIR = ["#2b2420", "#4a3627", "#6b4e34", "#a3876a", "#d6d0c4", "#1d1b1a"];
const CASUAL_TOPS = ["#3d4443", "#b9805a", "#8d9b8c", "#4c5d73", "#cbbfae", "#6e5a4b", "#9c6b5b"];
const TROUSERS = ["#3e4a5c", "#2f3433", "#7a6d5c", "#4f5b66"];

interface Look {
  skin: string;
  hair: string;
  top: string;
  legs: string;
  shoes: string;
  coat: string | null;
  gown: string | null;
  scale: number;
  hairLong: boolean;
}

export function lookFor(role: PedestrianRole, seed: number): Look {
  const pick = <T,>(list: T[], salt: number) => list[Math.abs((seed >> salt) ^ (seed * (salt + 7))) % list.length]!;
  const base = { skin: pick(SKIN, 1), hair: pick(HAIR, 3), shoes: "#2b2f2e", hairLong: (seed & 4) === 4, scale: 1 };
  switch (role) {
    case "doctor":
      return { ...base, top: "#b9cbd6", legs: pick(["#3e4a5c", "#2f3433"], 5), coat: "#f4f2ec", gown: null };
    case "nurse": {
      const scrubs = pick(["#7f9db8", "#6f93a8", "#8aa596"], 5);
      return { ...base, top: scrubs, legs: scrubs, shoes: "#e9e7e1", coat: null, gown: null };
    }
    case "patient":
      return { ...base, top: "#cfd9df", legs: base.skin, shoes: "#d9d4c9", coat: null, gown: "#cfd9df" };
    case "child":
      return { ...base, top: pick(["#c9a96a", "#7f9d9a", "#b9805a"], 5), legs: pick(TROUSERS, 6), coat: null, gown: null, scale: 0.66 };
    default:
      return { ...base, top: pick(CASUAL_TOPS, 5), legs: pick(TROUSERS, 6), coat: null, gown: null };
  }
}

export function Humans({ frame }: { frame: WorldFrame }) {
  // re-render the crowd only when people arrive or leave (ids change)
  const idKey = useStore(simulationStore, (state) =>
    state.snapshot ? state.snapshot.pedestrians.map((p) => `${p.id}:${p.role}:${p.appearance}`).join("|") : "",
  );
  const people = useMemo(
    () =>
      idKey
        ? idKey.split("|").map((entry) => {
            const [id, role, appearance] = entry.split(":");
            return { id: id!, role: role as PedestrianRole, appearance: Number(appearance) };
          })
        : [],
    [idKey],
  );
  return (
    <>
      {people.map((person) => (
        <Human key={person.id} id={person.id} role={person.role} appearance={person.appearance} frame={frame} />
      ))}
    </>
  );
}

function Human({ id, role, appearance, frame }: { id: string; role: PedestrianRole; appearance: number; frame: WorldFrame }) {
  const look = useMemo(() => lookFor(role, appearance), [role, appearance]);
  const root = useRef<Group>(null);
  const body = useRef<Group>(null);
  const legL = useRef<Group>(null);
  const legR = useRef<Group>(null);
  const armL = useRef<Group>(null);
  const armR = useRef<Group>(null);
  const phase = useRef((appearance % 100) / 10);

  useFrame((_, delta) => {
    const pose = liveFrame.pedestrians.get(id);
    if (!root.current) return;
    if (!pose) {
      root.current.visible = false;
      return;
    }
    root.current.visible = true;
    const [x, , z] = worldToScene(frame, pose.x, pose.y);
    root.current.position.set(x, 0, z);
    // characters are modelled facing +Z; heading 0 = +X
    root.current.rotation.y = headingToRotationY(pose.heading) + Math.PI / 2;
    const speed = Math.min(1.6, pose.speed);
    const stride = 1.25 * look.scale;
    phase.current += (speed * delta * Math.PI * 2) / stride;
    const amount = Math.min(1, speed / 1.0);
    const swing = Math.sin(phase.current) * 0.55 * amount;
    if (legL.current) legL.current.rotation.x = swing;
    if (legR.current) legR.current.rotation.x = -swing;
    if (armL.current) armL.current.rotation.x = -swing * 0.7;
    if (armR.current) armR.current.rotation.x = swing * 0.7;
    if (body.current) body.current.position.y = Math.abs(Math.cos(phase.current)) * 0.025 * amount;
  });

  const s = look.scale;
  const hip = 0.9;
  return (
    <group ref={root} scale={[s, s, s]}>
      <group ref={body}>
        {/* legs (pivot at the hip) */}
        {[
          [legL, 0.1],
          [legR, -0.1],
        ].map(([ref, side]) => (
          <group key={String(side)} ref={ref as React.RefObject<Group>} position={[side as number, hip, 0]}>
            <mesh geometry={GEOMETRY.limb} material={mat(look.legs)} position={[0, -0.4, 0]} scale={[0.07, 0.33, 0.07]} castShadow />
            <mesh geometry={GEOMETRY.box} material={mat(look.shoes, 0.6)} position={[0, -0.86, 0.04]} scale={[0.1, 0.07, 0.24]} castShadow />
          </group>
        ))}
        {/* torso */}
        <mesh geometry={GEOMETRY.box} material={mat(look.top)} position={[0, 1.2, 0]} scale={[0.38, 0.56, 0.22]} castShadow />
        <mesh geometry={GEOMETRY.box} material={mat(look.legs)} position={[0, 0.93, 0]} scale={[0.34, 0.12, 0.2]} />
        {look.coat ? (
          <mesh geometry={GEOMETRY.box} material={mat(look.coat, 0.75)} position={[0, 1.05, -0.005]} scale={[0.42, 0.86, 0.25]} castShadow />
        ) : null}
        {look.gown ? (
          <mesh geometry={GEOMETRY.box} material={mat(look.gown, 0.95)} position={[0, 1.02, 0]} scale={[0.41, 0.8, 0.25]} castShadow />
        ) : null}
        {/* arms (pivot at the shoulder) */}
        {[
          [armL, 0.24],
          [armR, -0.24],
        ].map(([ref, side]) => (
          <group key={String(side)} ref={ref as React.RefObject<Group>} position={[side as number, 1.43, 0]}>
            <mesh
              geometry={GEOMETRY.limb}
              material={mat(look.coat ?? look.gown ?? look.top)}
              position={[0, -0.27, 0]}
              scale={[0.055, 0.22, 0.055]}
              castShadow
            />
            <mesh geometry={GEOMETRY.sphere} material={mat(look.skin, 0.7)} position={[0, -0.56, 0]} scale={0.05} />
          </group>
        ))}
        {/* neck, head, hair */}
        <mesh geometry={GEOMETRY.limb} material={mat(look.skin, 0.7)} position={[0, 1.53, 0]} scale={[0.045, 0.03, 0.045]} />
        <mesh geometry={GEOMETRY.sphere} material={mat(look.skin, 0.7)} position={[0, 1.66, 0]} scale={[0.1, 0.12, 0.11]} castShadow />
        <mesh
          geometry={GEOMETRY.sphere}
          material={mat(look.hair, 0.9)}
          position={[0, look.hairLong ? 1.68 : 1.71, -0.015]}
          scale={look.hairLong ? [0.11, 0.13, 0.12] : [0.105, 0.08, 0.115]}
        />
        {role === "doctor" ? (
          <mesh geometry={GEOMETRY.box} material={mat("#3a4241", 0.4)} position={[0, 1.33, 0.13]} scale={[0.16, 0.02, 0.02]} />
        ) : null}
      </group>
    </group>
  );
}

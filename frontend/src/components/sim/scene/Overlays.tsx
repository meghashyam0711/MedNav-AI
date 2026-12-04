"use client";

import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import { CanvasTexture, type Group, type Mesh, RepeatWrapping, SRGBColorSpace } from "three";

import type { BuildingModel } from "@/lib/building/buildingModel";
import { rectToWorld } from "@/lib/building/buildingModel";
import { worldToScene, type WorldFrame } from "@/lib/sim/coords";
import { liveFrame } from "@/lib/sim/liveFrame";
import { simulationStore } from "@/lib/sim/simulationClient";
import { useStore } from "@/lib/sim/store";
import { uiStore } from "@/lib/sim/uiStore";
import type { RoomRecord } from "@/types/environment";

const TEAL = "#476B68";
const TERRACOTTA = "#C68D62";

/** Planned route on the floor (dashed while awaiting confirmation). */
export function RouteLine({ frame }: { frame: WorldFrame }) {
  const route = useStore(simulationStore, (s) => s.snapshot?.mission.route ?? null);
  const status = useStore(simulationStore, (s) => s.snapshot?.mission.status ?? "none");
  const points = useMemo(
    () => (route && route.length > 1 ? route.map((p) => worldToScene(frame, p.x, p.y, 0.06)) : null),
    [route, frame],
  );
  if (!points) return null;
  const pending = status === "awaiting_confirmation";
  return (
    <Line
      points={points}
      color={pending ? TERRACOTTA : TEAL}
      lineWidth={pending ? 3 : 4}
      dashed={pending}
      dashSize={0.5}
      gapSize={0.3}
      transparent
      opacity={0.9}
    />
  );
}

const RISK_HALO: Record<string, string> = { LOW: TEAL, MODERATE: "#B08A3E", HIGH: TERRACOTTA, CRITICAL: "#9b4a33" };

/** Alternative route evaluated by the decision engine (dashed, terracotta). */
export function AlternativeRouteLine({ frame }: { frame: WorldFrame }) {
  const route = useStore(simulationStore, (s) => s.snapshot?.decision?.alternative_route ?? null);
  const points = useMemo(
    () => (route && route.length > 1 ? route.map((p) => worldToScene(frame, p.x, p.y, 0.05)) : null),
    [route, frame],
  );
  if (!points) return null;
  return <Line points={points} color={TERRACOTTA} lineWidth={2.5} dashed dashSize={0.3} gapSize={0.25} transparent opacity={0.8} />;
}

/** Runtime obstacles; undiscovered ones are drawn as faint ghosts (the robot has not seen them yet). */
export function Obstacles({ frame }: { frame: WorldFrame }) {
  const obstacles = useStore(simulationStore, (s) => s.snapshot?.obstacles ?? null);
  if (!obstacles?.length) return null;
  return (
    <group>
      {obstacles.map((o) => {
        const [x, , z] = worldToScene(frame, o.x, o.y);
        const h = o.type === "cabinet" ? 1.6 : o.type === "bed" ? 0.7 : o.type === "box" ? 0.5 : 1.0;
        return (
          <mesh key={o.id} position={[x, h / 2, z]} rotation={[0, -o.yaw, 0]} castShadow>
            <boxGeometry args={[o.length, h, o.width]} />
            <meshStandardMaterial
              color={o.discovered ? "#8a7a68" : "#b9b2a6"}
              transparent={!o.discovered}
              opacity={o.discovered ? 1 : 0.35}
              roughness={0.7}
            />
          </mesh>
        );
      })}
    </group>
  );
}

/** Floor halo under the robot coloured by the decision engine's risk level. */
export function RiskHalo({ frame }: { frame: WorldFrame }) {
  const ring = useRef<Mesh>(null);
  const level = useStore(simulationStore, (s) => s.snapshot?.decision?.latest?.risk_level ?? null);
  useFrame(() => {
    if (!liveFrame.ready || !ring.current) return;
    const [x, , z] = worldToScene(frame, liveFrame.robot.x, liveFrame.robot.y);
    ring.current.position.set(x, 0.04, z);
  });
  if (!level) return null;
  return (
    <mesh ref={ring} rotation={[-Math.PI / 2, 0, 0]}>
      <ringGeometry args={[0.46, 0.56, 48]} />
      <meshBasicMaterial color={RISK_HALO[level]} transparent opacity={0.9} depthWrite={false} />
    </mesh>
  );
}

/** Pin + floor ring at the destination; also marks the selected room. */
export function DestinationMarker({ building }: { building: BuildingModel }) {
  const destinationId = useStore(simulationStore, (s) => s.snapshot?.mission.destination_room_id ?? null);
  const status = useStore(simulationStore, (s) => s.snapshot?.mission.status ?? "none");
  const goal = useStore(simulationStore, (s) => {
    const route = s.snapshot?.mission.route;
    return route && route.length ? route[route.length - 1]! : null;
  });
  const pin = useRef<Group>(null);
  const room = building.rooms.find((r) => r.id === destinationId) ?? null;
  useFrame((state) => {
    if (pin.current) pin.current.position.y = 2.3 + Math.sin(state.clock.elapsedTime * 2) * 0.08;
  });
  if (!room || status === "cancelled" || status === "none") return null;
  const at = goal ?? { x: (room.center.x + 0.5) * building.frame.cellSize, y: (room.center.y + 0.5) * building.frame.cellSize };
  const [x, , z] = worldToScene(building.frame, at.x, at.y);
  return (
    <group position={[x, 0, z]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
        <ringGeometry args={[0.45, 0.6, 40]} />
        <meshBasicMaterial color={TERRACOTTA} transparent opacity={0.85} />
      </mesh>
      <group ref={pin}>
        <mesh position={[0, 0, 0]}>
          <sphereGeometry args={[0.16, 20, 14]} />
          <meshStandardMaterial color={TERRACOTTA} roughness={0.5} />
        </mesh>
        <mesh position={[0, -0.32, 0]} rotation={[Math.PI, 0, 0]}>
          <coneGeometry args={[0.1, 0.4, 16]} />
          <meshStandardMaterial color={TERRACOTTA} roughness={0.5} />
        </mesh>
      </group>
    </group>
  );
}

/** Stop / slow-down zones around the robot and links to detected humans. */
export function SafetyZones({ frame }: { frame: WorldFrame }) {
  const stopRing = useRef<Mesh>(null);
  const slowRing = useRef<Mesh>(null);
  const group = useRef<Group>(null);
  const detections = useStore(simulationStore, (s) => s.snapshot?.perception.detections ?? null);

  useFrame(() => {
    if (!liveFrame.ready || !group.current) return;
    const { robot, snapshot } = liveFrame;
    const [x, , z] = worldToScene(frame, robot.x, robot.y);
    group.current.position.set(x, 0.035, z);
    const stop = snapshot?.safety.stop_distance_m ?? 0.9;
    const slow = snapshot?.safety.slow_distance_m ?? 2.1;
    stopRing.current?.scale.setScalar(stop);
    slowRing.current?.scale.setScalar(slow);
  });

  const robot = liveFrame.robot;
  const peds = liveFrame.pedestrians;
  const links =
    detections
      ?.filter((d) => d.risk === "medium" || d.risk === "high" || d.risk === "critical")
      .map((d) => {
        const p = peds.get(d.pedestrian_id);
        if (!p) return null;
        return {
          id: d.pedestrian_id,
          color: d.risk === "critical" ? "#b4553c" : TERRACOTTA,
          points: [worldToScene(frame, robot.x, robot.y, 0.9), worldToScene(frame, p.x, p.y, 0.9)] as [number, number, number][],
        };
      })
      .filter((l): l is NonNullable<typeof l> => l !== null) ?? [];

  return (
    <>
      <group ref={group}>
        <mesh ref={slowRing} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.96, 1, 64]} />
          <meshBasicMaterial color="#8d9a8d" transparent opacity={0.55} />
        </mesh>
        <mesh ref={stopRing} rotation={[-Math.PI / 2, 0, 0]}>
          <circleGeometry args={[1, 48]} />
          <meshBasicMaterial color={TERRACOTTA} transparent opacity={0.16} depthWrite={false} />
        </mesh>
      </group>
      {links.map((link) => (
        <Line key={link.id} points={link.points} color={link.color} lineWidth={1.5} dashed dashSize={0.15} gapSize={0.1} />
      ))}
    </>
  );
}

function stripeTexture(): CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.clearRect(0, 0, 64, 64);
  ctx.strokeStyle = "rgba(198,141,98,0.55)";
  ctx.lineWidth = 6;
  for (let i = -64; i < 128; i += 22) {
    ctx.beginPath();
    ctx.moveTo(i, 64);
    ctx.lineTo(i + 64, 0);
    ctx.stroke();
  }
  const texture = new CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

/** Floor tints: restricted rooms (hatched), hovered, selected and destination rooms. */
export function RoomHighlights({ building }: { building: BuildingModel }) {
  const hovered = useStore(uiStore, (s) => s.hoveredRoomId);
  const selected = useStore(uiStore, (s) => s.selectedRoomId);
  const destination = useStore(simulationStore, (s) => s.snapshot?.mission.destination_room_id ?? null);
  const restricted = useMemo(() => building.rooms.filter((r) => r.restricted), [building]);
  const texture = useMemo(stripeTexture, []);

  const patch = (room: RoomRecord, color: string, opacity: number, y: number, key: string) => {
    const rect = rectToWorld(building.frame, room.bounds, 0.5);
    const [x, , z] = worldToScene(building.frame, rect.x + rect.w / 2, rect.y + rect.h / 2);
    return (
      <mesh key={key} rotation={[-Math.PI / 2, 0, 0]} position={[x, y, z]}>
        <planeGeometry args={[rect.w, rect.h]} />
        <meshBasicMaterial color={color} transparent opacity={opacity} depthWrite={false} />
      </mesh>
    );
  };
  const byId = (id: string | null) => (id ? building.rooms.find((r) => r.id === id) ?? null : null);
  const hoveredRoom = byId(hovered);
  const selectedRoom = byId(selected);
  const destinationRoom = byId(destination);

  return (
    <group>
      {texture
        ? restricted.map((room) => {
            const rect = rectToWorld(building.frame, room.bounds, 0.5);
            const [x, , z] = worldToScene(building.frame, rect.x + rect.w / 2, rect.y + rect.h / 2);
            const t = texture.clone();
            t.repeat.set(rect.w / 1.2, rect.h / 1.2);
            t.needsUpdate = true;
            return (
              <mesh key={`r-${room.id}`} rotation={[-Math.PI / 2, 0, 0]} position={[x, 0.012, z]}>
                <planeGeometry args={[rect.w, rect.h]} />
                <meshBasicMaterial map={t} transparent depthWrite={false} />
              </mesh>
            );
          })
        : null}
      {hoveredRoom && hoveredRoom.id !== selected ? patch(hoveredRoom, "#ffffff", 0.28, 0.016, "hover") : null}
      {selectedRoom ? patch(selectedRoom, TEAL, 0.2, 0.018, "selected") : null}
      {destinationRoom && destinationRoom.id !== selected ? patch(destinationRoom, TERRACOTTA, 0.18, 0.02, "dest") : null}
    </group>
  );
}


"use client";

import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import { Color, type Group, type Mesh, MeshStandardMaterial } from "three";

import { headingToRotationY, worldToScene, type WorldFrame } from "@/lib/sim/coords";
import { liveFrame } from "@/lib/sim/liveFrame";
import type { RobotStatus } from "@/types/simulation";

/** Status light colours: restrained, readable, no neon. */
export const STATUS_LIGHT: Record<RobotStatus, string> = {
  idle: "#a6b1a6",
  awaiting_confirmation: "#d8c9a8",
  moving: "#5d9a92",
  slowing: "#d6a65c",
  stopped_for_safety: "#c0634a",
  replanning: "#8fa7c0",
  paused: "#c9c2b4",
  arrived: "#5d9a92",
};

const WHEEL_RADIUS = 0.1;

/**
 * Procedural autonomous delivery robot (~0.72 x 0.6 x 1.15 m). Its pose is the
 * interpolated backend pose; forward is local +X.
 */
export function Robot3D({ frame }: { frame: WorldFrame }) {
  const root = useRef<Group>(null);
  const wheelL = useRef<Mesh>(null);
  const wheelR = useRef<Mesh>(null);
  const lidar = useRef<Mesh>(null);
  const statusMaterial = useMemo(
    () => new MeshStandardMaterial({ color: "#5d9a92", emissive: new Color("#5d9a92"), emissiveIntensity: 0.9, roughness: 0.4 }),
    [],
  );
  const screenMaterial = useMemo(
    () => new MeshStandardMaterial({ color: "#1e2726", emissive: new Color("#3d6662"), emissiveIntensity: 0.7, roughness: 0.3 }),
    [],
  );
  const target = useMemo(() => new Color(), []);

  useFrame((state, delta) => {
    if (!root.current || !liveFrame.ready) return;
    const { robot, snapshot } = liveFrame;
    const [x, , z] = worldToScene(frame, robot.x, robot.y);
    root.current.position.set(x, 0, z);
    root.current.rotation.y = headingToRotationY(robot.heading);
    const spin = (robot.speed * delta) / WHEEL_RADIUS;
    if (wheelL.current) wheelL.current.rotation.y -= spin;
    if (wheelR.current) wheelR.current.rotation.y -= spin;
    if (lidar.current) lidar.current.rotation.y += delta * 6;
    const status = snapshot?.robot.status ?? "idle";
    target.set(STATUS_LIGHT[status]);
    statusMaterial.color.lerp(target, 0.2);
    statusMaterial.emissive.lerp(target, 0.2);
    const blink = status === "stopped_for_safety" || status === "replanning";
    statusMaterial.emissiveIntensity = blink ? 0.5 + 0.5 * Math.abs(Math.sin(state.clock.elapsedTime * 4)) : 0.9;
  });

  return (
    <group ref={root}>
      {/* chassis and bumper */}
      <mesh position={[0, 0.1, 0]} castShadow>
        <boxGeometry args={[0.74, 0.12, 0.6]} />
        <meshStandardMaterial color="#3b4443" roughness={0.7} />
      </mesh>
      <mesh position={[0, 0.24, 0]} castShadow>
        <boxGeometry args={[0.68, 0.18, 0.56]} />
        <meshStandardMaterial color="#333c3a" roughness={0.6} />
      </mesh>
      {/* drive wheels + casters */}
      <mesh ref={wheelL} position={[0, WHEEL_RADIUS, 0.3]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[WHEEL_RADIUS, WHEEL_RADIUS, 0.06, 20]} />
        <meshStandardMaterial color="#202625" roughness={0.9} />
      </mesh>
      <mesh ref={wheelR} position={[0, WHEEL_RADIUS, -0.3]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[WHEEL_RADIUS, WHEEL_RADIUS, 0.06, 20]} />
        <meshStandardMaterial color="#202625" roughness={0.9} />
      </mesh>
      {[0.27, -0.27].map((cx) => (
        <mesh key={cx} position={[cx, 0.035, 0]}>
          <sphereGeometry args={[0.035, 12, 8]} />
          <meshStandardMaterial color="#5a6261" metalness={0.5} roughness={0.4} />
        </mesh>
      ))}
      {/* body with delivery compartment */}
      <mesh position={[0, 0.6, 0]} castShadow>
        <boxGeometry args={[0.62, 0.56, 0.54]} />
        <meshStandardMaterial color="#f2efe8" roughness={0.45} />
      </mesh>
      {[0.47, 0.73].map((y) => (
        <group key={y}>
          <mesh position={[-0.315, y, 0]}>
            <boxGeometry args={[0.012, 0.22, 0.46]} />
            <meshStandardMaterial color="#e3ded3" roughness={0.5} />
          </mesh>
          <mesh position={[-0.325, y, 0]}>
            <boxGeometry args={[0.02, 0.03, 0.18]} />
            <meshStandardMaterial color="#c68d62" roughness={0.5} />
          </mesh>
        </group>
      ))}
      {/* status light ring */}
      <mesh position={[0, 0.885, 0]} material={statusMaterial}>
        <boxGeometry args={[0.64, 0.025, 0.56]} />
      </mesh>
      <mesh position={[0, 0.92, 0]} castShadow>
        <boxGeometry args={[0.6, 0.05, 0.52]} />
        <meshStandardMaterial color="#ddd8ce" roughness={0.6} />
      </mesh>
      {/* front display */}
      <mesh position={[0.312, 0.7, 0]} material={screenMaterial}>
        <boxGeometry args={[0.008, 0.16, 0.3]} />
      </mesh>
      {/* sensor mast, stereo cameras and lidar */}
      <mesh position={[0.12, 1.02, 0]} castShadow>
        <cylinderGeometry args={[0.035, 0.035, 0.16, 12]} />
        <meshStandardMaterial color="#9aa09d" metalness={0.5} roughness={0.4} />
      </mesh>
      <mesh position={[0.16, 1.11, 0]} castShadow>
        <boxGeometry args={[0.12, 0.07, 0.26]} />
        <meshStandardMaterial color="#333c3a" roughness={0.5} />
      </mesh>
      {[0.07, -0.07].map((cz) => (
        <mesh key={cz} position={[0.224, 1.11, cz]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.022, 0.022, 0.01, 16]} />
          <meshStandardMaterial color="#0f1413" roughness={0.1} metalness={0.3} />
        </mesh>
      ))}
      <mesh ref={lidar} position={[0.12, 1.18, 0]} castShadow>
        <cylinderGeometry args={[0.065, 0.07, 0.07, 18]} />
        <meshStandardMaterial color="#2a3231" roughness={0.35} metalness={0.4} />
      </mesh>
      {/* ultrasonic sensors */}
      {[0.18, -0.18].map((cz) => (
        <mesh key={cz} position={[0.342, 0.26, cz]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.02, 0.02, 0.01, 12]} />
          <meshStandardMaterial color="#9aa09d" roughness={0.3} />
        </mesh>
      ))}
    </group>
  );
}

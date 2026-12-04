"use client";

import { OrbitControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import { type PerspectiveCamera, Vector3 } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

import { worldToScene, type WorldFrame } from "@/lib/sim/coords";
import { liveFrame } from "@/lib/sim/liveFrame";
import { useStore } from "@/lib/sim/store";
import { uiStore, type CameraMode } from "@/lib/sim/uiStore";

const OVERVIEW = new Vector3(0, 48, 52);

/**
 * Camera modes:
 *  orbit  – free orbit/pan/zoom around the building
 *  track  – orbit controls whose target follows the robot
 *  follow – third-person chase camera behind the robot
 *  pov    – first-person view from the robot's sensor mast
 *  top    – top-down plan view (pan + zoom)
 */
export function CameraRig({ frame }: { frame: WorldFrame }) {
  const mode = useStore(uiStore, (s) => s.cameraMode);
  const nonce = useStore(uiStore, (s) => s.cameraNonce);
  const controls = useRef<OrbitControlsImpl>(null);
  const camera = useThree((s) => s.camera);
  const desired = useRef(new Vector3());
  const look = useRef(new Vector3());
  const lastRobot = useRef(new Vector3());

  // initial framing per mode
  useEffect(() => {
    const robot = robotScene(frame);
    if ("fov" in camera) {
      (camera as PerspectiveCamera).fov = mode === "pov" ? 72 : mode === "follow" ? 60 : 42;
    }
    if (mode === "orbit") {
      camera.position.copy(OVERVIEW);
      controls.current?.target.set(0, 0, 0);
    } else if (mode === "top") {
      camera.position.set(0, 95, 0.01);
      controls.current?.target.set(0, 0, 0);
    } else if (mode === "track") {
      camera.position.set(robot.x - 10, 14, robot.z + 12);
      controls.current?.target.copy(robot);
    }
    lastRobot.current.copy(robot);
    camera.updateProjectionMatrix();
    controls.current?.update();
  }, [mode, nonce, camera, frame]);

  useFrame((_, delta) => {
    if (!liveFrame.ready) return;
    const robot = robotScene(frame);
    const heading = liveFrame.robot.heading;
    const forward = new Vector3(Math.cos(heading), 0, Math.sin(heading));
    if (mode === "track" && controls.current) {
      const moved = robot.clone().sub(lastRobot.current);
      camera.position.add(moved);
      controls.current.target.add(moved);
      controls.current.update();
    } else if (mode === "follow") {
      desired.current.copy(robot).addScaledVector(forward, -4.6).setY(3.0);
      camera.position.lerp(desired.current, 1 - Math.exp(-delta * 3));
      look.current.lerp(robot.clone().addScaledVector(forward, 2.5).setY(0.9), 1 - Math.exp(-delta * 5));
      camera.lookAt(look.current);
    } else if (mode === "pov") {
      desired.current.copy(robot).addScaledVector(forward, 0.42).setY(1.12);
      camera.position.lerp(desired.current, 1 - Math.exp(-delta * 12));
      look.current.copy(desired.current).addScaledVector(forward, 6).setY(0.95);
      camera.lookAt(look.current);
    }
    lastRobot.current.copy(robot);
  });

  if (mode === "follow" || mode === "pov") return null;
  return (
    <OrbitControls
      ref={controls}
      key={mode as CameraMode}
      makeDefault
      enableDamping
      dampingFactor={0.08}
      enableRotate={mode !== "top"}
      screenSpacePanning={mode === "top"}
      minDistance={4}
      maxDistance={140}
      maxPolarAngle={mode === "top" ? 0.0001 : Math.PI / 2.15}
    />
  );
}

function robotScene(frame: WorldFrame): Vector3 {
  const [x, , z] = worldToScene(frame, liveFrame.robot.x, liveFrame.robot.y);
  return new Vector3(x, 0, z);
}

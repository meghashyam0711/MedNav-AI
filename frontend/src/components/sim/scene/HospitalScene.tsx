"use client";

import { PerformanceMonitor } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import { PCFShadowMap, Vector3 } from "three";

import type { BuildingModel } from "@/lib/building/buildingModel";
import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { labelRegistry } from "@/lib/sim/labelRegistry";
import { sampleLiveFrame } from "@/lib/sim/liveFrame";
import { useStore } from "@/lib/sim/store";
import { QUALITY_PRESETS, renderStats, uiStore } from "@/lib/sim/uiStore";
import { disposeMaterials } from "@/lib/three/materials";

import { Building } from "./Building";
import { CameraRig } from "./CameraRig";
import { Humans } from "./Humans";
import {
  AlternativeRouteLine,
  DestinationMarker,
  Obstacles,
  RiskHalo,
  RoomHighlights,
  RouteLine,
  SafetyZones,
} from "./Overlays";
import { Robot3D } from "./Robot3D";
import { RobotCamera } from "./RobotCamera";
import { PredictedPaths, SensorFan } from "./SensorOverlays";

export interface HospitalSceneProps {
  building: BuildingModel;
  environment: EnvironmentModel;
  onSelectRoom: (roomId: string) => void;
  onReady?: () => void;
}

/** Samples the interpolated simulation state once per frame, before anything draws. */
function FrameSampler() {
  useFrame(() => {
    sampleLiveFrame(performance.now());
  }, -1);
  return null;
}

/** Moves the DOM labels of `LabelLayer` to their projected screen positions. */
function LabelProjector() {
  const camera = useThree((s) => s.camera);
  const size = useThree((s) => s.size);
  const v = useMemo(() => new Vector3(), []);
  useFrame(() => {
    labelRegistry.forEach(({ element, anchor }) => {
      if (!anchor) {
        element.style.display = "none";
        return;
      }
      v.set(anchor[0], anchor[1], anchor[2]).project(camera);
      if (v.z > 1 || Math.abs(v.x) > 1.2 || Math.abs(v.y) > 1.2) {
        element.style.display = "none";
        return;
      }
      const x = (v.x * 0.5 + 0.5) * size.width;
      const y = (-v.y * 0.5 + 0.5) * size.height;
      element.style.display = "block";
      element.style.transform = `translate(-50%, -50%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    });
  });
  return null;
}

/** FPS / frame time / renderer counters, published to `renderStats` twice a second. */
function StatsCollector() {
  const gl = useThree((s) => s.gl);
  const acc = useRef({ frames: 0, start: performance.now() });
  useFrame(() => {
    const a = acc.current;
    a.frames += 1;
    const now = performance.now();
    if (now - a.start >= 500) {
      renderStats.fps = (a.frames * 1000) / (now - a.start);
      renderStats.frameMs = (now - a.start) / a.frames;
      renderStats.dpr = gl.getPixelRatio();
      renderStats.drawCalls = gl.info.render.calls;
      renderStats.triangles = gl.info.render.triangles;
      a.frames = 0;
      a.start = now;
    }
  });
  return null;
}

/** Reports once the first frame has actually been drawn. */
function ReadySignal({ onReady }: { onReady?: () => void }) {
  const done = useRef(false);
  useFrame(() => {
    if (!done.current) {
      done.current = true;
      onReady?.();
    }
  });
  return null;
}

export function HospitalScene({ building, environment, onSelectRoom, onReady }: HospitalSceneProps) {
  const cutaway = useStore(uiStore, (s) => s.cutaway);
  const showSafety = useStore(uiStore, (s) => s.showSafety);
  const showSensor = useStore(uiStore, (s) => s.showSensor);
  const showPredictions = useStore(uiStore, (s) => s.showPredictions);
  const showDetections = useStore(uiStore, (s) => s.showDetections);
  const quality = useStore(uiStore, (s) => s.quality);
  const preset = QUALITY_PRESETS[quality === "auto" ? "high" : quality];
  // adaptive mode: PerformanceMonitor lowers / raises the pixel ratio with the measured frame rate
  const [autoDpr, setAutoDpr] = useState(1.5);
  const dpr: number | [number, number] = quality === "auto" ? autoDpr : preset.dpr;
  const shadows = quality === "auto" ? autoDpr >= 1 : preset.shadows;
  const mode = useStore(uiStore, (s) => s.cameraMode);
  const firstPerson = mode === "pov" || mode === "follow";
  const { widthM, heightM } = building.frame;
  const span = Math.max(widthM, heightM);

  useEffect(() => () => disposeMaterials(), []);

  return (
    <Canvas
      key={`${quality}-${preset.antialias}`}
      shadows={shadows ? { type: PCFShadowMap } : false}
      dpr={dpr}
      camera={{ position: [0, 48, 52], fov: 42, near: 0.1, far: 600 }}
      gl={{ antialias: preset.antialias, powerPreference: "high-performance" }}
      onPointerMissed={() => uiStore.set({ hoveredRoomId: null })}
    >
      <color attach="background" args={["#e9e5dc"]} />
      <fog attach="fog" args={["#e9e5dc", span * 1.4, span * 3.2]} />
      <hemisphereLight args={["#fbf8f1", "#9aa597", firstPerson ? 1.05 : 0.85]} />
      <ambientLight intensity={firstPerson ? 0.45 : 0.25} />
      <directionalLight
        position={[-span * 0.35, span * 0.6, -span * 0.25]}
        intensity={1.5}
        color="#fff6e8"
        castShadow={shadows}
        shadow-mapSize={[preset.shadowMapSize, preset.shadowMapSize]}
        shadow-bias={-0.0004}
        shadow-normalBias={0.03}
        shadow-camera-left={-widthM * 0.62}
        shadow-camera-right={widthM * 0.62}
        shadow-camera-top={heightM * 0.75}
        shadow-camera-bottom={-heightM * 0.75}
        shadow-camera-near={1}
        shadow-camera-far={span * 2}
      />
      {quality === "auto" ? (
        <PerformanceMonitor
          bounds={() => [50, 58]}
          onIncline={() => setAutoDpr((d) => Math.min(1.75, d + 0.25))}
          onDecline={() => setAutoDpr((d) => Math.max(0.75, d - 0.25))}
          flipflops={4}
          onFallback={() => setAutoDpr(1)}
        />
      ) : null}
      <FrameSampler />
      <StatsCollector />
      <Building
        building={building}
        environment={environment}
        cutaway={cutaway && !firstPerson}
        showCeiling={mode === "pov"}
        onHoverRoom={(roomId) => {
          if (uiStore.get().hoveredRoomId !== roomId) uiStore.set({ hoveredRoomId: roomId });
        }}
        onSelectRoom={onSelectRoom}
      />
      <RoomHighlights building={building} />
      <RouteLine frame={building.frame} />
      <AlternativeRouteLine frame={building.frame} />
      <Obstacles frame={building.frame} />
      <RiskHalo frame={building.frame} />
      <DestinationMarker building={building} />
      {showSafety ? <SafetyZones frame={building.frame} /> : null}
      {showSensor ? <SensorFan frame={building.frame} /> : null}
      {showPredictions ? <PredictedPaths frame={building.frame} /> : null}
      {showDetections ? <RobotCamera frame={building.frame} environment={environment} /> : null}
      <Robot3D frame={building.frame} />
      <Humans frame={building.frame} />
      <CameraRig frame={building.frame} />
      <LabelProjector />
      <ReadySignal onReady={onReady} />
    </Canvas>
  );
}

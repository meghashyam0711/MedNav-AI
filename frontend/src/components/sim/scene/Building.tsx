"use client";

import type { ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import type { BufferGeometry } from "three";

import type { BuildingModel } from "@/lib/building/buildingModel";
import type { EnvironmentModel } from "@/lib/map/environmentModel";
import { sceneToWorld, worldToCell } from "@/lib/sim/coords";
import { buildBuildingGeometry } from "@/lib/three/buildingGeometry";
import { getMaterial } from "@/lib/three/materials";
import { materialOf } from "@/lib/three/partBuilder";

export interface BuildingProps {
  building: BuildingModel;
  environment: EnvironmentModel;
  cutaway: boolean;
  showCeiling: boolean;
  onHoverRoom: (roomId: string | null) => void;
  onSelectRoom: (roomId: string) => void;
}

/** The static hospital: ground, walls, furniture and (optionally) ceilings. */
export function Building({ building, environment, cutaway, showCeiling, onHoverRoom, onSelectRoom }: BuildingProps) {
  const geometry = useMemo(() => buildBuildingGeometry(building), [building]);

  useEffect(
    () => () => {
      for (const layer of [geometry.ground, geometry.walls, geometry.furniture, geometry.ceiling]) {
        layer.forEach((g) => g.dispose());
      }
    },
    [geometry],
  );

  const roomAt = (event: ThreeEvent<PointerEvent | MouseEvent>): string | null => {
    const world = sceneToWorld(building.frame, event.point.x, event.point.z);
    const { cx, cy } = worldToCell(building.frame, world.x, world.y);
    return environment.roomAt(cx, cy)?.id ?? null;
  };

  const wallScale = cutaway ? 0.42 : 1;

  return (
    <group>
      <group
        onPointerMove={(event) => onHoverRoom(roomAt(event))}
        onPointerOut={() => onHoverRoom(null)}
        onClick={(event) => {
          if (event.delta > 6) return; // a drag (orbit), not a click
          const room = roomAt(event);
          if (room) onSelectRoom(room);
        }}
      >
        <Layer layer={geometry.ground} receiveShadow />
      </group>
      <group scale={[1, wallScale, 1]}>
        <Layer layer={geometry.walls} castShadow receiveShadow />
      </group>
      <Layer layer={geometry.furniture} castShadow receiveShadow />
      {showCeiling && !cutaway ? <Layer layer={geometry.ceiling} /> : null}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]} receiveShadow>
        <planeGeometry args={[building.frame.widthM * 2.2, building.frame.heightM * 2.6]} />
        <meshStandardMaterial color="#cdc8bb" roughness={1} />
      </mesh>
    </group>
  );
}

function Layer({
  layer,
  castShadow = false,
  receiveShadow = false,
}: {
  layer: Map<string, BufferGeometry>;
  castShadow?: boolean;
  receiveShadow?: boolean;
}) {
  return (
    <>
      {[...layer.entries()].map(([key, geometry]) => {
        const material = getMaterial(materialOf(key));
        return (
          <mesh
            key={key}
            geometry={geometry}
            material={material}
            castShadow={castShadow && !material.transparent}
            receiveShadow={receiveShadow}
            renderOrder={material.transparent ? 2 : 0}
          />
        );
      })}
    </>
  );
}

# Phase 3 – 3D hospital, human movement and robot navigation

![Overview](images/phase3-overview.jpg)

## 1. What was built

| Area | Implementation |
| --- | --- |
| Architectural reconstruction | `backend/tools/generate_general_hospital.py` encodes the reference site plan (Image 1) as the layout `general_hospital` (84 rooms, 9 corridors, 269 furniture items, 2 courtyards). |
| 3D building | Generated at runtime from `/api/environment/map`: floors, walls with ribbon windows, glazed courtyard walls, swing doors, glass sliding entrances with canopies, handrails, ceilings with light panels (robot view), site (plaza, roads, ambulance bay, trees). |
| Furniture & equipment | 34 procedural assets: hospital/treatment beds, exam couches, desks + chairs, reception / information / nurse counters, waiting benches, lab benches, fume hoods, MRI, CT, X-ray table + unit, shelving, lockers, sofas, WC cubicles, elevators, stairs, columns, plants. |
| Robot | Procedural model (chassis, drive wheels + casters, delivery drawers, display, status light ring, stereo camera mast, spinning lidar, ultrasonic sensors). Pose comes only from the backend simulation. |
| Humans | Procedural articulated characters with walk cycles. Five roles from the corridor reference image: doctor (white coat), nurse (scrubs), patient (gown), visitor (casual), child. |
| Navigation | Clearance-aware cost map + 8-connected A* + line-of-sight smoothing (`backend/app/navigation`). Restricted rooms are never traversed. |
| Simulation | 20 Hz fixed-timestep engine (`backend/app/simulation`): unicycle kinematics with acceleration limits, pure-pursuit path following, pedestrians, simulated perception, safety controller, missions. Streamed over `/ws/simulation`. |
| Perception | `GroundTruthPerception`: the simulator's known pedestrian positions, limited by range (6 m) and wall occlusion. It is labelled "simulated ground truth" everywhere and is **not** a vision model. |
| Safety | Speed-dependent stop/slow distances, near-miss (time-to-closest-approach) check, emergency stop, resume after the path is confirmed clear for 1.2 s, replanning around people after 4 s, and people stepping aside for a waiting robot. |
| UI | Full-screen 3D view, floating top-right 2D floor plan (collapsible, enlargeable, clickable), destination selector, mission panel with confirmation, robot/safety/perception panel, five camera modes. |

## 2. Reconstruction of the reference plan

* **Primary reference:** Image 1, the site plan with the Clinics, Labs, Main Entrance, Radiology and Emergency departments.
* **Scale:** 1 grid cell = 0.4 m, about 8 image pixels per cell (`cell = (px − 200) / 8`, `row = (py − 350) / 8`). The building is about 76 m × 40 m; all heights are configurable in the layout's `architecture` block.
* The orthogonal **central and east blocks** (main entrance, waiting, retail, Radiology around the inner courtyard, Emergency Department) follow the image geometry directly.
* The **45° Clinics/Labs wing is straightened** into two axis-aligned blocks at the same relative position (Clinics north-west, Labs south-west, healing garden between Labs and Radiology). The grid navigation engine is axis-aligned. Room order and adjacencies are kept.
* **Departures from the image** (required by the task but absent from the plan):
  * a **Pharmacy** occupies the retail strip next to the main entrance, and is the robot's dock;
  * the Emergency Department's "Space 1/2" are modelled as **Observation Wards**;
  * "Room for stay" rooms are **patient wards**.
* **Restricted areas:** X-ray, MRI, CT scan, central control and chemical stores.

### How Images 2–4 were used

The task text describes Image 3 as an editing interface and Image 4 as a floor plan. The supplied files are actually interior renders, so they were used as follows:

* **Image 2** (nurse station with wood ceiling): material and colour direction (warm white walls, wood accents, stone worktops).
* **Image 3** (corridor with people): corridor proportions, strip ceiling lights, wood handrails, glazed walls, and the five character roles and their clothing.
* **Image 4** (blue-striped nurse station): wall protection strips, floor guidance stripes, nurse counter and door style. Saturated blue was replaced by the requested natural palette.

## 3. Shared coordinate system (single source of truth)

```
grid cell (cx, cy) ──► world metres (x, y) = ((cx + 0.5)·cell, (cy + 0.5)·cell)   x east, y south
world (x, y)       ──► scene (X, Y, Z)     = (x − W/2, height, y − H/2)            Three.js, Y up
world (x, y)       ──► minimap (px, py)    = (left + x·s, top + y·s)
heading θ (0 = east, + towards south) ──► Three.js rotation.y = −θ (models face +X)
```

`frontend/src/lib/sim/coords.ts` is the only implementation on the frontend. The backend uses the same frame (`HospitalGrid.cell_center_world`, `CostMap.cell_to_world`).

| Data | Single source |
| --- | --- |
| Building geometry, rooms, doors, obstacles, outdoor areas | `GET /api/environment/map?layout=general_hospital` |
| Robot pose, pedestrians, destination, route, safety, perception | `WS /ws/simulation` snapshots (20 Hz) |
| Selection, hover, camera, overlays | `uiStore` (frontend) |

Both the 3D scene and the 2D minimap draw from these, at the same interpolated instant (`liveFrame`). Neither keeps its own map.

## 4. Destination flow

1. The user picks a room by clicking it in the minimap, choosing it in the destination selector, or clicking its floor in 3D.
2. `uiStore.selectedRoomId` is set; both views highlight the room.
3. `POST /api/simulation/destination` runs the planner from the robot's current pose to a clearance-safe cell inside the room. Restricted rooms are refused with 403.
4. The route arrives in the next snapshot and is drawn dashed, in terracotta, on the minimap and in 3D (status: awaiting confirmation).
5. **Start delivery** (`POST /api/simulation/mission/start`) replans from the current pose and the robot drives. Pause, resume, cancel and return-to-pharmacy are available.

## 5. Robot motion

* **Kinematic model:** unicycle with v ≤ 1.1 m/s, acceleration 0.6 m/s², deceleration 1.0 m/s² (3.0 m/s² for emergency stops) and turn rate ≤ 1.6 rad/s.
* **Path following:** pure pursuit with a speed-dependent look-ahead (0.6–1.3 m). The robot turns on the spot when the heading error exceeds 65° and slows as it approaches the goal.
* **Physical guard:** a move is rejected if the robot body would intersect a wall or obstacle. This uses bilinear interpolation of the signed clearance field.
* **No faked motion:** the 3D model interpolates between consecutive backend poses only. It renders 60 ms in the past so it always lies between computed states.

## 6. Pedestrians

* **Destinations by role:** doctors go to clinics, wards and offices; nurses to wards, nurse stations and storage; patients to waiting rooms, clinics and labs; visitors to waiting rooms, wards and exits. They also make corridor trips and dwell for 4–14 s on arrival.
* **Entering and leaving:** they enter and leave through exterior doors, so the crowd changes over time.
* **Routing:** the same A* planner with a pedestrian profile (radius 0.26 m, a penalty for cutting through rooms, never entering restricted rooms).
* **Local interaction:** they slow for people or the robot ahead, keep right when meeting someone head-on, and keep a small repulsion distance.
* **Hard constraints:** every move is checked against the clearance field and every other agent's footprint. Tests run 24 people for 60 s and assert no wall penetration and no overlap.
* **The pharmacy dispensary is staff/robot-only** (it is the robot's dock), and people step aside when the robot has been waiting for them.

## 7. Human detection and safety (simulated)

```
stop_distance = r_robot + r_human + 0.30 + v·0.25 + v² / (2·3.0)
slow_distance = stop_distance + 1.2 + v·1.0
relevant      = human within ±70° of the heading, or within r_sum + 0.3 m of the next 4.5 m of route
```

| State | Trigger | Behaviour |
| --- | --- | --- |
| caution | relevant human inside the slow distance, or a near miss within 2.5 s | speed scaled between 25 % and 100 % |
| stop | relevant human inside the stop distance, or a near miss within 1 s | emergency deceleration |
| resume | no critical human for 1.2 s | normal driving |
| replan | stopped for 4 s | A* again with nearby humans as temporary obstacles |

## 8. Camera modes

| Key | Mode | Behaviour |
| --- | --- | --- |
| 1 | Orbit | free orbit, pan and zoom |
| 2 | Track | orbit around the moving robot |
| 3 | Follow | third-person chase camera |
| 4 | Robot view | first person from the sensor mast, with ceilings and lights |
| 5 | Top | plan view |

Toggles: labels, cutaway walls (1.26 m) and safety zones. `Esc` clears the selection.

## 9. Rendering and resource management

* **Merged geometry:** static geometry is merged into one buffer per material, so the whole hospital, furniture included, renders in under 80 draw calls (asserted by `buildingGeometry.test.ts`).
* **Materials:** one shared material per finish; materials and geometries are disposed when the view unmounts.
* **Picking:** room selection uses the shared grid (`EnvironmentModel.roomAt`) at the click position instead of per-room meshes.
* **Labels:** DOM elements positioned by a per-frame projector, with no extra React roots.
* **Minimap:** the static plan is drawn once into a canvas; only the dynamic layer is redrawn each frame.

## 10. Screenshots

| | |
| --- | --- |
| ![Destination chosen on the 2D map](images/phase3-destination-from-map.jpg) | ![Route across the building (top view)](images/phase3-top-route.jpg) |
| Destination chosen on the 2D map is labelled in 3D | Route from the pharmacy to the Pathology Lab |
| ![Follow camera](images/phase3-follow-camera.jpg) | ![Robot view](images/phase3-robot-view.jpg) |
| Third-person follow camera, people ahead | First-person robot view with ceiling lights |
| ![Close-up](images/phase3-track-closeup.jpg) | ![Restricted area](images/phase3-restricted-mri.jpg) |
| Interior detail around the pharmacy | Clicking the MRI Suite in 3D is refused (restricted) |

## 11. Known limitations

* The Clinics/Labs wing is straightened (axis-aligned grid); its 45° geometry is not reproduced.
* Single floor; stairs and elevators are scenery, not connections.
* Characters and furniture are procedural (no GLB/GLTF assets were supplied). The reference photos guide the look but are not used as textures.
* Perception is simulated ground truth. Camera-based detection, trajectory prediction (LSTM) and learning-based control (PPO) are later phases.
* Doors are always open (no door dynamics). Pedestrian interaction is a lightweight social-force model, not a crowd simulator.
* The simulation runs in a single backend process and keeps its state in memory. There is no database in this project, so nothing is persisted.
* In development mode the 3D view needs a few seconds to build geometry and compile shaders; a "Preparing the 3D hospital" overlay covers this.

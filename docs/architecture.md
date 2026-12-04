# Architecture

MedNav AI is a **modular monolith**: one FastAPI process serving one feature module per project
phase, and one Next.js dashboard consuming it over REST. Phase 1 adds the `environment` module.

```
┌──────────────────────── frontend (Next.js 16, TypeScript, Tailwind) ────────────────────────┐
│  app/page.tsx            dashboard composition, selection + display state                   │
│  components/             MapToolbar · HospitalMapCanvas · RoomInspector · DepartmentList ... │
│  hooks/useEnvironment    load + error state machine for the environment                     │
│  lib/map/                EnvironmentModel · viewport (camera) · renderer · theme            │
│  lib/api/                typed fetch client + payload guards                                │
└───────────────────────────────────┬─────────────────────────────────────────────────────────┘
                                    │ REST (JSON), no shared runtime
┌───────────────────────────────────▼─────────────────────────────────────────────────────────┐
│  backend (FastAPI, Pydantic v2)                                                             │
│  environment/router.py      HTTP layer only                                                 │
│  environment/service.py     application service, caching, layout resolution                 │
│  environment/validation.py  structural + topological rules                                  │
│  environment/builder.py     layout configuration  ->  occupancy grid + records              │
│  environment/grid.py        HospitalGrid / Cell, BFS, encoding                              │
│  environment/layout_schema  Pydantic models of a layout *configuration*                     │
│  environment/geometry.py    Rect / Point value objects                                       │
│  config/layouts/*.json      configuration data (no logic)                                   │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Dependency direction

`geometry → grid → layout_schema → builder → validation → service → router`

Nothing in the inner layers imports the outer ones, so the grid and the builder can be reused
unchanged by Phase 2 (robot kinematics, sensor ray-casting, planners) without going through HTTP.

## Backend modules

| Module | Responsibility |
| --- | --- |
| `core/config.py` | Settings from environment variables (layout directory, default layout, CORS). No defaults hard-coded in business logic. |
| `environment/geometry.py` | `Rect`/`Point` value objects: containment, intersection, interior (wall inset), perimeter and corner tests. Pydantic models, so the same types validate configuration input. |
| `environment/enums.py` | Closed vocabularies: `RoomType`, `CorridorKind`, `ObstacleKind`, `CellKind`, `Severity`. |
| `environment/layout_schema.py` | What a hospital *is*, as data: grid spec, rooms (+doors), corridors, obstacles. Frozen models, no behaviour. |
| `environment/grid.py` | The occupancy grid: cell state, 4-connected neighbourhood, flood fill / BFS, world-coordinate conversion, compact row encoding. |
| `environment/builder.py` | Paints a configuration onto a grid and derives per-room / per-obstacle records and statistics. |
| `environment/validation.py` | Structural rules (bounds, overlaps, doors, obstacles) and topological rules (single connected walkable region, every room reachable). Returns a report, never raises for a modelling mistake. |
| `environment/repository.py` | Loads and caches layout JSON files; converts load failures into typed errors. |
| `environment/service.py` | Application service: resolves the active layout, validates once, caches the built map, maps domain objects to API responses. |
| `environment/schemas.py` | API request/response models (`MapResponse`, `RoomRecord`, `ValidationReport`, …). |
| `environment/router.py` | HTTP endpoints only; no environment logic. |

## Frontend modules

| Module | Responsibility |
| --- | --- |
| `lib/api/client.ts` | `fetch` wrapper: URL building, JSON parsing, `ApiError` with the backend's own error code, network-failure detection. |
| `lib/api/environment.ts` | Typed endpoint functions + `assertValidMapResponse` guard (row count, row width, legend coverage, non-empty rooms). |
| `lib/map/environmentModel.ts` | Decodes the row encoding once and builds `Int32Array` indexes for O(1) room/corridor/obstacle lookup; exposes run-length traversal for the renderer. |
| `lib/map/viewport.ts` | Pure camera maths: fit, clamp, zoom-at-pointer, centre-on-cell, screen↔cell conversion, visible-range culling. |
| `lib/map/renderer.ts` | Pure drawing function `(model, viewport, options) → canvas`. No React, no state. |
| `lib/map/theme.ts` | Single source of truth for department colours, corridor colours and structural colours; shared by canvas and legend. |
| `hooks/useEnvironment.ts` | Fetches map + layout catalogue, aborts in-flight requests, converts failures into user-facing messages. |
| `components/HospitalMapCanvas.tsx` | Owns interaction (pan, zoom, hover, selection, keyboard) and device-pixel-ratio handling; delegates all drawing to the renderer. |

## Key decisions

1. **Configuration is data, not code.** Hospitals live in JSON files validated by Pydantic. Adding a
   hospital never touches the environment engine, which satisfies the "expandable without rewriting
   core logic" requirement.
2. **Walls and doors are derived, not declared.** A room's footprint implies its wall ring; doors are
   openings in that ring. This removes a whole class of inconsistent configurations (a wall that
   does not match the room) and keeps layout files short.
3. **The builder is permissive, the validator is strict.** The builder paints whatever it is given so
   that a broken layout can still be inspected; `validate_layout` decides whether a layout may be
   served. The service refuses to serve an invalid layout (HTTP 422 with the issue list).
4. **The grid travels as one string per row.** A full per-cell JSON array for the large layout would
   be ~10 800 objects. Row strings plus a legend keep `/map` at ~50 KB while remaining
   human-readable; `GET /environment/cell/{x}/{y}` returns the full object model for a single cell.
5. **Rendering is a pure function.** All interaction state lives in React; the renderer only reads.
   That makes the canvas testable in plain Node with a recording context stub, and keeps redraws
   cheap (run-length merged rectangles, batched per colour, culled to the viewport).
6. **The frontend owns no map data.** There is no hard-coded layout in the UI: the backend is the
   single source of truth, down to the legend and the colour-independent cell semantics.
7. **Typed boundaries on both sides.** Pydantic models on the wire, TypeScript interfaces mirroring
   them, and a runtime guard for payloads that are syntactically valid JSON but semantically broken.

## Error handling

| Situation | Backend | Frontend |
| --- | --- | --- |
| Unknown layout id | 404 `layout_not_found` + available ids | "Layout not found" panel |
| Layout file fails validation | 422 `invalid_layout` + issue list | "Layout rejected by validation" panel |
| Cell outside the grid | 400 `coordinate_out_of_bounds` | n/a (UI never requests one) |
| Malformed request body | 422 (FastAPI/Pydantic) | n/a |
| Backend unreachable | — | "Backend unreachable" panel with the start command |
| Inconsistent map payload | — | "Invalid environment data" panel (`EnvironmentDataError`) |

## Phase 3 additions

```
backend/app/navigation   costmap.py   signed clearance field (multi-source Dijkstra), agent profiles
                         planner.py   8-connected A*, no corner cutting, line-of-sight smoothing
                         service.py   cost-map cache, room goal resolution, restricted-area policy
backend/app/simulation   robot.py        unicycle kinematics, accel limits, pure pursuit, wall guard
                         pedestrians.py  role-based destinations, A* routes, social-force interaction
                         perception.py   GroundTruthPerception (range, occlusion) behind PerceptionProvider
                         safety.py       speed-dependent stop/slow zones, near-miss, hysteresis, replan
                         engine.py       fixed 20 Hz step, missions, snapshots (pure, unit-testable)
                         runtime.py      asyncio loop + WebSocket fan-out (drops stale frames)
                         router.py       REST commands + /ws/simulation

frontend/src/lib/sim        coords.ts (shared frame), simulationClient.ts (WS + REST + store),
                            interpolation.ts, liveFrame.ts, uiStore.ts, minimapRenderer.ts
frontend/src/lib/building   buildingModel.ts (walls/windows/doors/floors from the grid; pure data)
frontend/src/lib/three      materials.ts, partBuilder.ts (merge per material), buildingGeometry.ts,
                            furnitureAssets.ts (34 procedural assets)
frontend/src/components/sim scene/ (Building, Robot3D, Humans, Overlays, CameraRig, HospitalScene)
                            ui/ (MiniMap, MissionPanel, StatusPanel, Toolbar, LabelLayer)
```

Phase 3 decisions:

1. **The backend owns the simulation; the frontend renders.** Robot pose, pedestrians, route and
   destination come only from the WebSocket stream. The browser interpolates between computed
   states and never invents motion.
2. **One coordinate contract** (`coords.ts` ↔ `HospitalGrid`) for the 3D scene, the 2D minimap
   and the backend. Both views render the same interpolated instant from the same stores.
3. **The 3D building is derived from the occupancy grid**, so 3D, 2D and navigation can never
   disagree about where walls and doors are.
4. **Merged static geometry**: under 80 draw calls for the whole hospital (tested); room picking
   uses the grid rather than per-room meshes.
5. **Perception sits behind an interface** and is labelled simulated ground truth, ready to be
   replaced by camera-based detection without touching the safety logic.
6. **Rendering and simulation are separated**: `engine.step()` is synchronous and deterministic
   (seeded), so behaviour is unit-tested headless. The runtime only schedules it.

## Phase 2 hand-off points

* `HospitalGrid.is_walkable / neighbours / reachable_from` — ready for A* and collision checks.
* `HospitalGrid.cell_center_world / world_to_cell` — metric ↔ cell conversion for kinematics.
* `RoomRecord.access_point` — per-room delivery target already computed.
* `GET /environment/cell/{x}/{y}` — single-cell queries for sensor/occupancy debugging.
* `EnvironmentModel` + renderer layers — the robot sprite, sensor cones and paths become additional
  draw passes on the same canvas.

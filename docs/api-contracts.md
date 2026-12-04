# API contracts

Base URL: `http://127.0.0.1:8000` · prefix `/api` · OpenAPI: `/docs`, `/openapi.json`

All environment endpoints accept an optional `?layout=<layout_id>` query parameter. When it is
omitted the configured default layout is used (`MEDNAV_DEFAULT_LAYOUT`, default
`standard_hospital`). Every response is generated from the layout configuration — there is no
hard-coded map anywhere in the API or the UI.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | liveness probe |
| `GET` | `/api/environment/map` | full environment snapshot (grid + rooms + corridors + obstacles + stats) |
| `GET` | `/api/environment/rooms` | rooms of a layout |
| `GET` | `/api/environment/obstacles` | static obstacles (configured + derived walls/doors) |
| `GET` | `/api/environment/config` | active layout configuration + catalogue of layouts |
| `GET` | `/api/environment/layouts` | short descriptors of the available layouts |
| `GET` | `/api/environment/cell/{x}/{y}` | full state of one grid cell |
| `POST` | `/api/environment/validate` | validate a stored layout or an inline configuration |

---

## `GET /api/health`

```json
{ "status": "ok", "service": "MedNav AI Backend", "version": "0.1.0" }
```

## `GET /api/environment/map`

Query: `layout` (optional).

```jsonc
{
  "layout_id": "standard_hospital",
  "layout_name": "Standard Hospital Floor (40m x 30m)",
  "description": "Default MedNav AI environment: ...",
  "version": "1.0",
  "grid": {
    "width": 80, "height": 60, "cell_size_m": 0.5,
    "width_m": 40.0, "height_m": 30.0,
    "origin": "top-left", "axes": "x -> right (column), y -> down (row)"
  },
  "legend": {
    "X": { "kind": "void",     "walkable": false, "label": "Outside / structural void" },
    "#": { "kind": "wall",     "walkable": false, "label": "Wall" },
    "R": { "kind": "room",     "walkable": true,  "label": "Room floor" },
    "C": { "kind": "corridor", "walkable": true,  "label": "Main corridor" },
    "~": { "kind": "corridor", "walkable": true,  "label": "Secondary corridor" },
    "D": { "kind": "door",     "walkable": true,  "label": "Door" },
    "O": { "kind": "obstacle", "walkable": false, "label": "Static obstacle" }
  },
  "rows": [
    "#########################...",   // one string per row, `grid.height` entries
    "#OOO....................#..."    // each exactly `grid.width` characters
  ],
  "rooms":     [ /* RoomRecord,     see below */ ],
  "corridors": [ /* CorridorRecord, see below */ ],
  "obstacles": [ /* ObstacleRecord, see below */ ],
  "stats": {
    "total_cells": 4800, "walkable_cells": 3540, "blocked_cells": 1260,
    "walkable_ratio": 0.7375, "reachable_cells": 3540,
    "room_count": 16, "corridor_count": 4, "obstacle_count": 98, "door_count": 16
  }
}
```

`reachable_cells < walkable_cells` would mean the floor plan has isolated pockets; the shipped
layouts are fully connected.

### `RoomRecord`

```jsonc
{
  "id": "ward_a",
  "name": "Patient Ward A",
  "type": "ward",                                   // emergency|ward|pharmacy|laboratory|reception|storage|utility
  "bounds":          { "x": 0, "y": 16, "width": 19, "height": 11 },   // includes the wall ring
  "interior_bounds": { "x": 1, "y": 17, "width": 17, "height": 9 },    // walkable floor, null if none
  "center":       { "x": 9, "y": 21 },
  "access_point": { "x": 8, "y": 25 },              // delivery target for Phase 2, may be null
  "doors": [
    { "id": "ward_a_door", "room_id": "ward_a",
      "bounds": { "x": 8, "y": 26, "width": 3, "height": 1 }, "cell_count": 3 }
  ],
  "area_cells": 209, "walkable_cells": 132, "blocked_cells": 77, "area_m2": 52.25
}
```

### `CorridorRecord`

```jsonc
{
  "id": "corr_main_h", "name": "Main Corridor", "kind": "main",   // main | secondary
  "bounds": { "x": 0, "y": 27, "width": 80, "height": 6 },
  "cell_count": 480, "walkable_cells": 480
}
```

### `ObstacleRecord`

```jsonc
{
  "id": "ward_a_obs_1", "name": "Patient Bed 1",
  "type": "furniture",            // wall | door | furniture | medical_equipment | storage
  "bounds": { "x": 1, "y": 18, "width": 3, "height": 2 },
  "cell_count": 6,
  "blocking": true,               // doors are obstacles that stay walkable
  "room_id": "ward_a",
  "source": "config"              // "config" = declared in the layout, "derived" = wall ring / door
}
```

## `GET /api/environment/rooms`

```json
{ "layout_id": "standard_hospital", "count": 16, "rooms": [ /* RoomRecord[] */ ] }
```

## `GET /api/environment/obstacles`

Query: `layout` (optional), `include_derived` (default `true`).

```json
{ "layout_id": "standard_hospital", "count": 98, "obstacles": [ /* ObstacleRecord[] */ ] }
```

With `include_derived=false` only the obstacles declared in the layout file are returned
(66 for `standard_hospital`); walls and doors are omitted.

## `GET /api/environment/config`

```jsonc
{
  "layout_id": "standard_hospital",
  "default_layout_id": "standard_hospital",
  "available_layouts": [
    { "id": "large_hospital", "name": "Large Hospital Floor (60m x 45m)", "description": "...",
      "version": "1.0", "width": 120, "height": 90, "cell_size_m": 0.5,
      "room_count": 24, "is_default": false }
  ],
  "grid": { /* GridInfo */ },
  "config": { /* the raw HospitalLayoutConfig: grid, rooms, corridors, obstacles */ }
}
```

## `GET /api/environment/layouts`

Array of the `LayoutSummary` objects shown above — used by the dashboard's layout selector.

## `GET /api/environment/cell/{x}/{y}`

```jsonc
{
  "layout_id": "standard_hospital",
  "cell": {
    "x": 0, "y": 30, "kind": "corridor",
    "walkable": true, "blocked": false,
    "room_id": null, "corridor_id": "corr_main_h", "corridor_kind": "main",
    "obstacle_id": null,
    "world_x_m": 0.25, "world_y_m": 15.25
  }
}
```

Returns **400** `coordinate_out_of_bounds` for coordinates outside the grid.

## `POST /api/environment/validate`

Body — exactly one of:

```json
{ "layout_id": "standard_hospital" }
```

```json
{ "config": { "id": "my_hospital", "name": "...", "grid": { ... }, "rooms": [ ... ] } }
```

Response (`200` even when the layout is invalid — validation *results* are not request errors):

```jsonc
{
  "valid": false,
  "layout_id": "my_hospital",
  "error_count": 1,
  "warning_count": 0,
  "issues": [
    {
      "code": "ROOM_OVERLAP",
      "severity": "error",                       // error | warning
      "message": "Rooms 'room_a' and 'room_b' overlap on [x=4, y=4, w=5, h=5].",
      "entity_id": "room_a",
      "related_id": "room_b",
      "location": { "x": 4, "y": 4 }
    }
  ],
  "stats": null                                   // populated only when the layout builds
}
```

Supplying both `layout_id` and `config`, neither of them, or a structurally invalid `config`
(negative coordinates, unknown room type, …) returns **422** from Pydantic validation.
See [simulation-design.md](simulation-design.md#5-validation) for the full list of issue codes.

---

## Error responses

| Status | `error` | When | Extra fields |
| --- | --- | --- | --- |
| 400 | `coordinate_out_of_bounds` | cell coordinates outside the grid | `x`, `y` |
| 404 | `layout_not_found` | unknown `layout` id | `layout_id`, `available_layouts` |
| 422 | `invalid_layout` | the stored layout fails validation | `layout_id`, `issues` |
| 422 | *(FastAPI default)* | malformed request body/query | `detail` |

```json
{
  "error": "layout_not_found",
  "message": "Unknown hospital layout 'mars_base'. Available layouts: large_hospital, small_clinic, standard_hospital",
  "layout_id": "mars_base",
  "available_layouts": ["large_hospital", "small_clinic", "standard_hospital"]
}
```

---

# Phase 3 – navigation and simulation

World frame for every coordinate below: metres from the grid's top-left corner, `x` east, `y`
south, `heading` in radians (0 = east, positive towards south).

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/navigation/plan` | clearance-aware A* route on any layout |
| `GET` | `/api/simulation/info` | layout, robot dimensions, home, sensor range |
| `GET` | `/api/simulation/state` | current `SimulationSnapshot` |
| `POST` | `/api/simulation/destination` | select a destination room; plans a route awaiting confirmation |
| `POST` | `/api/simulation/mission/start` | confirm and start driving |
| `POST` | `/api/simulation/mission/pause` · `/resume` · `/cancel` | mission control |
| `POST` | `/api/simulation/return-home` | plan and start a mission back to the pharmacy dock |
| `POST` | `/api/simulation/reset` | restart the simulation (same seed) |
| `PUT` | `/api/simulation/settings` | `pedestrian_count` (0–60), `time_scale` (0.25–8), `max_speed`, `running` |
| `POST` | `/api/simulation/step?steps=n` | advance manually (debugging, tests) |
| `WS` | `/ws/simulation` | `hello` message, then one snapshot per tick (20 Hz) |

## Map payload additions (Phase 3)

`GET /api/environment/map` additionally returns:

* `outdoor_areas[]`: `{id, name, kind: courtyard|garden|plaza|parking|road, bounds}`;
* `architecture`: `{wall_height_m, door_height_m, window_sill_m, window_head_m, wall_thickness_m}`;
* rooms: `department`, `restricted`; doors: `kind` (`interior` | `exterior`);
* obstacles: `asset` (3D model hint) and `facing` (`north|south|east|west`).

Room types gain `radiology, clinic, waiting, nurse_station, office, staff, entrance, retail,
circulation`. All additions are optional, so the Phase 1 layouts and clients are unchanged.

## `POST /api/navigation/plan`

```json
{ "layout": "general_hospital", "start": {"x": 55.4, "y": 11.8}, "goal_room_id": "stay_room_1", "agent": "robot" }
```

```json
{ "layout_id": "general_hospital", "agent": "robot", "waypoints": [{"x": 55.4, "y": 11.8}, "..."],
  "cells": 164, "length_m": 69.0, "expanded_nodes": 3395 }
```

`goal` (a world point) may replace `goal_room_id`. Errors: `404 room_not_found`,
`403 restricted_area`, `409 no_path | start_blocked | goal_blocked | room_unreachable`.

## `SimulationSnapshot` (REST responses and WebSocket frames)

```jsonc
{
  "type": "snapshot", "tick": 1234, "time_s": 61.7, "layout_id": "general_hospital",
  "running": true, "time_scale": 1.0,
  "robot": { "x": 41.2, "y": 17.0, "heading": 3.14, "speed": 0.82, "angular_speed": 0.0,
             "target_speed": 0.82, "speed_factor": 0.74, "max_speed": 1.1, "radius": 0.35,
             "status": "slowing", "odometer_m": 18.3 },
  // status: idle | awaiting_confirmation | moving | slowing | stopped_for_safety | replanning | paused | arrived
  "pedestrians": [ { "id": "P7", "role": "nurse", "x": 38.0, "y": 17.2, "heading": 0.1, "speed": 1.2,
                     "radius": 0.25, "state": "walking", "appearance": 48213 } ],
  "perception": {
    "source": "simulated_ground_truth",
    "note": "Detections come from the simulator's known pedestrian positions ... not a trained vision model.",
    "sensor_range_m": 6.0,
    "detections": [ { "pedestrian_id": "P7", "distance_m": 3.2, "gap_m": 2.6, "bearing_deg": -4.0,
                      "closing_speed": 2.0, "ttc_s": 1.4, "in_path": true, "in_front": true, "risk": "high" } ],
    "nearest_distance_m": 3.2
  },
  "safety": { "state": "caution", "speed_factor": 0.74, "stop_distance_m": 1.08, "slow_distance_m": 3.1,
              "reason": "Human P7 3.2 m ahead - reducing speed to 74%", "blocking_pedestrian_id": "P7",
              "stopped_for_s": 0.0, "replans": 0 },
  "mission": { "status": "executing", "destination_room_id": "pathology_lab", "destination_name": "Pathology Lab",
               "route": [ {"x": 41.2, "y": 17.0}, "..." ], "route_version": 3, "route_length_m": 59.5,
               "remaining_m": 42.1, "eta_s": 51.0, "progress": 0.29, "message": null },
  // mission.status: none | awaiting_confirmation | executing | paused | arrived | cancelled | failed
  "events": [ { "time_s": 58.2, "level": "warning", "message": "Human P7 3.2 m ahead - reducing speed to 74%" } ]
}
```

The first WebSocket frame is `{"type": "hello", "info": SimulationInfo}`. Clients may send any
text (e.g. `ping`) as a keep-alive; it is ignored. Slow clients get the newest frame (stale
frames are dropped rather than queued).

## Simulation errors

| Status | `error` | When |
| --- | --- | --- |
| 403 | `restricted_area` | destination is X-ray, MRI, CT, central control or chemical stores |
| 404 | `room_not_found` | unknown room id |
| 409 | `no_pending_mission` / `not_executing` / `not_paused` / `no_mission` | command not valid in the current mission state |
| 409 | `no_path` / `start_blocked` | the planner found no route |

## CORS

`MEDNAV_CORS_ORIGINS` (comma separated, default `http://localhost:3000,http://127.0.0.1:3000`).

## Client contract notes

* The row encoding, the legend and all bounds use the coordinate system documented in
  [simulation-design.md](simulation-design.md#1-coordinate-system).
* Clients must treat `rows` as authoritative for cell state and the legend as authoritative for
  walkability — never infer walkability from colours or from room membership.
* `frontend/tests/fixtures/*.json` are verbatim `/map` responses used as the frontend's contract
  tests; regenerate them with `python tools/export_map_fixture.py <layout_id>` whenever this
  contract changes.

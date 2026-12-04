# Simulation design — hospital environment (Phase 1)

> Phase 3 (3D environment, navigation, robot motion, pedestrians, simulated perception and
> safety) is documented in [phase3-3d-simulation.md](phase3-3d-simulation.md). Phase 3 extends
> the layout schema below. All extensions are optional fields:
>
> * rooms may **share one wall line** with a neighbour (a 1-cell overlap on both wall rings);
>   rooms are painted in three passes (all walls, then all floors, then all doors), so doors in
>   shared walls survive;
> * obstacles of type `wall` are painted as structural walls, which the generator uses to seal
>   corridor ends on the building envelope;
> * new fields: `department`, `restricted`, door `kind`, obstacle `asset` / `facing`,
>   `outdoor_areas`, `architecture`;
> * new validation codes: `OUTDOOR_AREA_OUT_OF_BOUNDS`, `OUTDOOR_AREA_OVERLAP`.

## 1. Coordinate system

| Property | Value |
| --- | --- |
| Origin | top-left cell `(0, 0)` |
| `x` | column index, grows to the **right** |
| `y` | row index, grows **downwards** |
| Addressing | integer cell indices only (never sub-cell positions) |
| Cell size | `grid.cell_size_m`, default `0.5 m` (a 0.5 m cell suits a ~0.6 m delivery robot) |
| Metric centre of a cell | `((x + 0.5) · cell_size_m, (y + 0.5) · cell_size_m)` metres from the top-left corner |
| World → cell | `floor(world_m / cell_size_m)` |

`HospitalGrid.cell_center_world()` and `world_to_cell()` are the only conversions; Phase 2 should use
them instead of re-deriving the maths. The same convention is used by the canvas renderer, so screen
space, grid space and world space never disagree:

```
screen_px = cell_index · scale + offset        (scale = pixels per cell)
```

## 2. Grid representation

The floor is a `width × height` array of cells. Every cell carries:

| Field | Meaning |
| --- | --- |
| `kind` | `void` · `room` · `corridor` · `door` · `wall` · `obstacle` |
| `walkable` | may the robot occupy this cell |
| `blocked` | `not walkable` (explicit, so API consumers need no inversion) |
| `room_id` | owning room (walls and doors included) |
| `corridor_id` / `corridor_kind` | owning corridor segment and whether it is a main or secondary artery |
| `obstacle_id` | obstacle occupying the cell, if any |

`void` is everything outside any room or corridor (the structural "outside the building" area). It is
blocked, which means the robot can never leave the floor plan.

### Transport encoding

`GET /api/environment/map` sends one string per row plus a legend:

| Code | Cell kind | Walkable |
| --- | --- | --- |
| `X` | void / outside | no |
| `#` | wall | no |
| `R` | room floor | yes |
| `C` | main corridor | yes |
| `~` | secondary corridor | yes |
| `D` | door | yes |
| `O` | static obstacle | no |

Codes never differ only by letter case, so clients with case-insensitive mapping keys (PowerShell's
`ConvertFrom-Json`, some YAML tools) can consume the legend safely. Room/corridor/obstacle ownership
is recovered on the client from the `rooms`, `corridors` and `obstacles` arrays, which also carry
their bounds — or exactly, per cell, from `GET /api/environment/cell/{x}/{y}`.

## 3. Layout configuration schema

A layout file (`backend/app/config/layouts/*.json`) is pure data:

```jsonc
{
  "id": "standard_hospital",
  "name": "Standard Hospital Floor (40m x 30m)",
  "description": "...",
  "version": "1.0",
  "grid": { "width": 80, "height": 60, "cell_size_m": 0.5 },
  "corridors": [
    { "id": "corr_main_h", "name": "Main Corridor", "kind": "main",
      "bounds": { "x": 0, "y": 27, "width": 80, "height": 6 } }
  ],
  "rooms": [
    { "id": "ward_a", "name": "Patient Ward A", "type": "ward",
      "bounds": { "x": 0, "y": 16, "width": 19, "height": 11 },
      "doors": [ { "id": "ward_a_door",
                   "bounds": { "x": 8, "y": 26, "width": 3, "height": 1 } } ],
      "access_point": { "x": 8, "y": 25 }           // optional, derived when absent
    }
  ],
  "obstacles": [
    { "id": "ward_a_obs_1", "name": "Patient Bed 1", "type": "furniture",
      "bounds": { "x": 1, "y": 18, "width": 3, "height": 2 }, "room_id": "ward_a" }
  ]
}
```

Rules worth remembering:

* **`room.bounds` includes the wall ring.** The walkable floor is `bounds` inset by one cell, so the
  minimum room is 3 × 3.
* **Doors are openings in that ring**: one cell thick, on the perimeter, never on a corner.
* **Corridors have no walls** and may overlap each other (junctions) but never a room footprint.
* **Obstacles may only stand on otherwise walkable space** (a room floor or a corridor).
* `access_point` is the cell a delivery robot should drive to inside the room. When omitted it is
  derived: the floor cell next to the first door, else the interior centre.

Supported room types: `emergency`, `ward`, `pharmacy`, `laboratory`, `reception`, `storage`,
`utility`. Supported obstacle types: `wall`, `door`, `furniture`, `medical_equipment`, `storage`
(walls and doors are generated from room footprints, the rest are configured).

### Shipped layouts

| Layout | Grid | Footprint | Rooms | Corridors | Purpose |
| --- | --- | --- | --- | --- | --- |
| `small_clinic` | 40 × 30 | 20 × 15 m | 8 | 2 main | fast tests, small-screen demos |
| `standard_hospital` *(default)* | 80 × 60 | 40 × 30 m | 16 | 2 main + 2 secondary | the reference environment |
| `large_hospital` | 120 × 90 | 60 × 45 m | 24 | 2 main + 2 secondary | scale/performance check |

`backend/tools/generate_layouts.py` computes the floor-plan arithmetic (band splitting, door
centring, furniture placement that keeps the door lane clear) and writes these JSON files. The JSON
is the source of truth; the generator is an authoring convenience.

## 4. Build pipeline

`build_hospital_map(config)` paints the grid in a fixed order — later layers win:

1. **Corridors** → `corridor`, walkable, `corridor_id`/`corridor_kind`.
2. **Room wall rings** → `wall`, blocked, `room_id`.
3. **Room interiors** → `room`, walkable, `room_id`.
4. **Doors** → `door`, walkable, `room_id`.
5. **Obstacles** → `obstacle`, blocked (doors declared as obstacles stay walkable).

It then derives:

* `RoomRecord` — bounds, interior bounds, centre, access point, doors, cell counts, area in m².
* `CorridorRecord` — bounds and painted cell count.
* `ObstacleRecord` — configured obstacles **plus** derived entries for every room's wall ring and
  every door, each flagged `source: "config" | "derived"` and `blocking: true | false`.
* `EnvironmentStats` — totals, walkable ratio, reachable cell count, counts per entity type.

## 5. Validation

`validate_layout(config)` returns a `ValidationReport` (`valid`, counts, `issues[]`, `stats`), never
an exception, so the UI can explain what is wrong. Schema-level problems (negative coordinates, zero
width, unknown room type, grid outside 8…600 cells) are rejected earlier by Pydantic.

### Structural rules

| Code | Severity | Meaning |
| --- | --- | --- |
| `NO_ROOMS` | error | layout has no room |
| `NO_CORRIDORS` | warning | no corridor segments defined |
| `DUPLICATE_ID` | error | an id is used by more than one room/door/corridor/obstacle |
| `ROOM_OUT_OF_BOUNDS` | error | room leaves the grid |
| `ROOM_TOO_SMALL` | error | room smaller than 3 × 3 (no floor left after the wall ring) |
| `ROOM_OVERLAP` | error | two room footprints intersect |
| `ACCESS_POINT_OUTSIDE_ROOM` | error | access point is not on the room floor |
| `CORRIDOR_OUT_OF_BOUNDS` | error | corridor leaves the grid |
| `CORRIDOR_ROOM_OVERLAP` | error | a corridor cuts through a room footprint |
| `ROOM_WITHOUT_DOOR` | error | room can never be entered |
| `DOOR_OUTSIDE_ROOM` | error | door is not inside its room's footprint |
| `DOOR_NOT_ON_WALL` | error | door covers an interior cell |
| `DOOR_AT_CORNER` | error | door covers a corner of the wall ring |
| `DOOR_INVALID_SHAPE` | error | door is not one cell thick |
| `OBSTACLE_OUT_OF_BOUNDS` | error | obstacle leaves the grid |
| `OBSTACLE_NOT_IN_FREE_SPACE` | error | obstacle is not fully inside a room floor or corridor |
| `OBSTACLE_BLOCKS_DOOR` | error | obstacle covers door cells |
| `OBSTACLE_UNKNOWN_ROOM` | error | `room_id` does not exist |
| `OBSTACLE_OVERLAP` | warning | two obstacles intersect |

### Topological rules (on the built grid)

| Code | Severity | Meaning |
| --- | --- | --- |
| `NO_WALKABLE_CELLS` | error | nothing to drive on |
| `ISOLATED_REGION` | error | walkable cells disconnected from the main region (reports size + a sample cell) |
| `ROOM_UNREACHABLE` | error | room floor cannot be reached from the corridor network |
| `ROOM_FULLY_BLOCKED` | warning | obstacles consumed the entire room floor |

Every issue carries a machine-readable `code`, a human-readable `message`, and where applicable
`entity_id`, `related_id` and a `location` cell — enough for the UI to jump to the problem.

Reachability uses a breadth-first search from the first walkable corridor cell over the 4-connected
neighbourhood, i.e. exactly the connectivity a Phase 2 grid planner will assume.

## 6. Rendering pipeline (HTML Canvas)

```
MapResponse → EnvironmentModel → renderHospitalMap(ctx, {viewport, options, selection, hover})
```

Per frame:

1. clear + hospital footprint plate;
2. compute the visible cell range from the camera (**culling**);
3. walk the visible rows as **run-length merged** horizontal runs, grouping rectangles into one
   `Path2D` per colour, then fill once per colour (a 120 × 90 grid becomes a few hundred rectangles
   instead of 10 800);
4. optional walkability overlay (green = walkable, red = blocked), computed from the legend, not
   from colours;
5. optional grid lines (only from 7 px/cell upward);
6. room boundaries in the department colour, then labels with measured truncation and a backing
   plate; labels disappear when a room is too small on screen;
7. selection highlight (dashed outline, door outlines, access-point marker) and hover outline.

Camera: `scale` is pixels per cell, clamped to 2…36; zoom keeps the cell under the pointer fixed;
panning is clamped so the map cannot be dragged off-screen (and re-centres when it is smaller than
the canvas). Rendering honours `devicePixelRatio` (capped at 2) for crisp lines on HiDPI screens.

Interaction: drag to pan, wheel to zoom, click a department to select it, hover for a live cell
read-out (cell index, world position in metres, cell type, walkable state, owning room/corridor/
obstacle), `+` / `-` / `0` / arrow keys / `Esc` on the focused map.

## 7. Extension points for Phase 2

* The robot's pose will be stored in world metres and converted with `world_to_cell`.
* Collision checks: `grid.is_walkable(x, y)`; planners: `grid.neighbours()` / `reachable_from()`.
* Delivery targets: `RoomRecord.access_point`.
* The renderer gains additional passes (robot sprite, sensor cone, planned path) that consume the
  same `EnvironmentModel` and `Viewport` — no changes to the environment layers.
* Dynamic obstacles will be a separate overlay list, leaving the static grid immutable and cacheable.

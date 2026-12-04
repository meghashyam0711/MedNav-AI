"""Pydantic models describing a hospital layout *configuration*.

A layout configuration is pure data (stored as JSON under
``app/config/layouts/``) and contains no behaviour. The builder
(:mod:`app.environment.builder`) turns it into an occupancy grid, the validator
(:mod:`app.environment.validation`) checks it for consistency.

Adding a new hospital only means adding a JSON file; no core logic changes.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.environment.enums import (
    CorridorKind,
    DoorKind,
    Facing,
    ObstacleKind,
    OutdoorAreaKind,
    RoomType,
)
from app.environment.geometry import Point, Rect

MIN_GRID_SIDE = 8
MAX_GRID_SIDE = 600
MIN_ROOM_SIDE = 3
"""A room needs a wall ring plus at least one interior cell."""


class GridSpec(BaseModel):
    """Dimensions and metric scale of the occupancy grid."""

    model_config = ConfigDict(frozen=True)

    width: int = Field(ge=MIN_GRID_SIDE, le=MAX_GRID_SIDE, description="Number of columns")
    height: int = Field(ge=MIN_GRID_SIDE, le=MAX_GRID_SIDE, description="Number of rows")
    cell_size_m: float = Field(
        gt=0.0, le=5.0, default=0.5, description="Edge length of one cell in metres"
    )

    @property
    def total_cells(self) -> int:
        return self.width * self.height

    @property
    def width_m(self) -> float:
        return self.width * self.cell_size_m

    @property
    def height_m(self) -> float:
        return self.height * self.cell_size_m

    def as_rect(self) -> Rect:
        return Rect(x=0, y=0, width=self.width, height=self.height)


class DoorSpec(BaseModel):
    """A walkable opening in a room wall.

    ``bounds`` must lie entirely on the room's wall ring and must not cover a
    corner cell.
    """

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    bounds: Rect
    kind: DoorKind = DoorKind.INTERIOR


class RoomSpec(BaseModel):
    """A hospital room.

    ``bounds`` is the full footprint *including* the surrounding wall ring; the
    walkable floor is ``bounds.interior()``.
    """

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: RoomType
    bounds: Rect
    doors: tuple[DoorSpec, ...] = ()
    access_point: Point | None = Field(
        default=None,
        description="Preferred delivery/approach cell inside the room (Phase 2 hand-off).",
    )
    department: str | None = Field(
        default=None, description="Department grouping shown in the UI (e.g. 'Radiology')."
    )
    restricted: bool = Field(
        default=False,
        description="Restricted rooms are never traversed by the robot and cannot be a destination.",
    )


class CorridorSpec(BaseModel):
    """A corridor segment. Corridors are fully walkable and have no walls."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    kind: CorridorKind = CorridorKind.MAIN
    bounds: Rect


class ObstacleSpec(BaseModel):
    """A static obstacle explicitly placed by the layout designer.

    Room walls and doors are *derived* from room footprints and do not need to be
    declared here.
    """

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: ObstacleKind
    bounds: Rect
    room_id: str | None = None
    asset: str | None = Field(
        default=None,
        description="3D model hint, e.g. 'hospital_bed', 'mri_scanner'. Ignored by the grid.",
    )
    facing: Facing | None = None


class OutdoorAreaSpec(BaseModel):
    """A presentational area of the site (courtyard, parking, road...).

    Outdoor areas sit on void cells: they are rendered but never walkable.
    """

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    kind: OutdoorAreaKind
    bounds: Rect


class ArchitectureSpec(BaseModel):
    """Vertical dimensions used by 3D renderers (configurable; plans rarely state them)."""

    model_config = ConfigDict(frozen=True)

    wall_height_m: float = Field(default=3.0, gt=1.5, le=8.0)
    door_height_m: float = Field(default=2.2, gt=1.5, le=4.0)
    window_sill_m: float = Field(default=0.9, ge=0.0, le=3.0)
    window_head_m: float = Field(default=2.4, gt=0.5, le=6.0)
    wall_thickness_m: float = Field(
        default=0.2, gt=0.05, le=1.0, description="Rendered wall thickness (<= cell size)."
    )


class HospitalLayoutConfig(BaseModel):
    """Complete, self-contained description of one hospital floor."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    version: str = "1.0"
    grid: GridSpec
    rooms: tuple[RoomSpec, ...] = ()
    corridors: tuple[CorridorSpec, ...] = ()
    obstacles: tuple[ObstacleSpec, ...] = ()
    outdoor_areas: tuple[OutdoorAreaSpec, ...] = ()
    architecture: ArchitectureSpec = ArchitectureSpec()

    def room_by_id(self, room_id: str) -> RoomSpec | None:
        return next((room for room in self.rooms if room.id == room_id), None)

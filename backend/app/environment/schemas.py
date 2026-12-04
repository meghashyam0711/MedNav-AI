"""API request/response models for the environment endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from app.environment.enums import (
    CellKind,
    CorridorKind,
    DoorKind,
    Facing,
    ObstacleKind,
    RoomType,
    Severity,
)
from app.environment.geometry import Point, Rect
from app.environment.grid import GridCell
from app.environment.layout_schema import (
    ArchitectureSpec,
    HospitalLayoutConfig,
    OutdoorAreaSpec,
)


# --------------------------------------------------------------------- records
class DoorRecord(BaseModel):
    """A walkable opening belonging to a room."""

    id: str
    room_id: str
    bounds: Rect
    cell_count: int = Field(ge=1)
    kind: DoorKind = DoorKind.INTERIOR


class RoomRecord(BaseModel):
    """A room as materialised on the grid."""

    id: str
    name: str
    type: RoomType
    bounds: Rect
    interior_bounds: Rect | None = None
    center: Point
    access_point: Point | None = None
    doors: list[DoorRecord] = Field(default_factory=list)
    area_cells: int = Field(ge=1)
    walkable_cells: int = Field(ge=0)
    blocked_cells: int = Field(ge=0)
    area_m2: float = Field(ge=0.0)
    department: str | None = None
    restricted: bool = False


class CorridorRecord(BaseModel):
    """A corridor segment as materialised on the grid."""

    id: str
    name: str
    kind: CorridorKind
    bounds: Rect
    cell_count: int = Field(ge=1)
    walkable_cells: int = Field(ge=0)


class ObstacleRecord(BaseModel):
    """A static obstacle.

    ``source`` is ``"config"`` for obstacles declared in the layout file and
    ``"derived"`` for walls/doors generated from room footprints.
    """

    id: str
    name: str
    type: ObstacleKind
    bounds: Rect
    cell_count: int = Field(ge=1)
    blocking: bool
    room_id: str | None = None
    source: str = Field(pattern="^(config|derived)$")
    asset: str | None = None
    facing: Facing | None = None


# ----------------------------------------------------------------- aggregates
class GridInfo(BaseModel):
    """Grid dimensions and metric scale."""

    width: int
    height: int
    cell_size_m: float
    width_m: float
    height_m: float
    origin: str = "top-left"
    axes: str = "x -> right (column), y -> down (row)"


class EnvironmentStats(BaseModel):
    """Aggregate counters, useful for dashboards and Phase 2 sanity checks."""

    total_cells: int
    walkable_cells: int
    blocked_cells: int
    walkable_ratio: float
    reachable_cells: int
    room_count: int
    corridor_count: int
    obstacle_count: int
    door_count: int


class CellLegendEntry(BaseModel):
    kind: CellKind
    walkable: bool
    label: str


class MapResponse(BaseModel):
    """Full environment snapshot used by the frontend renderer.

    The grid is transported as one string per row (``rows``) to keep the payload
    small; ``legend`` maps each character to its semantics.
    """

    layout_id: str
    layout_name: str
    description: str
    version: str
    grid: GridInfo
    legend: dict[str, CellLegendEntry]
    rows: list[str]
    rooms: list[RoomRecord]
    corridors: list[CorridorRecord]
    obstacles: list[ObstacleRecord]
    stats: EnvironmentStats
    outdoor_areas: list[OutdoorAreaSpec] = Field(default_factory=list)
    architecture: ArchitectureSpec = ArchitectureSpec()


class RoomsResponse(BaseModel):
    layout_id: str
    count: int
    rooms: list[RoomRecord]


class ObstaclesResponse(BaseModel):
    layout_id: str
    count: int
    obstacles: list[ObstacleRecord]


class LayoutSummary(BaseModel):
    """Short descriptor of an available layout."""

    id: str
    name: str
    description: str
    version: str
    width: int
    height: int
    cell_size_m: float
    room_count: int
    is_default: bool


class ConfigResponse(BaseModel):
    """The active layout configuration plus the catalogue of available layouts."""

    layout_id: str
    default_layout_id: str
    available_layouts: list[LayoutSummary]
    grid: GridInfo
    config: HospitalLayoutConfig


class CellResponse(BaseModel):
    layout_id: str
    cell: GridCell


# ----------------------------------------------------------------- validation
class ValidationIssue(BaseModel):
    """A single validation finding."""

    code: str
    severity: Severity
    message: str
    entity_id: str | None = None
    related_id: str | None = None
    location: Point | None = None


class ValidationReport(BaseModel):
    """Result of validating a layout configuration."""

    valid: bool
    layout_id: str
    error_count: int
    warning_count: int
    issues: list[ValidationIssue] = Field(default_factory=list)
    stats: EnvironmentStats | None = None


class ValidationRequest(BaseModel):
    """Validate either a stored layout (``layout_id``) or an inline ``config``."""

    layout_id: str | None = None
    config: HospitalLayoutConfig | None = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "ValidationRequest":
        if (self.layout_id is None) == (self.config is None):
            raise ValueError("Provide exactly one of 'layout_id' or 'config'")
        return self

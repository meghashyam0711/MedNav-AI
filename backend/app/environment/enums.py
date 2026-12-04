"""Closed vocabularies used across the hospital environment module."""

from __future__ import annotations

from enum import Enum


class RoomType(str, Enum):
    """Functional type of a hospital room."""

    EMERGENCY = "emergency"
    WARD = "ward"
    PHARMACY = "pharmacy"
    LABORATORY = "laboratory"
    RECEPTION = "reception"
    STORAGE = "storage"
    UTILITY = "utility"
    # Added in Phase 3 for the architectural reconstruction. Phase 1 layouts do
    # not use them, so existing configurations stay valid.
    RADIOLOGY = "radiology"
    CLINIC = "clinic"
    WAITING = "waiting"
    NURSE_STATION = "nurse_station"
    OFFICE = "office"
    STAFF = "staff"
    ENTRANCE = "entrance"
    RETAIL = "retail"
    CIRCULATION = "circulation"


class DoorKind(str, Enum):
    """Interior doors connect spaces; exterior doors are building entrances."""

    INTERIOR = "interior"
    EXTERIOR = "exterior"


class OutdoorAreaKind(str, Enum):
    """Presentational site areas outside the building (never walkable)."""

    COURTYARD = "courtyard"
    GARDEN = "garden"
    PLAZA = "plaza"
    PARKING = "parking"
    ROAD = "road"


class Facing(str, Enum):
    """Compass direction an asset faces (north = towards row 0)."""

    NORTH = "north"
    SOUTH = "south"
    EAST = "east"
    WEST = "west"


class CorridorKind(str, Enum):
    """Corridors are either primary arteries or secondary connectors."""

    MAIN = "main"
    SECONDARY = "secondary"


class ObstacleKind(str, Enum):
    """Type of a static obstacle."""

    WALL = "wall"
    DOOR = "door"
    FURNITURE = "furniture"
    MEDICAL_EQUIPMENT = "medical_equipment"
    STORAGE = "storage"


class CellKind(str, Enum):
    """What a single grid cell represents."""

    VOID = "void"
    """Outside any room or corridor (structurally blocked)."""

    ROOM = "room"
    CORRIDOR = "corridor"
    DOOR = "door"
    WALL = "wall"
    OBSTACLE = "obstacle"


class Severity(str, Enum):
    """Severity of a validation issue."""

    ERROR = "error"
    WARNING = "warning"


BLOCKING_OBSTACLE_KINDS: frozenset[ObstacleKind] = frozenset(
    {
        ObstacleKind.WALL,
        ObstacleKind.FURNITURE,
        ObstacleKind.MEDICAL_EQUIPMENT,
        ObstacleKind.STORAGE,
    }
)
"""Obstacle kinds that make their cells non-walkable. Doors stay walkable."""

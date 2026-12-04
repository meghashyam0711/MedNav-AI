"""Hospital environment module (Phase 1).

Layering, from the inside out:

``geometry``       value objects for grid rectangles / points
``enums``          closed vocabularies (room types, cell kinds, ...)
``layout_schema``  Pydantic models describing a hospital layout *configuration*
``grid``           the occupancy grid and its cells
``builder``        turns a layout configuration into a :class:`HospitalMap`
``validation``     structural + reachability validation of a configuration
``repository``     loads layout configurations from JSON files
``service``        application service used by the API layer
``schemas``        API response models
``router``         FastAPI endpoints
"""

from app.environment.builder import HospitalMap, build_hospital_map
from app.environment.enums import CellKind, CorridorKind, ObstacleKind, RoomType, Severity
from app.environment.geometry import Point, Rect
from app.environment.grid import GridCell, HospitalGrid
from app.environment.layout_schema import HospitalLayoutConfig
from app.environment.validation import validate_layout

__all__ = [
    "CellKind",
    "CorridorKind",
    "GridCell",
    "HospitalGrid",
    "HospitalLayoutConfig",
    "HospitalMap",
    "ObstacleKind",
    "Point",
    "Rect",
    "RoomType",
    "Severity",
    "build_hospital_map",
    "validate_layout",
]

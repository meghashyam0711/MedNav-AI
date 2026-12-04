"""Application service for the hospital environment.

The service owns the (lazily built, cached) :class:`HospitalMap` instances and
translates them into API response models. The API layer contains no environment
logic of its own.
"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import Settings, get_settings
from app.environment.builder import CELL_LEGEND, HospitalMap, build_hospital_map
from app.environment.layout_schema import HospitalLayoutConfig
from app.environment.repository import InvalidLayoutError, LayoutRepository
from app.environment.schemas import (
    CellResponse,
    ConfigResponse,
    LayoutSummary,
    MapResponse,
    ObstaclesResponse,
    RoomsResponse,
    ValidationReport,
    ValidationRequest,
)
from app.environment.validation import validate_layout


class EnvironmentService:
    """Serves environment data for one or more hospital layouts."""

    def __init__(self, repository: LayoutRepository, settings: Settings) -> None:
        self._repository = repository
        self._settings = settings
        self._maps: dict[str, HospitalMap] = {}

    # ------------------------------------------------------------------ helpers
    @property
    def default_layout_id(self) -> str:
        default = self._settings.default_layout_id
        available = self._repository.list_ids()
        if default in available:
            return default
        return available[0] if available else default

    def resolve_layout_id(self, layout_id: str | None) -> str:
        return layout_id or self.default_layout_id

    def get_config(self, layout_id: str | None = None) -> HospitalLayoutConfig:
        return self._repository.get(self.resolve_layout_id(layout_id))

    def get_hospital_map(self, layout_id: str | None = None) -> HospitalMap:
        """Return the built map for ``layout_id``, validating it on first use."""

        resolved = self.resolve_layout_id(layout_id)
        cached = self._maps.get(resolved)
        if cached is not None:
            return cached

        config = self._repository.get(resolved)
        report = validate_layout(config)
        if not report.valid:
            raise InvalidLayoutError(
                resolved,
                f"{report.error_count} validation error(s)",
                details=[issue.model_dump(mode="json") for issue in report.issues],
            )
        hospital_map = build_hospital_map(config)
        self._maps[resolved] = hospital_map
        return hospital_map

    def invalidate_cache(self) -> None:
        self._maps.clear()
        self._repository.reload()

    # ---------------------------------------------------------------- responses
    def get_map_response(self, layout_id: str | None = None) -> MapResponse:
        hospital_map = self.get_hospital_map(layout_id)
        config = hospital_map.config
        return MapResponse(
            layout_id=config.id,
            layout_name=config.name,
            description=config.description,
            version=config.version,
            grid=hospital_map.grid_info(),
            legend=CELL_LEGEND,
            rows=hospital_map.grid.encode_rows(),
            rooms=hospital_map.rooms,
            corridors=hospital_map.corridors,
            obstacles=hospital_map.obstacles,
            stats=hospital_map.stats(),
            outdoor_areas=list(config.outdoor_areas),
            architecture=config.architecture,
        )

    def get_rooms_response(self, layout_id: str | None = None) -> RoomsResponse:
        hospital_map = self.get_hospital_map(layout_id)
        return RoomsResponse(
            layout_id=hospital_map.layout_id,
            count=len(hospital_map.rooms),
            rooms=hospital_map.rooms,
        )

    def get_obstacles_response(
        self, layout_id: str | None = None, *, include_derived: bool = True
    ) -> ObstaclesResponse:
        hospital_map = self.get_hospital_map(layout_id)
        obstacles = [
            obstacle
            for obstacle in hospital_map.obstacles
            if include_derived or obstacle.source == "config"
        ]
        return ObstaclesResponse(
            layout_id=hospital_map.layout_id,
            count=len(obstacles),
            obstacles=obstacles,
        )

    def get_config_response(self, layout_id: str | None = None) -> ConfigResponse:
        hospital_map = self.get_hospital_map(layout_id)
        return ConfigResponse(
            layout_id=hospital_map.layout_id,
            default_layout_id=self.default_layout_id,
            available_layouts=self.list_layouts(),
            grid=hospital_map.grid_info(),
            config=hospital_map.config,
        )

    def get_cell_response(self, x: int, y: int, layout_id: str | None = None) -> CellResponse:
        hospital_map = self.get_hospital_map(layout_id)
        return CellResponse(
            layout_id=hospital_map.layout_id,
            cell=hospital_map.grid.to_grid_cell(x, y),
        )

    def list_layouts(self) -> list[LayoutSummary]:
        default_id = self.default_layout_id
        return [
            LayoutSummary(
                id=config.id,
                name=config.name,
                description=config.description,
                version=config.version,
                width=config.grid.width,
                height=config.grid.height,
                cell_size_m=config.grid.cell_size_m,
                room_count=len(config.rooms),
                is_default=config.id == default_id,
            )
            for config in self._repository.list_configs()
        ]

    # --------------------------------------------------------------- validation
    def validate(self, request: ValidationRequest) -> ValidationReport:
        config = (
            request.config
            if request.config is not None
            else self._repository.get(request.layout_id or "")
        )
        return validate_layout(config)


@lru_cache(maxsize=1)
def get_environment_service() -> EnvironmentService:
    """FastAPI dependency returning the process-wide environment service."""

    settings = get_settings()
    return EnvironmentService(LayoutRepository(settings.layout_dir), settings)

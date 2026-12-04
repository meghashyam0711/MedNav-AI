"""FastAPI endpoints exposing the hospital environment."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.environment.grid import CoordinateOutOfBoundsError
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
from app.environment.service import EnvironmentService, get_environment_service

router = APIRouter(prefix="/environment", tags=["environment"])

ServiceDep = Annotated[EnvironmentService, Depends(get_environment_service)]
LayoutQuery = Annotated[
    str | None,
    Query(
        description="Layout identifier; defaults to the configured default layout.",
        examples=["standard_hospital"],
    ),
]


@router.get(
    "/map",
    response_model=MapResponse,
    summary="Full environment snapshot (grid, rooms, corridors, obstacles, stats)",
)
def get_map(service: ServiceDep, layout: LayoutQuery = None) -> MapResponse:
    return service.get_map_response(layout)


@router.get("/rooms", response_model=RoomsResponse, summary="All rooms of a layout")
def get_rooms(service: ServiceDep, layout: LayoutQuery = None) -> RoomsResponse:
    return service.get_rooms_response(layout)


@router.get(
    "/obstacles",
    response_model=ObstaclesResponse,
    summary="Static obstacles, including walls and doors derived from room footprints",
)
def get_obstacles(
    service: ServiceDep,
    layout: LayoutQuery = None,
    include_derived: Annotated[
        bool, Query(description="Include walls/doors derived from room footprints.")
    ] = True,
) -> ObstaclesResponse:
    return service.get_obstacles_response(layout, include_derived=include_derived)


@router.get(
    "/config",
    response_model=ConfigResponse,
    summary="Active layout configuration and catalogue of available layouts",
)
def get_config(service: ServiceDep, layout: LayoutQuery = None) -> ConfigResponse:
    return service.get_config_response(layout)


@router.get("/layouts", response_model=list[LayoutSummary], summary="Available layouts")
def get_layouts(service: ServiceDep) -> list[LayoutSummary]:
    return service.list_layouts()


@router.get(
    "/cell/{x}/{y}",
    response_model=CellResponse,
    summary="Detailed state of one grid cell",
    responses={400: {"description": "Coordinate outside the grid"}},
)
def get_cell(x: int, y: int, service: ServiceDep, layout: LayoutQuery = None) -> CellResponse:
    if x < 0 or y < 0:
        raise CoordinateOutOfBoundsError(x, y, 0, 0)
    return service.get_cell_response(x, y, layout)


@router.post(
    "/validate",
    response_model=ValidationReport,
    summary="Validate a stored layout or an inline layout configuration",
)
def validate_environment(request: ValidationRequest, service: ServiceDep) -> ValidationReport:
    return service.validate(request)

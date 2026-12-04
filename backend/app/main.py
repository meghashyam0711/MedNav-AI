"""FastAPI application entry point for the MedNav AI backend."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.core.config import get_settings
from app.environment.grid import CoordinateOutOfBoundsError
from app.environment.repository import InvalidLayoutError, LayoutNotFoundError
from app.analytics.router import router as analytics_router
from app.environment.router import router as environment_router
from app.navigation.service import NavigationError
from app.simulation.engine import SimulationError
from app.simulation.router import router as simulation_router
from app.simulation.router import ws_router as simulation_ws_router
from app.simulation.runtime import get_simulation_runtime
from app.vision.router import router as vision_router

logger = logging.getLogger("mednav")

DESCRIPTION = """
Backend for **MedNav AI**, a software-only autonomous hospital delivery robot.

* Phase 1 – configurable grid-based hospital environment with validation.
* Phase 3 – clearance-aware A* navigation, real-time simulation of the robot,
  pedestrians, simulated ground-truth perception and human-aware safety,
  streamed over a WebSocket (`/ws/simulation`).
"""


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    runtime = None
    if settings.simulation_autostart:
        try:
            runtime = get_simulation_runtime()
            await runtime.start()
        except (LayoutNotFoundError, InvalidLayoutError) as exc:  # pragma: no cover - config issue
            logger.warning("Simulation not started: %s", exc)
            runtime = None
    try:
        yield
    finally:
        if runtime is not None:
            await runtime.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description=DESCRIPTION,
        version=__version__,
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(environment_router, prefix=settings.api_prefix)
    app.include_router(simulation_router, prefix=settings.api_prefix)
    app.include_router(vision_router, prefix=settings.api_prefix)
    app.include_router(analytics_router, prefix=settings.api_prefix)
    app.include_router(simulation_ws_router)

    @app.exception_handler(SimulationError)
    async def _simulation_error(_: Request, exc: SimulationError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"error": exc.code, "message": exc.message})

    @app.exception_handler(NavigationError)
    async def _navigation_error(_: Request, exc: NavigationError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"error": exc.code, "message": exc.message})

    @app.get("/api/health", tags=["system"], summary="Liveness probe")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name, "version": __version__}

    @app.exception_handler(LayoutNotFoundError)
    async def _layout_not_found(_: Request, exc: LayoutNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": "layout_not_found",
                "message": str(exc),
                "layout_id": exc.layout_id,
                "available_layouts": exc.available,
            },
        )

    @app.exception_handler(InvalidLayoutError)
    async def _invalid_layout(_: Request, exc: InvalidLayoutError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "invalid_layout",
                "message": str(exc),
                "layout_id": exc.layout_id,
                "issues": exc.details,
            },
        )

    @app.exception_handler(CoordinateOutOfBoundsError)
    async def _out_of_bounds(_: Request, exc: CoordinateOutOfBoundsError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={
                "error": "coordinate_out_of_bounds",
                "message": str(exc),
                "x": exc.x,
                "y": exc.y,
            },
        )

    return app


app = create_app()

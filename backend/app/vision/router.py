"""REST endpoints for camera-based perception."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.vision.service import get_vision_service

router = APIRouter(prefix="/perception", tags=["perception"])


class GroundTruthBox(BaseModel):
    id: str
    label: str = "person"
    box: list[float] = Field(min_length=4, max_length=4)


class DetectRequest(BaseModel):
    image: str = Field(description="JPEG frame, base64 or data URL")
    ground_truth: list[GroundTruthBox] = Field(default_factory=list)


@router.post("/detect", summary="Run YOLO on one robot-camera frame (+ online precision/recall vs ground truth)")
async def detect(request: DetectRequest) -> dict:
    service = get_vision_service()
    try:
        # inference runs in a worker thread: the simulation loop keeps its 20 Hz
        return await run_in_threadpool(service.detect_b64, request.image, [g.model_dump() for g in request.ground_truth])
    except ImportError as exc:
        raise HTTPException(503, f"Perception dependencies missing: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/stats", summary="Detection precision / recall / latency since the last reset")
async def stats() -> dict:
    return get_vision_service().stats.summary()


@router.post("/stats/reset")
async def reset_stats() -> dict:
    get_vision_service().reset_stats()
    return {"ok": True}

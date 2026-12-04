"""Camera-based perception: YOLOv8 object detection + IoU tracking + online evaluation.

Input frames are rendered by the frontend from the robot's forward camera (the
same 3D scene the user sees). Detection runs in a worker thread so the simulation
loop is never blocked. This module is *separate* from the simulator's ground-truth
perception (``app.simulation.perception``), which the planners keep using; camera
detections are displayed and evaluated against the projected ground truth.

Pretrained COCO weights (yolov8n.pt) are used as-is: COCO has ``person``, ``chair``,
``bed``, ``couch``... but no ``wheelchair`` or ``trolley`` class, so those cannot be
detected without fine-tuning on labelled data (not available in this project).
"""

from __future__ import annotations

import base64
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "yolov8n.pt"
RELEVANT = {"person", "chair", "bed", "couch", "bench", "dining table", "potted plant", "suitcase", "tv", "laptop"}


def iou(a: list[float], b: list[float]) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Track:
    track_id: int
    label: str
    box: list[float]
    misses: int = 0
    hits: int = 1


@dataclass
class IoUTracker:
    """Greedy IoU association between consecutive frames (same class only)."""

    min_iou: float = 0.3
    max_misses: int = 3
    tracks: list[Track] = field(default_factory=list)
    _next: int = 1

    def update(self, detections: list[dict]) -> list[dict]:
        unmatched = set(range(len(self.tracks)))
        for det in sorted(detections, key=lambda d: -d["confidence"]):
            best, best_iou = None, self.min_iou
            for i in unmatched:
                t = self.tracks[i]
                if t.label == det["label"] and (s := iou(t.box, det["box"])) > best_iou:
                    best, best_iou = i, s
            if best is None:
                self.tracks.append(Track(self._next, det["label"], det["box"]))
                det["track_id"] = self._next
                self._next += 1
            else:
                t = self.tracks[best]
                t.box, t.misses, t.hits = det["box"], 0, t.hits + 1
                det["track_id"] = t.track_id
                unmatched.discard(best)
        for i in unmatched:
            self.tracks[i].misses += 1
        self.tracks = [t for t in self.tracks if t.misses <= self.max_misses]
        return detections


@dataclass
class DetectionStats:
    frames: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    latencies_ms: deque = field(default_factory=lambda: deque(maxlen=500))
    ious: deque = field(default_factory=lambda: deque(maxlen=2000))

    def add(self, persons: list[dict], truth: list[dict], latency_ms: float) -> None:
        self.frames += 1
        self.latencies_ms.append(latency_ms)
        used: set[int] = set()
        for det in sorted(persons, key=lambda d: -d["confidence"]):
            best, best_iou = None, 0.5
            for j, gt in enumerate(truth):
                if j not in used and (s := iou(det["box"], gt["box"])) >= best_iou:
                    best, best_iou = j, s
            if best is None:
                self.fp += 1
            else:
                used.add(best)
                self.tp += 1
                self.ious.append(best_iou)
        self.fn += len(truth) - len(used)

    def summary(self) -> dict:
        lat = sorted(self.latencies_ms)
        return {
            "frames": self.frames, "true_positives": self.tp, "false_positives": self.fp, "false_negatives": self.fn,
            "precision": round(self.tp / (self.tp + self.fp), 3) if self.tp + self.fp else None,
            "recall": round(self.tp / (self.tp + self.fn), 3) if self.tp + self.fn else None,
            "mean_iou": round(sum(self.ious) / len(self.ious), 3) if self.ious else None,
            "latency_ms_mean": round(sum(lat) / len(lat), 1) if lat else None,
            "latency_ms_p95": round(lat[int(0.95 * (len(lat) - 1))], 1) if lat else None,
            "iou_threshold": 0.5, "class": "person",
        }


class VisionService:
    def __init__(self, conf: float = 0.35) -> None:
        self.conf = conf
        self._model = None
        self._lock = threading.Lock()
        self.tracker = IoUTracker()
        self.stats = DetectionStats()
        self.device = "cpu"
        self.error: str | None = None

    def _load(self):
        if self._model is None:
            import torch
            from ultralytics import YOLO

            MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
            self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
            self._model = YOLO(str(MODEL_PATH))  # downloads the official yolov8n.pt on first use
        return self._model

    def detect(self, jpeg: bytes, ground_truth: list[dict]) -> dict:
        import cv2
        import numpy as np

        with self._lock:  # one inference at a time; frames arriving meanwhile wait (client drops)
            model = self._load()
            image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("could not decode the JPEG frame")
            image = cv2.GaussianBlur(image, (3, 3), 0)  # light denoise of the rendered frame
            started = time.perf_counter()
            result = model.predict(image, conf=self.conf, device=self.device, verbose=False, imgsz=640)[0]
            latency = (time.perf_counter() - started) * 1000
            names = result.names
            detections = []
            for box, cls, score in zip(result.boxes.xyxy.tolist(), result.boxes.cls.tolist(), result.boxes.conf.tolist()):
                label = names[int(cls)]
                detections.append({"label": label, "confidence": round(float(score), 3),
                                   "box": [round(v, 1) for v in box], "relevant": label in RELEVANT})
            detections = self.tracker.update(detections)
            self.stats.add([d for d in detections if d["label"] == "person"], ground_truth, latency)
            return {"model": "yolov8n (COCO, pretrained)", "device": self.device, "latency_ms": round(latency, 1),
                    "width": int(image.shape[1]), "height": int(image.shape[0]), "detections": detections}

    def detect_b64(self, image_b64: str, ground_truth: list[dict]) -> dict:
        if "," in image_b64[:64]:
            image_b64 = image_b64.split(",", 1)[1]
        return self.detect(base64.b64decode(image_b64), ground_truth)

    def reset_stats(self) -> None:
        self.stats = DetectionStats()


_service: VisionService | None = None


def get_vision_service() -> VisionService:
    global _service
    if _service is None:
        _service = VisionService()
    return _service

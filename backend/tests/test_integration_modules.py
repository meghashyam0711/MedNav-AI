"""PID tracking, camera-detection tracking/evaluation, analytics and report export."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from app.navigation.local.base import LocalGoal, LocalScene, RobotLimits, RobotState
from app.navigation.local.pid import PIDTracker
from app.vision.service import DetectionStats, IoUTracker, iou

LIMITS = RobotLimits(radius=0.35, max_speed=1.1, accel=0.8, decel=1.2, max_angular=1.6)


def _goal(path):
    return LocalGoal(carrot=path[1], goal=path[-1], distance_to_goal=math.dist(path[0], path[-1]), path=path)


def test_pid_steers_back_to_the_line() -> None:
    pid = PIDTracker()
    path = [(0.0, 0.0), (10.0, 0.0)]
    # robot 0.5 m to the +y side (south) of an eastbound segment, heading east
    left = pid.compute(RobotState(1.0, 0.5, 0.0, 1.0, 0.0), LIMITS, _goal(path), LocalScene(clearance=lambda x, y: 2.0), 0.05)
    assert left.omega < 0 and left.v > 0  # turn back towards y = 0 (negative heading = north)
    pid.reset()
    right = pid.compute(RobotState(1.0, -0.5, 0.0, 1.0, 0.0), LIMITS, _goal(path), LocalScene(clearance=lambda x, y: 2.0), 0.05)
    assert right.omega > 0


def test_pid_converges_in_closed_loop() -> None:
    pid = PIDTracker()
    x, y, th, v = 0.0, 0.8, 0.3, 0.0
    path = [(0.0, 0.0), (30.0, 0.0)]
    for _ in range(400):
        cmd = pid.compute(RobotState(x, y, th, v, 0.0), LIMITS, LocalGoal((x + 1.5, 0.0), path[-1], 30 - x, path),
                          LocalScene(clearance=lambda a, b: 2.0), 0.05)
        v = cmd.v
        th += cmd.omega * 0.05
        x += v * math.cos(th) * 0.05
        y += v * math.sin(th) * 0.05
    assert abs(y) < 0.1 and x > 8.0


def test_pid_rotates_in_place_for_large_heading_error() -> None:
    cmd = PIDTracker().compute(RobotState(0, 0, math.pi, 0, 0), LIMITS, _goal([(0.0, 0.0), (5.0, 0.0)]),
                               LocalScene(clearance=lambda x, y: 2.0), 0.05)
    assert cmd.v == 0.0 and abs(cmd.omega) > 0


def test_iou_and_tracker_keep_identities() -> None:
    assert iou([0, 0, 10, 10], [0, 0, 10, 10]) == pytest.approx(1.0)
    assert iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    tracker = IoUTracker()
    a = tracker.update([{"label": "person", "confidence": 0.9, "box": [10, 10, 50, 120]}])
    b = tracker.update([{"label": "person", "confidence": 0.8, "box": [14, 10, 54, 121]},
                        {"label": "person", "confidence": 0.7, "box": [200, 10, 240, 120]}])
    assert b[0]["track_id"] == a[0]["track_id"] and b[1]["track_id"] != a[0]["track_id"]


def test_detection_stats_precision_recall() -> None:
    stats = DetectionStats()
    truth = [{"box": [10, 10, 50, 120]}, {"box": [100, 10, 140, 120]}]
    dets = [{"confidence": 0.9, "box": [12, 11, 51, 119]}, {"confidence": 0.6, "box": [300, 10, 340, 120]}]
    stats.add(dets, truth, 12.0)
    s = stats.summary()
    assert (s["true_positives"], s["false_positives"], s["false_negatives"]) == (1, 1, 1)
    assert s["precision"] == 0.5 and s["recall"] == 0.5


def test_analytics_summary_and_reports(client: TestClient) -> None:
    summary = client.get("/api/analytics/summary").json()
    for key in ("deliveries", "decision", "detection", "prediction", "ppo", "benchmark"):
        assert key in summary
    assert summary["deliveries"]["runs"] >= 0
    md = client.get("/api/analytics/report", params={"fmt": "md"})
    assert md.status_code == 200 and md.text.startswith("# MedNav AI evaluation report")
    assert client.get("/api/analytics/report", params={"fmt": "csv"}).status_code == 200
    assert client.get("/api/analytics/report", params={"fmt": "xml"}).status_code == 422


def test_perception_stats_endpoint(client: TestClient) -> None:
    assert client.post("/api/perception/stats/reset").json() == {"ok": True}
    stats = client.get("/api/perception/stats").json()
    assert stats["frames"] == 0 and stats["precision"] is None


def test_pid_planner_selectable_via_api(client: TestClient) -> None:
    client.post("/api/simulation/reset")
    snap = client.put("/api/scenarios/params", json={"local_planner": "pid"}).json()
    assert snap["navigation"]["local_planner"] == "pid"
    client.put("/api/scenarios/params", json={"local_planner": "pure_pursuit"})

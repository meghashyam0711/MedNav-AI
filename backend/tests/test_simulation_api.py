"""REST commands and the WebSocket state stream."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.simulation.runtime import get_simulation_runtime


@pytest.fixture()
def api(client: TestClient) -> TestClient:
    client.post("/api/simulation/reset")
    client.put("/api/simulation/settings", json={"pedestrian_count": 0, "time_scale": 1.0})
    return client


def test_info_and_state(api: TestClient) -> None:
    info = api.get("/api/simulation/info").json()
    assert info["layout_id"] == "general_hospital"
    assert info["home_room_id"] == "pharmacy"
    state = api.get("/api/simulation/state").json()
    assert state["type"] == "snapshot"
    assert state["robot"]["status"] == "idle"
    assert state["perception"]["source"] == "simulated_ground_truth"


def test_destination_confirm_and_drive(api: TestClient) -> None:
    pending = api.post("/api/simulation/destination", json={"room_id": "clinic_4"}).json()
    assert pending["mission"]["status"] == "awaiting_confirmation"
    assert pending["mission"]["destination_name"] == "Clinic 4"
    assert len(pending["mission"]["route"]) >= 2

    started = api.post("/api/simulation/mission/start").json()
    assert started["mission"]["status"] == "executing"
    moved = api.post("/api/simulation/step", params={"steps": 100}).json()
    assert moved["robot"]["odometer_m"] > 1.0
    assert moved["mission"]["remaining_m"] < pending["mission"]["route_length_m"]


def test_restricted_destination_is_refused(api: TestClient) -> None:
    response = api.post("/api/simulation/destination", json={"room_id": "mri"})
    assert response.status_code == 403
    assert response.json()["error"] == "restricted_area"


def test_unknown_destination_and_invalid_commands(api: TestClient) -> None:
    assert api.post("/api/simulation/destination", json={"room_id": "nowhere"}).status_code == 404
    assert api.post("/api/simulation/mission/start").status_code == 409
    assert api.post("/api/simulation/mission/pause").status_code == 409


def test_settings_update(api: TestClient) -> None:
    state = api.put("/api/simulation/settings", json={"pedestrian_count": 6, "time_scale": 2.0}).json()
    assert len(state["pedestrians"]) == 6
    assert state["time_scale"] == 2.0
    assert api.put("/api/simulation/settings", json={"time_scale": 100}).status_code == 422


def test_navigation_plan_endpoint(api: TestClient) -> None:
    home = api.get("/api/simulation/info").json()["home"]
    plan = api.post(
        "/api/navigation/plan",
        json={"layout": "general_hospital", "start": home, "goal_room_id": "stay_room_1"},
    ).json()
    assert plan["agent"] == "robot"
    assert plan["length_m"] > 40
    assert plan["waypoints"][0] == pytest.approx(home, abs=0.01) or len(plan["waypoints"]) > 2
    refused = api.post(
        "/api/navigation/plan", json={"layout": "general_hospital", "start": home, "goal_room_id": "xray"}
    )
    assert refused.status_code == 403


def test_websocket_streams_live_snapshots() -> None:
    with TestClient(create_app()) as live:  # lifespan starts the 20 Hz loop
        with live.websocket_connect("/ws/simulation") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            assert hello["info"]["layout_id"] == "general_hospital"
            first = ws.receive_json()
            ticks = [first["tick"]]
            for _ in range(5):
                ticks.append(ws.receive_json()["tick"])
            assert ticks[-1] > ticks[0]  # the simulation advances in real time
            assert {"robot", "pedestrians", "mission", "safety", "perception"} <= set(first)
    assert not get_simulation_runtime().active  # loop stopped on shutdown


# ------------------------------------------------------------------ decision API
def test_decision_endpoints(api: TestClient) -> None:
    status = api.get("/api/decision/status").json()
    assert status["strategy"] in ("fuzzy", "weighted") and status["priority"] == "normal"
    api.post("/api/simulation/destination", json={"room_id": "clinic_4", "auto_start": True, "priority": "high"})
    snap = api.post("/api/simulation/step", params={"steps": 40}).json()
    assert snap["decision"]["priority"] == "high" and snap["decision"]["latest"] is not None
    risk = api.get("/api/decision/risk").json()
    assert 0.0 <= risk["score"] <= 1.0 and risk["level"] in ("LOW", "MODERATE", "HIGH", "CRITICAL")
    action = api.get("/api/decision/action").json()
    assert action["action"] and action["navigation"]["speed_factor"] >= 0
    history = api.get("/api/decision/history", params={"limit": 5}).json()
    assert history["recent"] and "counts" in history
    assert "recent" in api.get("/api/decision/safety-events").json()


def test_delivery_queue_and_config(api: TestClient) -> None:
    api.post("/api/decision/deliveries", json={"room_id": "clinic_4", "priority": "normal"})
    api.post("/api/decision/deliveries", json={"room_id": "clinic_3", "priority": "emergency"})
    queue = api.get("/api/decision/deliveries").json()
    assert queue["all"] and (queue["active"] or queue["queue"])
    assert api.put("/api/decision/config", json={"moderate": 0.8, "high": 0.5}).status_code == 422
    ok = api.put("/api/decision/config", json={"strategy": "weighted", "moderate": 0.3, "high": 0.55,
                                               "critical": 0.75}).json()
    assert ok["strategy"] == "weighted"
    api.put("/api/decision/config", json={"strategy": "fuzzy"})

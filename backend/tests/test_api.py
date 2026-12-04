"""Integration tests for the environment HTTP API."""

from __future__ import annotations

from tests.conftest import layout_dict

API = "/api/environment"


def test_health_endpoint(client) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_get_map_returns_grid_rooms_and_stats(client) -> None:
    response = client.get(f"{API}/map")
    assert response.status_code == 200
    payload = response.json()

    assert payload["layout_id"] == "standard_hospital"
    assert payload["grid"]["width"] == 80
    assert payload["grid"]["height"] == 60
    assert payload["grid"]["origin"] == "top-left"
    assert len(payload["rows"]) == 60
    assert all(len(row) == 80 for row in payload["rows"])
    assert len(payload["rooms"]) == 16
    assert len(payload["corridors"]) == 4
    assert payload["obstacles"]
    assert payload["stats"]["walkable_cells"] > 0
    assert payload["stats"]["reachable_cells"] == payload["stats"]["walkable_cells"]


def test_map_rows_only_use_declared_legend_characters(client) -> None:
    payload = client.get(f"{API}/map").json()
    legend = set(payload["legend"])
    used = {char for row in payload["rows"] for char in row}
    assert used <= legend
    assert payload["legend"]["R"] == {
        "kind": "room",
        "walkable": True,
        "label": "Room floor",
    }


def test_map_can_be_requested_for_another_layout(client) -> None:
    payload = client.get(f"{API}/map", params={"layout": "small_clinic"}).json()
    assert payload["layout_id"] == "small_clinic"
    assert payload["grid"]["width"] == 40
    assert len(payload["rows"]) == 30


def test_unknown_layout_returns_404_with_alternatives(client) -> None:
    response = client.get(f"{API}/map", params={"layout": "mars_base"})
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "layout_not_found"
    assert "standard_hospital" in body["available_layouts"]


def test_get_rooms(client) -> None:
    payload = client.get(f"{API}/rooms").json()
    assert payload["count"] == len(payload["rooms"]) == 16
    room = next(room for room in payload["rooms"] if room["id"] == "ed_main")
    assert room["name"] == "Emergency Department"
    assert room["type"] == "emergency"
    assert room["bounds"]["width"] > 0
    assert room["doors"]
    assert room["access_point"] is not None
    assert room["area_m2"] > 0


def test_get_obstacles_with_and_without_derived_entries(client) -> None:
    full = client.get(f"{API}/obstacles").json()
    config_only = client.get(f"{API}/obstacles", params={"include_derived": False}).json()

    assert full["count"] > config_only["count"]
    assert {obstacle["source"] for obstacle in config_only["obstacles"]} == {"config"}
    assert {obstacle["source"] for obstacle in full["obstacles"]} == {"config", "derived"}
    walls = [obstacle for obstacle in full["obstacles"] if obstacle["type"] == "wall"]
    doors = [obstacle for obstacle in full["obstacles"] if obstacle["type"] == "door"]
    assert walls and all(obstacle["blocking"] for obstacle in walls)
    assert doors and not any(obstacle["blocking"] for obstacle in doors)


def test_get_config_exposes_layout_catalogue(client) -> None:
    payload = client.get(f"{API}/config").json()
    assert payload["layout_id"] == "standard_hospital"
    assert payload["default_layout_id"] == "standard_hospital"
    assert {layout["id"] for layout in payload["available_layouts"]} == {
        "small_clinic",
        "standard_hospital",
        "large_hospital",
        "general_hospital",
    }
    assert payload["config"]["grid"]["cell_size_m"] == 0.5
    assert payload["config"]["rooms"][0]["doors"]


def test_get_layouts(client) -> None:
    payload = client.get(f"{API}/layouts").json()
    assert len(payload) == 4
    default = [layout for layout in payload if layout["is_default"]]
    assert len(default) == 1
    assert default[0]["id"] == "standard_hospital"


def test_get_cell_returns_full_cell_state(client) -> None:
    corridor = client.get(f"{API}/cell/0/30").json()["cell"]
    assert corridor["kind"] == "corridor"
    assert corridor["walkable"] is True
    assert corridor["blocked"] is False
    assert corridor["corridor_id"] == "corr_main_h"
    assert corridor["world_x_m"] == 0.25

    wall = client.get(f"{API}/cell/0/0").json()["cell"]
    assert wall["walkable"] is False
    assert wall["room_id"] == "ed_main"


def test_get_cell_rejects_out_of_bounds_coordinates(client) -> None:
    response = client.get(f"{API}/cell/500/500")
    assert response.status_code == 400
    assert response.json()["error"] == "coordinate_out_of_bounds"


def test_validate_stored_layout(client) -> None:
    response = client.post(f"{API}/validate", json={"layout_id": "standard_hospital"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["valid"] is True
    assert payload["error_count"] == 0
    assert payload["stats"]["room_count"] == 16


def test_validate_inline_configuration_reports_issues(client) -> None:
    broken = layout_dict()
    broken["rooms"][1]["bounds"] = {"x": 4, "y": 4, "width": 8, "height": 8}

    response = client.post(f"{API}/validate", json={"config": broken})
    assert response.status_code == 200
    payload = response.json()
    assert payload["valid"] is False
    assert payload["error_count"] >= 1
    codes = {issue["code"] for issue in payload["issues"]}
    assert "ROOM_OVERLAP" in codes
    issue = next(issue for issue in payload["issues"] if issue["code"] == "ROOM_OVERLAP")
    assert issue["severity"] == "error"
    assert issue["entity_id"] == "room_a"
    assert issue["location"] == {"x": 4, "y": 4}


def test_validate_requires_exactly_one_source(client) -> None:
    assert client.post(f"{API}/validate", json={}).status_code == 422
    assert (
        client.post(
            f"{API}/validate", json={"layout_id": "standard_hospital", "config": layout_dict()}
        ).status_code
        == 422
    )


def test_validate_rejects_schema_violations(client) -> None:
    broken = layout_dict()
    broken["grid"]["width"] = -5
    response = client.post(f"{API}/validate", json={"config": broken})
    assert response.status_code == 422


def test_openapi_documents_environment_endpoints(client) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path in (
        f"{API}/map",
        f"{API}/rooms",
        f"{API}/obstacles",
        f"{API}/config",
        f"{API}/validate",
    ):
        assert path in paths

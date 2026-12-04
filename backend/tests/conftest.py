"""Shared test fixtures and synthetic layout helpers."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.environment.layout_schema import HospitalLayoutConfig
from app.environment.repository import LayoutRepository
from app.environment.service import EnvironmentService
from app.main import create_app

# A deliberately tiny but fully valid hospital:
#   - one horizontal corridor on rows 9..10
#   - room_a above it (door on its bottom wall), room_b below it (door on its top wall)
BASE_LAYOUT: dict[str, Any] = {
    "id": "unit_test_layout",
    "name": "Unit Test Hospital",
    "description": "Synthetic layout used by the test-suite.",
    "version": "1.0",
    "grid": {"width": 20, "height": 20, "cell_size_m": 0.5},
    "corridors": [
        {
            "id": "corr_main",
            "name": "Main Corridor",
            "kind": "main",
            "bounds": {"x": 0, "y": 9, "width": 20, "height": 2},
        }
    ],
    "rooms": [
        {
            "id": "room_a",
            "name": "Pharmacy",
            "type": "pharmacy",
            "bounds": {"x": 1, "y": 1, "width": 8, "height": 8},
            "doors": [{"id": "room_a_door", "bounds": {"x": 4, "y": 8, "width": 2, "height": 1}}],
        },
        {
            "id": "room_b",
            "name": "Patient Ward A",
            "type": "ward",
            "bounds": {"x": 1, "y": 11, "width": 8, "height": 8},
            "doors": [{"id": "room_b_door", "bounds": {"x": 4, "y": 11, "width": 2, "height": 1}}],
        },
    ],
    "obstacles": [
        {
            "id": "obs_bed",
            "name": "Patient Bed",
            "type": "furniture",
            "bounds": {"x": 2, "y": 2, "width": 3, "height": 2},
            "room_id": "room_a",
        }
    ],
}


def layout_dict(**overrides: Any) -> dict[str, Any]:
    """A deep copy of :data:`BASE_LAYOUT` with top-level keys replaced."""

    data = copy.deepcopy(BASE_LAYOUT)
    data.update(copy.deepcopy(overrides))
    return data


def make_layout(**overrides: Any) -> HospitalLayoutConfig:
    return HospitalLayoutConfig.model_validate(layout_dict(**overrides))


@pytest.fixture()
def base_layout() -> HospitalLayoutConfig:
    return make_layout()


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture()
def repository(settings) -> LayoutRepository:
    return LayoutRepository(settings.layout_dir)


@pytest.fixture()
def service(repository, settings) -> EnvironmentService:
    return EnvironmentService(repository, settings)


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(create_app())

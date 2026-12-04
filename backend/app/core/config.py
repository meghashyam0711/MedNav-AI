"""Application settings.

Configuration is read from environment variables so that deployment concerns
stay out of the business logic. All environment variables are optional and have
sensible development defaults.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

BACKEND_ROOT: Path = Path(__file__).resolve().parents[2]
"""Absolute path of the ``backend/`` directory."""


def _env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value if value is not None and value.strip() != "" else default


def _split_csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    app_name: str = "MedNav AI Backend"
    api_prefix: str = "/api"
    layout_dir: Path = field(
        default_factory=lambda: Path(
            _env_str("MEDNAV_LAYOUT_DIR", str(BACKEND_ROOT / "app" / "config" / "layouts"))
        )
    )
    default_layout_id: str = field(
        default_factory=lambda: _env_str("MEDNAV_DEFAULT_LAYOUT", "standard_hospital")
    )
    simulation_layout_id: str = field(
        default_factory=lambda: _env_str("MEDNAV_SIMULATION_LAYOUT", "general_hospital")
    )
    simulation_pedestrians: int = field(
        default_factory=lambda: int(_env_str("MEDNAV_SIMULATION_PEDESTRIANS", "16"))
    )
    simulation_seed: int = field(
        default_factory=lambda: int(_env_str("MEDNAV_SIMULATION_SEED", "7"))
    )
    simulation_autostart: bool = field(
        default_factory=lambda: _env_str("MEDNAV_SIMULATION_AUTOSTART", "1") not in ("0", "false", "no")
    )
    decision_db_path: str = field(
        default_factory=lambda: _env_str("MEDNAV_DB_PATH", str(BACKEND_ROOT / "data" / "mednav.db"))
    )
    decision_strategy: str = field(default_factory=lambda: _env_str("MEDNAV_DECISION_STRATEGY", "fuzzy"))
    predictor: str = field(default_factory=lambda: _env_str("MEDNAV_PREDICTOR", "cv"))
    local_planner: str = field(default_factory=lambda: _env_str("MEDNAV_LOCAL_PLANNER", "pure_pursuit"))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            _split_csv(
                _env_str(
                    "MEDNAV_CORS_ORIGINS",
                    "http://localhost:3000,http://127.0.0.1:3000",
                )
            )
        )
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""

    return Settings()

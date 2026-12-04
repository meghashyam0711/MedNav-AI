"""Loads hospital layout configurations from JSON files.

Layout files live in ``app/config/layouts/*.json`` (configurable through the
``MEDNAV_LAYOUT_DIR`` environment variable). Configuration is therefore fully
separated from the environment logic: adding a hospital means adding a file.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from app.environment.layout_schema import HospitalLayoutConfig


class LayoutNotFoundError(LookupError):
    """Raised when a layout id is unknown."""

    def __init__(self, layout_id: str, available: list[str]) -> None:
        super().__init__(
            f"Unknown hospital layout '{layout_id}'. Available layouts: "
            f"{', '.join(available) if available else 'none'}"
        )
        self.layout_id = layout_id
        self.available = available


class InvalidLayoutError(ValueError):
    """Raised when a layout file exists but cannot be used."""

    def __init__(self, layout_id: str, reason: str, details: object | None = None) -> None:
        super().__init__(f"Layout '{layout_id}' is invalid: {reason}")
        self.layout_id = layout_id
        self.reason = reason
        self.details = details


class LayoutRepository:
    """Reads and caches layout configurations from disk."""

    def __init__(self, layout_dir: Path) -> None:
        self._layout_dir = Path(layout_dir)
        self._configs: dict[str, HospitalLayoutConfig] = {}
        self._load_errors: dict[str, str] = {}
        self._loaded = False

    # ------------------------------------------------------------------ loading
    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self.reload()

    def reload(self) -> None:
        """Re-read every layout file from disk."""

        self._configs = {}
        self._load_errors = {}
        if self._layout_dir.is_dir():
            for path in sorted(self._layout_dir.glob("*.json")):
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    config = HospitalLayoutConfig.model_validate(raw)
                except json.JSONDecodeError as exc:
                    self._load_errors[path.stem] = f"malformed JSON ({exc})"
                    continue
                except ValidationError as exc:
                    self._load_errors[path.stem] = f"schema violation ({exc.error_count()} issues)"
                    continue
                self._configs[config.id] = config
        self._loaded = True

    # ------------------------------------------------------------------ queries
    @property
    def layout_dir(self) -> Path:
        return self._layout_dir

    @property
    def load_errors(self) -> dict[str, str]:
        self._ensure_loaded()
        return dict(self._load_errors)

    def list_ids(self) -> list[str]:
        self._ensure_loaded()
        return sorted(self._configs)

    def list_configs(self) -> list[HospitalLayoutConfig]:
        self._ensure_loaded()
        return [self._configs[layout_id] for layout_id in self.list_ids()]

    def get(self, layout_id: str) -> HospitalLayoutConfig:
        self._ensure_loaded()
        if layout_id in self._configs:
            return self._configs[layout_id]
        if layout_id in self._load_errors:
            raise InvalidLayoutError(layout_id, self._load_errors[layout_id])
        raise LayoutNotFoundError(layout_id, self.list_ids())

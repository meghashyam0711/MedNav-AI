"""Exports a real `/api/environment/map` payload as a frontend test fixture.

The frontend contract tests decode this file, so it must be regenerated whenever
the map response schema changes::

    python tools/export_map_fixture.py            # small_clinic (default)
    python tools/export_map_fixture.py standard_hospital
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.core.config import BACKEND_ROOT, get_settings
from app.environment.repository import LayoutRepository
from app.environment.service import EnvironmentService

FIXTURE_DIR = BACKEND_ROOT.parent / "frontend" / "tests" / "fixtures"


def main(layout_id: str = "small_clinic") -> None:
    settings = get_settings()
    service = EnvironmentService(LayoutRepository(settings.layout_dir), settings)
    payload = service.get_map_response(layout_id).model_dump(mode="json")

    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    target: Path = FIXTURE_DIR / f"{layout_id}_map.json"
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {target} ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "small_clinic")

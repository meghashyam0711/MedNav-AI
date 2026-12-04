"""Grid geometry value objects.

Coordinate system
-----------------
* The grid origin ``(0, 0)`` is the **top-left** cell.
* ``x`` grows to the right (column index), ``y`` grows downwards (row index).
* All coordinates are non-negative integers addressing a *cell*, never a point
  between cells.
* World/metric coordinates are derived from the grid with
  :meth:`app.environment.grid.HospitalGrid.cell_center_world`.
"""

from __future__ import annotations

from typing import Iterator

from pydantic import BaseModel, ConfigDict, Field


class Point(BaseModel):
    """A single grid cell coordinate."""

    model_config = ConfigDict(frozen=True)

    x: int = Field(ge=0, description="Column index, 0 = leftmost column")
    y: int = Field(ge=0, description="Row index, 0 = topmost row")

    def as_tuple(self) -> tuple[int, int]:
        return self.x, self.y


class Rect(BaseModel):
    """An axis-aligned rectangle of grid cells.

    ``x``/``y`` address the top-left cell; ``width``/``height`` are measured in
    cells and are always at least 1. The rectangle therefore covers the inclusive
    cell range ``[x, max_x] x [y, max_y]``.
    """

    model_config = ConfigDict(frozen=True)

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(ge=1)
    height: int = Field(ge=1)

    # ------------------------------------------------------------------ bounds
    @property
    def max_x(self) -> int:
        return self.x + self.width - 1

    @property
    def max_y(self) -> int:
        return self.y + self.height - 1

    @property
    def area(self) -> int:
        return self.width * self.height

    # ----------------------------------------------------------------- queries
    def contains_point(self, x: int, y: int) -> bool:
        return self.x <= x <= self.max_x and self.y <= y <= self.max_y

    def contains_rect(self, other: "Rect") -> bool:
        return (
            self.x <= other.x
            and self.y <= other.y
            and other.max_x <= self.max_x
            and other.max_y <= self.max_y
        )

    def intersects(self, other: "Rect") -> bool:
        return not (
            other.x > self.max_x
            or other.max_x < self.x
            or other.y > self.max_y
            or other.max_y < self.y
        )

    def intersection(self, other: "Rect") -> "Rect | None":
        if not self.intersects(other):
            return None
        x0 = max(self.x, other.x)
        y0 = max(self.y, other.y)
        x1 = min(self.max_x, other.max_x)
        y1 = min(self.max_y, other.max_y)
        return Rect(x=x0, y=y0, width=x1 - x0 + 1, height=y1 - y0 + 1)

    # ------------------------------------------------------------- derivations
    def interior(self) -> "Rect | None":
        """The rectangle inset by one cell (``None`` when it would be empty).

        Room footprints include their surrounding wall, so the interior is the
        walkable part of a room.
        """

        if self.width <= 2 or self.height <= 2:
            return None
        return Rect(x=self.x + 1, y=self.y + 1, width=self.width - 2, height=self.height - 2)

    def expanded(self, margin: int) -> "Rect":
        """Grow the rectangle by ``margin`` cells on every side (clamped at 0)."""

        x = max(0, self.x - margin)
        y = max(0, self.y - margin)
        return Rect(
            x=x,
            y=y,
            width=self.max_x + margin - x + 1,
            height=self.max_y + margin - y + 1,
        )

    def center(self) -> Point:
        return Point(x=self.x + self.width // 2, y=self.y + self.height // 2)

    # ----------------------------------------------------------- cell iterators
    def cells(self) -> Iterator[tuple[int, int]]:
        for y in range(self.y, self.max_y + 1):
            for x in range(self.x, self.max_x + 1):
                yield x, y

    def perimeter_cells(self) -> Iterator[tuple[int, int]]:
        for x in range(self.x, self.max_x + 1):
            yield x, self.y
            if self.height > 1:
                yield x, self.max_y
        for y in range(self.y + 1, self.max_y):
            yield self.x, y
            if self.width > 1:
                yield self.max_x, y

    def is_perimeter_cell(self, x: int, y: int) -> bool:
        if not self.contains_point(x, y):
            return False
        return x in (self.x, self.max_x) or y in (self.y, self.max_y)

    def is_corner_cell(self, x: int, y: int) -> bool:
        return x in (self.x, self.max_x) and y in (self.y, self.max_y)

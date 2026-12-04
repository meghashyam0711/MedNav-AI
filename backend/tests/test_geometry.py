"""Unit tests for grid geometry value objects."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.environment.geometry import Point, Rect


def test_rect_bounds_and_area() -> None:
    rect = Rect(x=2, y=3, width=4, height=5)
    assert (rect.max_x, rect.max_y) == (5, 7)
    assert rect.area == 20
    assert rect.center() == Point(x=4, y=5)


def test_rect_rejects_invalid_dimensions() -> None:
    with pytest.raises(ValidationError):
        Rect(x=0, y=0, width=0, height=4)
    with pytest.raises(ValidationError):
        Rect(x=-1, y=0, width=4, height=4)


def test_contains_and_intersects() -> None:
    rect = Rect(x=0, y=0, width=10, height=10)
    assert rect.contains_point(0, 0)
    assert rect.contains_point(9, 9)
    assert not rect.contains_point(10, 9)
    assert rect.contains_rect(Rect(x=1, y=1, width=2, height=2))
    assert not rect.contains_rect(Rect(x=8, y=8, width=5, height=5))
    assert rect.intersects(Rect(x=9, y=9, width=3, height=3))
    assert not rect.intersects(Rect(x=10, y=0, width=3, height=3))


def test_intersection() -> None:
    first = Rect(x=0, y=0, width=5, height=5)
    second = Rect(x=3, y=3, width=5, height=5)
    assert first.intersection(second) == Rect(x=3, y=3, width=2, height=2)
    assert first.intersection(Rect(x=20, y=20, width=2, height=2)) is None


def test_interior_excludes_wall_ring() -> None:
    assert Rect(x=0, y=0, width=5, height=4).interior() == Rect(x=1, y=1, width=3, height=2)
    # 2 cells wide => no interior left once the wall ring is removed
    assert Rect(x=0, y=0, width=2, height=9).interior() is None


def test_perimeter_and_corner_detection() -> None:
    rect = Rect(x=0, y=0, width=3, height=3)
    perimeter = set(rect.perimeter_cells())
    assert len(perimeter) == 8
    assert (1, 1) not in perimeter
    assert rect.is_perimeter_cell(0, 1)
    assert not rect.is_perimeter_cell(1, 1)
    assert rect.is_corner_cell(2, 2)
    assert not rect.is_corner_cell(1, 0)


def test_expanded_is_clamped_at_origin() -> None:
    assert Rect(x=0, y=0, width=2, height=2).expanded(2) == Rect(x=0, y=0, width=4, height=4)
    assert Rect(x=5, y=5, width=2, height=2).expanded(1) == Rect(x=4, y=4, width=4, height=4)


def test_cells_enumeration_is_row_major() -> None:
    assert list(Rect(x=0, y=0, width=2, height=2).cells()) == [(0, 0), (1, 0), (0, 1), (1, 1)]

import pytest

from byte_pet.physics import Surface
from byte_pet.world import (
    Ground,
    adjacent_ground,
    ground_at,
    ground_for_work_area,
    ground_span,
    window_y_for,
)

SCREEN = (0, 0, 1920, 1080)


@pytest.mark.parametrize("work_area,expected", [
    ((0, 0, 1920, 1032), Ground(0, 1920, 1032)),     # bottom taskbar, 48 px
    ((0, 48, 1920, 1032), Ground(0, 1920, 1080)),    # top taskbar -> screen bottom
    ((60, 0, 1860, 1080), Ground(60, 1920, 1080)),   # left taskbar
    ((0, 0, 1860, 1080), Ground(0, 1860, 1080)),     # right taskbar
    ((0, 0, 1920, 1080), Ground(0, 1920, 1080)),     # auto-hide
    ((1920, -200, 2560, 1400), Ground(1920, 4480, 1200)),  # secondary monitor, offset
])
def test_ground_for_work_area(work_area, expected):
    assert ground_for_work_area(*work_area) == expected


@pytest.mark.parametrize("scale,expected", [(1.0, 1032 - 66), (1.5, 1032 - 99), (2.0, 1032 - 132)])
def test_window_y_puts_feet_on_ground(scale, expected):
    assert window_y_for(1032, 66, scale) == expected


# -- multi-monitor ground selection ----------------------------------------------------
# Two 1920-wide monitors side by side at the same height, and one stacked above the left one.
LEFT = Surface(0, 1920, 1080)
RIGHT = Surface(1920, 3840, 1080)
TALL = Surface(0, 1920, 700)          # a shorter screen above LEFT (same x-range)


def test_ground_at_picks_the_screen_under_the_column():
    assert ground_at([LEFT, RIGHT], 2500) == RIGHT
    assert ground_at([LEFT, RIGHT], 100) == LEFT


def test_ground_at_dead_zone_uses_nearest_not_primary():
    # x is past both screens (a gap / offset layout): nearest real ground, never a fallback.
    assert ground_at([LEFT, RIGHT], 5000) == RIGHT
    assert ground_at([LEFT, RIGHT], -500) == LEFT


def test_ground_at_stacked_picks_ground_at_or_below_the_feet():
    # Feet near the top screen fall to the upper floor; feet lower fall to the bottom floor.
    assert ground_at([TALL, LEFT], 100, y=200) == TALL
    assert ground_at([TALL, LEFT], 100, y=900) == LEFT
    # No y: topmost ground at the column.
    assert ground_at([TALL, LEFT], 100) == TALL


def test_ground_at_empty():
    assert ground_at([], 100) is None


def test_adjacent_ground_steps_onto_contiguous_neighbour():
    assert adjacent_ground([LEFT, RIGHT], LEFT, direction=1) == RIGHT
    assert adjacent_ground([LEFT, RIGHT], RIGHT, direction=-1) == LEFT


def test_adjacent_ground_none_at_outer_edges():
    assert adjacent_ground([LEFT, RIGHT], LEFT, direction=-1) is None
    assert adjacent_ground([LEFT, RIGHT], RIGHT, direction=1) is None


def test_adjacent_ground_rejects_big_gap_or_height_step():
    far = Surface(1960, 3880, 1080)                 # 40 px gap: not contiguous
    assert adjacent_ground([LEFT, far], LEFT, direction=1) is None
    step = Surface(1920, 3840, 1080 + 200)          # contiguous but a 200 px drop
    assert adjacent_ground([LEFT, step], LEFT, direction=1) is None


def test_ground_span_merges_contiguous_same_height_monitors():
    # Two abutting monitors at the same height read as one continuous floor, from either column.
    assert ground_span([LEFT, RIGHT], 100, 1080) == (0.0, 3840.0)
    assert ground_span([LEFT, RIGHT], 2500, 1080) == (0.0, 3840.0)


def test_ground_span_single_when_not_contiguous_or_different_height():
    far = Surface(1960, 3880, 1080)                 # 40 px gap: own span only
    assert ground_span([LEFT, far], 100, 1080) == (0.0, 1920.0)
    step = Surface(1920, 3840, 1280)                # contiguous but a 200 px drop: not merged
    assert ground_span([LEFT, step], 100, 1080) == (0.0, 1920.0)


def test_ground_span_three_in_a_row():
    third = Surface(3840, 5760, 1080)
    assert ground_span([LEFT, RIGHT, third], 100, 1080) == (0.0, 5760.0)


def test_ground_span_empty():
    assert ground_span([], 100, 1080) == (100, 100)



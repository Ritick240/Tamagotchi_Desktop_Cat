import pytest

from byte_pet.world import Ground, ground_for_work_area, window_y_for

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



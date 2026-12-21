from byte_pet.physics import Surface
from byte_pet.world import (Ground, ScreenMap, is_usable, phys_to_logical, subtract_intervals,
                            visible_top_segments)


def test_subtract_intervals():
    assert subtract_intervals(0, 100, []) == [(0, 100)]
    assert subtract_intervals(0, 100, [(20, 40)]) == [(0, 20), (40, 100)]
    assert subtract_intervals(0, 100, [(-10, 30), (70, 200)]) == [(30, 70)]
    assert subtract_intervals(0, 100, [(-10, 200)]) == []
    assert subtract_intervals(0, 100, [(100, 200)]) == [(0, 100)]


def test_top_window_fully_visible():
    wins = [(1, 100, 100, 500, 400)]
    assert visible_top_segments(wins) == [(1, 100.0, 500.0, 100)]


def test_lower_window_title_bar_cut_by_window_above():
    # window 1 (on top) covers x 200..300 across window 2's title row y=150
    wins = [(1, 200, 50, 300, 400), (2, 100, 150, 600, 500)]
    segs = visible_top_segments(wins)
    assert (2, 100.0, 200.0, 150) in segs and (2, 300.0, 600.0, 150) in segs
    assert len([s for s in segs if s[0] == 2]) == 2


def test_window_above_not_covering_title_row_does_not_cut():
    wins = [(1, 200, 300, 300, 400), (2, 100, 150, 600, 500)]   # window 1 starts below y=150
    assert (2, 100.0, 600.0, 150) in visible_top_segments(wins)


def test_fully_covered_and_tiny_windows_skipped():
    wins = [(1, 0, 0, 1000, 1000), (2, 100, 150, 600, 500), (3, 10, 10, 30, 20)]
    segs = visible_top_segments(wins)
    assert all(s[0] == 1 for s in segs)


def test_phys_to_logical_mixed_dpi():
    screens = [ScreenMap(0, 0, 1920, 1080, 1.0), ScreenMap(1920, 0, 1280, 720, 2.0)]
    assert phys_to_logical(100, 200, screens) == (100, 200)
    # second monitor: native 2560x1440 starting at x=1920
    assert phys_to_logical(1920 + 200, 400, screens) == (1920 + 100, 200)
    assert phys_to_logical(-50, -50, screens) == (-50, -50)


def test_is_usable():
    grounds = [(Ground(0, 1920, 1032), 0), (Ground(1920, 3840, 1032), 0)]
    assert is_usable(Surface(100, 900, 300, 1), grounds, 66)
    assert not is_usable(Surface(100, 900, 0, 1), grounds, 66)      # maximized: no headroom
    assert not is_usable(Surface(100, 900, 40, 1), grounds, 66)
    assert not is_usable(Surface(100, 900, 1040, 1), grounds, 66)   # behind the taskbar
    assert is_usable(Surface(2000, 2600, 500, 1), grounds, 66)      # second monitor
    assert not is_usable(Surface(5000, 5600, 500, 1), grounds, 66)  # off every screen

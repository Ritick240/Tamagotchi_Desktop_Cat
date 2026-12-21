import pytest

from byte_pet.cursor_sense import (CURIOUS_S, LINGER_S, NEAR_PX, STARTLE_COOLDOWN_S, CursorSense,
                                   look_pose)


@pytest.mark.parametrize("dx,dy,pose", [
    (0, 0, "center"), (5, -5, "center"), (100, 0, "e"), (100, -100, "ne"), (0, -100, "n"),
    (-100, -100, "nw"), (-100, 0, "w"), (-100, 100, "sw"), (0, 100, "s"), (100, 100, "se"),
    (100, -30, "e"), (100, -50, "ne"),
])
def test_look_pose(dx, dy, pose):
    assert look_pose(dx, dy) == pose


def test_near_then_curious_once_then_looking():
    c = CursorSense()
    t = 0.0
    c.update(t, 1000, 1000, 0, 0)
    assert not c.view.near
    while t < LINGER_S - 0.1:
        t += 1 / 30
        c.update(t, 60, -60, 0, 0)
    assert c.view.near and not c.view.linger and c.view.pose == "ne"
    t = LINGER_S + 0.05
    c.update(t, 60, -60, 0, 0)
    assert c.view.linger
    t = LINGER_S + CURIOUS_S + 0.1
    c.update(t, 60, -60, 0, 0)
    assert c.view.near and not c.view.linger         # curious once; back to looking
    c.update(t + 1, 2000, 0, 0, 0)                   # leaves...
    c.update(t + 2, 50, 0, 0, 0)                     # ...comes back: curious again later
    c.update(t + 2 + LINGER_S + 0.01, 50, 0, 0, 0)
    assert c.view.linger


def test_fast_pass_startles_slow_pass_does_not_and_cooldown():
    c = CursorSense()
    t = 0.0
    for x in range(-300, 301, 10):                   # 10 px per 1/60 s = 600 px/s: slow
        t += 1 / 60
        assert not c.update(t, x, 20, 0, 0)
    hits = []
    for x in range(-400, 401, 60):                   # 60 px per 1/60 s = 3600 px/s
        t += 1 / 60
        if c.update(t, x, 20, 0, 0):
            hits.append(x)
    assert len(hits) == 1 and abs(hits[0]) <= 80
    t += 1.0
    for x in range(-400, 401, 60):                   # within the cooldown: no second jump
        t += 1 / 60
        assert not c.update(t, x, 20, 0, 0)
    t += STARTLE_COOLDOWN_S
    assert any(c.update(t + i / 60, x, 20, 0, 0) for i, x in enumerate(range(-400, 401, 60)))


def test_fast_far_away_is_fine():
    c = CursorSense()
    assert not any(c.update(i / 60, -2000 + i * 80, 300, 0, 0) for i in range(50))


def test_click_next_to_byte_startles_but_not_on_him():
    c = CursorSense()
    assert not c.update(0.0, 30, 0, 0, 0, button_down=False)
    assert not c.update(0.1, 30, 0, 0, 0, button_down=True, over_byte=True)   # clicked Byte
    assert not c.update(0.2, 30, 0, 0, 0, button_down=False)
    assert not c.update(0.3, 100, 0, 0, 0, button_down=True)                  # too far
    assert not c.update(0.4, 30, 0, 0, 0, button_down=True)                   # held, not a click
    c.update(0.5, 30, 0, 0, 0, button_down=False)
    assert c.update(0.6, 30, 0, 0, 0, button_down=True)


def test_toggles():
    c = CursorSense()
    c.update(0, 50, 0, 0, 0, look=False)
    assert not c.view.near
    assert not any(c.update(i / 60, -400 + i * 60, 0, 0, 0, startle=False) for i in range(15))
    assert NEAR_PX >= 100

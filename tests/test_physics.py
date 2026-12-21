import pytest

from byte_pet import physics
from byte_pet.physics import Body, Bounds, Mode, Surface

BOUNDS = Bounds(0, 0, 1920, 1080)
GROUND = Surface(0, 1920, 1032)
HALF_W, HEIGHT = 32.0, 66.0


def fall(body: Body, surfaces, seconds=3.0, dt=1 / 30):
    t = 0.0
    while t < seconds:
        hit = physics.step_airborne(body, dt, surfaces, BOUNDS, HALF_W, HEIGHT)
        if hit is not None:
            return hit, t
        t += dt
    return None, t


def test_falls_and_lands_on_ground():
    b = Body(500, 200, mode=Mode.AIRBORNE)
    hit, t = fall(b, [GROUND])
    assert hit == GROUND and b.mode == Mode.GROUNDED and b.y == 1032 and b.vy == 0
    assert 0.5 < t < 1.2   # ~0.8 s for 830 px under 2600 px/s^2


def test_lands_on_window_top_before_ground():
    win = Surface(400, 900, 600, hwnd=42)
    b = Body(500, 100, mode=Mode.AIRBORNE)
    hit, _ = fall(b, [GROUND, win])
    assert hit == win and b.surface == win and b.y == 600


def test_misses_window_when_not_above_it():
    win = Surface(400, 900, 600, hwnd=42)
    b = Body(1000, 100, mode=Mode.AIRBORNE)
    hit, _ = fall(b, [GROUND, win])
    assert hit == GROUND


def test_fast_fall_does_not_tunnel_through_thin_surface():
    win = Surface(0, 1920, 500, hwnd=1)
    b = Body(500, 480, vy=2600, mode=Mode.AIRBORNE)
    hit = physics.step_airborne(b, 0.05, [win, GROUND], BOUNDS, HALF_W, HEIGHT)
    assert hit == win


def test_rising_body_does_not_land():
    win = Surface(0, 1920, 500, hwnd=1)
    b = Body(500, 510, vy=-800, mode=Mode.AIRBORNE)
    assert physics.step_airborne(b, 1 / 30, [win], BOUNDS, HALF_W, HEIGHT) is None


def test_hop_lands_back_on_same_surface():
    win = Surface(400, 900, 600, hwnd=42)
    b = Body(500, 600, surface=win)
    physics.take_off(b, 0, -physics.HOP_SPEED, hopping=True)
    assert b.hopping
    hit, t = fall(b, [GROUND, win])
    assert hit == win and not b.hopping and t < 0.6


def test_wall_bounce_and_ceiling():
    b = Body(40, 500, vx=-2000, vy=-3000, mode=Mode.AIRBORNE)
    physics.step_airborne(b, 0.05, [GROUND], BOUNDS, HALF_W, HEIGHT)
    assert b.x == HALF_W and b.vx > 0
    b = Body(500, 80, vy=-2000, mode=Mode.AIRBORNE)
    physics.step_airborne(b, 0.05, [GROUND], BOUNDS, HALF_W, HEIGHT)
    assert b.y == HEIGHT and b.vy >= 0


def test_safety_net_below_desktop():
    b = Body(500, 1070, vy=2600, mode=Mode.AIRBORNE)
    hit = physics.step_airborne(b, 0.05, [Surface(1920, 3840, 1032)], BOUNDS, HALF_W, HEIGHT)
    assert hit is not None and b.mode == Mode.GROUNDED


def test_walk_clamps_to_screen_and_window_edges():
    b = Body(40, 1032, surface=GROUND)
    assert physics.walk(b, -100, HALF_W) == (True, False) and b.x == HALF_W
    b = Body(1900, 1032, surface=GROUND)
    assert physics.walk(b, 100, HALF_W) == (False, True) and b.x == 1920 - HALF_W
    win = Surface(400, 900, 600, hwnd=7)
    b = Body(890, 600, surface=win)
    assert physics.walk(b, 50, HALF_W) == (False, True) and b.x == 900   # centre may reach a window edge
    b = Body(899, 600, surface=win)
    physics.walk(b, 50, HALF_W, Bounds(0, 0, 910, 1080))
    assert b.x == 910 - HALF_W


def test_throw_velocity():
    samples = [(0.00, 100, 100), (0.90, 100, 100), (0.95, 150, 80), (1.00, 200, 60)]
    vx, vy = physics.throw_velocity(samples, now=1.0)
    assert vx == pytest.approx(1000) and vy == pytest.approx(-400)
    assert physics.throw_velocity(samples[:1], now=1.0) == (0.0, 0.0)
    assert physics.throw_velocity(samples, now=5.0) == (0.0, 0.0)   # stale: just dropped
    fast = [(0.95, 0, 0), (1.0, 1000, 0)]
    vx, vy = physics.throw_velocity(fast, now=1.0)
    assert vx == pytest.approx(physics.MAX_THROW_SPEED)


def test_squash_factors():
    assert physics.squash_factors(0.0, 100) == (1.0, 1.0)      # gentle landing: no squash
    fx, fy = physics.squash_factors(0.0, 2000)
    assert fx > 1.1 and fy < 0.85
    assert fx <= 1.16  # stays inside the sprite's transparent margins
    assert physics.squash_factors(1.0, 2000) == (1.0, 1.0)

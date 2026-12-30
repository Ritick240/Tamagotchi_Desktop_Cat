import random

from byte_pet.play import (BAT_RANGE_PX, CATCH_EVERY, POUNCE_RANGE_PX, ToyPlay, YarnPlay)


def test_runs_toward_a_far_toy():
    p = ToyPlay()
    step = p.step(POUNCE_RANGE_PX + 200, 0.0)
    assert step.anim == "run" and step.speed_factor > 1.0 and not step.pounced


def _run_to_next_pounce(p, t, dx=40.0):
    """Hold the toy close and still, stepping time forward until a pounce lands; return it."""
    while t < 100.0:
        step = p.step(dx, t)
        if step.pounced:
            return step, t
        t += 0.05
    raise AssertionError("no pounce landed")


def test_close_and_still_leads_to_stalk_then_pounce():
    p = ToyPlay()
    # a near, motionless toy: the pet crouches first...
    assert p.step(40.0, 0.0).anim == "stalk"
    assert p.step(40.0, 0.3).anim == "stalk"
    # ...then eventually leaps
    saw_pounce = any(p.step(40.0, 0.5 + i * 0.05).anim == "pounce" for i in range(40))
    assert saw_pounce


def test_every_third_pounce_is_a_catch():
    p = ToyPlay()
    t = 0.0
    results = []
    for _ in range(CATCH_EVERY * 2):           # two full cycles
        step, t = _run_to_next_pounce(p, t)
        results.append(step.caught)
        t += 0.05
    # misses then a catch, repeating: only every CATCH_EVERY-th landing counts
    assert results == [False] * (CATCH_EVERY - 1) + [True] \
                       + [False] * (CATCH_EVERY - 1) + [True]


def test_a_moving_toy_keeps_the_pet_chasing_not_pouncing():
    p = ToyPlay()
    # the toy jumps around within range every tick: never "still" long enough to pounce
    pounced = False
    for i in range(60):
        dx = 40.0 if i % 2 else -40.0          # flips each tick -> always "moving"
        pounced = pounced or p.step(dx, i * 0.05).pounced
    assert not pounced


def test_reset_clears_the_session():
    p = ToyPlay()
    _run_to_next_pounce(p, 0.0)
    p.reset()
    assert p.step(POUNCE_RANGE_PX + 200, 0.0).anim == "run"   # back to chasing from scratch


def _step_into_pounce(p):
    """Advance a near, still toy until a pounce is airborne (mid-leap, not landed); return now."""
    t = 0.0
    while t < 100.0:
        step = p.step(40.0, t)
        if step.anim == "pounce" and not step.pounced:
            return t
        t += 0.05
    raise AssertionError("never reached an airborne pounce")


def test_far_toy_runs_across_without_pouncing():
    p = ToyPlay()
    step = p.step(40.0, 0.0, far=True)   # close in x, but the dot is on another monitor
    assert step.anim == "run" and step.speed_factor > 1.0 and not step.pounced


def test_far_mid_pounce_finishes_the_leap_instead_of_aborting():
    p = ToyPlay()
    t = _step_into_pounce(p)
    # the pet's centre overshoots a nearby seam mid-leap, so far flips true for a frame: the leap
    # must keep going (not snap to "run") and the landing/catch must still fire.
    assert p.step(40.0, t + 0.05, far=True).anim == "pounce"
    landed = any(p.step(40.0, t + i * 0.05, far=True).pounced for i in range(1, 60))
    assert landed


def test_far_preserves_progress_toward_the_next_catch():
    p = ToyPlay()
    t = 0.0
    for _ in range(CATCH_EVERY - 1):     # land the misses that precede a scheduled catch
        step, t = _run_to_next_pounce(p, t)
        assert not step.caught
        t += 0.05
    p.step(40.0, t, far=True)            # dot flicks to another monitor for a frame
    t += 0.05
    step, t = _run_to_next_pounce(p, t)  # counter survived, so the next landing is still the catch
    assert step.caught


# -- yarn ball ---------------------------------------------------------------------------------
class _Rng:
    """A random.Random stand-in with scripted .random() / .uniform() for deterministic tests."""
    def __init__(self, randoms): self._r = list(randoms)
    def random(self): return self._r.pop(0)
    def uniform(self, a, b): return (a + b) / 2


def _run_to_next_swat(p, t, dx):
    while t < 100.0:
        step = p.step(dx, t)
        if step.swatted:
            return step, t
        t += 0.05
    raise AssertionError("no swat landed")


def test_yarn_runs_to_a_far_ball():
    p = YarnPlay(random.Random(0))
    step = p.step(BAT_RANGE_PX + 200, 0.0)
    assert step.anim == "run" and step.speed_factor > 1.0 and not step.swatted


def test_yarn_swats_a_near_ball_and_knocks_it_away():
    p = YarnPlay(_Rng([0.9]))            # 0.9 >= CUDDLE_CHANCE -> a plain swat, no hug
    step, t = _run_to_next_swat(p, 0.0, dx=20.0)
    assert step.anim == "bat" and step.swatted and not step.carrying


def test_yarn_sometimes_hugs_the_ball():
    p = YarnPlay(_Rng([0.0]))            # 0.0 < CUDDLE_CHANCE -> a hug
    step, t = _run_to_next_swat(p, 0.0, dx=20.0)
    assert step.swatted and step.carrying and step.anim == "play_yarn"
    # stays hugging (play_yarn, no movement) for a few seconds
    assert p.step(20.0, t + 0.1).anim == "play_yarn"
    assert p.step(20.0, t + 0.1).speed_factor == 0.0


def test_yarn_reset_clears_the_session():
    p = YarnPlay(_Rng([0.9]))
    _run_to_next_swat(p, 0.0, dx=20.0)
    p.reset()
    assert p.step(BAT_RANGE_PX + 200, 0.0).anim == "run"

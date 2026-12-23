from byte_pet.play import CATCH_EVERY, POUNCE_RANGE_PX, ToyPlay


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

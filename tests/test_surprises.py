"""Surprises, Pixie, ghost mode and watch mode, driven with Qt but no real clock waits."""
import random
import time
from dataclasses import replace

import pytest

from byte_pet.friend_window import GREET_S, OFFSCREEN_PX, STOP_GAP_PX, FriendVisit
from byte_pet.surprises import RandomTimer
from pet_helpers import make_pet


class _Bridge:
    def __init__(self):
        self.notes = []

    def say_note(self, text, seconds):
        self.notes.append(text)


def _setup(tmp_path):
    from byte_pet.settings import Settings
    from byte_pet.surprises import Surprises

    pet = make_pet(tmp_path, seed=1)
    bridge = _Bridge()
    return pet, Surprises(pet, bridge, Settings(), lambda: 1.0), bridge


# -- pure parts -----------------------------------------------------------------------------
def test_random_timer():
    t = RandomTimer((10, 20), (100, 200), now=0.0, rng=random.Random(3))
    assert 10 <= t.next_at <= 20 and not t.due(9.9) and t.due(20)
    t.postpone(20, 300)
    assert t.next_at == 320
    t.done(400)
    assert 500 <= t.next_at <= 600


@pytest.mark.parametrize("byte_x,from_left", [(300, True), (1600, False)])
def test_friend_visit_path(byte_x, from_left):
    v = FriendVisit(0, 1920, byte_x, start=0.0)
    d = 1 if from_left else -1
    assert v.start_x == (-OFFSCREEN_PX if from_left else 1920 + OFFSCREEN_PX)
    t, phases = 0.0, []
    while v.phase != "gone" and t < 200:
        t += 0.05
        st = v.step(t)
        if not phases or phases[-1][0] != st.phase:
            phases.append((st.phase, t, st.x, st.facing))
    names = [p[0] for p in phases]
    assert names == ["in", "greet", "out", "gone"]
    _, t_greet, x_greet, facing = phases[1]
    assert x_greet == byte_x - d * STOP_GAP_PX and facing == -d        # stops beside Byte, faces him
    assert phases[2][1] - t_greet == pytest.approx(GREET_S, abs=0.06)
    assert phases[2][3] == d                                          # leaves the other way


def test_friend_visit_follows_byte_and_can_leave_early():
    v = FriendVisit(0, 1920, 500, start=0.0)
    v.step(0.05, byte_x=200)
    assert v.stop_x == 200 - STOP_GAP_PX
    v.leave(0.1)
    assert v.step(0.15).phase == "out"


# -- with Qt ----------------------------------------------------------------------------------
def test_friend_visit_flow(qapp, tmp_path):
    pet, sur, _ = _setup(tmp_path)
    w = pet.window
    w.place_on_ground()
    w.show()
    qapp.processEvents()
    pet.needs.happiness = 50
    assert sur.friend_visit()
    assert sur.friend.isVisible() and w.surprise_inputs["friend_visit"] == "wait"
    assert not sur.friend_visit()                       # only one Pixie at a time
    sur._friend_phase("greet")
    assert w.surprise_inputs["friend_visit"] == "greet" and pet.needs.happiness >= 64
    out = w.brain.update(w._make_inputs(False, False), time.monotonic())
    assert out.anim == "greet"
    sur._friend_phase("out")
    assert "friend_visit" not in w.surprise_inputs
    w.hide()                                            # hiding Byte sends Pixie home
    assert not sur.friend.isVisible() and not sur.friend.active
    sur.friend.stop()


def test_mood_and_reset_leave_the_friend_visit_alone(qapp, tmp_path):
    pet, sur, _ = _setup(tmp_path)
    sur._set_visit("wait")
    pet.needs.happiness = 5
    pet.refresh_mood()
    pet.reset()
    assert pet.window.surprise_inputs == {"friend_visit": "wait"}


def test_ghost_only_in_pet_can_die_mode_and_revive(qapp, tmp_path):
    from byte_pet.needs import GHOST_AFTER_S
    from PySide6.QtWidgets import QMenu
    pet, sur, _ = _setup(tmp_path)
    n = pet.needs
    n.hunger = n.happiness = 0
    n.neglected_since = time.time() - GHOST_AFTER_S - 1
    sur.settings = replace(sur.settings, pet_can_die=False)
    sur._check_ghost()
    assert not n.ghost                                  # default: he just stays sad
    sur.settings = replace(sur.settings, pet_can_die=True)
    sur._check_ghost()
    assert n.ghost and pet.window.is_ghost
    out = pet.window.brain.update(pet.window._make_inputs(False, False), time.monotonic())
    assert out.anim == "ghost"
    menu = QMenu()
    pet.fill_menu(menu)
    assert [a.text() for a in menu.actions()] == [f"Revive {pet.name}", "Stats…"]
    pet.revive()
    assert not n.ghost and not pet.window.is_ghost and n.hunger == pytest.approx(30)


def test_coffee_break_and_timer(qapp, tmp_path, monkeypatch):
    pet, sur, bridge = _setup(tmp_path)
    sur.coffee_break()
    out = pet.window.brain.update(pet.window._make_inputs(False, False), time.monotonic())
    assert out.anim == "coffee" and bridge.notes == ["Coffee break? ☕"]
    sur.set_timer(5)
    assert sur._user_timer.isActive()
    sur._timer_done()
    out = pet.window.brain.update(pet.window._make_inputs(False, False), time.monotonic() + 0.1)
    assert out.anim == "dance" and bridge.notes[-1].startswith("Time's up")
    sur.cancel_timer()
    assert not sur._user_timer.isActive()


def test_watch_mode_shrinks_fades_and_returns(qapp, tmp_path):
    from byte_pet.settings import Settings
    from dataclasses import replace
    pet, _, _ = _setup(tmp_path)
    w = pet.window
    w.apply_settings(replace(Settings(), scale=2.0))
    w.place_on_ground()
    x0, size0 = w.body.x, w.size()
    w.set_watch_mode(True)
    assert w.sheet.scale == 1.0 and w.windowOpacity() == pytest.approx(0.6, abs=0.01)
    assert w.size().width() == size0.width() // 2 and w.body.x > x0
    w.set_watch_mode(False)
    assert w.sheet.scale == 2.0 and w.windowOpacity() == 1.0 and w.body.x == pytest.approx(x0)


def test_look_frame_follows_the_cursor_pose(qapp, tmp_path):
    pet, _, _ = _setup(tmp_path)
    w = pet.window
    w._anim_name = "look"
    look = w.sheet["look"]
    for pose in ("center", "nw", "se"):
        w.cursor.view.pose = pose
        w._update_frame(time.monotonic())
        assert w._frame_index == look.order.index(pose)


def test_a_ghost_cant_be_picked_up_hops_or_talks_and_floats(qapp, tmp_path):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from byte_pet.physics import Mode
    pet, sur, _ = _setup(tmp_path)
    w = pet.window
    w.place_on_ground()
    w.show()
    qapp.processEvents()
    y_alive = w.y()
    sur.make_ghost()
    assert w.is_ghost
    w.hop()
    assert w.body.mode == Mode.GROUNDED                     # no hops
    centre = QPointF(w.width() / 2, w.height() * 0.6)
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, centre, w.mapToGlobal(centre),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    w.mousePressEvent(ev)
    assert not ev.isAccepted() and w._press_global is None   # can't be grabbed
    w._apply_position()
    assert w.y() < y_alive - 3                              # floats above the ground
    pet.revive()
    w._apply_position()
    assert w.y() == y_alive


def test_becoming_a_ghost_while_held_drops_him(qapp, tmp_path):
    from byte_pet.physics import Mode
    pet, sur, _ = _setup(tmp_path)
    w = pet.window
    w.place_on_ground()
    w._start_drag()
    assert w.body.mode == Mode.HELD
    sur.make_ghost()
    assert w.body.mode != Mode.HELD and w._press_global is None
    out = w.brain.update(w._make_inputs(False, False), time.monotonic())
    assert out.anim == "ghost"


def test_switching_character_swaps_sprites_and_names(qapp, tmp_path):
    from byte_pet.settings import Settings
    pet, sur, _ = _setup(tmp_path)
    w = pet.window
    assert pet.name == "Miso" and w.settings.friend_name == "Byte"
    miso_idle = w.sheet["idle"].images[0]
    w.apply_settings(replace(Settings(), character="byte"))
    assert pet.name == "Byte" and w.settings.friend_name == "Pixie"
    assert w.windowTitle() == "Byte" and w.sheet["idle"].images[0] != miso_idle
    sur.settings = w.settings
    sur.make_ghost()
    assert pet.notifier.last[0].startswith("Byte became a ghost")
    from PySide6.QtWidgets import QMenu
    menu = QMenu()
    pet.fill_menu(menu)
    assert menu.actions()[0].text() == "Revive Byte"

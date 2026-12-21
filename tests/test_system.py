"""Phase 5 Windows / Qt pieces: full-screen geometry, autostart registry, sounds, live settings."""
import wave
import winreg

import pytest

from byte_pet import autostart
from byte_pet.sounds import NAMES, Sounds
from byte_pet.world import covers_monitor, is_fullscreen_window
from pet_helpers import make_pet

MON = (0, 0, 1920, 1080)


@pytest.mark.parametrize("rect,covers", [
    ((0, 0, 1920, 1080), True),
    ((-8, -8, 1928, 1088), True),       # borderless with overhang
    ((0, 0, 1920, 1032), False),        # maximized above a taskbar
    ((100, 100, 800, 600), False),
    ((1920, 0, 3840, 1080), False),     # the other monitor
])
def test_covers_monitor(rect, covers):
    assert covers_monitor(rect, MON) is covers


def test_maximized_window_with_title_bar_is_not_fullscreen():
    # with an auto-hiding taskbar a maximized window covers the monitor too
    assert not is_fullscreen_window((-8, -8, 1928, 1088), MON, maximized_with_caption=True)
    assert is_fullscreen_window((0, 0, 1920, 1080), MON, maximized_with_caption=False)


def test_launch_command(tmp_path):
    scripts = tmp_path / "venv" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "python.exe").touch()
    (scripts / "pythonw.exe").touch()
    cmd = autostart.launch_command(str(scripts / "python.exe"), frozen=False, project_root=tmp_path)
    assert cmd == f'"{scripts / "pythonw.exe"}" "{tmp_path / "run_byte.pyw"}"'
    assert autostart.launch_command(r"C:\Apps\ByteBuddy.exe", frozen=True) == r'"C:\Apps\ByteBuddy.exe"'


def test_launcher_exists():
    root = autostart.Path(autostart.__file__).resolve().parent.parent
    assert (root / autostart.LAUNCHER).is_file()


def test_autostart_registry_round_trip():
    key = r"Software\ByteBuddyTests\Run"      # a throwaway key, never the real Run key
    try:
        assert not autostart.is_enabled(key)
        autostart.set_enabled(True, '"x.exe"', key_path=key)
        assert autostart.is_enabled(key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            assert winreg.QueryValueEx(k, autostart.VALUE_NAME)[0] == '"x.exe"'
        autostart.set_enabled(False, key_path=key)
        assert not autostart.is_enabled(key)
        autostart.set_enabled(False, key_path=key)     # removing twice is fine
    finally:
        for sub in (key, r"Software\ByteBuddyTests"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
            except OSError:
                pass


def test_sound_files_are_short_wavs():
    s = Sounds()
    for name in NAMES:
        with wave.open(str(s.path(name))) as w:
            assert w.getnchannels() == 1 and w.getsampwidth() == 2
            assert w.getnframes() / w.getframerate() < 0.5


def test_sounds_muted_by_default_and_in_dnd(monkeypatch):
    played = []
    monkeypatch.setattr("byte_pet.sounds.winsound.PlaySound", lambda *a: played.append(a))
    s = Sounds()
    assert not s.play("boop") and played == []
    s.enabled = True
    s.muted = True
    assert not s.play("boop")
    s.muted = False
    assert s.play("boop") and len(played) == 1
    assert not s.play("boop")                 # too soon after the last blip
    assert not s.play("nonsense")


def test_window_applies_settings_live(qapp):
    from dataclasses import replace

    from byte_pet.brain import Brain
    from byte_pet.pet_window import PetWindow
    from byte_pet.settings import Settings
    from byte_pet.world import World

    s = Settings()
    w = PetWindow(s, World(), Brain(s.walk_speed))
    w.place_on_ground()
    feet = w.body.y
    assert (w.width(), w.height()) == (64, 74)
    w.apply_settings(replace(s, scale=2.0, fps_set=60, walk_speed=80.0))
    assert (w.width(), w.height()) == (128, 148)
    assert w.sheet.fps == 60 and w.brain.walk_speed == 80.0
    assert w.body.y == feet and w.y() + w.feet_offset == pytest.approx(feet, abs=1)


def _pet(tmp_path):
    return make_pet(tmp_path)


def test_naps_while_away_and_wakes_when_you_return(qapp, tmp_path):
    pet = _pet(tmp_path)
    pet.needs.energy = 60
    pet.nap()
    assert pet.needs.asleep
    pet.welcome_back()
    assert not pet.needs.asleep


def test_bedtime_you_chose_survives_your_return(qapp, tmp_path):
    pet = _pet(tmp_path)
    pet.toggle_sleep()                 # you put him to bed
    pet.nap()
    pet.welcome_back()
    assert pet.needs.asleep


def test_reset_makes_a_new_baby(qapp, tmp_path):
    pet = _pet(tmp_path)
    pet.needs.born_at -= 10 * 86400
    pet.needs.stage = "adult"
    pet.reset()
    assert pet.needs.stage == "baby" and pet.window.needs is pet.needs
    assert (tmp_path / "state.json").exists()


# -- Phase 6: single instance, logging, status line mode ------------------------------------
def test_single_instance_and_show_signal(tmp_path):
    from byte_pet.single_instance import SingleInstance, instance_names

    first, second = SingleInstance(tmp_path), SingleInstance(tmp_path)
    other = SingleInstance(tmp_path / "elsewhere")
    try:
        assert first.acquire()
        assert not second.acquire()            # same app folder: already running
        assert other.acquire()                 # a different BYTEBUDDY_HOME is independent
        assert not first.show_requested()
        assert second.signal_first()
        assert first.show_requested()
        assert not first.show_requested()      # auto-reset: one request, one show
    finally:
        for i in (first, second, other):
            i.release()
    again = SingleInstance(tmp_path)
    assert again.acquire()                     # released: a new Byte can start
    again.release()
    assert instance_names(tmp_path)[0].startswith("Local\\ByteBuddy-")


def test_second_launch_shows_a_hidden_pet(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("BYTEBUDDY_HOME", str(tmp_path))
    from byte_pet.main import ByteApp
    from byte_pet.settings import Settings

    b = ByteApp(qapp, Settings(port=47790))
    try:
        b.window.place_on_ground()
        b.window.hide()
        b.show_pet()
        assert b.window.isVisible()
    finally:
        b.window.hide()
        b.claude.stop()


def test_logging_writes_file_and_catches_uncaught(tmp_path):
    import logging
    import sys

    from byte_pet.logs import setup_logging

    old_hook, old_handlers = sys.excepthook, logging.getLogger().handlers[:]
    try:
        folder = setup_logging(tmp_path)
        logging.getLogger("byte_pet.test").info("hello log")
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
        for h in logging.getLogger().handlers:
            h.flush()
        text = (folder / "byte.log").read_text(encoding="utf-8")
        assert "hello log" in text and "uncaught exception" in text and "RuntimeError: boom" in text
    finally:
        root = logging.getLogger()
        for h in root.handlers[:]:
            root.removeHandler(h)
            h.close()
        for h in old_handlers:
            root.addHandler(h)
        sys.excepthook = old_hook


def test_log_rotation(tmp_path):
    import logging

    from byte_pet import logs

    root = logging.getLogger()
    old = root.handlers[:]
    try:
        folder = logs.setup_logging(tmp_path)
        fh = next(h for h in root.handlers if isinstance(h, logging.handlers.RotatingFileHandler))
        fh.maxBytes = 2000
        for i in range(200):
            logging.getLogger("rot").info("line %d %s", i, "x" * 50)
        names = sorted(p.name for p in folder.glob("byte.log*"))
        assert "byte.log" in names and "byte.log.1" in names
        assert len(names) <= logs.BACKUPS + 1
    finally:
        for h in root.handlers[:]:
            root.removeHandler(h)
            h.close()
        for h in old:
            root.addHandler(h)


def test_statusline_mode_does_not_load_qt(tmp_path):
    import json as _json
    import subprocess
    import sys

    code = ("import sys; from byte_pet.cli import run; rc = run(['--statusline']); "
            "sys.stderr.write('QT' if any(m.startswith('PySide6') for m in sys.modules) else 'NOQT'); "
            "sys.exit(rc)")
    payload = _json.dumps({"model": {"display_name": "Opus"}, "context_window": {"used_percentage": 7}})
    r = subprocess.run([sys.executable, "-c", code], input=payload.encode(), capture_output=True,
                       cwd=str(autostart.Path(autostart.__file__).resolve().parent.parent),
                       env={**__import__("os").environ, "BYTEBUDDY_HOME": str(tmp_path)}, timeout=20)
    assert r.returncode == 0
    assert r.stdout.decode("utf-8").strip() == "Opus · ctx 7%"
    assert r.stderr.decode().endswith("NOQT")


def test_exe_statusline_command():
    from byte_pet.claude_setup import exe_statusline_command

    assert exe_statusline_command(r"C:\Apps\ByteBuddy\ByteBuddy.exe") == \
        '"C:/Apps/ByteBuddy/ByteBuddy.exe" --statusline'
    assert exe_statusline_command("b.exe", existing="my.sh") == "\"b.exe\" --statusline --chain 'my.sh'"


def test_version_is_numeric_for_the_exe_resource():
    """ByteBuddy.spec turns __version__ into the exe's Windows version (up to 4 numbers)."""
    import re

    from byte_pet import __version__
    assert re.fullmatch(r"\d+(\.\d+){1,3}", __version__)
    assert all(int(n) <= 0xFFFF for n in __version__.split("."))



def test_sad_pet_is_cheered_up_by_feeding_with_a_hop(qapp, tmp_path, monkeypatch):
    pet = _pet(tmp_path)
    pet.needs.happiness, pet.needs.hunger = 10, 40
    pet.refresh_mood()
    assert pet.sad and pet.window.pet_inputs == {"sad": True}
    hops = []
    monkeypatch.setattr("byte_pet.pet.QTimer.singleShot", lambda ms, fn: hops.append(ms))
    pet.feed()
    assert not pet.sad and pet.needs.happiness >= 35
    assert hops and hops[0] > 2000                       # the hop waits for the meal to end


def test_lonely_after_two_hours_and_a_click_clears_it(qapp, tmp_path):
    from byte_pet.needs import LONELY_AFTER_S
    pet = _pet(tmp_path)
    pet.needs.happiness = 80
    pet._last_interaction -= LONELY_AFTER_S + 1
    pet.refresh_mood()
    assert pet.sad
    pet.on_clicked()
    assert not pet.sad


def test_playing_cheers_up_a_sad_pet_and_hops(qapp, tmp_path, monkeypatch):
    pet = _pet(tmp_path)
    pet.needs.happiness, pet.needs.energy = 5, 80
    pet.refresh_mood()
    hops = []
    monkeypatch.setattr(pet.window, "hop", lambda: hops.append(1))
    pet.play()
    assert not pet.sad and hops == [1]


def test_animation_speed_follows_the_brain(qapp):
    import time as _time

    from byte_pet.brain import Brain, BrainOutput
    from byte_pet.pet_window import PetWindow
    from byte_pet.settings import Settings
    from byte_pet.world import World

    w = PetWindow(Settings(), World(), Brain(40))
    w._anim_name = "typing"
    w._out = BrainOutput("typing", 1, 0.0, anim_speed=1.5)
    w._anim_ms = 0.0
    w._next_think = 1e18                                 # keep this output for the test
    w._inputs = w._make_inputs(False, False)
    w._last_tick = _time.monotonic() - 0.1
    w._tick_inner()
    assert 140 <= w._anim_ms <= 200                      # ~0.1 s at 1.5x

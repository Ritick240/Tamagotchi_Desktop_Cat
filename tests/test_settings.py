import json

import pytest

from byte_pet.settings import (Settings, from_args, load_settings, parse_args, read_json,
                               save_settings)


def test_defaults():
    s = Settings()
    s.validate()
    assert (s.fps_set, s.scale, s.walk_speed) == (30, 1.0, 40.0)
    assert s.sounds is False and s.dnd is False and s.dnd_schedule is False
    assert s.dnd_minutes == (22 * 60, 8 * 60)


def test_save_and_load_round_trip(tmp_path):
    p = tmp_path / "settings.json"
    s = Settings(fps_set=60, scale=2.0, walk_speed=55.0, sounds=True, dnd=True,
                 dnd_schedule=True, dnd_start="21:15", dnd_end="07:45", typing_detection=False)
    save_settings(p, s)
    assert json.loads(p.read_text(encoding="utf-8"))["version"] == 1
    assert load_settings(p) == s


def test_missing_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path / "nope.json") == Settings()


def test_invalid_fields_fall_back_individually(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"fps_set": 45, "scale": 2, "walk_speed": "fast", "port": 80,   # port: an old setting, ignored
                             "sounds": "yes", "dnd": True, "dnd_start": "25:00", "dnd_end": "06:30",
                             "unknown": 1}), encoding="utf-8")
    s = load_settings(p)
    assert s.fps_set == 30 and s.walk_speed == 40.0 and s.sounds is False
    assert not hasattr(s, "port")
    assert s.dnd_start == "22:00"
    assert s.scale == 2.0 and isinstance(s.scale, float)   # int 2 accepted as 2.0
    assert s.dnd is True and s.dnd_end == "06:30"


def test_corrupt_file_gives_defaults_and_is_kept(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{oops", encoding="utf-8")
    assert load_settings(p) == Settings()
    assert (tmp_path / "settings.json.corrupt").exists()


def test_command_line_overrides_saved(tmp_path):
    p = tmp_path / "settings.json"
    save_settings(p, Settings(scale=2.0, sounds=True))
    s = load_settings(p, parse_args(["--fps", "60"]))
    assert s.fps_set == 60 and s.scale == 2.0 and s.sounds is True
    assert parse_args([]) == {}


def test_bad_override_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_settings(tmp_path / "x.json", parse_args(["--speed", "5"]))
    assert from_args(["--scale", "1.5"]).scale == 1.5


def test_save_refuses_invalid(tmp_path):
    with pytest.raises(ValueError):
        save_settings(tmp_path / "s.json", Settings(dnd_start="later"))
    assert read_json(tmp_path / "s.json") is None


def test_old_character_and_port_settings_are_ignored(tmp_path):
    from byte_pet.settings import FRIEND_NAME, PET_NAME
    assert (PET_NAME, FRIEND_NAME) == ("Miso", "Byte")
    p = tmp_path / "settings.json"
    p.write_text('{"character": "byte", "port": 47770, "fps_set": 60}', encoding="utf-8")
    assert load_settings(p) == Settings(fps_set=60)

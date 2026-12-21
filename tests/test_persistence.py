import json

from byte_pet.settings import app_data_dir, atomic_write_json, read_json


def test_atomic_write_and_read(tmp_path):
    p = tmp_path / "sub" / "state.json"
    atomic_write_json(p, {"a": 1})
    assert read_json(p) == {"a": 1}
    atomic_write_json(p, {"a": 2})
    assert read_json(p) == {"a": 2}
    assert [f.name for f in p.parent.iterdir()] == ["state.json"]   # no temp files left


def test_read_missing_and_corrupt(tmp_path):
    assert read_json(tmp_path / "nope.json") is None
    p = tmp_path / "state.json"
    p.write_text("{not json")
    assert read_json(p) is None
    assert (tmp_path / "state.json.corrupt").exists() and not p.exists()
    p.write_text(json.dumps([1, 2]))
    assert read_json(p) is None


def test_app_data_dir_override(tmp_path, monkeypatch):
    monkeypatch.setenv("BYTEBUDDY_HOME", str(tmp_path / "home"))
    d = app_data_dir()
    assert d == tmp_path / "home" and d.is_dir()

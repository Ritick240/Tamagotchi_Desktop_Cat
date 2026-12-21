"""Settings (saved in settings.json, edited in the settings dialog, overridable on the command
line for one run) and app-data persistence helpers (`atomic_write_json`, `read_json`)."""
from __future__ import annotations

import argparse
import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

from .awareness import parse_hhmm

log = logging.getLogger(__name__)

# sprite folder -> (pet's name, name of the friend who visits; the friend is drawn in the same set)
CHARACTERS = {"miso": ("Miso", "Byte"), "byte": ("Byte", "Pixie")}
VALID_FPS = (30, 60)
VALID_SCALES = (1.0, 1.5, 2.0)
SPEED_RANGE = (10.0, 200.0)
SETTINGS_FILE = "settings.json"
SETTINGS_VERSION = 1


@dataclass
class Settings:
    character: str = "miso"    # which pet: a key of CHARACTERS
    fps_set: int = 30          # which sprite set to use: 30 or 60
    scale: float = 1.0         # render scale: 1, 1.5 or 2 (nearest-neighbour)
    walk_speed: float = 40.0   # logical px per second
    port: int = 47770          # localhost port for Claude Code events
    sounds: bool = False       # short blips; muted by default
    dnd: bool = False          # do-not-disturb, toggled by hand
    dnd_schedule: bool = False # do-not-disturb every day between dnd_start and dnd_end
    dnd_start: str = "22:00"
    dnd_end: str = "08:00"
    typing_detection: bool = True  # Byte types along when you type (counts key presses only)
    # activities (each can be turned off)
    act_coffee: bool = True        # coffee-break nudge after 90 active minutes; random sips
    act_reading: bool = True       # reads a little book now and then
    act_music: bool = True         # headphones (and sometimes dancing) while audio plays
    act_watching: bool = True      # "Watch with me": popcorn in a corner during full-screen video
    act_curious: bool = True       # looks at a nearby cursor; curious if it lingers
    act_startled: bool = True      # jumps when the cursor whizzes past or you click next to him
    act_bored: bool = True         # bored after a couple of quiet minutes
    act_scratch: bool = True       # stays bored -> claws at the screen, leaves marks for a while
    scratch_marks_s: int = 20      # how long marks stay before fading (seconds)
    scratch_max_marks: int = 3     # most marks on screen at once
    # surprises
    friend_visits: bool = True     # the pet's friend drops by once or twice a day
    pet_can_die: bool = False      # neglected for a day -> ghost (off: he just stays sad)
    # pet chat (internet, via ntfy.sh, end-to-end encrypted with the shared code; off by default)
    chat_enabled: bool = False     # stays off in practice until chat_code is long enough
    chat_name: str = ""            # shown to your friend
    chat_code: str = field(default="", repr=False)   # shared secret: never logged

    def validate(self) -> None:
        if self.character not in CHARACTERS:
            raise ValueError(f"character must be one of {tuple(CHARACTERS)}, got {self.character!r}")
        if self.fps_set not in VALID_FPS:
            raise ValueError(f"fps_set must be one of {VALID_FPS}, got {self.fps_set}")
        if self.scale not in VALID_SCALES:
            raise ValueError(f"scale must be one of {VALID_SCALES}, got {self.scale}")
        if not SPEED_RANGE[0] <= self.walk_speed <= SPEED_RANGE[1]:
            raise ValueError(f"walk_speed must be within {SPEED_RANGE}")
        if not 1024 <= self.port <= 65535:
            raise ValueError("port must be between 1024 and 65535")
        for name in BOOL_FIELDS:
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be true or false")
        parse_hhmm(self.dnd_start)
        parse_hhmm(self.dnd_end)
        if not isinstance(self.scratch_marks_s, int) or not 5 <= self.scratch_marks_s <= 300:
            raise ValueError("scratch_marks_s must be 5..300 seconds")
        if not isinstance(self.scratch_max_marks, int) or not 1 <= self.scratch_max_marks <= 10:
            raise ValueError("scratch_max_marks must be 1..10")
        if not isinstance(self.chat_name, str) or len(self.chat_name) > 20:
            raise ValueError("chat_name must be text of at most 20 characters")
        if not isinstance(self.chat_code, str) or len(self.chat_code) > 100:
            raise ValueError("chat_code must be text")

    @property
    def pet_name(self) -> str:
        return CHARACTERS[self.character][0]

    @property
    def friend_name(self) -> str:
        """Who visits now and then."""
        return CHARACTERS[self.character][1]

    @property
    def dnd_minutes(self) -> tuple[int, int]:
        return parse_hhmm(self.dnd_start), parse_hhmm(self.dnd_end)


# every bool setting (validated alike); `from __future__ import annotations` makes types strings
BOOL_FIELDS = tuple(f.name for f in fields(Settings) if f.type in (bool, "bool"))


def parse_args(argv: list[str] | None = None) -> dict:
    """Command-line overrides (only the flags actually given) for this run."""
    p = argparse.ArgumentParser(prog="byte_pet", description="Byte, a desktop pet")
    p.add_argument("--character", choices=tuple(CHARACTERS), help="which pet")
    p.add_argument("--fps", type=int, choices=VALID_FPS, help="sprite set fps")
    p.add_argument("--scale", type=float, choices=VALID_SCALES, help="render scale")
    p.add_argument("--speed", type=float, help="walk speed in px/s")
    p.add_argument("--port", type=int, help="localhost port for Claude Code events")
    a = p.parse_args(argv)
    given = {"character": a.character, "fps_set": a.fps, "scale": a.scale, "walk_speed": a.speed, "port": a.port}
    return {k: v for k, v in given.items() if v is not None}


def from_args(argv: list[str] | None = None) -> Settings:
    """Defaults + command-line overrides (no saved settings)."""
    s = replace(Settings(), **parse_args(argv))
    s.validate()
    return s


def load_settings(path: Path, overrides: dict | None = None) -> Settings:
    """Saved settings (each invalid or missing field falls back to its default) + overrides."""
    s = Settings()
    data = read_json(path) or {}
    for f in fields(Settings):
        if f.name not in data:
            continue
        value = data[f.name]
        if f.type in ("float",) and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        candidate = replace(s, **{f.name: value})
        try:
            candidate.validate()
        except (ValueError, TypeError):
            log.warning("ignoring invalid setting %s=%r", f.name, value)
            continue
        s = candidate
    if overrides:
        s = replace(s, **overrides)
        s.validate()
    return s


def save_settings(path: Path, s: Settings) -> None:
    s.validate()
    atomic_write_json(path, {"version": SETTINGS_VERSION, **asdict(s)})


# -- persistence ------------------------------------------------------------------------
APP_DIR_NAME = "ByteBuddy"


def app_data_dir() -> Path:
    """%APPDATA%\\ByteBuddy (override with BYTEBUDDY_HOME, e.g. for tests). Created if missing."""
    override = os.environ.get("BYTEBUDDY_HOME")
    base = Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / APP_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON so a crash mid-write never leaves a truncated file (temp file + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path: Path) -> dict | None:
    """Parsed JSON object, or None if missing/corrupt (a corrupt file is kept as *.corrupt)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        log.warning("could not read %s; starting fresh", path, exc_info=True)
        try:
            os.replace(path, path.with_suffix(path.suffix + ".corrupt"))
        except OSError:
            pass
        return None

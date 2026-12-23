"""Pet chat: short messages between two pets (yours and a friend's) over the internet.

Off by default. Both pets share a secret **chat code**. From it we derive (scrypt):
- a 256-bit key: every message is end-to-end encrypted with AES-GCM before it leaves the PC;
- a topic name on the public ntfy.sh relay (https://ntfy.sh), which only ever sees ciphertext.

Each pet keeps one HTTPS stream open to `https://ntfy.sh/<topic>/json` (a background thread) and
POSTs its own messages to `https://ntfy.sh/<topic>`. Message text is never logged.
What ntfy.sh can see: your IP address, the topic name, message sizes and times.

Each pet also posts a small encrypted "I'm here" heartbeat on connect and every ~60 s (and again
at once when a new pet appears), so every pet on the code can show how many are currently connected
(see `online`). Heartbeats carry no text and never appear as a message.

Pets can also send small reactions (wave / heart / dance) instead of text: these carry an `emote`
field and make the friend's pet act (`emoted`). Like messages and beats, they go through the same
encrypted envelope and the `sender_of` gate.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)

SERVER = "https://ntfy.sh"
MAX_TEXT = 140              # characters per message
MAX_NAME = 20
MAX_AGE_S = 10 * 60         # ignore messages older than this (or this far in the future)
SEND_TIMEOUT_S = 10.0
READ_TIMEOUT_S = 90.0       # ntfy sends a keepalive every ~45 s
BACKOFF_S = (5, 10, 30, 60)
PRESENCE_BEAT_S = 60.0      # how often each pet quietly announces "I'm here"
PRESENCE_TTL_S = 150.0      # count a pet as present if we heard from it this recently
MIN_CODE_CHARS = 16
ALLOWED_EMOTES = frozenset({"wave", "heart", "dance"})   # reactions a pet can send a friend
_AAD = b"byte-pet-chat-v1"
_SALT = b"byte-pet-chat-v1"
_USER_AGENT = "ByteBuddy"
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")


# -- pure helpers -----------------------------------------------------------------------------
def normalize_code(code: str) -> str:
    """Letters and digits only, upper case (so spaces, dashes and case don't matter)."""
    return re.sub(r"[^0-9A-Za-z]", "", code or "").upper()


def code_ok(code: str) -> bool:
    return len(normalize_code(code)) >= MIN_CODE_CHARS


def new_code() -> str:
    """A fresh random code: 20 base32 characters (100 bits), grouped for reading aloud."""
    raw = base64.b32encode(secrets.token_bytes(15)).decode()[:20]
    return "-".join(raw[i:i + 5] for i in range(0, 20, 5))


@dataclass(frozen=True)
class Channel:
    key: bytes      # AES-256-GCM key
    topic: str      # ntfy topic


def derive(code: str) -> Channel:
    """Key and topic from the shared code (the same code always gives the same channel)."""
    if not code_ok(code):
        raise ValueError("chat code is too short")
    out = hashlib.scrypt(normalize_code(code).encode(), salt=_SALT, n=2 ** 14, r=8, p=1, dklen=64)
    topic = "bytepet_" + base64.b32encode(out[32:]).decode().rstrip("=").lower()[:40]
    return Channel(out[:32], topic)


def clean_text(text: str, limit: int) -> str:
    return _CONTROL.sub(" ", text or "").strip()[:limit]


def seal(key: bytes, payload: dict) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(nonce + AESGCM(key).encrypt(nonce, data, _AAD)).decode()


def unseal(key: bytes, token: str) -> dict | None:
    """The payload, or None if it isn't ours / was tampered with / is malformed."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        raw = base64.urlsafe_b64decode(token.encode())
        if len(raw) < 12 + 16:
            return None
        data = AESGCM(key).decrypt(raw[:12], raw[12:], _AAD)
        payload = json.loads(data.decode("utf-8"))
    except (InvalidTag, ValueError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def load_sender_id(path: Path) -> str:
    """This install's chat id, kept across restarts so the pet recognises its own messages when
    the relay replays the last minute after a restart (a fresh id would show them as a friend's)."""
    try:
        sid = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{16}", sid):
            return sid
    except (OSError, ValueError):     # missing, unreadable, or not text (UnicodeDecodeError)
        pass
    sid = secrets.token_hex(8)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(sid, encoding="utf-8")
    except OSError:
        log.warning("pet chat: could not save the chat id")
    return sid


def make_payload(sender: str, name: str, text: str, now: float) -> dict:
    return {"v": 1, "from": sender, "name": clean_text(name, MAX_NAME),
            "text": clean_text(text, MAX_TEXT), "ts": round(now)}


def make_beat(sender: str, name: str, now: float) -> dict:
    """A presence heartbeat: proves this pet is on the code, carries no message (no `text`)."""
    return {"v": 1, "from": sender, "name": clean_text(name, MAX_NAME), "ts": round(now)}


def make_emote(sender: str, name: str, emote: str, now: float) -> dict:
    """A reaction (wave / heart / dance): makes the friend's pet act, carries no `text`."""
    return {"v": 1, "from": sender, "name": clean_text(name, MAX_NAME),
            "emote": emote, "ts": round(now)}


def sender_of(payload: dict | None, me: str, now: float, max_age: float) -> str | None:
    """The sender id if `payload` is a fresh, well-formed v1 envelope from someone else, else None.
    The one gate both presence and messages go through, so the wire format is checked in one place."""
    if not payload or payload.get("v") != 1:
        return None
    sender, ts = payload.get("from"), payload.get("ts")
    if not isinstance(sender, str) or not sender or sender == me:
        return None
    if not isinstance(ts, (int, float)) or abs(now - ts) > max_age:
        return None
    return sender


def present_sender(payload: dict | None, me: str, now: float) -> str | None:
    """Sender id if this payload (message or heartbeat) shows a pet is present right now."""
    return sender_of(payload, me, now, PRESENCE_TTL_S)


def accept(payload: dict | None, me: str, now: float) -> tuple[str, str] | None:
    """(name, text) if `payload` is a fresh, well-formed message from someone else.
    A heartbeat carries no `text`, so it falls through to None here and is counted only as presence."""
    if sender_of(payload, me, now, MAX_AGE_S) is None:
        return None
    text, name = payload.get("text"), payload.get("name")
    if not isinstance(text, str) or not isinstance(name, str):
        return None
    text, name = clean_text(text, MAX_TEXT), clean_text(name, MAX_NAME)
    if not text:
        return None
    return name or "Friend", text


def accept_emote(payload: dict | None, me: str, now: float) -> tuple[str, str] | None:
    """(name, emote) if `payload` is a fresh reaction from someone else with a known emote."""
    if sender_of(payload, me, now, MAX_AGE_S) is None:
        return None
    emote, name = payload.get("emote"), payload.get("name")
    if not isinstance(emote, str) or emote not in ALLOWED_EMOTES:
        return None
    return clean_text(name, MAX_NAME) or "Friend", emote


# -- Qt / network ---------------------------------------------------------------------------
@dataclass
class _Stream:
    channel: Channel
    stop: threading.Event = field(default_factory=threading.Event)
    wake: threading.Event = field(default_factory=threading.Event)   # nudge the beater to announce now
    lock: threading.Lock = field(default_factory=threading.Lock)
    present: dict[str, float] = field(default_factory=dict)   # sender id -> last-heard monotonic


class PetChat(QObject):
    """Receives (background thread -> `received`) and sends (background thread -> `sent`)."""
    received = Signal(str, str)        # (name, text)
    emoted = Signal(str, str)          # (name, emote): a friend's pet reacted
    sent = Signal(bool)                # delivered to the relay?

    def __init__(self, sender_id: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.sender_id = sender_id
        self.name = ""
        self._stream: _Stream | None = None
        self._seen: set[str] = set()

    @property
    def active(self) -> bool:
        return self._stream is not None

    @property
    def online(self) -> int:
        """How many pets are on this code right now, including you (0 if chat is off).
        `present` holds only *other* pets (you never receive your own beats), hence the + 1."""
        s = self._stream
        if s is None:
            return 0
        cutoff = time.monotonic() - PRESENCE_TTL_S
        with s.lock:
            return 1 + sum(1 for seen in s.present.values() if seen >= cutoff)

    def configure(self, enabled: bool, code: str, name: str) -> None:
        """Start, restart (new code) or stop listening."""
        self.name = name
        channel = derive(code) if enabled and code_ok(code) else None
        if self._stream is not None and channel == self._stream.channel:
            return
        self.stop()
        if channel is None:
            return
        self._stream = s = _Stream(channel)
        threading.Thread(target=self._listen, args=(s,), name="pet-chat", daemon=True).start()
        threading.Thread(target=self._beat, args=(s,), name="pet-chat-beat", daemon=True).start()
        log.info("pet chat on")

    def stop(self) -> None:
        s, self._stream = self._stream, None
        if s is None:
            return
        # Returns at once. The reader (a daemon thread, so it never delays quitting) may be
        # blocked in a TLS read that Windows won't interrupt (and close() would wait on its
        # lock); it ignores everything from now on and exits at the next keepalive (~45 s).
        s.stop.set()
        s.wake.set()        # let the beater stop waiting and exit now
        log.info("pet chat off")

    def send(self, text: str) -> bool:
        """Encrypt and post `text` in the background; False if chat is off or text is empty."""
        s = self._stream
        text = clean_text(text, MAX_TEXT)
        if s is None or not text:
            return False
        token = seal(s.channel.key, make_payload(self.sender_id, self.name, text, time.time()))
        threading.Thread(target=self._post, args=(s.channel.topic, token), daemon=True).start()
        return True

    def send_emote(self, emote: str) -> bool:
        """Send a reaction (wave / heart / dance) in the background; False if chat is off or the
        emote isn't one we know."""
        s = self._stream
        if s is None or emote not in ALLOWED_EMOTES:
            return False
        token = seal(s.channel.key, make_emote(self.sender_id, self.name, emote, time.time()))
        threading.Thread(target=self._post_token, args=(s.channel.topic, token, True),
                         daemon=True).start()        # quiet: the sender already shows the emote
        return True

    def _post(self, topic: str, token: str) -> None:
        self.sent.emit(self._post_token(topic, token, quiet=False))

    def _post_token(self, topic: str, token: str, quiet: bool) -> bool:
        req = urllib.request.Request(f"{SERVER}/{topic}", data=token.encode(), method="POST",
                                     headers={"User-Agent": _USER_AGENT, "Cache": "yes"})
        try:
            with urllib.request.urlopen(req, timeout=SEND_TIMEOUT_S) as r:
                return 200 <= r.status < 300
        except Exception as e:
            if not quiet:       # heartbeats fail silently; they retry on their own
                log.warning("pet chat: sending failed (%s)", type(e).__name__)
            return False

    def _beat(self, s: _Stream) -> None:
        """Announce "I'm here" on connect and every PRESENCE_BEAT_S, and again straight away
        whenever a new pet turns up (so it can count us without waiting a whole interval)."""
        while not s.stop.is_set():
            self._send_beat(s)
            if s.wake.wait(PRESENCE_BEAT_S):    # woken early by a newcomer, or by stop()
                s.wake.clear()

    def _send_beat(self, s: _Stream) -> None:
        if s.stop.is_set():
            return
        token = seal(s.channel.key, make_beat(self.sender_id, self.name, time.time()))
        self._post_token(s.channel.topic, token, quiet=True)

    def _listen(self, s: _Stream) -> None:
        since = str(int(time.time()) - 60)
        failures = 0
        while not s.stop.is_set():
            url = f"{SERVER}/{s.channel.topic}/json?" + urllib.parse.urlencode({"since": since})
            req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=READ_TIMEOUT_S) as r:
                    failures = 0
                    for line in r:
                        if s.stop.is_set():
                            return
                        since = self._handle_line(s, line) or since
            except Exception as e:
                if s.stop.is_set():
                    return
                delay = BACKOFF_S[min(failures, len(BACKOFF_S) - 1)]
                failures += 1
                log.info("pet chat: connection dropped (%s); retrying in %d s", type(e).__name__, delay)
                s.stop.wait(delay)

    def _handle_line(self, s: _Stream, line: bytes) -> str | None:
        """Process one ntfy event; returns its id (to resume from) for messages."""
        try:
            event = json.loads(line)
        except ValueError:
            return None
        if event.get("event") != "message":
            return None
        if s.stop.is_set():
            # a stream that was stopped (it can linger ~45 s) must not mark ids as seen: the
            # live stream would then skip the message and it would never be shown
            return None
        mid = str(event.get("id", ""))
        if mid in self._seen:
            return mid
        if len(self._seen) > 1000:      # old ids can't come back (`since` moves on)
            self._seen.clear()
        self._seen.add(mid)
        now = time.time()
        payload = unseal(s.channel.key, str(event.get("message", "")))
        sender = present_sender(payload, self.sender_id, now)
        if sender is not None and self._mark_present(s, sender):
            s.wake.set()        # a new pet appeared: nudge the beater to announce us so it counts us
        got = accept(payload, self.sender_id, now)
        if got is not None:
            log.info("pet chat: message received")
            self.received.emit(*got)
        else:
            emote = accept_emote(payload, self.sender_id, now)
            if emote is not None:
                log.info("pet chat: reaction received")
                self.emoted.emit(*emote)
        return mid or None

    def _mark_present(self, s: _Stream, sender: str) -> bool:
        """Record that `sender` is here; return True if it wasn't counted a moment ago."""
        mono = time.monotonic()
        with s.lock:
            was_here = mono - s.present.get(sender, -1e18) <= PRESENCE_TTL_S
            s.present[sender] = mono
        return not was_here

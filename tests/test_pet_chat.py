import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from byte_pet import pet_chat
from byte_pet.pet_chat import (MAX_TEXT, PetChat, accept, code_ok, derive, make_payload,
                               new_code, normalize_code, seal, unseal)
from byte_pet.settings import Settings, load_settings

CODE = "ABCDE-FGHIJ-KLMNO-PQRST"


def test_codes():
    c = new_code()
    assert len(c) == 23 and c.count("-") == 3 and code_ok(c)
    assert new_code() != c
    assert normalize_code(" abcde fghij-klmno_pqrst ") == "ABCDEFGHIJKLMNOPQRST"
    assert not code_ok("short-code") and not code_ok("")


def test_derive_is_deterministic_and_code_specific():
    a, b = derive(CODE), derive("abcde fghij klmno pqrst")
    assert a == b                                    # case / spacing don't matter
    other = derive(new_code())
    assert other.key != a.key and other.topic != a.topic
    assert a.topic.startswith("bytepet_") and len(a.topic) <= 64
    assert a.topic.replace("_", "").isalnum()
    with pytest.raises(ValueError):
        derive("too-short")


def test_seal_round_trip_and_tamper():
    ch = derive(CODE)
    token = seal(ch.key, {"text": "hi"})
    # the plaintext is nowhere in the sealed bytes (checking the base64 text for "hi" would
    # fail now and then by pure chance)
    assert b'"text"' not in base64.urlsafe_b64decode(token)
    assert unseal(ch.key, token) == {"text": "hi"}
    assert unseal(derive(new_code()).key, token) is None      # wrong code
    raw = bytearray(token.encode())
    raw[-5] = ord("A") if raw[-5] != ord("A") else ord("B")
    assert unseal(ch.key, raw.decode()) is None               # tampered
    assert unseal(ch.key, "not base64!!") is None
    assert unseal(ch.key, "") is None


def test_accept_rules():
    now = 1_000_000.0
    msg = make_payload("them", "Ritu", "hello", now)
    assert accept(msg, "me", now) == ("Ritu", "hello")
    assert accept(msg, "them", now) is None                   # my own echo
    assert accept(msg, "me", now + 11 * 60) is None           # stale (replayed)
    assert accept(msg, "me", now - 11 * 60) is None           # from the future
    assert accept(make_payload("them", "", "x", now), "me", now) == ("Friend", "x")
    assert accept(make_payload("them", "A", "   ", now), "me", now) is None
    assert accept({**msg, "text": 5}, "me", now) is None
    assert accept({**msg, "v": 2}, "me", now) is None
    assert accept(None, "me", now) is None
    long = make_payload("them", "N" * 50, "\x07ab\ncd" + "z" * 500, now)
    name, text = accept(long, "me", now)
    assert len(name) == 20 and len(text) == MAX_TEXT and text.startswith("ab cd")


def test_chat_settings():
    s = Settings()
    assert not s.chat_enabled and s.chat_code == ""
    assert CODE not in repr(Settings(chat_code=CODE))         # never logged
    Settings(chat_enabled=True, chat_code=CODE).validate()
    with pytest.raises(ValueError):
        Settings(chat_name="x" * 21).validate()


def test_chat_settings_round_trip(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"chat_enabled": True, "chat_code": CODE, "chat_name": "Ritu"}))
    s = load_settings(p)
    assert (s.chat_enabled, s.chat_code, s.chat_name) == (True, CODE, "Ritu")


class FakeRelay:
    """A tiny ntfy look-alike: POST /<topic> stores, GET /<topic>/json streams JSON lines."""

    def __init__(self):
        self.messages: dict[str, list[dict]] = {}
        self.lock = threading.Lock()
        relay = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                topic = self.path.strip("/")
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                with relay.lock:
                    lst = relay.messages.setdefault(topic, [])
                    lst.append({"id": f"m{len(lst)}", "event": "message", "message": body})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self):
                topic = self.path.split("/")[1]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"event": "open"}).encode() + b"\n")
                sent = 0
                end = time.time() + 3
                while time.time() < end:
                    with relay.lock:
                        new = relay.messages.get(topic, [])[sent:]
                    for m in new:
                        self.wfile.write(json.dumps(m).encode() + b"\n")
                        self.wfile.flush()
                        sent += 1
                    time.sleep(0.05)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _wait(qapp, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        qapp.processEvents()
        time.sleep(0.02)
    return cond()


def test_two_pets_talk_through_the_relay(qapp, monkeypatch):
    relay = FakeRelay()
    monkeypatch.setattr(pet_chat, "SERVER", relay.url)
    mine, theirs = PetChat("me"), PetChat("friend")
    got_mine, got_theirs, sent = [], [], []
    mine.received.connect(lambda n, t: got_mine.append((n, t)))
    theirs.received.connect(lambda n, t: got_theirs.append((n, t)))
    mine.sent.connect(sent.append)
    stranger = PetChat("stranger")
    got_stranger = []
    stranger.received.connect(lambda n, t: got_stranger.append((n, t)))
    try:
        mine.configure(True, CODE, "Me")
        theirs.configure(True, CODE.lower(), "Pal")
        stranger.configure(True, new_code(), "Eve")
        time.sleep(0.3)
        assert mine.send("hi pal")
        assert _wait(qapp, lambda: got_theirs and sent)
        assert got_theirs == [("Me", "hi pal")] and sent == [True]
        assert theirs.send("hey!")
        assert _wait(qapp, lambda: got_mine)
        assert got_mine == [("Pal", "hey!")]          # and not my own echo
        assert got_stranger == []                     # other code: other topic, can't read
        # only ciphertext reaches the relay
        stored = json.dumps(relay.messages)
        assert "hi pal" not in stored and "hey!" not in stored
        assert list(relay.messages) == [derive(CODE).topic]
    finally:
        for c in (mine, theirs, stranger):
            c.stop()
        relay.close()
    assert not mine.active and not mine.send("after stop")


def test_short_code_keeps_chat_off(qapp):
    c = PetChat("me")
    c.configure(True, "short", "Me")
    assert not c.active and not c.send("hi")


def test_send_failure_reports(qapp, monkeypatch):
    monkeypatch.setattr(pet_chat, "SERVER", "http://127.0.0.1:9")    # nothing listens
    monkeypatch.setattr(pet_chat, "SEND_TIMEOUT_S", 1.0)
    c = PetChat("me")
    sent = []
    c.sent.connect(sent.append)
    try:
        c.configure(True, CODE, "Me")
        assert c.send("hello")
        assert _wait(qapp, lambda: sent)
        assert sent == [False]
    finally:
        c.stop()


def test_sender_id_survives_restarts(tmp_path):
    """Review fix: after a restart the pet still recognises (and skips) its own messages."""
    from byte_pet.pet_chat import load_sender_id
    path = tmp_path / "chat_id"
    first = load_sender_id(path)
    assert len(first) == 16 and load_sender_id(path) == first
    now = time.time()
    mine = make_payload(first, "Me", "hi", now)       # sent before the restart...
    assert accept(mine, load_sender_id(path), now) is None    # ...still recognised as mine after
    path.write_text("garbage", encoding="utf-8")
    assert load_sender_id(path) != "garbage"               # a corrupt file gets a fresh id
    path.write_bytes(b"\xff\xfe\x00\x81 not text")
    fresh = load_sender_id(path)                           # binary junk: no crash, fresh id
    assert len(fresh) == 16 and load_sender_id(path) == fresh


def test_stopped_stream_does_not_swallow_messages(qapp):
    """Review fix: a lingering stopped stream must not mark a message as seen."""
    from byte_pet.pet_chat import _Stream
    ch = derive(CODE)
    c = PetChat("me")
    got = []
    c.received.connect(lambda n, t: got.append(t))
    line = json.dumps({"id": "abc", "event": "message",
                       "message": seal(ch.key, make_payload("pal", "Pal", "hello", time.time()))})
    old, new = _Stream(ch), _Stream(ch)
    old.stop.set()
    assert c._handle_line(old, line.encode()) is None
    assert c._handle_line(new, line.encode()) == "abc"
    qapp.processEvents()
    assert got == ["hello"]
    assert c._handle_line(new, line.encode()) == "abc"       # duplicates still shown once
    qapp.processEvents()
    assert got == ["hello"]

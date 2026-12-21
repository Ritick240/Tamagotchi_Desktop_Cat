"""Generate Byte's short blip sounds into assets/sounds/*.wav (stdlib only).

Soft sine/triangle chirps, 16-bit mono 22.05 kHz, each well under half a second.
Run: python tools/make_sounds.py
"""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

RATE = 22050
VOLUME = 0.28
OUT = Path(__file__).resolve().parent.parent / "assets" / "sounds"

# name -> list of (start_hz, end_hz, seconds) notes, played back to back
SOUNDS: dict[str, list[tuple[float, float, float]]] = {
    "boop": [(520, 780, 0.07)],                                   # click / hop
    "eat": [(420, 380, 0.06), (0, 0, 0.03), (440, 400, 0.06)],    # nom nom
    "alert": [(880, 880, 0.09), (0, 0, 0.04), (1175, 1175, 0.12)],  # Claude needs you
    "done": [(660, 660, 0.06), (880, 880, 0.06), (1320, 1320, 0.1)],  # Claude finished
    "hello": [(600, 900, 0.08), (900, 750, 0.08)],                # welcome back
}


def render(notes: list[tuple[float, float, float]]) -> bytes:
    frames = bytearray()
    phase = 0.0
    for f0, f1, dur in notes:
        n = int(RATE * dur)
        attack, release = int(RATE * 0.006), int(RATE * 0.03)
        for i in range(n):
            t = i / max(n - 1, 1)
            freq = f0 + (f1 - f0) * t
            phase += 2 * math.pi * freq / RATE
            env = min(1.0, i / attack if attack else 1.0, (n - i) / release if release else 1.0)
            # sine with a little 3rd harmonic: a soft "chiptune" blip
            v = 0.0 if freq <= 0 else (math.sin(phase) + 0.18 * math.sin(3 * phase)) / 1.18
            frames += struct.pack("<h", int(32767 * VOLUME * env * v))
    return bytes(frames)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, notes in SOUNDS.items():
        path = OUT / f"{name}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(render(notes))
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

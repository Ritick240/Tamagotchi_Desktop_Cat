"""The pet's speech bubble: short notes (coffee break, timer, "Sent ✓") and friends' chat
messages, which take precedence. Hidden while the pet is hidden; a ghost doesn't talk."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer

from .bubble import SpeechBubble


class PetSpeech(QObject):
    def __init__(self, window, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.bubble = SpeechBubble()
        self._note: tuple[str, float] = ("", 0.0)      # (text, until time.time())
        self._message: tuple[str, float] = ("", 0.0)   # a friend's chat message: shown above notes
        window.moved.connect(self.bubble.follow)
        window.visibility_changed.connect(lambda _visible: self.refresh())

    def say_note(self, text: str, seconds: float) -> None:
        self._note = (text, time.time() + seconds)
        self._show_for(seconds)

    def show_message(self, text: str, seconds: float) -> None:
        self._message = (text, time.time() + seconds)
        self._show_for(seconds)

    def _show_for(self, seconds: float) -> None:
        self.refresh()
        QTimer.singleShot(int(seconds * 1000) + 50, self.refresh)

    def refresh(self) -> None:
        now = time.time()
        text = ""
        if now < self._message[1]:
            text = self._message[0]
        elif now < self._note[1]:
            text = self._note[0]
        if self.window.is_ghost or not self.window.isVisible():
            text = ""
        if text:
            self.bubble.follow(self.window.frameGeometry())
        self.bubble.say(text)

    def stop(self) -> None:
        self.bubble.say("")

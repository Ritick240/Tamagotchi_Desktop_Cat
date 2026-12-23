"""Shared bits for the toy overlays: a small animation window and the heart-pop effect.

`AnimWindow` is a frameless, always-on-top, click-through window that plays one sprite
animation (looping, or once then closing). `Hearts` spawns short `heart_pop` animations above
the pet when a toy scores (a laser catch, a yarn hug). Both the laser and the yarn ball use them.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from .overlay import setup_overlay
from .sprite import Animation

log = logging.getLogger(__name__)


class AnimWindow(QWidget):
    """A borderless click-through window that plays one toy animation."""

    def __init__(self, anim: Animation, interval_ms: int, loop: bool, on_done=None) -> None:
        super().__init__(None)
        setup_overlay(self, Qt.WindowType.WindowTransparentForInput)   # never blocks the mouse
        self.setWindowTitle("Toy")
        self._anim = anim
        self._loop = loop
        self._on_done = on_done
        self._i = 0
        self._elapsed = 0.0
        self._interval = interval_ms
        pm = anim.frames[0]
        dpr = pm.devicePixelRatio() or 1.0
        self.setFixedSize(round(pm.width() / dpr), round(pm.height() / dpr))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(interval_ms)

    def _advance(self) -> None:
        self._elapsed += self._interval
        i, done = self._anim.index_at(self._elapsed)
        if i != self._i:
            self._i = i
            self.update()
        if done and not self._loop:
            self.close()
            if self._on_done is not None:
                self._on_done(self)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(0, 0, self._anim.frames[self._i])
        p.end()


class Hearts:
    """Spawns and owns transient `heart_pop` windows; `clear()` tears any live ones down."""

    def __init__(self, sheet) -> None:
        self._sheet = sheet
        self._interval = sheet.frame_interval_ms
        self._live: set[AnimWindow] = set()

    def pop(self, center_x: int, bottom_y: int) -> None:
        """Pop a heart with its bottom at (center_x, bottom_y), e.g. just above the pet's head."""
        heart = AnimWindow(self._sheet.toys["heart_pop"], self._interval, loop=False,
                           on_done=self._live.discard)
        heart.move(center_x - heart.width() // 2, bottom_y - heart.height())
        self._live.add(heart)
        heart.show()

    def clear(self) -> None:
        for heart in list(self._live):
            heart.close()
        self._live.clear()

"""Scratch marks: after a `scratch`, claw marks stay on the screen for a while, then fade out.

Each mark is its own small click-through, always-on-top window showing the sprite set's
`scratch_marks` overlay at the exact top-left where the pet's frame was (the overlay matches the
marks on the last frame of `scratch`, so the hand-off is seamless). At most `max_marks` are on
screen; a new one pushes out the oldest.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .overlay import setup_overlay

log = logging.getLogger(__name__)

FADE_MS = 3000
QUICK_FADE_MS = 400      # an old mark making room for a new one


class ScratchMark(QWidget):
    def __init__(self, pixmap: QPixmap, top_left: QPoint, life_s: float,
                 on_gone) -> None:
        super().__init__(None)
        setup_overlay(self, Qt.WindowType.WindowTransparentForInput)   # never blocks the mouse
        self.setWindowTitle("Scratch marks")
        self._pix = pixmap
        self._on_gone = on_gone
        self._fade: QPropertyAnimation | None = None
        dpr = pixmap.devicePixelRatio() or 1.0
        self.setFixedSize(round(pixmap.width() / dpr), round(pixmap.height() / dpr))
        self.move(top_left)
        self._life = QTimer(self)
        self._life.setSingleShot(True)
        self._life.timeout.connect(lambda: self.fade_out(FADE_MS))
        self._life.start(int(life_s * 1000))

    @property
    def fading(self) -> bool:
        return self._fade is not None

    def fade_out(self, ms: int) -> None:
        if self._fade is not None:
            return
        self._life.stop()
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(ms)
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InQuad)
        self._fade.finished.connect(self._gone)
        self._fade.start()

    def _gone(self) -> None:
        self.hide()
        self._on_gone(self)
        self.deleteLater()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(0, 0, self._pix)
        p.end()


class ScratchMarks:
    """Keeps track of the marks on screen."""

    def __init__(self, life_s: float = 20.0, max_marks: int = 3) -> None:
        self.life_s = life_s
        self.max_marks = max_marks
        self.marks: list[ScratchMark] = []

    def spawn(self, pixmap: QPixmap, top_left: QPoint) -> ScratchMark:
        live = [m for m in self.marks if not m.fading]
        for old in live[:max(0, len(live) - self.max_marks + 1)]:
            old.fade_out(QUICK_FADE_MS)
        mark = ScratchMark(pixmap, top_left, self.life_s, self._forget)
        self.marks.append(mark)
        mark.show()
        log.info("scratch marks left (%d on screen)", len(self.marks))
        return mark

    def _forget(self, mark: ScratchMark) -> None:
        if mark in self.marks:
            self.marks.remove(mark)

    def clear(self) -> None:
        for m in list(self.marks):
            m._life.stop()
            m.hide()
            m.deleteLater()
        self.marks.clear()

"""The laser-pointer toy: a little red dot that follows the mouse for the pet to chase.

The dot is its own small frameless, always-on-top, click-through window (so normal clicking keeps
working everywhere) that re-centres on the cursor every tick and loops its `laser_dot` animation.
A catch pops a short `heart_pop` above the pet. `LaserToy` owns the dot and any live hearts and
tears them all down on `stop()`.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import QWidget

from .overlay import setup_overlay
from .sprite import Animation

log = logging.getLogger(__name__)

TRACK_MS = 16            # how often the dot re-centres on the cursor (~60 Hz)


class _AnimWindow(QWidget):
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


class LaserToy:
    """Shows the laser dot at the cursor and spawns heart pops on a catch."""

    def __init__(self, sheet) -> None:
        self._sheet = sheet
        self._interval = sheet.frame_interval_ms
        self._dot = _AnimWindow(sheet.toys["laser_dot"], self._interval, loop=True)
        self._hearts: set[_AnimWindow] = set()
        self._follow()
        self._dot.show()
        self._track = QTimer(self._dot)
        self._track.timeout.connect(self._follow)
        self._track.start(TRACK_MS)
        log.info("laser toy on")

    def _follow(self) -> None:
        pos = QCursor.pos()
        self._dot.move(pos.x() - self._dot.width() // 2, pos.y() - self._dot.height() // 2)

    @property
    def x(self) -> float:
        """Current dot x in global pixels (its centre = the cursor)."""
        return float(QCursor.pos().x())

    def pop_heart(self, center_x: int, bottom_y: int) -> None:
        """Pop a heart with its bottom at (center_x, bottom_y), e.g. just above the pet's head."""
        heart = _AnimWindow(self._sheet.toys["heart_pop"], self._interval, loop=False,
                            on_done=self._hearts.discard)
        heart.move(center_x - heart.width() // 2, bottom_y - heart.height())
        self._hearts.add(heart)
        heart.show()

    def stop(self) -> None:
        self._track.stop()
        self._dot.close()
        for heart in list(self._hearts):
            heart.close()
        self._hearts.clear()
        log.info("laser toy off")

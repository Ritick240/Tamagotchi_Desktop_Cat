"""The laser-pointer toy: a little red dot that follows the mouse for the pet to chase.

The dot is its own small frameless, always-on-top, click-through window (so normal clicking keeps
working everywhere) that re-centres on the cursor every tick and loops its `laser_dot` animation.
A catch pops a short `heart_pop` above the pet. `LaserToy` owns the dot and any live hearts and
tears them all down on `stop()`.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor

from .toy_window import AnimWindow, Hearts

log = logging.getLogger(__name__)

TRACK_MS = 16            # how often the dot re-centres on the cursor (~60 Hz)


class LaserToy:
    """Shows the laser dot at the cursor and spawns heart pops on a catch."""

    def __init__(self, sheet) -> None:
        self._dot = AnimWindow(sheet.toys["laser_dot"], sheet.frame_interval_ms, loop=True)
        self._hearts = Hearts(sheet)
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
        self._hearts.pop(center_x, bottom_y)

    def stop(self) -> None:
        self._track.stop()
        self._dot.close()
        self._hearts.clear()
        log.info("laser toy off")

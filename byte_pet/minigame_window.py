"""The "Treat Catch" minigame window: a small always-on-top panel where treats fall and you
click them before they land. Pure game logic lives in `minigame.CatchGame`; this just renders it,
forwards clicks, and emits `finished(score)` once when the round ends or the window closes.
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from .minigame import CatchGame

log = logging.getLogger(__name__)

W, H = 360, 360
HEADER = 48                       # top strip for the title / score / close button
TICK_MS = 16                      # ~60 Hz
GLYPHS = {"fish": "🐟", "cookie": "🍪", "star": "⭐"}
SUMMARY_MS = 3200                 # how long the end screen shows before it closes itself


class MinigameWindow(QWidget):
    finished = Signal(int)        # emitted once with the final score

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle("Treat Catch")
        self.setFixedSize(W, H)
        self.game = CatchGame()
        self._last = time.monotonic()
        self._ended = False
        self._emitted = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.center().x() - W // 2, geo.center().y() - H // 2)
        self.game.start(time.monotonic())
        self._last = time.monotonic()
        self._timer.start(TICK_MS)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # -- loop ---------------------------------------------------------------------------------
    def _tick(self) -> None:
        now = time.monotonic()
        dt, self._last = now - self._last, now
        if "end" in self.game.update(now, dt):
            self._end()
        self.update()

    def _end(self) -> None:
        if self._ended:
            return
        self._ended = True
        self.game.running = False
        self._emit()
        QTimer.singleShot(SUMMARY_MS, self.close)

    def _emit(self) -> None:
        if not self._emitted:
            self._emitted = True
            self.finished.emit(self.game.score)

    # -- input --------------------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        p = event.position()
        if self._close_rect().contains(p):
            self.close()
            return
        if self.game.running and p.y() >= HEADER:
            nx = p.x() / W
            ny = (p.y() - HEADER) / (H - HEADER)
            if self.game.click(nx, ny) is not None:
                self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._emit()            # reward whatever was caught, even on an early quit
        super().closeEvent(event)

    def _close_rect(self) -> QRectF:
        return QRectF(W - 34, 10, 24, 24)

    # -- paint --------------------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QPainterPath()
        panel.addRoundedRect(QRectF(0, 0, W, H), 18, 18)
        p.fillPath(panel, QColor(32, 34, 46, 236))
        p.setClipPath(panel)

        p.setPen(QColor(235, 235, 245))
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
        p.drawText(QRectF(16, 0, 220, HEADER), Qt.AlignmentFlag.AlignVCenter, "🐟 Treat Catch")
        p.setFont(QFont("Segoe UI", 11))
        p.drawText(QRectF(0, 0, W - 44, HEADER), Qt.AlignmentFlag.AlignVCenter
                   | Qt.AlignmentFlag.AlignRight, f"★ {self.game.score}")
        # close button
        p.setPen(QColor(200, 200, 210))
        p.drawText(self._close_rect(), Qt.AlignmentFlag.AlignCenter, "✕")
        self._draw_time_bar(p)

        if self._ended or not self.game.running:
            self._draw_summary(p)
        else:
            p.setFont(QFont("Segoe UI Emoji", 24))
            for tr in self.game.treats:
                cx = tr.x * W
                cy = HEADER + tr.y * (H - HEADER)
                p.drawText(QRectF(cx - 22, cy - 22, 44, 44), Qt.AlignmentFlag.AlignCenter,
                           GLYPHS.get(tr.kind, "🐟"))
        p.end()

    def _draw_time_bar(self, p: QPainter) -> None:
        from .minigame import ROUND_S
        frac = max(0.0, min(1.0, self.game.time_left / ROUND_S))
        x, y, w, h = 16, HEADER - 6, W - 32, 4
        p.fillRect(QRectF(x, y, w, h), QColor(70, 72, 90))
        p.fillRect(QRectF(x, y, w * frac, h), QColor(120, 200, 255))

    def _draw_summary(self, p: QPainter) -> None:
        p.fillRect(QRectF(0, HEADER, W, H - HEADER), QColor(20, 22, 32, 180))
        p.setPen(QColor(240, 240, 250))
        p.setFont(QFont("Segoe UI", 15, QFont.Weight.DemiBold))
        p.drawText(QRectF(0, HEADER, W, 70), Qt.AlignmentFlag.AlignCenter, "Round over!")
        p.setFont(QFont("Segoe UI", 12))
        msg = (f"You caught {self.game.caught} treat{'s' if self.game.caught != 1 else ''} "
               f"for {self.game.score} point{'s' if self.game.score != 1 else ''} 🐟")
        p.drawText(QRectF(24, HEADER + 64, W - 48, 90),
                   Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, msg)

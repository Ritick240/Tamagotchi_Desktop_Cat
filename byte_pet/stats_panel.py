"""Stats popup near the pet, styled as a Windows 11 Fluent widget: a light card with circular
ring gauges for Food / Happy / Energy, a CPU / Memory mini-card, and a state · stage · age line.
Design values (colours, radii, spacing) follow the supplied Fluent widget mockup."""
from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QProgressBar, QVBoxLayout, QWidget)

# Fluent widget palette (light theme).
INK = "#1b1b1f"
MUTED = "#5d6470"
# (ring track, ring arc) per metric — fixed accent per metric, as in the mockup.
RING_SPECS = (
    ("hunger", "Food", "#f3e4d2", "#e8820c"),
    ("happiness", "Happy", "#f6dde6", "#d6336c"),
    ("energy", "Energy", "#d9e8f3", "#0a7bc2"),
)
SYS_SPECS = (("cpu", "CPU", "#e8820c"), ("ram", "Memory", "#0a7bc2"))

STYLE = f"""
#panel {{ background: rgba(251,252,254,0.97); border: 1px solid rgba(0,0,0,0.07);
          border-radius: 12px; }}
QLabel {{ color: {INK}; font-family: "Segoe UI Variable","Segoe UI",sans-serif; font-size: 12px; }}
#title {{ font-size: 15px; font-weight: 600; }}
#sub {{ color: {MUTED}; font-size: 12px; }}
#tile {{ background: #fde7cf; border-radius: 10px; font-size: 22px; }}
#syscard {{ background: #f2f4f8; border-radius: 8px; }}
"""


def format_age(days: float) -> str:
    if days < 1 / 24:
        return f"{max(1, int(days * 24 * 60))} min"
    if days < 1:
        return f"{int(days * 24)} h"
    d = int(days)
    return f"day {d}"


class RingGauge(QWidget):
    """A circular progress ring with the value in the middle (0..100)."""

    def __init__(self, track: str, arc: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._track = QColor(track)
        self._arc = QColor(arc)
        self._value = 0.0
        self.setFixedSize(52, 52)

    @property
    def value(self) -> int:
        return round(self._value)

    def set_value(self, value: float) -> None:
        self._value = max(0.0, min(100.0, value))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(5, 5, self.width() - 10, self.height() - 10)
        pen = QPen()
        pen.setWidthF(5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setColor(self._track)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        if self._value > 0:
            pen.setColor(self._arc)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -int(360 * self._value / 100 * 16))   # from top, clockwise
        font = QFont()
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(INK))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(round(self._value)))
        p.end()


class StatsPanel(QWidget):
    def __init__(self, needs_provider: Callable[[], object],
                 sad_provider: Callable[[], bool] = lambda: False,
                 name_provider: Callable[[], str] = lambda: "Miso",
                 system_provider: Callable[[], tuple[float | None, float | None]] | None = None
                 ) -> None:
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self._needs = needs_provider
        self._sad = sad_provider
        self._name = name_provider
        self._system = system_provider

        frame = QFrame(self)
        frame.setObjectName("panel")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(30, 45, 70, 46))
        frame.setGraphicsEffect(shadow)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 22)      # room for the soft shadow
        outer.addWidget(frame)

        card = QVBoxLayout(frame)
        card.setContentsMargins(14, 14, 14, 14)
        card.setSpacing(14)

        # header: icon tile + name + "state · stage · age"
        head = QHBoxLayout()
        head.setSpacing(10)
        tile = QLabel("🐱")
        tile.setObjectName("tile")
        tile.setFixedSize(40, 40)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_col = QVBoxLayout()
        name_col.setSpacing(1)
        self.title = QLabel(name_provider())
        self.title.setObjectName("title")
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("sub")
        name_col.addWidget(self.title)
        name_col.addWidget(self.subtitle)
        head.addWidget(tile)
        head.addLayout(name_col, 1)
        card.addLayout(head)

        # needs as three ring gauges
        rings = QHBoxLayout()
        rings.setSpacing(8)
        self.rings: dict[str, RingGauge] = {}
        for key, label, track, arc in RING_SPECS:
            col = QVBoxLayout()
            col.setSpacing(3)
            gauge = RingGauge(track, arc)
            cap = QLabel(label)
            cap.setObjectName("sub")
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(gauge, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(cap, 0, Qt.AlignmentFlag.AlignCenter)
            rings.addLayout(col, 1)
            self.rings[key] = gauge
        card.addLayout(rings)

        # CPU / Memory mini-card
        self.syscard = QFrame()
        self.syscard.setObjectName("syscard")
        sysv = QVBoxLayout(self.syscard)
        sysv.setContentsMargins(12, 10, 12, 10)
        sysv.setSpacing(8)
        self.sys_bars: dict[str, QProgressBar] = {}
        self.sys_values: dict[str, QLabel] = {}
        for key, label, arc in SYS_SPECS:
            row = QHBoxLayout()
            row.setSpacing(8)
            lab = QLabel(label)
            lab.setObjectName("sub")
            lab.setFixedWidth(50)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(4)
            bar.setStyleSheet(f"QProgressBar {{ background: #dde3ea; border: 0; border-radius: 2px; }}"
                              f"QProgressBar::chunk {{ background: {arc}; border-radius: 2px; }}")
            val = QLabel("—")
            val.setObjectName("sub")
            val.setFixedWidth(34)
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(lab)
            row.addWidget(bar, 1)
            row.addWidget(val)
            sysv.addLayout(row)
            self.sys_bars[key], self.sys_values[key] = bar, val
        card.addWidget(self.syscard)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)

    def set_system_provider(self, provider: Callable[[], tuple[float | None, float | None]]) -> None:
        self._system = provider

    def refresh(self) -> None:
        n = self._needs()
        state = ("a ghost" if n.ghost else "asleep" if n.asleep else "tired" if n.tired
                 else "hungry" if n.hungry else "sad" if self._sad() else "happy" if n.happy else "ok")
        self.title.setText(self._name())
        self.subtitle.setText(f"{state} · {n.stage} · {format_age(n.age_days(time.time()))}")
        for key, gauge in self.rings.items():
            gauge.set_value(getattr(n, key))
        self._refresh_system()

    def _refresh_system(self) -> None:
        stats = self._system() if self._system else None
        if stats is None:
            self.syscard.hide()
            for key in self.sys_values:
                self.sys_values[key].setText("—")
            return
        self.syscard.show()
        for key, value in zip(("cpu", "ram"), stats):
            if value is None:
                self.sys_bars[key].setValue(0)
                self.sys_values[key].setText("—")
            else:
                self.sys_bars[key].setValue(round(value))
                self.sys_values[key].setText(f"{round(value)}%")

    def show_near(self, anchor: QRect) -> None:
        """Show above `anchor` (the pet's window rect), kept inside the anchor's screen."""
        self.refresh()
        self.adjustSize()
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        y = anchor.top() - self.height() - 4
        if y < area.top():
            y = anchor.bottom() + 4
        x = max(area.left() + 4, min(x, area.right() - self.width() - 4))
        y = max(area.top() + 4, min(y, area.bottom() - self.height() - 4))
        self.move(QPoint(x, y))
        self.show()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

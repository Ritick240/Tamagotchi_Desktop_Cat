"""Small stats popup near the pet: Food / Happy / Energy bars, age, stage, care score."""
from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFrame, QGridLayout, QLabel, QProgressBar, QVBoxLayout, QWidget)

from .needs import Needs

STYLE = """
QFrame#panel { background: #22202f; border: 2px solid #5ecdba; border-radius: 6px; }
QLabel { color: #e8fff8; font-size: 8pt; }
QLabel#title { font-weight: bold; font-size: 9pt; color: #5ecdba; }
QLabel#sub { color: #a9b8c8; font-size: 7pt; }
QProgressBar { background: #3a3850; border: 1px solid #14131c; border-radius: 2px;
               height: 7px; text-align: center; color: transparent; }
QProgressBar::chunk { border-radius: 2px; }
"""
BAR_WIDTH = 96          # compact bar width (px)
BAR_COLORS = {"good": "#5ecdba", "mid": "#ffc446", "low": "#ff7896"}


def need_color(v: float) -> str:
    """Pet needs: higher is better (green), lower is bad (red)."""
    return BAR_COLORS["good"] if v >= 50 else BAR_COLORS["mid"] if v >= 25 else BAR_COLORS["low"]


def load_color(v: float) -> str:
    """System load: lower is calm (green), higher is hot (red)."""
    return BAR_COLORS["good"] if v < 60 else BAR_COLORS["mid"] if v < 85 else BAR_COLORS["low"]


def format_age(days: float) -> str:
    if days < 1 / 24:
        return f"{max(1, int(days * 24 * 60))} min"
    if days < 1:
        return f"{int(days * 24)} h"
    d = int(days)
    return f"{d} day" + ("" if d == 1 else "s")


class StatsPanel(QWidget):
    def __init__(self, needs_provider: Callable[[], Needs],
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
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)

        grid = QGridLayout(frame)
        grid.setContentsMargins(8, 5, 8, 6)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(2)
        self.title = QLabel(name_provider())
        self.title.setObjectName("title")
        grid.addWidget(self.title, 0, 0, 1, 3)
        self.bars: dict[str, QProgressBar] = {}
        self.values: dict[str, QLabel] = {}
        for row, (key, label) in enumerate((("hunger", "Food"), ("happiness", "Happy"),
                                            ("energy", "Energy")), start=1):
            grid.addWidget(QLabel(label), row, 0)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setFixedWidth(BAR_WIDTH)
            grid.addWidget(bar, row, 1)
            val = QLabel("0")
            val.setMinimumWidth(20)
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(val, row, 2)
            self.bars[key], self.values[key] = bar, val

        # System load (CPU / RAM): shown only when a system_provider is wired in.
        self.sys_bars: dict[str, QProgressBar] = {}
        self.sys_values: dict[str, QLabel] = {}
        self.sys_widgets: list[QWidget] = []
        for row, (key, label) in enumerate((("cpu", "CPU"), ("ram", "RAM")), start=4):
            name = QLabel(label)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setFixedWidth(BAR_WIDTH)
            val = QLabel("—")
            val.setMinimumWidth(20)
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(name, row, 0)
            grid.addWidget(bar, row, 1)
            grid.addWidget(val, row, 2)
            self.sys_bars[key], self.sys_values[key] = bar, val
            self.sys_widgets += [name, bar, val]

        self.sub = QLabel("")
        self.sub.setObjectName("sub")
        grid.addWidget(self.sub, 6, 0, 1, 3)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)

    def set_system_provider(self, provider: Callable[[], tuple[float | None, float | None]]) -> None:
        """Wire in a source of (cpu%, ram%) so the panel can show system load."""
        self._system = provider

    def refresh(self) -> None:
        n = self._needs()
        state = ("a ghost" if n.ghost else "asleep" if n.asleep else "tired" if n.tired else "hungry" if n.hungry
                 else "sad" if self._sad() else "happy" if n.happy else "ok")
        self.title.setText(f"{self._name()} · {n.stage}  —  {state}")
        for key, bar in self.bars.items():
            v = getattr(n, key)
            bar.setValue(round(v))
            bar.setStyleSheet(f"QProgressBar::chunk {{ background: {need_color(v)}; }}")
            self.values[key].setText(str(round(v)))
        self._refresh_system()
        self.sub.setText(f"Age {format_age(n.age_days(time.time()))} · care {n.care_score:.0f}%")

    def _refresh_system(self) -> None:
        """Fill the CPU / RAM bars, or hide them when there's no system reading."""
        stats = self._system() if self._system else None
        for key, value in zip(("cpu", "ram"), stats or (None, None)):
            bar, val = self.sys_bars[key], self.sys_values[key]
            if value is None:
                bar.setValue(0)
                val.setText("—")
            else:
                bar.setValue(round(value))
                bar.setStyleSheet(f"QProgressBar::chunk {{ background: {load_color(value)}; }}")
                val.setText(f"{round(value)}%")
        if stats is None:
            for w in self.sys_widgets:
                w.hide()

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

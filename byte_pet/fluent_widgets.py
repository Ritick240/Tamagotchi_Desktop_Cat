"""Small Windows 11 Fluent-style controls for the settings dialog: a pill toggle switch and a
segmented control. Both keep a Qt-standard API so they drop in for QCheckBox / a combo box."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QWidget

ACCENT = "#005fb8"


class ToggleSwitch(QCheckBox):
    """A checkbox painted as a Fluent pill toggle (keeps isChecked / setChecked / toggled)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(40, 22)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, 22)

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        on = self.isChecked()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        track = QColor(ACCENT if on else "#ffffff")
        border = QColor(ACCENT if on else "#8a93a3")
        knob = QColor("#ffffff" if on else "#5d6470")
        p.setPen(QPen(border, 1))
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0.5, 1.5, 39, 19), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(knob)
        p.drawEllipse(QRectF(23 if on else 3, 4.5, 13, 13))
        p.end()


class SegmentedControl(QWidget):
    """A row of mutually-exclusive buttons; exposes currentData()/setCurrentData() like a combo."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("seg")
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self._buttons: list[QPushButton] = []
        self._data: list[Any] = []
        self._current: Any = None

    def add_item(self, label: str, data: Any) -> None:
        b = QPushButton(label)
        b.setObjectName("segbtn")
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(28)
        b.clicked.connect(lambda _=False, d=data: self.setCurrentData(d))
        self.layout().addWidget(b)
        self._buttons.append(b)
        self._data.append(data)
        if self._current is None:
            self.setCurrentData(data)

    def setCurrentData(self, data: Any) -> None:  # noqa: N802
        self._current = data
        for b, d in zip(self._buttons, self._data):
            b.setChecked(d == data)
        self.changed.emit()

    def currentData(self) -> Any:  # noqa: N802
        return self._current

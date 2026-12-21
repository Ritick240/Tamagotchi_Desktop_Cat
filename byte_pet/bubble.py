"""A small speech bubble that floats above the pet. Click-through, never takes focus."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

PAD_X, PAD_Y, TAIL, RADIUS = 8, 5, 6, 7
MAX_TEXT_W = 220      # longer text wraps onto more lines
_WRAP = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
STYLES = {
    "normal": (QColor("#fdfdf8"), QColor("#22202f"), QColor("#22202f")),
    "urgent": (QColor("#fff1f4"), QColor("#c4304f"), QColor("#7a1630")),
    "sleepy": (QColor("#eef1ff"), QColor("#6f7fd8"), QColor("#2d356b")),
}


class SpeechBubble(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._text = ""
        self._style = "normal"
        self._font = QFont("Segoe UI", 9)
        self._font.setBold(True)
        self._anchor = QRect()

    @property
    def text(self) -> str:
        return self._text

    def say(self, text: str, style: str = "normal") -> None:
        """Show `text` (empty hides the bubble)."""
        if text == self._text and style == self._style:
            return
        self._text, self._style = text, style
        if not text:
            self.hide()
            return
        fm = QFontMetrics(self._font)
        r = fm.boundingRect(QRect(0, 0, MAX_TEXT_W, 10_000), int(_WRAP), text)
        w = r.width() + 2 * PAD_X + 2
        h = r.height() + 2 * PAD_Y + TAIL + 2
        self.setFixedSize(w, h)
        self._reposition()
        self.update()
        self.show()

    def follow(self, anchor: QRect) -> None:
        """Keep the bubble centred above `anchor` (the pet's window rect)."""
        self._anchor = QRect(anchor)
        if self._text:
            self._reposition()

    def _reposition(self) -> None:
        a = self._anchor
        if a.isNull():
            return
        pos = QPoint(a.center().x() - self.width() // 2, a.top() - self.height() + 6)
        if pos != self.pos():
            self.move(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        fill, border, ink = STYLES.get(self._style, STYLES["normal"])
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(1, 1, self.width() - 2, self.height() - TAIL - 2)
        path = QPainterPath()
        path.addRoundedRect(body, RADIUS, RADIUS)
        cx = self.width() / 2
        tail = QPainterPath()
        tail.moveTo(cx - TAIL, body.bottom() - 1)
        tail.lineTo(cx, body.bottom() + TAIL)
        tail.lineTo(cx + TAIL, body.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(QPen(border, 1.5))
        p.setBrush(fill)
        p.drawPath(path)
        p.setPen(ink)
        p.setFont(self._font)
        p.drawText(body, int(_WRAP), self._text)
        p.end()

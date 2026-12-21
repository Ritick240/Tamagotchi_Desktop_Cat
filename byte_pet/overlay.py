"""Shared setup for the pet's (and its visiting friend's) frameless, transparent, always-on-top windows."""
from __future__ import annotations

import logging

import win32con
import win32gui
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

log = logging.getLogger(__name__)

OVERLAY_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus)


def setup_overlay(widget: QWidget, extra_flags: Qt.WindowType = Qt.WindowType.Widget) -> None:
    """Frameless, translucent, topmost tool window that never takes focus."""
    widget.setWindowFlags(OVERLAY_FLAGS | extra_flags)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def assert_topmost(widget: QWidget) -> None:
    """The taskbar can rise above other topmost windows; quietly reclaim the top."""
    try:
        win32gui.SetWindowPos(
            int(widget.winId()), win32con.HWND_TOPMOST, 0, 0, 0, 0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
            | win32con.SWP_NOOWNERZORDER)
    except Exception:  # pragma: no cover - never crash the pet over z-order
        log.debug("SetWindowPos failed", exc_info=True)

"""Logging to %APPDATA%\\ByteBuddy\\logs (rotating), plus crash capture.

- byte.log: everything at INFO and above, rotated at 1 MB, 5 old files kept.
- Uncaught exceptions (main thread, other threads, and Qt slots, which PySide reports through
  sys.excepthook) are logged with their traceback instead of vanishing. The pet keeps running.
- faults.log: native crashes (segfaults in Qt or a driver) via faulthandler.
- Qt's own warnings go to the log too.
"""
from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import sys
import threading
from pathlib import Path

LOG_DIR = "logs"
LOG_FILE = "byte.log"
FAULT_FILE = "faults.log"
MAX_BYTES = 1_000_000
BACKUPS = 5
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

log = logging.getLogger("byte_pet")
_fault_file = None   # kept open for faulthandler


def setup_logging(app_dir: Path, level: int = logging.INFO) -> Path:
    """Configure the root logger; returns the log folder."""
    folder = app_dir / LOG_DIR
    folder.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    fh = logging.handlers.RotatingFileHandler(folder / LOG_FILE, maxBytes=MAX_BYTES,
                                              backupCount=BACKUPS, encoding="utf-8", delay=True)
    fh.setFormatter(logging.Formatter(FORMAT))
    root.addHandler(fh)
    if sys.stderr is not None:          # a console (dev run); none under pythonw / the exe
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(sh)
    _install_crash_hooks(folder)
    return folder


def _install_crash_hooks(folder: Path) -> None:
    global _fault_file

    def excepthook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("uncaught exception", exc_info=(exc_type, exc, tb))

    def thread_hook(args: threading.ExceptHookArgs) -> None:
        log.critical("uncaught exception in thread %s",
                     args.thread.name if args.thread else "?",
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = excepthook
    threading.excepthook = thread_hook
    try:
        if _fault_file is None:
            _fault_file = open(folder / FAULT_FILE, "a", encoding="utf-8")
        faulthandler.enable(_fault_file)
    except OSError:
        log.warning("could not enable faulthandler", exc_info=True)


def route_qt_messages() -> None:
    """Send Qt's qWarning/qCritical output to the log (call after importing PySide6)."""
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    qt_log = logging.getLogger("qt")
    levels = {QtMsgType.QtDebugMsg: logging.DEBUG, QtMsgType.QtInfoMsg: logging.INFO,
              QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
              QtMsgType.QtFatalMsg: logging.CRITICAL}

    def handler(mode, _context, message) -> None:
        qt_log.log(levels.get(mode, logging.WARNING), "%s", message)

    qInstallMessageHandler(handler)

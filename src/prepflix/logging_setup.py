"""Rotating file logging, plus console logging when a console is actually attached."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from prepflix.config import log_dir

_FORMAT = "%(asctime)s %(levelname)-7s %(name)-28s %(message)s"
_MAX_BYTES = 2 * 1024 * 1024
_BACKUPS = 3


def configure_logging(level: int = logging.INFO, to_console: bool = True) -> None:
    """Idempotent root logger setup. Safe to call from both the CLI and the GUI."""
    root = logging.getLogger()
    if root.handlers:
        return

    root.setLevel(level)
    formatter = logging.Formatter(_FORMAT)

    directory = log_dir()
    directory.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        directory / "prepflix.log", maxBytes=_MAX_BYTES, backupCount=_BACKUPS, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # sys.stderr is None in a windowed PyInstaller build, so guard before adding a handler.
    if to_console and sys.stderr is not None:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)

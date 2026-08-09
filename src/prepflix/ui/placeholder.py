"""Empty-state text for item views, which Qt has no built-in support for."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from prepflix.ui import theme


def paint_placeholder(viewport: QWidget, text: str) -> None:
    """Draw centred muted text over an empty view. Call from `paintEvent`."""
    painter = QPainter(viewport)
    painter.setPen(QColor(theme.TEXT_FAINT))
    painter.drawText(viewport.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()

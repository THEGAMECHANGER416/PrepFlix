"""Collapsible live view of ffmpeg output."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

# Old lines are dropped rather than accumulated, so a long job cannot grow without bound.
_MAX_LINES = 500


class LogView(QWidget):
    """Hidden by default; useful when something goes wrong and the details matter."""

    def __init__(self) -> None:
        super().__init__()
        self._toggle = QPushButton("Show details")
        self._toggle.setProperty("role", "link")
        self._toggle.setCheckable(True)
        self._toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle.toggled.connect(self._on_toggled)

        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._text.setMaximumBlockCount(_MAX_LINES)
        self._text.setMinimumHeight(140)
        self._text.setVisible(False)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self._toggle)
        header.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addWidget(self._text)

    def append(self, line: str) -> None:
        self._text.appendPlainText(line)

    def clear(self) -> None:
        self._text.clear()

    def _on_toggled(self, shown: bool) -> None:
        self._text.setVisible(shown)
        self._toggle.setText("Hide details" if shown else "Show details")

"""A labelled file picker that also accepts drag-and-drop."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from prepflix.ui.styling import restyle


class FileDropZone(QFrame):
    """Accepts one file, by drop or by dialog, restricted to a set of extensions."""

    file_selected = Signal(Path)

    def __init__(self, title: str, hint: str, extensions: Iterable[str], filter_text: str) -> None:
        super().__init__()
        self._extensions = {ext.lower() for ext in extensions}
        self._filter_text = filter_text
        self._hint = hint
        self._path: Path | None = None

        self.setProperty("role", "dropzone")
        self.setProperty("state", "empty")
        self.setAcceptDrops(True)

        self._title = QLabel(title.upper())
        self._title.setProperty("role", "caption")

        self._value = QLabel(hint)
        self._value.setProperty("role", "muted")
        # Elide long paths rather than letting them stretch the window.
        self._value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._browse = QPushButton("Browse")
        self._browse.clicked.connect(self._open_dialog)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        text.addWidget(self._title)
        text.addWidget(self._value)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(16, 12, 12, 12)
        self._layout.setSpacing(8)
        self._layout.addLayout(text, stretch=1)
        self._layout.addWidget(self._browse, alignment=Qt.AlignmentFlag.AlignVCenter)

    def add_action(self, button: QPushButton) -> None:
        """Add another button beside Browse, for subclasses that offer a second input mode."""
        self._layout.insertWidget(
            self._layout.count() - 1, button, alignment=Qt.AlignmentFlag.AlignVCenter
        )

    def show_value(self, text: str, tooltip: str = "") -> None:
        """Display a filled state that did not come from a file on disk."""
        self._value.setText(text)
        self._value.setToolTip(tooltip)
        self._value.setProperty("role", "path")
        self._set_state("filled")

    @property
    def path(self) -> Path | None:
        return self._path

    def set_path(self, path: Path) -> None:
        self._path = path
        self._value.setText(path.name)
        self._value.setToolTip(str(path))
        self._value.setProperty("role", "path")
        self._set_state("filled")
        self.file_selected.emit(path)

    def clear(self) -> None:
        self._path = None
        self._value.setText(self._hint)
        self._value.setToolTip("")
        self._value.setProperty("role", "muted")
        self._set_state("empty")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 - Qt naming
        if self._first_accepted(event.mimeData().urls()) is not None:
            self._set_state("active")
            event.acceptProposedAction()

    def dragLeaveEvent(self, event: object) -> None:  # noqa: N802, ARG002 - Qt naming
        self._set_state("filled" if self._path else "empty")

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 - Qt naming
        candidate = self._first_accepted(event.mimeData().urls())
        if candidate is None:
            self._set_state("filled" if self._path else "empty")
            return
        self.set_path(candidate)
        event.acceptProposedAction()

    def _first_accepted(self, urls: Iterable[object]) -> Path | None:
        """The first dropped local file whose extension we handle."""
        for url in urls:
            local = getattr(url, "toLocalFile", lambda: "")()
            if not local:
                continue
            candidate = Path(local)
            if candidate.suffix.lower() in self._extensions and candidate.is_file():
                return candidate
        return None

    def _open_dialog(self) -> None:
        start = str(self._path.parent) if self._path else ""
        chosen, _ = QFileDialog.getOpenFileName(self, self._title.text(), start, self._filter_text)
        if chosen:
            self.set_path(Path(chosen))

    def _set_state(self, state: str) -> None:
        self.setProperty("state", state)
        restyle(self, self._value)

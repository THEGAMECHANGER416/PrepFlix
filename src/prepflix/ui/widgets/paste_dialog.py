"""A dialog for pasting a segment list instead of picking a file off disk."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from prepflix.adapters.parsing.segment_json import SegmentJsonLoader
from prepflix.domain.errors import InvalidSegmentsError
from prepflix.domain.models import summarize_types
from prepflix.formatting import duration

_PLACEHOLDER = """[
  { "id": 420, "start": 812348, "finish": 971701, "type": "Sex", "isPending": false }
]"""

_PROMPT = "Paste the scene list below. Times are in milliseconds."


class PasteJsonDialog(QDialog):
    """
    Collects a pasted segment list, validating as the user types.

    Validation runs through the very same loader the pipeline uses, so anything accepted
    here is guaranteed to load later - the dialog cannot drift from the real parser.
    """

    def __init__(self, parent: QWidget | None = None, initial: str = "") -> None:
        super().__init__(parent)
        self._loader = SegmentJsonLoader()

        self.setWindowTitle("Paste segment list")
        self.setMinimumSize(560, 460)

        prompt = QLabel(_PROMPT)
        prompt.setProperty("role", "muted")

        self._editor = QPlainTextEdit()
        self._editor.setPlaceholderText(_PLACEHOLDER)
        self._editor.setPlainText(initial)
        self._editor.textChanged.connect(self._validate)

        self._status = QLabel("")
        self._status.setWordWrap(True)

        paste = QPushButton("Paste from clipboard")
        paste.setProperty("role", "link")
        paste.clicked.connect(self._paste_clipboard)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        self._ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok.setText("Use this list")
        self._ok.setProperty("role", "primary")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        layout.addWidget(prompt)
        layout.addWidget(paste, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self._editor, stretch=1)
        layout.addWidget(self._status)
        layout.addWidget(self._buttons)

        # Offer the clipboard straight away when opening with nothing to edit.
        if not initial and self._clipboard_looks_like_json():
            self._paste_clipboard()
        self._validate()

    @property
    def text(self) -> str:
        return self._editor.toPlainText()

    def _clipboard_looks_like_json(self) -> bool:
        candidate = QGuiApplication.clipboard().text().strip()
        return candidate.startswith(("[", "{"))

    def _paste_clipboard(self) -> None:
        self._editor.setPlainText(QGuiApplication.clipboard().text())

    def _validate(self) -> None:
        """Parse on every keystroke and report what was understood, or what went wrong."""
        text = self.text
        if not text.strip():
            self._report("", ok=False, role="muted")
            return

        try:
            segments = self._loader.parse(text, source="Pasted JSON")
        except InvalidSegmentsError as exc:
            self._report(str(exc), ok=False, role="danger")
            return

        summaries = summarize_types(segments)
        total = duration(sum(s.duration_s for s in segments))
        categories = ", ".join(s.type for s in summaries)
        self._report(
            f"{len(segments)} segment(s), {total} in total - {categories}",
            ok=True,
            role="success",
        )

    def _report(self, message: str, *, ok: bool, role: str) -> None:
        self._status.setText(message)
        self._status.setProperty("role", role)
        style = self._status.style()
        style.unpolish(self._status)
        style.polish(self._status)
        self._ok.setEnabled(ok)

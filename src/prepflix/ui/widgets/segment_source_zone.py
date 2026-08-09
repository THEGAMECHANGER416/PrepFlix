"""
The segment-list input, which accepts either a file or pasted JSON.

Extends `FileDropZone` rather than modifying it: drag-and-drop and the file dialog keep
working exactly as before, and pasting is added alongside them.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QPushButton

from prepflix.domain.models import SegmentSource
from prepflix.ui.widgets.drop_zone import FileDropZone
from prepflix.ui.widgets.paste_dialog import PasteJsonDialog

_TITLE = "Segment list"
_HINT = "Drop the scene JSON here, or paste it"
_FILTER = "Segment lists (*.json);;All files (*)"


class SegmentSourceZone(FileDropZone):
    """A drop zone whose value is a `SegmentSource`, from disk or from the clipboard."""

    source_changed = Signal(SegmentSource)

    def __init__(self) -> None:
        super().__init__(_TITLE, _HINT, {".json"}, _FILTER)
        self._source: SegmentSource | None = None

        self._paste = QPushButton("Paste")
        self._paste.setToolTip("Paste a segment list instead of choosing a file")
        self._paste.clicked.connect(self._open_paste_dialog)
        self.add_action(self._paste)

        # Picking or dropping a file is just one of the two ways to set the source.
        self.file_selected.connect(self._on_file_selected)

    @property
    def source(self) -> SegmentSource | None:
        return self._source

    def set_busy(self, busy: bool) -> None:
        self.setEnabled(not busy)

    def _on_file_selected(self, path: Path) -> None:
        self._set_source(SegmentSource.from_file(path))

    def _open_paste_dialog(self) -> None:
        existing = self._source.text if self._source and self._source.is_inline else ""
        dialog = PasteJsonDialog(self, initial=existing or "")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        source = SegmentSource.from_text(dialog.text)
        self.show_value(source.label, "Pasted segment list")
        self._set_source(source)

    def _set_source(self, source: SegmentSource) -> None:
        self._source = source
        self.source_changed.emit(source)

"""Per-category checkboxes showing how much each type of scene removes."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPaintEvent
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from prepflix.domain.models import TypeSummary
from prepflix.formatting import duration
from prepflix.ui.placeholder import paint_placeholder

_COLUMNS = ("Category", "Segments", "Time removed")

_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_ALIGNMENTS = (_LEFT, _RIGHT, _RIGHT)

_EMPTY_TEXT = "Categories appear here once a segment list is loaded"


class SegmentTable(QTableWidget):
    """Lists every `type` found in the JSON, all ticked by default."""

    selection_changed = Signal()

    def __init__(self) -> None:
        super().__init__(0, len(_COLUMNS))
        self.setHorizontalHeaderLabels(_COLUMNS)
        self.verticalHeader().setVisible(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.setShowGrid(False)
        self.setMinimumHeight(180)

        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setHighlightSections(False)

        # Header items default to centred, which reads as misaligned against left-aligned cells.
        for column, alignment in enumerate(_ALIGNMENTS):
            item = self.horizontalHeaderItem(column)
            if item is not None:
                item.setTextAlignment(alignment)

        self.itemChanged.connect(self._on_item_changed)

    def set_summaries(self, summaries: Sequence[TypeSummary]) -> None:
        """Repopulate the table, preserving any categories the user already unticked."""
        unticked = self._unticked()

        self.blockSignals(True)
        self.setRowCount(len(summaries))
        for row, summary in enumerate(summaries):
            name = QTableWidgetItem(summary.type)
            name.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            checked = summary.type not in unticked
            name.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

            self.setItem(row, 0, name)
            self.setItem(row, 1, self._readonly(str(summary.count), _ALIGNMENTS[1]))
            self.setItem(row, 2, self._readonly(duration(summary.total_duration), _ALIGNMENTS[2]))
        self.blockSignals(False)

    def enabled_types(self) -> frozenset[str] | None:
        """Ticked categories, or None when everything is ticked, meaning no filter."""
        ticked = set()
        total = self.rowCount()
        for row in range(total):
            item = self.item(row, 0)
            if item is not None and item.checkState() is Qt.CheckState.Checked:
                ticked.add(item.text())
        return None if len(ticked) == total else frozenset(ticked)

    def clear_all(self) -> None:
        self.setRowCount(0)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt naming
        super().paintEvent(event)
        if self.rowCount() == 0:
            paint_placeholder(self.viewport(), _EMPTY_TEXT)

    def _unticked(self) -> set[str]:
        names = set()
        for row in range(self.rowCount()):
            item = self.item(row, 0)
            if item is not None and item.checkState() is Qt.CheckState.Unchecked:
                names.add(item.text())
        return names

    def _readonly(self, text: str, alignment: Qt.AlignmentFlag) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setTextAlignment(alignment)
        return item

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self.selection_changed.emit()

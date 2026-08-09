"""The list of queued jobs and their outcomes."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPaintEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from prepflix.services.job_queue import JobStatus, QueuedJob
from prepflix.ui import theme
from prepflix.ui.placeholder import paint_placeholder

_COLUMNS = ("File", "Engine", "Status", "Details")

_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

_EMPTY_TEXT = "Nothing queued - press Clean up to run the current file"


class _QueueTable(QTableWidget):
    """Table that shows guidance instead of an empty box when there is no work."""

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt naming
        super().paintEvent(event)
        if self.rowCount() == 0:
            paint_placeholder(self.viewport(), _EMPTY_TEXT)

_STATUS_COLOURS = {
    JobStatus.COMPLETED: theme.SUCCESS,
    JobStatus.FAILED: theme.DANGER,
    JobStatus.CANCELLED: theme.WARNING,
    JobStatus.RUNNING: theme.ACCENT,
}


class QueuePanel(QWidget):
    """Shows queued work and lets the user drop entries that are no longer wanted."""

    remove_requested = Signal(int)
    clear_finished_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._table = _QueueTable(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setShowGrid(False)
        self._table.setMinimumHeight(130)

        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(len(_COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(_COLUMNS) - 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setHighlightSections(False)

        # Header items default to centred, which reads as misaligned against the cells.
        for column in range(len(_COLUMNS)):
            item = self._table.horizontalHeaderItem(column)
            if item is not None:
                item.setTextAlignment(_LEFT)

        self._remove = QPushButton("Remove selected")
        self._remove.setProperty("role", "link")
        self._remove.clicked.connect(self._emit_remove)
        clear = QPushButton("Clear finished")
        clear.setProperty("role", "link")
        clear.clicked.connect(self.clear_finished_requested.emit)

        buttons = QHBoxLayout()
        buttons.setSpacing(14)
        buttons.addStretch(1)
        buttons.addWidget(self._remove)
        buttons.addWidget(clear)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self._table)
        layout.addLayout(buttons)

    def refresh(self, jobs: Sequence[QueuedJob]) -> None:
        self._table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            self._table.setItem(row, 0, self._cell(job.name, job.id))
            self._table.setItem(row, 1, self._cell(job.spec.engine.value))
            self._table.setItem(row, 2, self._status_cell(job))
            self._table.setItem(row, 3, self._cell(self._details(job)))

    def set_busy(self, busy: bool) -> None:
        self._remove.setEnabled(not busy)

    def _details(self, job: QueuedJob) -> str:
        if job.error:
            return job.error
        if job.result is None:
            return ""
        warnings = len(job.result.warnings)
        suffix = f", {warnings} warning(s)" if warnings else ""
        return f"{job.result.subtitle_tracks} subtitle track(s){suffix}"

    def _cell(self, text: str, job_id: int | None = None) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        if job_id is not None:
            item.setData(Qt.ItemDataRole.UserRole, job_id)
        return item

    def _status_cell(self, job: QueuedJob) -> QTableWidgetItem:
        item = QTableWidgetItem(job.status.value.capitalize())
        colour = _STATUS_COLOURS.get(job.status)
        if colour:
            item.setForeground(QColor(colour))
        return item

    def _emit_remove(self) -> None:
        for index in self._table.selectionModel().selectedRows():
            item = self._table.item(index.row(), 0)
            if item is not None:
                self.remove_requested.emit(int(item.data(Qt.ItemDataRole.UserRole)))

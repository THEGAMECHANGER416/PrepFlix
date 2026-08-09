"""
The main window.

It owns no domain logic of its own: it collects choices, asks `EditService` to plan, shows
the plan, and hands work to the queue. Everything slow runs on a worker thread.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from prepflix import APP_NAME, __version__
from prepflix.app import Container, build_container
from prepflix.assets import icon_path
from prepflix.config import VIDEO_EXTENSIONS, AppSettings, default_output_path
from prepflix.domain.errors import PrepflixError
from prepflix.domain.models import JobSpec
from prepflix.formatting import duration, timecode
from prepflix.logging_setup import configure_logging
from prepflix.ports.progress import CancelToken
from prepflix.services.job_planner import EditPlan
from prepflix.services.job_queue import JobStatus, QueuedJob
from prepflix.ui import theme
from prepflix.ui.styling import restyle
from prepflix.ui.widgets.drop_zone import FileDropZone
from prepflix.ui.widgets.log_view import LogView
from prepflix.ui.widgets.options_panel import OptionsPanel
from prepflix.ui.widgets.queue_panel import QueuePanel
from prepflix.ui.widgets.segment_source_zone import SegmentSourceZone
from prepflix.ui.widgets.segment_table import SegmentTable
from prepflix.ui.workers import PlanWorker, QtProgressSink, QueueWorker

logger = logging.getLogger(__name__)

# Options can change on every keystroke, so replanning waits for the user to settle.
_REPLAN_DELAY_MS = 300

_VIDEO_FILTER = "Video files (*.mkv *.mp4 *.m4v *.avi *.mov *.webm *.ts *.m2ts);;All files (*)"
_JSON_FILTER = "Segment lists (*.json);;All files (*)"

_IDLE_SUMMARY = "Choose a video and a segment list to begin."


class MainWindow(QMainWindow):
    """Single-window interface: pick two files, review the plan, run it."""

    def __init__(self, container: Container) -> None:
        super().__init__()
        self._container = container
        self._plan: EditPlan | None = None
        self._plan_worker: PlanWorker | None = None
        self._queue_worker: QueueWorker | None = None
        self._cancel = CancelToken()

        self.setWindowTitle(f"{APP_NAME} {__version__}")
        icon = icon_path()
        if icon is not None:
            self.setWindowIcon(QIcon(str(icon)))
        self.setMinimumSize(1040, 780)
        self.resize(1120, 820)

        self._replan_timer = QTimer(self)
        self._replan_timer.setSingleShot(True)
        self._replan_timer.timeout.connect(self._replan)

        self._build_ui()
        self._connect()
        self._update_actions()

    # -- construction ---------------------------------------------------------------

    def _build_ui(self) -> None:
        self._video_zone = FileDropZone(
            "Video file", "Drop a movie or episode here", VIDEO_EXTENSIONS, _VIDEO_FILTER
        )
        self._json_zone = SegmentSourceZone()

        self._segments = SegmentTable()
        self._options = OptionsPanel(self._container.settings)

        self._summary = QLabel(_IDLE_SUMMARY)
        self._summary.setProperty("role", "title")
        self._summary.setWordWrap(True)

        self._warnings = QLabel("")
        self._warnings.setProperty("role", "warning")
        self._warnings.setWordWrap(True)
        self._warnings.setVisible(False)

        self._queue_panel = QueuePanel()
        self._log = LogView()

        self._add_button = QPushButton("Add to queue")
        self._start_button = QPushButton("Clean up")
        self._start_button.setProperty("role", "primary")
        self._cancel_button = QPushButton("Cancel")
        self._cancel_button.setVisible(False)

        sources = QHBoxLayout()
        sources.setSpacing(12)
        sources.addWidget(self._video_zone)
        sources.addWidget(self._json_zone)

        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(self._segments, stretch=4)
        middle.addWidget(self._options, stretch=5)

        layout = QVBoxLayout()
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)
        layout.addLayout(sources)
        layout.addWidget(self._section("What to remove"))
        layout.addLayout(middle)
        layout.addWidget(self._summary)
        layout.addWidget(self._warnings)
        layout.addWidget(self._build_run_bar())
        layout.addWidget(self._section("Queue"))
        layout.addWidget(self._queue_panel, stretch=1)
        layout.addWidget(self._log)

        root = QWidget()
        root.setObjectName("Root")
        root.setLayout(layout)
        self.setCentralWidget(root)

    def _build_run_bar(self) -> QWidget:
        """Progress and the action buttons share a row, so no gap is left when idle."""
        self._stage = QLabel("")
        self._stage.setProperty("role", "muted")

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setTextVisible(False)
        self._progress.setFixedWidth(220)
        self._progress.setVisible(False)

        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(self._stage)
        row.addWidget(self._progress)
        row.addStretch(1)
        row.addWidget(self._add_button)
        row.addWidget(self._cancel_button)
        row.addWidget(self._start_button)
        return bar

    def _section(self, text: str) -> QLabel:
        label = QLabel(text.upper())
        label.setProperty("role", "section")
        return label

    def _connect(self) -> None:
        self._video_zone.file_selected.connect(self._on_video_chosen)
        self._json_zone.source_changed.connect(lambda _: self._schedule_replan())
        self._segments.selection_changed.connect(self._schedule_replan)
        self._options.options_changed.connect(self._schedule_replan)

        self._add_button.clicked.connect(self._add_to_queue)
        self._start_button.clicked.connect(self._start)
        self._cancel_button.clicked.connect(self._request_cancel)

        self._queue_panel.remove_requested.connect(self._remove_job)
        self._queue_panel.clear_finished_requested.connect(self._clear_finished)

    # -- planning -------------------------------------------------------------------

    def _on_video_chosen(self, path: Path) -> None:
        """Pre-fill the output path, and adopt a same-named JSON when one sits alongside."""
        self._options.set_output_path(default_output_path(path))
        sibling = path.with_suffix(".json")
        if self._json_zone.source is None and sibling.is_file():
            self._json_zone.set_path(sibling)
        else:
            self._schedule_replan()

    def _schedule_replan(self) -> None:
        self._replan_timer.start(_REPLAN_DELAY_MS)

    def _current_spec(self) -> JobSpec | None:
        video = self._video_zone.path
        segments = self._json_zone.source
        output = self._options.output_path
        if video is None or segments is None or output is None:
            return None
        return JobSpec(
            video_path=video,
            segments=segments,
            output_path=output,
            engine=self._options.engine,
            padding_s=self._options.padding_s,
            include_pending=self._options.include_pending,
            enabled_types=self._segments.enabled_types(),
        )

    def _replan(self) -> None:
        spec = self._current_spec()
        if spec is None or self._is_busy():
            return

        self._set_summary("Reading files...", failed=False)
        worker = PlanWorker(self._container.service, spec)
        worker.planned.connect(self._on_planned)
        worker.failed.connect(self._on_plan_failed)
        worker.finished.connect(worker.deleteLater)
        self._plan_worker = worker
        worker.start()

    def _on_planned(self, plan: EditPlan) -> None:
        self._plan = plan
        self._segments.set_summaries(plan.type_summaries)
        self._set_summary(
            f"Removing {len(plan.timeline.cuts)} region(s), "
            f"{duration(plan.timeline.removed_duration)} of "
            f"{timecode(plan.info.duration)}, leaving {timecode(plan.expected_duration)}.",
            failed=False,
        )
        self._show_warnings(plan.warnings)
        self._update_actions()

    def _on_plan_failed(self, message: str) -> None:
        self._plan = None
        self._segments.clear_all()
        self._set_summary(message, failed=True)
        self._show_warnings(())
        self._update_actions()

    def _set_summary(self, text: str, *, failed: bool) -> None:
        self._summary.setText(text)
        self._summary.setProperty("role", "danger" if failed else "title")
        restyle(self._summary)

    def _show_warnings(self, warnings: tuple[str, ...]) -> None:
        self._warnings.setText("\n".join(f"! {w}" for w in warnings))
        self._warnings.setVisible(bool(warnings))

    # -- running --------------------------------------------------------------------

    def _add_to_queue(self) -> None:
        spec = self._current_spec()
        if spec is None:
            return
        self._container.queue.add(spec)
        self._queue_panel.refresh(self._container.queue.jobs)
        self._update_actions()

    def _start(self) -> None:
        if not self._container.queue.pending:
            self._add_to_queue()
        if not self._container.queue.pending:
            return

        self._cancel = CancelToken()
        sink = QtProgressSink()
        sink.stage_changed.connect(self._stage.setText)
        sink.progress_changed.connect(self._progress.setValue)
        sink.line_logged.connect(self._log.append)
        sink.warning_raised.connect(self._log.append)

        worker = QueueWorker(self._container.queue, sink, self._cancel)
        worker.job_changed.connect(self._on_job_changed)
        worker.all_finished.connect(self._on_all_finished)
        worker.finished.connect(worker.deleteLater)
        self._queue_worker = worker

        self._log.clear()
        self._progress.setValue(0)
        self._progress.setVisible(True)
        self._set_busy(True)
        worker.start()

    def _request_cancel(self) -> None:
        self._cancel.cancel()
        self._stage.setText("Cancelling...")
        self._cancel_button.setEnabled(False)

    def _on_job_changed(self, job: QueuedJob) -> None:
        self._queue_panel.refresh(self._container.queue.jobs)
        if job.result is not None and job.result.warnings:
            self._show_warnings(job.result.warnings)

    def _on_all_finished(self) -> None:
        self._queue_worker = None
        self._set_busy(False)
        self._progress.setVisible(False)
        self._queue_panel.refresh(self._container.queue.jobs)

        failures = [j for j in self._container.queue.jobs if j.status is JobStatus.FAILED]
        if failures:
            self._stage.setText(f"{len(failures)} job(s) failed - see the queue for details.")
        else:
            self._stage.setText("All done.")

    def _remove_job(self, job_id: int) -> None:
        self._container.queue.remove(job_id)
        self._queue_panel.refresh(self._container.queue.jobs)
        self._update_actions()

    def _clear_finished(self) -> None:
        self._container.queue.clear_finished()
        self._queue_panel.refresh(self._container.queue.jobs)
        self._update_actions()

    # -- state ----------------------------------------------------------------------

    def _is_busy(self) -> bool:
        return self._queue_worker is not None and self._queue_worker.isRunning()

    def _set_busy(self, busy: bool) -> None:
        self._cancel_button.setVisible(busy)
        self._cancel_button.setEnabled(busy)
        self._options.set_busy(busy)
        self._queue_panel.set_busy(busy)
        self._video_zone.setEnabled(not busy)
        self._json_zone.setEnabled(not busy)
        self._segments.setEnabled(not busy)
        self._update_actions()

    def _update_actions(self) -> None:
        ready = self._plan is not None and not self._is_busy()
        self._add_button.setEnabled(ready)
        self._start_button.setEnabled(
            not self._is_busy() and (ready or bool(self._container.queue.pending))
        )

    def closeEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        """Stop any running job cleanly so no ffmpeg process is orphaned."""
        if self._is_busy():
            self._cancel.cancel()
            if self._queue_worker is not None:
                self._queue_worker.wait(10_000)
        super().closeEvent(event)  # type: ignore[arg-type]


def _claim_taskbar_identity() -> None:
    """
    Tell Windows this process is its own application.

    Without an explicit AppUserModelID the taskbar groups the window under whichever
    interpreter launched it and shows that program's icon instead of ours.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"Prepflix.{APP_NAME}")
    except (AttributeError, OSError) as exc:  # pragma: no cover - cosmetic only
        logger.debug("Could not set the taskbar identity: %s", exc)


def run_gui() -> int:
    """Entry point used when PrepFlix is launched without CLI arguments."""
    configure_logging()
    _claim_taskbar_identity()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(theme.STYLESHEET)

    icon = icon_path()
    if icon is not None:
        app.setWindowIcon(QIcon(str(icon)))

    try:
        container = build_container(AppSettings())
    except PrepflixError as exc:
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 1

    window = MainWindow(container)
    window.show()
    return app.exec()

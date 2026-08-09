"""
Background threads.

Every call into `EditService` happens here rather than on the GUI thread, and results come
back as Qt signals. Nothing in this module touches a widget, which is what keeps the
long-running work and the interface fully decoupled.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QThread, Signal

from prepflix.domain.errors import PrepflixError
from prepflix.domain.models import JobSpec
from prepflix.ports.progress import CancelToken
from prepflix.services.edit_service import EditService
from prepflix.services.job_queue import JobQueue, QueuedJob

logger = logging.getLogger(__name__)

# Log lines arrive faster than a text widget can render, so only keep the useful ones.
_LOG_NOISE = ("frame=", "size=", "bitrate=", "speed=")


class QtProgressSink(QObject):
    """`ProgressSink` that re-emits everything as thread-safe Qt signals."""

    stage_changed = Signal(str)
    progress_changed = Signal(int)
    line_logged = Signal(str)
    warning_raised = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._last_percent = -1

    def on_stage(self, stage: str) -> None:
        self.stage_changed.emit(stage)

    def on_progress(self, fraction: float) -> None:
        # Emitting per ffmpeg frame would flood the event loop; whole percents are enough.
        percent = int(min(100, max(0, fraction * 100)))
        if percent != self._last_percent:
            self._last_percent = percent
            self.progress_changed.emit(percent)

    def on_log(self, line: str) -> None:
        if not line.startswith(_LOG_NOISE):
            self.line_logged.emit(line)

    def on_warning(self, message: str) -> None:
        self.warning_raised.emit(message)


class PlanWorker(QThread):
    """Plans a job off the GUI thread so choosing a file never freezes the window."""

    planned = Signal(object)
    failed = Signal(str)

    def __init__(self, service: EditService, spec: JobSpec) -> None:
        super().__init__()
        self._service = service
        self._spec = spec

    def run(self) -> None:
        try:
            self.planned.emit(self._service.plan(self._spec))
        except PrepflixError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - a planning crash must not kill the window
            logger.exception("Planning failed")
            self.failed.emit(f"Unexpected error while planning: {exc}")


class QueueWorker(QThread):
    """Runs every pending job in order, reporting progress and per-job status changes."""

    job_changed = Signal(object)
    all_finished = Signal()

    def __init__(self, queue: JobQueue, sink: QtProgressSink, cancel: CancelToken) -> None:
        super().__init__()
        self._queue = queue
        self._sink = sink
        self._cancel = cancel

    def run(self) -> None:
        try:
            for job in self._queue.run_all(self._sink, self._cancel, self._on_change):
                logger.info("Job %s finished with status %s", job.name, job.status)
        finally:
            self.all_finished.emit()

    def _on_change(self, job: QueuedJob) -> None:
        self.job_changed.emit(job)

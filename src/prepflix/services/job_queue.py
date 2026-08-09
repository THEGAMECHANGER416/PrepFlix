"""
Sequential job queue.

Jobs run one at a time on purpose: ffmpeg already saturates disk and CPU, so running two
at once makes both slower and makes progress reporting meaningless.
"""

from __future__ import annotations

import itertools
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum

from prepflix.domain.errors import JobCancelledError, PrepflixError
from prepflix.domain.models import JobResult, JobSpec
from prepflix.ports.progress import CancelToken, ProgressSink
from prepflix.services.edit_service import EditService

logger = logging.getLogger(__name__)

_ids = itertools.count(1)


class JobStatus(StrEnum):
    """Lifecycle of a single queued job."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class QueuedJob:
    """One entry in the queue, mutated in place as it progresses."""

    spec: JobSpec
    id: int = field(default_factory=lambda: next(_ids))
    status: JobStatus = JobStatus.PENDING
    result: JobResult | None = None
    error: str | None = None

    @property
    def name(self) -> str:
        return self.spec.video_path.name

    @property
    def is_finished(self) -> bool:
        return self.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED)


# Called before and after each job so the UI can refresh a row without polling.
JobListener = Callable[[QueuedJob], None]


class JobQueue:
    """Holds pending work and runs it in order against a single `EditService`."""

    def __init__(self, service: EditService) -> None:
        self._service = service
        self._jobs: list[QueuedJob] = []

    @property
    def jobs(self) -> tuple[QueuedJob, ...]:
        return tuple(self._jobs)

    @property
    def pending(self) -> tuple[QueuedJob, ...]:
        return tuple(job for job in self._jobs if job.status is JobStatus.PENDING)

    def add(self, spec: JobSpec) -> QueuedJob:
        job = QueuedJob(spec=spec)
        self._jobs.append(job)
        return job

    def remove(self, job_id: int) -> None:
        self._jobs = [job for job in self._jobs if job.id != job_id]

    def clear_finished(self) -> None:
        self._jobs = [job for job in self._jobs if not job.is_finished]

    def run_all(
        self,
        progress: ProgressSink,
        cancel: CancelToken,
        on_change: JobListener | None = None,
    ) -> Iterator[QueuedJob]:
        """
        Run every pending job, yielding each as it finishes.

        A failure stops that job only; the rest of the queue still runs, because one bad
        segment list should not strand a whole season of episodes.
        """
        for job in self.pending:
            if cancel.is_cancelled:
                job.status = JobStatus.CANCELLED
                self._notify(on_change, job)
                yield job
                continue

            job.status = JobStatus.RUNNING
            self._notify(on_change, job)
            self._run_one(job, progress, cancel)
            self._notify(on_change, job)
            yield job

    def _run_one(self, job: QueuedJob, progress: ProgressSink, cancel: CancelToken) -> None:
        try:
            job.result = self._service.run(job.spec, progress, cancel)
            job.status = JobStatus.COMPLETED
        except JobCancelledError:
            job.status = JobStatus.CANCELLED
            job.error = "Cancelled."
        except PrepflixError as exc:
            logger.exception("Job failed: %s", job.name)
            job.status = JobStatus.FAILED
            job.error = str(exc)
        except Exception as exc:  # noqa: BLE001 - the queue must survive unexpected failures
            logger.exception("Unexpected failure: %s", job.name)
            job.status = JobStatus.FAILED
            job.error = f"Unexpected error: {exc}"

    def _notify(self, listener: JobListener | None, job: QueuedJob) -> None:
        if listener is not None:
            listener(job)

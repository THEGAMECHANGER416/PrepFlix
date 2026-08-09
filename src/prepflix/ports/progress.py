"""Progress reporting and cooperative cancellation."""

from __future__ import annotations

import threading
from typing import Protocol, runtime_checkable

from prepflix.domain.errors import JobCancelledError


@runtime_checkable
class ProgressSink(Protocol):
    """Receives progress updates from long-running work. Implementations must be cheap."""

    def on_stage(self, stage: str) -> None:
        """A new named phase of the job has begun."""

    def on_progress(self, fraction: float) -> None:
        """Overall completion of the current job, in the range 0.0 to 1.0."""

    def on_log(self, line: str) -> None:
        """A line of diagnostic output, typically straight from ffmpeg."""

    def on_warning(self, message: str) -> None:
        """Something the user should see but that does not stop the job."""


class NullProgressSink:
    """Discards everything. Used by tests and by non-interactive code paths."""

    def on_stage(self, stage: str) -> None: ...

    def on_progress(self, fraction: float) -> None: ...

    def on_log(self, line: str) -> None: ...

    def on_warning(self, message: str) -> None: ...


class ScaledProgressSink:
    """
    Maps a sub-task's 0.0-1.0 progress into a slice of an outer job's progress bar.

    Lets each stage report its own completion without knowing anything about the stages
    around it, which keeps the pipeline stages independent of each other.
    """

    def __init__(self, inner: ProgressSink, start: float, end: float) -> None:
        self._inner = inner
        self._start = start
        self._span = max(0.0, end - start)

    def on_stage(self, stage: str) -> None:
        self._inner.on_stage(stage)

    def on_progress(self, fraction: float) -> None:
        clamped = min(1.0, max(0.0, fraction))
        self._inner.on_progress(self._start + clamped * self._span)

    def on_log(self, line: str) -> None:
        self._inner.on_log(line)

    def on_warning(self, message: str) -> None:
        self._inner.on_warning(message)


class CancelToken:
    """Thread-safe cancellation flag, polled by the runner between and during steps."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise JobCancelledError("Job cancelled.")

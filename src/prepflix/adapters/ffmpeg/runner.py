"""
Subprocess plumbing for ffmpeg and ffprobe.

This is the only module that knows how to start a process. It never builds argument
lists of its own - callers own the command semantics, the runner owns execution,
cancellation and error reporting.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from collections import deque
from collections.abc import Callable, Sequence

from prepflix.adapters.ffmpeg.locator import FfmpegBinaries
from prepflix.adapters.ffmpeg.progress_parser import ProgressParser
from prepflix.domain.errors import FfmpegFailedError, JobCancelledError
from prepflix.ports.progress import CancelToken

logger = logging.getLogger(__name__)

# Keeps console windows from flashing up behind the GUI on Windows.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

# How many output lines to retain for the error message when a command fails.
_ERROR_TAIL = 200

# Seconds to wait for a graceful exit after cancellation before killing the process.
_TERMINATE_GRACE_S = 5.0

_PROBE_ARGS = ("-hide_banner", "-loglevel", "warning")

# -nostdin is an ffmpeg-only option; ffprobe rejects it.
_FFMPEG_ARGS = (*_PROBE_ARGS, "-nostdin")

ProgressCallback = Callable[[float], None]
LogCallback = Callable[[str], None]


class FfmpegRunner:
    """Runs ffmpeg and ffprobe, streaming progress and honouring cancellation."""

    def __init__(self, binaries: FfmpegBinaries) -> None:
        self._binaries = binaries

    @property
    def binaries(self) -> FfmpegBinaries:
        return self._binaries

    def capture(self, args: Sequence[str], *, tool: str = "ffprobe") -> str:
        """Run a short command to completion and return its stdout."""
        is_probe = tool == "ffprobe"
        executable = self._binaries.ffprobe if is_probe else self._binaries.ffmpeg
        command = [str(executable), *(_PROBE_ARGS if is_probe else _FFMPEG_ARGS), *args]
        logger.debug("capture: %s", " ".join(command))

        completed = subprocess.run(  # noqa: S603 - arguments are built internally, never shell
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
            check=False,
        )
        if completed.returncode != 0:
            raise FfmpegFailedError(tool, completed.returncode, completed.stderr or "")
        return completed.stdout

    def run(
        self,
        args: Sequence[str],
        *,
        cancel: CancelToken,
        total_s: float | None = None,
        on_progress: ProgressCallback | None = None,
        on_log: LogCallback | None = None,
    ) -> None:
        """
        Run an ffmpeg command, blocking until it finishes.

        Passing `total_s` enables `-progress` reporting; `on_progress` then receives a
        0.0-1.0 fraction for this single command.
        """
        progress_args = ["-progress", "pipe:1", "-nostats"] if total_s else []
        command = [str(self._binaries.ffmpeg), *_FFMPEG_ARGS, *progress_args, "-y", *args]
        logger.debug("run: %s", " ".join(command))

        parser = ProgressParser(total_s) if total_s else None
        tail: deque[str] = deque(maxlen=_ERROR_TAIL)

        # stderr is merged into stdout so a single reader thread-free loop sees everything.
        process = subprocess.Popen(  # noqa: S603 - arguments are built internally, never shell
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_NO_WINDOW,
        )

        try:
            self._pump(process, cancel, parser, on_progress, on_log, tail)
        except BaseException:
            self._stop(process)
            raise

        returncode = process.wait()
        if returncode != 0:
            raise FfmpegFailedError("ffmpeg", returncode, "\n".join(tail))
        if parser and on_progress:
            on_progress(1.0)

    def _pump(
        self,
        process: subprocess.Popen[str],
        cancel: CancelToken,
        parser: ProgressParser | None,
        on_progress: ProgressCallback | None,
        on_log: LogCallback | None,
        tail: deque[str],
    ) -> None:
        """Read merged output line by line, dispatching progress and log lines."""
        assert process.stdout is not None
        for raw in process.stdout:
            if cancel.is_cancelled:
                raise JobCancelledError("Job cancelled.")

            line = raw.rstrip("\r\n")
            if not line:
                continue

            if parser is not None:
                fraction = parser.feed(line)
                if fraction is not None and on_progress:
                    on_progress(fraction)
                # Progress keys are machine chatter; never surface them as log lines.
                if "=" in line and " " not in line.split("=", 1)[0]:
                    continue

            tail.append(line)
            if on_log:
                on_log(line)

    def _stop(self, process: subprocess.Popen[str]) -> None:
        """Terminate a running process, escalating to kill if it will not exit."""
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=_TERMINATE_GRACE_S)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

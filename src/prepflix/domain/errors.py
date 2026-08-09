"""Exception hierarchy. Every failure the user can plausibly cause has its own type."""

from __future__ import annotations


class PrepflixError(Exception):
    """Base class for all errors raised by PrepFlix."""


class FfmpegNotFoundError(PrepflixError):
    """Neither a bundled nor a system ffmpeg/ffprobe binary could be located."""


class FfmpegFailedError(PrepflixError):
    """An ffmpeg or ffprobe invocation exited with a non-zero status."""

    def __init__(self, command: str, returncode: int, stderr: str) -> None:
        self.command = command
        self.returncode = returncode
        self.stderr = stderr
        tail = "\n".join(stderr.strip().splitlines()[-12:])
        super().__init__(f"{command} exited with code {returncode}.\n{tail}")


class MediaProbeError(PrepflixError):
    """The input file could not be inspected or is not a usable media file."""


class InvalidSegmentsError(PrepflixError):
    """The segments JSON is missing, malformed, or semantically invalid."""


class NothingToCutError(PrepflixError):
    """No segments survived filtering, so there is nothing to remove."""


class EmptyTimelineError(PrepflixError):
    """The cut list would remove the entire file, leaving no video."""


class JobCancelledError(PrepflixError):
    """The user cancelled the job while it was running."""

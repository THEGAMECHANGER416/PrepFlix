"""Cutting video and audio down to a keep-map."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from prepflix.domain.models import EditResult, KeepMap, MediaInfo
from prepflix.ports.progress import CancelToken, ProgressSink


@dataclass(frozen=True, slots=True)
class CutRequest:
    """Everything an editor needs for one pass. Subtitles are handled separately."""

    source: MediaInfo
    keeps: KeepMap
    workdir: Path
    output: Path
    progress: ProgressSink
    cancel: CancelToken


@runtime_checkable
class VideoEditor(Protocol):
    """
    Produces a video+audio file containing only the requested keep intervals.

    Implementations return the keep-map they actually realized, which may differ from the
    requested one - the stream-copy editor snaps interval starts to keyframes. Downstream
    stages retime against the realized map, never the requested one.
    """

    @property
    def name(self) -> str:
        """Short identifier used in logs and progress messages."""
        ...

    def cut(self, request: CutRequest) -> EditResult:
        """Perform the cut, writing to `request.output`."""
        ...

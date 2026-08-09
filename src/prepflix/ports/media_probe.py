"""Reading metadata out of a media file."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from prepflix.domain.models import MediaInfo


@dataclass(frozen=True, slots=True)
class KeyframeWindow:
    """A keyframe and the one after it, which together bound a single GOP."""

    keyframe: float
    next_keyframe: float | None


@runtime_checkable
class MediaProbe(Protocol):
    """Inspects media files. Implementations must not modify anything on disk."""

    def describe(self, path: Path) -> MediaInfo:
        """Duration, streams and chapters for one file."""
        ...

    def duration(self, path: Path) -> float:
        """Just the duration, for cheap checks that do not need full metadata."""
        ...

    def keyframes_near(
        self, path: Path, times: Sequence[float], window_s: float
    ) -> list[KeyframeWindow]:
        """
        For each requested time, the first video keyframe at or after it, plus the next one.

        The following keyframe is what lets a caller aim at the middle of a GOP, which is
        the only reliable way to make ffmpeg's stream-copy seek land where it was asked to.
        Times with no keyframe inside `window_s` come back unchanged.
        """
        ...

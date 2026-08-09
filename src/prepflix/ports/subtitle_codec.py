"""Reading and writing subtitle files."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, runtime_checkable

from prepflix.domain.models import Cue


@runtime_checkable
class SubtitleCodec(Protocol):
    """
    Converts subtitle files to and from plain `Cue` objects.

    Cues carry the original library object in their `payload`, so writing back cues that
    were read by the same codec preserves styling and positioning exactly.
    """

    def supports(self, path: Path) -> bool:
        """True if this codec can handle the file's extension."""
        ...

    def read(self, path: Path) -> list[Cue]:
        """Parse a subtitle file into cues ordered by start time."""
        ...

    def write(self, cues: Sequence[Cue], path: Path) -> None:
        """Serialize cues to disk, choosing the format from the target extension."""
        ...

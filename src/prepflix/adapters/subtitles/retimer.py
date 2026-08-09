"""
Retiming subtitle cues against a keep-map.

Pure logic with no I/O, so every boundary case below is covered by unit tests:

    cue fully inside a keep   -> shifted by that keep's offset
    cue fully inside a cut    -> dropped
    cue straddling a boundary -> clipped to the surviving part
    cue spanning a whole cut  -> shortened, because removing the cut splices the two
                                 keeps directly together in the output
"""

from __future__ import annotations

from collections.abc import Iterable

from prepflix.domain.models import Cue, KeepMap

# Cues left shorter than this after clipping are unreadable, so they are dropped.
DEFAULT_MIN_CUE_S = 0.10


class SubtitleRetimer:
    """Maps cues from the source timeline onto the output timeline."""

    def __init__(self, min_cue_s: float = DEFAULT_MIN_CUE_S) -> None:
        self._min_cue_s = min_cue_s

    def retime(self, cues: Iterable[Cue], keeps: KeepMap) -> list[Cue]:
        """Return surviving cues in output time, ordered by start."""
        survivors = []
        for cue in cues:
            if cue.duration <= 0:
                continue
            projected = keeps.project(cue.start, cue.end)
            if projected is None or projected.duration < self._min_cue_s:
                continue
            survivors.append(cue.moved_to(projected))
        survivors.sort(key=lambda cue: (cue.start, cue.end))
        return survivors

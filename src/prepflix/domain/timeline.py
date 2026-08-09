"""
Timeline math: turning a list of flagged scenes into the ranges we actually keep.

This module is the correctness core of the application and is deliberately free of any
I/O, so every rule below is exercised by fast unit tests.

Pipeline:
    filter by type / pending  ->  pad and clamp  ->  merge overlaps  ->  invert to keeps
    ->  prune unplayably short keeps  ->  recompute cuts so both views always agree
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from prepflix.domain.errors import EmptyTimelineError, NothingToCutError
from prepflix.domain.models import EPSILON, Chapter, Interval, KeepMap, Segment, Timeline

# Keeps shorter than this produce unplayable slivers, so they are folded into the cut.
DEFAULT_MIN_KEEP_S = 0.10

# Cuts separated by less than this are merged, since the gap is not worth keeping.
DEFAULT_MERGE_GAP_S = 0.25


class TimelineBuilder:
    """Builds a `Timeline` from flagged segments. Stateless apart from its thresholds."""

    def __init__(
        self,
        min_keep_s: float = DEFAULT_MIN_KEEP_S,
        merge_gap_s: float = DEFAULT_MERGE_GAP_S,
    ) -> None:
        self._min_keep_s = min_keep_s
        self._merge_gap_s = merge_gap_s

    def select(
        self,
        segments: Iterable[Segment],
        *,
        enabled_types: frozenset[str] | None,
        include_pending: bool,
    ) -> tuple[Segment, ...]:
        """Apply the user's category checkboxes and the isPending switch."""
        chosen = []
        for segment in segments:
            if not include_pending and segment.is_pending:
                continue
            if enabled_types is not None and segment.type not in enabled_types:
                continue
            if segment.duration_s <= EPSILON:
                continue
            chosen.append(segment)
        return tuple(sorted(chosen, key=lambda s: (s.start_ms, s.finish_ms)))

    def to_cuts(
        self, segments: Sequence[Segment], *, duration: float, padding_s: float
    ) -> tuple[Interval, ...]:
        """Pad each segment on both ends, clamp to the file, then merge what overlaps."""
        padded = []
        for segment in segments:
            start = max(0.0, segment.start_s - padding_s)
            end = min(duration, segment.finish_s + padding_s)
            if end - start > EPSILON:
                padded.append(Interval(start, end))
        return self._merge(padded)

    def _merge(self, intervals: Sequence[Interval]) -> tuple[Interval, ...]:
        """Coalesce overlapping and near-touching intervals into a minimal set."""
        if not intervals:
            return ()
        ordered = sorted(intervals, key=lambda iv: iv.start)
        merged = [ordered[0]]
        for current in ordered[1:]:
            last = merged[-1]
            if current.start <= last.end + self._merge_gap_s:
                merged[-1] = Interval(last.start, max(last.end, current.end))
            else:
                merged.append(current)
        return tuple(merged)

    def _complement(self, covered: Sequence[Interval], duration: float) -> list[Interval]:
        """Everything in [0, duration) that the given ordered intervals do not cover."""
        gaps = []
        cursor = 0.0
        for interval in covered:
            if interval.start - cursor > EPSILON:
                gaps.append(Interval(cursor, interval.start))
            cursor = max(cursor, interval.end)
        if duration - cursor > EPSILON:
            gaps.append(Interval(cursor, duration))
        return gaps

    def build(
        self,
        segments: Iterable[Segment],
        *,
        duration: float,
        padding_s: float = 0.0,
        enabled_types: frozenset[str] | None = None,
        include_pending: bool = False,
    ) -> Timeline:
        """Run the full pipeline and return cuts and keeps that agree with each other."""
        selected = self.select(
            segments, enabled_types=enabled_types, include_pending=include_pending
        )
        if not selected:
            raise NothingToCutError(
                "No segments left after filtering by category and pending status."
            )

        cuts = self.to_cuts(selected, duration=duration, padding_s=padding_s)
        keeps = [iv for iv in self._complement(cuts, duration) if iv.duration >= self._min_keep_s]
        if not keeps:
            raise EmptyTimelineError("These cuts would remove the entire file.")

        # Pruned slivers become part of the cut, so derive the final cuts from the keeps.
        effective_cuts = self._complement(keeps, duration)
        return Timeline(
            cuts=tuple(effective_cuts),
            keeps=KeepMap.from_intervals(keeps),
            selected=selected,
        )


# Chapters shorter than this after retiming are noise in a chapter menu.
_MIN_CHAPTER_S = 1.0


def retime_chapters(chapters: Sequence[Chapter], keeps: KeepMap) -> tuple[Chapter, ...]:
    """Project chapter markers onto the output timeline, dropping any that were cut away."""
    survivors = []
    for chapter in chapters:
        projected = keeps.project(chapter.start, chapter.end)
        if projected is None or projected.duration < _MIN_CHAPTER_S:
            continue
        survivors.append(Chapter(projected.start, projected.end, chapter.title))
    return tuple(survivors)

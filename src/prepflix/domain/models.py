"""
Value objects shared by every layer.

Times are seconds (float) everywhere inside the application. Milliseconds appear
only at the JSON boundary, where `Segment` converts them once and for all.
"""

from __future__ import annotations

import bisect
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

MS_PER_SECOND = 1000.0

# Times closer together than this are treated as identical.
EPSILON = 1e-6


class CutEngine(StrEnum):
    """Which strategy the video editor should use."""

    FAST = "fast"
    PRECISE = "precise"


class StreamKind(StrEnum):
    """ffprobe codec_type values we care about."""

    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"
    ATTACHMENT = "attachment"
    DATA = "data"


class SubtitleSource(StrEnum):
    """Where a subtitle track came from."""

    EXTERNAL = "external"
    EMBEDDED = "embedded"


@dataclass(frozen=True, slots=True)
class Segment:
    """One flagged scene, exactly as it appears in the input JSON."""

    id: int
    start_ms: int
    finish_ms: int
    type: str
    is_pending: bool

    @property
    def start_s(self) -> float:
        return self.start_ms / MS_PER_SECOND

    @property
    def finish_s(self) -> float:
        return self.finish_ms / MS_PER_SECOND

    @property
    def duration_s(self) -> float:
        return (self.finish_ms - self.start_ms) / MS_PER_SECOND


@dataclass(frozen=True, slots=True, order=True)
class Interval:
    """A half-open time range [start, end) in seconds."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def contains(self, t: float) -> bool:
        return self.start - EPSILON <= t < self.end + EPSILON

    def intersect(self, other: Interval) -> Interval | None:
        start = max(self.start, other.start)
        end = min(self.end, other.end)
        return Interval(start, end) if end - start > EPSILON else None


@dataclass(frozen=True, slots=True)
class KeepMap:
    """
    The surviving portions of the source, in order, plus where each lands in the output.

    `offsets[i]` is the output start time of `intervals[i]`, so the whole output timeline
    is fully described by these two tuples. Every stage of the pipeline - video, audio,
    subtitles, chapters - is retimed through this one object, which is what keeps them
    in sync with each other.
    """

    intervals: tuple[Interval, ...]
    offsets: tuple[float, ...] = field(default=())

    @classmethod
    def from_intervals(cls, intervals: Iterable[Interval]) -> KeepMap:
        ordered = tuple(sorted(intervals, key=lambda iv: iv.start))
        offsets: list[float] = []
        running = 0.0
        for interval in ordered:
            offsets.append(running)
            running += interval.duration
        return cls(ordered, tuple(offsets))

    @property
    def total_duration(self) -> float:
        return sum(iv.duration for iv in self.intervals)

    @property
    def is_empty(self) -> bool:
        return not self.intervals

    def _index_at(self, t: float) -> int | None:
        """Index of the interval containing t, or None if t falls inside a cut."""
        starts = [iv.start for iv in self.intervals]
        idx = bisect.bisect_right(starts, t + EPSILON) - 1
        if idx < 0:
            return None
        return idx if self.intervals[idx].contains(t) else None

    def map_time(self, t: float) -> float | None:
        """Translate a source timestamp to its output timestamp, or None if it was cut."""
        idx = self._index_at(t)
        if idx is None:
            return None
        return self.offsets[idx] + (t - self.intervals[idx].start)

    def project(self, start: float, end: float) -> Interval | None:
        """
        Project a source range onto the output timeline.

        Surviving pieces are always contiguous in the output - removing a cut splices the
        keeps on either side of it directly together - so a range that straddles cuts
        collapses into a single shortened range rather than several fragments.
        """
        first: float | None = None
        last: float | None = None
        for interval, offset in zip(self.intervals, self.offsets, strict=True):
            overlap = interval.intersect(Interval(start, end))
            if overlap is None:
                continue
            piece_start = offset + (overlap.start - interval.start)
            piece_end = offset + (overlap.end - interval.start)
            first = piece_start if first is None else min(first, piece_start)
            last = piece_end if last is None else max(last, piece_end)
        if first is None or last is None:
            return None
        return Interval(first, last)


@dataclass(frozen=True, slots=True)
class StreamInfo:
    """One elementary stream reported by ffprobe."""

    index: int
    kind: StreamKind
    codec: str
    language: str | None = None
    title: str | None = None
    is_default: bool = False
    is_forced: bool = False

    @property
    def label(self) -> str:
        parts = [self.codec]
        if self.language:
            parts.append(self.language)
        if self.title:
            parts.append(self.title)
        return " / ".join(parts)


@dataclass(frozen=True, slots=True)
class Chapter:
    """A chapter marker in the source container."""

    start: float
    end: float
    title: str


@dataclass(frozen=True, slots=True)
class MediaInfo:
    """Everything we need to know about an input file before planning a cut."""

    path: Path
    duration: float
    streams: tuple[StreamInfo, ...]
    chapters: tuple[Chapter, ...] = ()

    def of_kind(self, kind: StreamKind) -> tuple[StreamInfo, ...]:
        return tuple(s for s in self.streams if s.kind is kind)

    @property
    def video_streams(self) -> tuple[StreamInfo, ...]:
        return self.of_kind(StreamKind.VIDEO)

    @property
    def audio_streams(self) -> tuple[StreamInfo, ...]:
        return self.of_kind(StreamKind.AUDIO)

    @property
    def subtitle_streams(self) -> tuple[StreamInfo, ...]:
        return self.of_kind(StreamKind.SUBTITLE)


@dataclass(frozen=True, slots=True)
class Cue:
    """
    One subtitle event, decoupled from any particular subtitle library.

    `payload` carries the original library object so that styling, positioning and other
    format-specific fields survive a retiming round-trip untouched.
    """

    start: float
    end: float
    text: str
    payload: Any = None

    def moved_to(self, interval: Interval) -> Cue:
        return Cue(interval.start, interval.end, self.text, self.payload)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass(frozen=True, slots=True)
class SubtitleTrack:
    """A subtitle file on disk, ready to be retimed and muxed back in."""

    path: Path
    source: SubtitleSource
    language: str | None = None
    title: str | None = None
    is_default: bool = False
    is_forced: bool = False

    @property
    def label(self) -> str:
        return self.title or self.language or self.path.stem


@dataclass(frozen=True, slots=True)
class SegmentSource:
    """
    Where a segment list came from: a file on disk, or JSON pasted straight in.

    Exactly one of `path` and `text` is set. Modelling both as a single value keeps every
    layer below the UI indifferent to which one the user chose.
    """

    path: Path | None = None
    text: str | None = None

    def __post_init__(self) -> None:
        if (self.path is None) == (self.text is None):
            raise ValueError("A segment source needs exactly one of `path` or `text`.")

    @classmethod
    def from_file(cls, path: Path) -> SegmentSource:
        return cls(path=path)

    @classmethod
    def from_text(cls, text: str) -> SegmentSource:
        return cls(text=text)

    @property
    def is_inline(self) -> bool:
        return self.path is None

    @property
    def label(self) -> str:
        """Short name for the UI."""
        return "Pasted list" if self.path is None else self.path.name

    @property
    def description(self) -> str:
        """Longer name, used in error messages and tooltips."""
        return "pasted JSON" if self.path is None else str(self.path)


@dataclass(frozen=True, slots=True)
class JobSpec:
    """A single unit of work: one video, one segment list, one output file."""

    video_path: Path
    segments: SegmentSource
    output_path: Path
    engine: CutEngine = CutEngine.FAST
    padding_s: float = 0.5
    include_pending: bool = False
    enabled_types: frozenset[str] | None = None

    def wants_type(self, name: str) -> bool:
        return self.enabled_types is None or name in self.enabled_types


@dataclass(frozen=True, slots=True)
class Timeline:
    """The result of turning a segment list into cut and keep intervals."""

    cuts: tuple[Interval, ...]
    keeps: KeepMap
    selected: tuple[Segment, ...]

    @property
    def removed_duration(self) -> float:
        return sum(cut.duration for cut in self.cuts)


@dataclass(frozen=True, slots=True)
class EditResult:
    """What a VideoEditor produced, including the keep-map it actually realized."""

    path: Path
    realized_keeps: KeepMap


@dataclass(frozen=True, slots=True)
class JobResult:
    """Outcome of a completed job, surfaced to the UI and the CLI."""

    output_path: Path
    source_duration: float
    output_duration: float
    expected_duration: float
    cuts: tuple[Interval, ...]
    # What the editor actually kept, which in Fast mode differs from the planned cuts.
    realized_keeps: KeepMap = field(default_factory=lambda: KeepMap((), ()))
    subtitle_tracks: int = 0
    warnings: tuple[str, ...] = ()

    @property
    def removed_duration(self) -> float:
        return self.source_duration - self.output_duration


@dataclass(frozen=True, slots=True)
class TypeSummary:
    """Per-category rollup shown in the segment table before a run."""

    type: str
    count: int
    total_duration: float


def summarize_types(
    present: Sequence[Segment], counted: Sequence[Segment] | None = None
) -> tuple[TypeSummary, ...]:
    """
    Group segments by `type`, ordered by most time removed first.

    Every category in `present` gets a row so the user can always re-enable one, but the
    numbers come from `counted` - the segments that will really be cut. A category excluded
    by the isPending switch therefore stays listed while honestly reporting zero.
    """
    totals: dict[str, list[float]] = {segment.type: [] for segment in present}
    for segment in counted if counted is not None else present:
        totals.setdefault(segment.type, []).append(segment.duration_s)
    summaries = [TypeSummary(name, len(d), sum(d)) for name, d in totals.items()]
    return tuple(sorted(summaries, key=lambda s: (-s.total_duration, s.type)))

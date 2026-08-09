"""
Fast engine: cut without re-encoding.

Every keep interval is extracted with `-c copy` and the pieces are spliced back together
with the concat demuxer, so the job runs at disk speed and the picture is bit-identical to
the source.

The one compromise is that a stream copy can only begin on a keyframe. Each keep interval's
start is therefore snapped forward to the next keyframe, which removes up to one extra GOP
after each flagged scene - never less than was asked for.

Two ffmpeg behaviours shape the implementation, and both were confirmed by measurement
rather than assumed:

* An input `-ss` aimed exactly at a keyframe seeks to the *previous* one, so the segment
  would silently begin a whole GOP early and let the flagged scene back in. Aiming at the
  middle of the target GOP instead lands on the intended keyframe every time.
* An output `-t` is measured from the requested seek target, not from the keyframe actually
  reached, so the duration is computed against that same mid-GOP target.

Each finished segment is then measured, and the realized keep-map is built from what was
actually produced. Subtitles and chapters retime against that, so they stay in sync even if
a container makes ffmpeg behave unexpectedly.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from prepflix.adapters.ffmpeg.probe import FfprobeMediaProbe
from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.config import AppSettings
from prepflix.domain.errors import EmptyTimelineError, FfmpegFailedError, MediaProbeError
from prepflix.domain.models import EditResult, Interval, KeepMap
from prepflix.ports.media_probe import KeyframeWindow
from prepflix.ports.video_editor import CutRequest

logger = logging.getLogger(__name__)

_SEGMENT_PREFIX = "segment_"
_CONCAT_LIST = "concat.txt"

# Copy the primary video stream and every audio stream; subtitles are rebuilt at mux time.
_STREAM_MAP = ("-map", "0:v:0", "-map", "0:a?")

_COPY_ARGS = (
    *_STREAM_MAP,
    "-c",
    "copy",
    "-avoid_negative_ts",
    "make_zero",
    # Chapters are rebuilt against the realized keep-map, so drop the source's copies.
    "-map_chapters",
    "-1",
    "-f",
    "matroska",
)

# Fraction of the concat stage's share of the progress bar.
_CONCAT_SHARE = 0.03


@dataclass(frozen=True, slots=True)
class _Segment:
    """One planned extraction: where it really starts, and where to aim the seek."""

    start: float
    end: float
    seek_target: float | None

    @property
    def copy_duration(self) -> float:
        """`-t` is relative to the seek target, so measure the span from there."""
        origin = self.seek_target if self.seek_target is not None else self.start
        return self.end - origin


class StreamCopyEditor:
    """`VideoEditor` that never re-encodes. The default engine."""

    def __init__(
        self, runner: FfmpegRunner, probe: FfprobeMediaProbe, settings: AppSettings
    ) -> None:
        self._runner = runner
        self._probe = probe
        self._settings = settings

    @property
    def name(self) -> str:
        return "fast"

    def cut(self, request: CutRequest) -> EditResult:
        request.cancel.raise_if_cancelled()
        request.progress.on_stage("Locating keyframes")

        segments = self._plan_segments(request)
        if not segments:
            raise EmptyTimelineError("Keyframe snapping left nothing to keep.")

        request.progress.on_stage("Extracting segments")
        parts, realized = self._extract(request, segments)

        if len(parts) == 1:
            request.progress.on_stage("Finishing")
            parts[0].replace(request.output)
        else:
            request.progress.on_stage("Joining segments")
            self._concat(request, parts, realized.total_duration)

        request.progress.on_progress(1.0)
        return EditResult(path=request.output, realized_keeps=realized)

    def _plan_segments(self, request: CutRequest) -> list[_Segment]:
        """Snap each keep start to a keyframe and choose a seek target inside that GOP."""
        starts = [interval.start for interval in request.keeps.intervals]
        windows = self._probe.keyframes_near(
            request.source.path, starts, self._settings.keyframe_probe_window_s
        )

        planned: list[_Segment] = []
        for original, window in zip(request.keeps.intervals, windows, strict=True):
            start = window.keyframe
            if original.end - start < self._settings.min_keep_s:
                logger.info(
                    "Dropping keep %.3f-%.3f: no keyframe leaves a usable segment",
                    original.start,
                    original.end,
                )
                continue
            if start - original.start > 0.001:
                logger.debug("Snapped keep start %.3f -> %.3f", original.start, start)
            target = self._seek_target(window, original.end)
            planned.append(_Segment(start=start, end=original.end, seek_target=target))
        return planned

    def _seek_target(self, window: KeyframeWindow, end: float) -> float | None:
        """Aim at the middle of the target GOP; `None` means start of file, so no seek."""
        if window.keyframe <= self._settings.min_keep_s / 2:
            return None
        upper = min(window.next_keyframe, end) if window.next_keyframe is not None else end
        return (window.keyframe + upper) / 2

    def _extract(self, request: CutRequest, segments: list[_Segment]) -> tuple[list[Path], KeepMap]:
        """Write one stream-copied file per segment and measure what each really contains."""
        total = sum(segment.end - segment.start for segment in segments)
        done = 0.0
        parts: list[Path] = []
        realized: list[Interval] = []

        for index, segment in enumerate(segments):
            request.cancel.raise_if_cancelled()
            part = request.workdir / f"{_SEGMENT_PREFIX}{index:04d}.mkv"

            args: list[str] = []
            if segment.seek_target is not None:
                args += ["-ss", f"{segment.seek_target:.6f}"]
            args += ["-i", str(request.source.path), "-t", f"{segment.copy_duration:.6f}"]
            args += [*_COPY_ARGS, str(part)]

            span = segment.end - segment.start
            base = done

            def report(fraction: float, base: float = base, span: float = span) -> None:
                """Fold this segment's own progress into the run across all segments."""
                request.progress.on_progress(
                    min(1.0 - _CONCAT_SHARE, (base + fraction * span) / total)
                )

            self._runner.run(
                args,
                cancel=request.cancel,
                total_s=span,
                on_progress=report,
                on_log=request.progress.on_log,
            )
            done += span
            parts.append(part)
            realized.append(Interval(segment.start, segment.start + self._measure(part, span)))

        return parts, KeepMap.from_intervals(realized)

    def _measure(self, part: Path, expected: float) -> float:
        """Actual segment length, so the realized keep-map reflects reality, not intent."""
        try:
            measured = self._probe.duration(part)
        except (MediaProbeError, FfmpegFailedError) as exc:
            logger.warning("Could not measure %s, assuming %.3fs: %s", part.name, expected, exc)
            return expected

        if abs(measured - expected) > 0.5:
            logger.warning(
                "Segment %s is %.3fs but %.3fs was planned; retiming against the real length",
                part.name,
                measured,
                expected,
            )
        return measured

    def _concat(self, request: CutRequest, parts: list[Path], total_s: float) -> None:
        """Splice the extracted pieces with the concat demuxer, still without re-encoding."""
        listing = request.workdir / _CONCAT_LIST
        # Entries are relative to the list file, which sidesteps Windows path quoting entirely.
        listing.write_text("".join(f"file '{part.name}'\n" for part in parts), encoding="utf-8")

        args = [
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-map",
            "0",
            "-c",
            "copy",
            "-f",
            "matroska",
            str(request.output),
        ]
        self._runner.run(
            args,
            cancel=request.cancel,
            total_s=total_s,
            on_progress=lambda f: request.progress.on_progress(
                min(1.0, (1.0 - _CONCAT_SHARE) + f * _CONCAT_SHARE)
            ),
            on_log=request.progress.on_log,
        )

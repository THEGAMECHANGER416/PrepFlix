"""ffprobe-backed `MediaProbe`: duration, streams, chapters and keyframe lookup."""

from __future__ import annotations

import bisect
import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.domain.errors import FfmpegFailedError, MediaProbeError
from prepflix.domain.models import EPSILON, Chapter, MediaInfo, StreamInfo, StreamKind
from prepflix.ports.media_probe import KeyframeWindow

logger = logging.getLogger(__name__)

_DESCRIBE_ARGS = (
    "-print_format",
    "json",
    "-show_format",
    "-show_streams",
    "-show_chapters",
)


class FfprobeMediaProbe:
    """Reads media metadata. Every call shells out; callers should probe once and cache."""

    def __init__(self, runner: FfmpegRunner) -> None:
        self._runner = runner

    def describe(self, path: Path) -> MediaInfo:
        if not path.is_file():
            raise MediaProbeError(f"Video file not found: {path}")

        payload = self._probe_json([*_DESCRIBE_ARGS, "-i", str(path)], path)
        streams = tuple(self._stream(raw) for raw in payload.get("streams", []))
        if not any(s.kind is StreamKind.VIDEO for s in streams):
            raise MediaProbeError(f"{path.name} contains no video stream.")

        duration = self._duration(payload)
        if duration <= EPSILON:
            raise MediaProbeError(f"Could not determine the duration of {path.name}.")

        return MediaInfo(
            path=path,
            duration=duration,
            streams=streams,
            chapters=tuple(self._chapters(payload)),
        )

    def duration(self, path: Path) -> float:
        """Cheap duration-only probe, used to measure intermediate files."""
        args = ["-print_format", "json", "-show_format", "-show_streams", "-i", str(path)]
        return self._duration(self._probe_json(args, path))

    def keyframes_near(
        self, path: Path, times: Sequence[float], window_s: float
    ) -> list[KeyframeWindow]:
        """
        First video keyframe at or after each requested time, plus the following keyframe.

        All requests go out in a single ffprobe call using `-read_intervals`, so a film
        with a dozen cut points costs one process launch rather than a dozen. Times with
        no keyframe inside the window come back unchanged, which the caller treats as a
        signal to fall back to an exact cut.
        """
        if not times:
            return []

        intervals = ",".join(f"{max(0.0, t):.3f}%+{window_s:.3f}" for t in times)
        args = [
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pts_time,flags",
            "-read_intervals",
            intervals,
            "-of",
            "csv=p=0",
            "-i",
            str(path),
        ]
        try:
            output = self._runner.capture(args)
        except FfmpegFailedError as exc:
            logger.warning("Keyframe probe failed, falling back to exact cuts: %s", exc)
            return [KeyframeWindow(t, None) for t in times]

        keyframes = self._parse_keyframes(output)
        if not keyframes:
            logger.warning("No keyframes reported for %s; falling back to exact cuts", path.name)
            return [KeyframeWindow(t, None) for t in times]

        return [self._window_at_or_after(keyframes, t) for t in times]

    def _parse_keyframes(self, output: str) -> list[float]:
        """Extract sorted pts_time values for packets flagged as keyframes."""
        found: set[float] = set()
        for line in output.splitlines():
            parts = line.strip().split(",")
            if len(parts) < 2 or "K" not in parts[1]:
                continue
            try:
                found.add(float(parts[0]))
            except ValueError:
                continue  # pts_time can be N/A on damaged packets.
        return sorted(found)

    def _window_at_or_after(self, keyframes: list[float], t: float) -> KeyframeWindow:
        index = bisect.bisect_left(keyframes, t - EPSILON)
        if index >= len(keyframes):
            return KeyframeWindow(t, None)
        following = keyframes[index + 1] if index + 1 < len(keyframes) else None
        return KeyframeWindow(keyframes[index], following)

    def _probe_json(self, args: Sequence[str], path: Path) -> dict[str, Any]:
        try:
            output = self._runner.capture(args)
        except FfmpegFailedError as exc:
            raise MediaProbeError(f"ffprobe could not read {path.name}: {exc}") from exc
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            raise MediaProbeError(f"ffprobe returned unreadable output for {path.name}.") from exc
        if not isinstance(payload, dict):
            raise MediaProbeError(f"ffprobe returned unexpected output for {path.name}.")
        return payload

    def _duration(self, payload: dict[str, Any]) -> float:
        """Container duration, falling back to per-stream values Matroska often uses."""
        container = _as_float(payload.get("format", {}).get("duration"))
        if container is not None:
            return container

        candidates = []
        for raw in payload.get("streams", []):
            value = _as_float(raw.get("duration"))
            if value is not None:
                candidates.append(value)
            tag = (raw.get("tags") or {}).get("DURATION") or (raw.get("tags") or {}).get("duration")
            timecode = _timecode_to_seconds(tag)
            if timecode is not None:
                candidates.append(timecode)
        return max(candidates) if candidates else 0.0

    def _stream(self, raw: dict[str, Any]) -> StreamInfo:
        tags = raw.get("tags") or {}
        disposition = raw.get("disposition") or {}
        return StreamInfo(
            index=int(raw.get("index", 0)),
            kind=_stream_kind(raw.get("codec_type")),
            codec=str(raw.get("codec_name") or "unknown"),
            language=_clean_tag(tags.get("language") or tags.get("LANGUAGE")),
            title=_clean_tag(tags.get("title") or tags.get("TITLE")),
            is_default=bool(disposition.get("default")),
            is_forced=bool(disposition.get("forced")),
        )

    def _chapters(self, payload: dict[str, Any]) -> list[Chapter]:
        chapters: list[Chapter] = []
        for raw in payload.get("chapters", []):
            start = _as_float(raw.get("start_time"))
            end = _as_float(raw.get("end_time"))
            if start is None or end is None or end <= start:
                continue
            title = str((raw.get("tags") or {}).get("title") or f"Chapter {len(chapters) + 1}")
            chapters.append(Chapter(start, end, title))
        return chapters


def _stream_kind(value: Any) -> StreamKind:
    try:
        return StreamKind(str(value))
    except ValueError:
        return StreamKind.DATA


def _clean_tag(value: Any) -> str | None:
    """Normalize a metadata tag, treating ffmpeg's `und` placeholder as absent."""
    if value is None:
        return None
    text = str(value).strip()
    return None if not text or text.lower() == "und" else text


def _as_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _timecode_to_seconds(value: Any) -> float | None:
    """Parse Matroska's `HH:MM:SS.nnnnnnnnn` duration tag."""
    if value is None:
        return None
    parts = str(value).strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours, minutes, seconds = float(parts[0]), float(parts[1]), float(parts[2])
    except ValueError:
        return None
    total = hours * 3600 + minutes * 60 + seconds
    return total if total > 0 else None

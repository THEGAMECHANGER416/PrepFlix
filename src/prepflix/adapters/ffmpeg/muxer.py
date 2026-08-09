"""
Final assembly: the cut video, the retimed subtitles and the rebuilt chapters in one MKV.

Everything here is a stream copy, so this stage costs seconds regardless of the engine
that produced the video.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from pathlib import Path

from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.domain.models import MS_PER_SECOND, Chapter, SubtitleTrack
from prepflix.ports.progress import CancelToken, ProgressSink

logger = logging.getLogger(__name__)

_METADATA_FILENAME = "chapters.ffmeta"

# Characters that carry meaning in the ffmetadata format and must be escaped.
_FFMETA_ESCAPE = re.compile(r"([=;#\\\n])")


class Muxer:
    """Combines the pieces produced by earlier stages into the finished file."""

    def __init__(self, runner: FfmpegRunner) -> None:
        self._runner = runner

    def mux(
        self,
        *,
        video: Path,
        subtitles: Sequence[SubtitleTrack],
        chapters: Sequence[Chapter],
        output: Path,
        workdir: Path,
        duration_s: float,
        cancel: CancelToken,
        progress: ProgressSink,
    ) -> None:
        progress.on_stage("Muxing subtitles and chapters")

        args: list[str] = ["-i", str(video)]
        for track in subtitles:
            args += ["-i", str(track.path)]

        metadata_index = len(subtitles) + 1
        chapter_file = self._write_chapters(chapters, workdir)
        if chapter_file is not None:
            args += ["-i", str(chapter_file)]

        args += ["-map", "0"]
        for index in range(1, len(subtitles) + 1):
            args += ["-map", str(index)]

        args += ["-c", "copy"]
        args += self._subtitle_metadata(subtitles)

        if chapter_file is not None:
            args += ["-map_metadata", str(metadata_index)]
        else:
            args += ["-map_chapters", "-1"]

        args += ["-f", "matroska", str(output)]

        self._runner.run(
            args,
            cancel=cancel,
            total_s=duration_s,
            on_progress=progress.on_progress,
            on_log=progress.on_log,
        )

    def _subtitle_metadata(self, subtitles: Sequence[SubtitleTrack]) -> list[str]:
        """Language, title and disposition for each subtitle stream in the output."""
        args: list[str] = []
        for position, track in enumerate(subtitles):
            if track.language:
                args += [f"-metadata:s:s:{position}", f"language={track.language}"]
            if track.title:
                args += [f"-metadata:s:s:{position}", f"title={track.title}"]

            dispositions = (("default", track.is_default), ("forced", track.is_forced))
            flags = [name for name, enabled in dispositions if enabled]
            args += [f"-disposition:s:{position}", "+".join(flags) if flags else "0"]
        return args

    def _write_chapters(self, chapters: Sequence[Chapter], workdir: Path) -> Path | None:
        """Emit an ffmetadata file, or None when the source had no chapters to keep."""
        if not chapters:
            return None

        lines = [";FFMETADATA1"]
        for chapter in chapters:
            lines += [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={int(round(chapter.start * MS_PER_SECOND))}",
                f"END={int(round(chapter.end * MS_PER_SECOND))}",
                f"title={_escape_ffmeta(chapter.title)}",
            ]

        path = workdir / _METADATA_FILENAME
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        logger.debug("Wrote %d chapters to %s", len(chapters), path)
        return path


def _escape_ffmeta(value: str) -> str:
    return _FFMETA_ESCAPE.sub(r"\\\1", value)

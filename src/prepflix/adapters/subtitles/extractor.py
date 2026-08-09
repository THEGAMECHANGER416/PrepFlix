"""Pulls embedded text subtitle tracks out of a container so they can be retimed."""

from __future__ import annotations

import logging
from pathlib import Path

from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.adapters.subtitles.discovery import EmbeddedSubtitle
from prepflix.domain.errors import FfmpegFailedError
from prepflix.domain.models import MediaInfo, SubtitleSource, SubtitleTrack
from prepflix.ports.progress import CancelToken

logger = logging.getLogger(__name__)

# Advanced SubStation tracks stay in .ass so styling and positioning survive.
_ASS_CODECS = frozenset({"ass", "ssa"})


class SubtitleExtractor:
    """Writes each embedded text track to a standalone file in the job's scratch directory."""

    def __init__(self, runner: FfmpegRunner) -> None:
        self._runner = runner

    def extract(
        self,
        info: MediaInfo,
        tracks: tuple[EmbeddedSubtitle, ...],
        workdir: Path,
        cancel: CancelToken,
    ) -> list[SubtitleTrack]:
        """Extract every given track, skipping any that ffmpeg refuses rather than failing."""
        extracted = []
        for track in tracks:
            cancel.raise_if_cancelled()
            destination = workdir / f"embedded_{track.ordinal:02d}{self._suffix(track)}"
            try:
                self._extract_one(info.path, track, destination, cancel)
            except FfmpegFailedError as exc:
                logger.warning("Skipping subtitle track %d: %s", track.ordinal, exc)
                continue

            extracted.append(
                SubtitleTrack(
                    path=destination,
                    source=SubtitleSource.EMBEDDED,
                    language=track.stream.language,
                    title=track.stream.title,
                    is_default=track.stream.is_default,
                    is_forced=track.stream.is_forced,
                )
            )
        return extracted

    def _extract_one(
        self, source: Path, track: EmbeddedSubtitle, destination: Path, cancel: CancelToken
    ) -> None:
        codec = "ass" if self._is_ass(track) else "srt"
        args = [
            "-i",
            str(source),
            "-map",
            f"0:s:{track.ordinal}",
            "-c:s",
            codec,
            str(destination),
        ]
        self._runner.run(args, cancel=cancel)

    def _is_ass(self, track: EmbeddedSubtitle) -> bool:
        return track.stream.codec.lower() in _ASS_CODECS

    def _suffix(self, track: EmbeddedSubtitle) -> str:
        return ".ass" if self._is_ass(track) else ".srt"

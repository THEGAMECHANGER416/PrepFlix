"""Finding subtitles: sibling files next to the video, and tracks inside the container."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from prepflix.adapters.subtitles.pysubs2_codec import SUPPORTED_EXTENSIONS
from prepflix.config import BITMAP_SUBTITLE_CODECS, TEXT_SUBTITLE_CODECS
from prepflix.domain.models import MediaInfo, StreamInfo, SubtitleSource, SubtitleTrack

logger = logging.getLogger(__name__)

# Filename tokens that describe the track rather than name its language.
_FLAG_TOKENS = frozenset({"forced", "sdh", "cc", "default", "full", "foreign"})

_LANGUAGE_TOKEN = re.compile(r"^[a-z]{2,3}$")


@dataclass(frozen=True, slots=True)
class EmbeddedSubtitle:
    """A subtitle stream inside the source container, with its `0:s:N` ordinal."""

    stream: StreamInfo
    ordinal: int

    @property
    def is_text(self) -> bool:
        return self.stream.codec.lower() in TEXT_SUBTITLE_CODECS

    @property
    def is_bitmap(self) -> bool:
        return self.stream.codec.lower() in BITMAP_SUBTITLE_CODECS


@dataclass(frozen=True, slots=True)
class SubtitleSurvey:
    """Everything we found, split by how it has to be handled."""

    external: tuple[SubtitleTrack, ...]
    embedded_text: tuple[EmbeddedSubtitle, ...]
    embedded_bitmap: tuple[EmbeddedSubtitle, ...]
    unsupported: tuple[EmbeddedSubtitle, ...]


class SubtitleDiscovery:
    """Locates every subtitle associated with a video and classifies each one."""

    def survey(self, info: MediaInfo) -> SubtitleSurvey:
        text: list[EmbeddedSubtitle] = []
        bitmap: list[EmbeddedSubtitle] = []
        unsupported: list[EmbeddedSubtitle] = []

        for ordinal, stream in enumerate(info.subtitle_streams):
            embedded = EmbeddedSubtitle(stream, ordinal)
            if embedded.is_text:
                text.append(embedded)
            elif embedded.is_bitmap:
                bitmap.append(embedded)
            else:
                unsupported.append(embedded)

        return SubtitleSurvey(
            external=self.external(info.path),
            embedded_text=tuple(text),
            embedded_bitmap=tuple(bitmap),
            unsupported=tuple(unsupported),
        )

    def external(self, video_path: Path) -> tuple[SubtitleTrack, ...]:
        """Sibling subtitle files sharing the video's stem, e.g. `Movie.en.forced.srt`."""
        stem = video_path.stem.lower()
        found = []
        for candidate in sorted(video_path.parent.glob(f"{glob_escape(video_path.stem)}*")):
            if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS or not candidate.is_file():
                continue
            remainder = candidate.stem[len(stem) :] if len(candidate.stem) >= len(stem) else ""
            language, forced, title = self._describe(remainder)
            found.append(
                SubtitleTrack(
                    path=candidate,
                    source=SubtitleSource.EXTERNAL,
                    language=language,
                    title=title,
                    is_forced=forced,
                )
            )
        if found:
            logger.info("Found %d external subtitle file(s) for %s", len(found), video_path.name)
        return tuple(found)

    def _describe(self, remainder: str) -> tuple[str | None, bool, str | None]:
        """Pull a language code, a forced flag and any leftover title from the filename."""
        tokens = [t for t in re.split(r"[.\-_ ]+", remainder.lower()) if t]
        forced = "forced" in tokens
        language = next(
            (t for t in tokens if _LANGUAGE_TOKEN.match(t) and t not in _FLAG_TOKENS), None
        )
        # Only keep a title for tokens that describe nothing we already captured.
        leftover = [t for t in tokens if t != language and t not in _FLAG_TOKENS]
        return language, forced, " ".join(leftover) or None


def glob_escape(value: str) -> str:
    """Escape glob metacharacters so titles containing brackets still match."""
    return re.sub(r"([\[\]*?])", r"[\1]", value)

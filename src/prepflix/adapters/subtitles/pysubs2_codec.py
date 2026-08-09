"""
SubRip, SubStation Alpha and WebVTT support, backed by pysubs2.

Cues carry their originating pysubs2 event in `payload`, so styling, positioning and
karaoke tags survive a read-retime-write round trip untouched. The originating document
travels with them as well, which is what lets `write` rebuild a valid .ass file - complete
with its style table - without this class holding any state between calls.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pysubs2

from prepflix.domain.models import MS_PER_SECOND, Cue

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = frozenset({".srt", ".ass", ".ssa", ".vtt"})

# Tried in order; subtitle files in the wild are frequently not UTF-8.
_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")


@dataclass(frozen=True, slots=True)
class _EventRef:
    """Links a cue back to its pysubs2 event and the document it came from."""

    document: pysubs2.SSAFile
    event: pysubs2.SSAEvent


class Pysubs2Codec:
    """`SubtitleCodec` covering every text subtitle format PrepFlix handles."""

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in SUPPORTED_EXTENSIONS

    def read(self, path: Path) -> list[Cue]:
        document = self._load(path)
        cues = [
            Cue(
                start=event.start / MS_PER_SECOND,
                end=event.end / MS_PER_SECOND,
                text=event.plaintext,
                payload=_EventRef(document, event),
            )
            for event in document.events
            if not event.is_comment and event.end > event.start
        ]
        cues.sort(key=lambda cue: (cue.start, cue.end))
        return cues

    def write(self, cues: Sequence[Cue], path: Path) -> None:
        """Rebuild a subtitle file from cues, inheriting styles from the source document."""
        output = self._new_document(cues)
        for cue in cues:
            event = self._event_for(cue)
            event.start = int(round(cue.start * MS_PER_SECOND))
            event.end = int(round(cue.end * MS_PER_SECOND))
            output.events.append(event)
        output.save(str(path), encoding="utf-8")

    def _new_document(self, cues: Sequence[Cue]) -> pysubs2.SSAFile:
        """A fresh document that keeps the source's style table where one is available."""
        document = pysubs2.SSAFile()
        source = next(
            (cue.payload.document for cue in cues if isinstance(cue.payload, _EventRef)), None
        )
        if source is not None:
            document.styles = source.styles
            document.info = dict(source.info)
            document.fonts_opaque = source.fonts_opaque
        return document

    def _event_for(self, cue: Cue) -> pysubs2.SSAEvent:
        if isinstance(cue.payload, _EventRef):
            return cue.payload.event.copy()
        return pysubs2.SSAEvent(text=cue.text)

    def _load(self, path: Path) -> pysubs2.SSAFile:
        """Load with encoding fallbacks, since srt files are rarely tagged."""
        last_error: Exception | None = None
        for encoding in _ENCODINGS:
            try:
                return pysubs2.load(str(path), encoding=encoding)
            except (UnicodeDecodeError, UnicodeError) as exc:
                last_error = exc
                continue
        logger.warning("Falling back to lossy decoding for %s (%s)", path.name, last_error)
        return pysubs2.load(str(path), encoding="utf-8", errors="replace")

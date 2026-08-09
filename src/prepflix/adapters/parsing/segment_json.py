"""
Loads the flagged-scene JSON.

Expected shape is a top-level array of objects:

    [{"id": 420, "start": 812348, "finish": 971701, "type": "Sex", "isPending": false}]

Times are milliseconds. Common field-name variants are accepted so lists exported by
different tools load without hand-editing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, field_validator

from prepflix.domain.errors import InvalidSegmentsError
from prepflix.domain.models import Segment, SegmentSource

# Keys we will look inside if the file is an object rather than a bare array.
_WRAPPER_KEYS = ("segments", "cuts", "items", "data", "results")


class _RawSegment(BaseModel):
    """Validation shim between arbitrary JSON and the immutable domain `Segment`."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: int = Field(default=0, validation_alias=AliasChoices("id", "Id", "ID"))
    start_ms: int = Field(validation_alias=AliasChoices("start", "start_ms", "startMs", "from"))
    finish_ms: int = Field(
        validation_alias=AliasChoices("finish", "finish_ms", "finishMs", "end", "to")
    )
    type: str = Field(
        default="Unknown", validation_alias=AliasChoices("type", "category", "label", "tag")
    )
    is_pending: bool = Field(
        default=False, validation_alias=AliasChoices("isPending", "is_pending", "pending")
    )

    @field_validator("type")
    @classmethod
    def _clean_type(cls, value: str) -> str:
        return value.strip() or "Unknown"

    def to_domain(self) -> Segment:
        return Segment(
            id=self.id,
            start_ms=self.start_ms,
            finish_ms=self.finish_ms,
            type=self.type,
            is_pending=self.is_pending,
        )


class SegmentJsonLoader:
    """Reads and validates a segment list. Raises `InvalidSegmentsError` on any problem."""

    def load(self, source: SegmentSource) -> tuple[Segment, ...]:
        """Read from wherever the list came from; parsing and validation are identical."""
        text = self._read_text(source.path) if source.path is not None else (source.text or "")
        return self.parse(text, source=source.description)

    def parse(self, text: str, source: str = "<input>") -> tuple[Segment, ...]:
        """Parse JSON text into validated, time-ordered segments."""
        # A BOM survives a copy-paste out of many Windows editors and through a shell pipe,
        # and json.loads rejects it outright, so strip it before anything else looks at it.
        text = text.lstrip("﻿").strip()
        if not text:
            raise InvalidSegmentsError(f"{source} is empty.")

        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InvalidSegmentsError(f"{source} is not valid JSON: {exc}") from exc

        entries = self._unwrap(payload, source)
        segments = [self._one(entry, index, source) for index, entry in enumerate(entries)]
        valid = [s for s in segments if s.finish_ms > s.start_ms]
        if not valid:
            raise InvalidSegmentsError(f"{source} contains no segments with a positive duration.")
        return tuple(sorted(valid, key=lambda s: (s.start_ms, s.finish_ms)))

    def _read_text(self, path: Path) -> str:
        if not path.is_file():
            raise InvalidSegmentsError(f"Segments file not found: {path}")
        try:
            # utf-8-sig transparently strips a BOM, which Windows editors often add.
            return path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise InvalidSegmentsError(f"Could not read {path}: {exc}") from exc

    def _unwrap(self, payload: Any, source: str) -> list[Any]:
        """Accept a bare array, or an object wrapping one under a familiar key."""
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in _WRAPPER_KEYS:
                value = payload.get(key)
                if isinstance(value, list):
                    return value
        raise InvalidSegmentsError(f"{source} must contain an array of segment objects.")

    def _one(self, entry: Any, index: int, source: str) -> Segment:
        if not isinstance(entry, dict):
            raise InvalidSegmentsError(f"{source}: entry {index} is not an object.")
        try:
            return _RawSegment.model_validate(entry).to_domain()
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in err['loc']) or 'entry'}: {err['msg']}"
                for err in exc.errors()
            )
            raise InvalidSegmentsError(f"{source}: entry {index} is invalid ({problems}).") from exc

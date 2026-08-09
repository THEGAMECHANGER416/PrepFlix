"""Parsing and validating the flagged-scene JSON."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prepflix.adapters.parsing.segment_json import SegmentJsonLoader
from prepflix.domain.errors import InvalidSegmentsError
from prepflix.domain.models import SegmentSource

SAMPLE = [
    {"id": 420, "start": 812348, "finish": 971701, "type": "Sex", "isPending": False},
    {"id": 421, "start": 1579393, "finish": 1587341, "type": "Nudity", "isPending": True},
]


@pytest.fixture
def loader() -> SegmentJsonLoader:
    return SegmentJsonLoader()


def test_parses_the_documented_shape(loader: SegmentJsonLoader) -> None:
    segments = loader.parse(json.dumps(SAMPLE))

    assert len(segments) == 2
    assert segments[0].id == 420
    assert segments[0].type == "Sex"
    assert segments[1].is_pending is True


def test_milliseconds_convert_to_seconds(loader: SegmentJsonLoader) -> None:
    (first, _) = loader.parse(json.dumps(SAMPLE))

    assert first.start_s == pytest.approx(812.348)
    assert first.duration_s == pytest.approx(159.353)


def test_segments_come_back_in_time_order(loader: SegmentJsonLoader) -> None:
    shuffled = list(reversed(SAMPLE))

    segments = loader.parse(json.dumps(shuffled))

    assert segments[0].start_ms < segments[1].start_ms


def test_accepts_end_as_an_alias_for_finish(loader: SegmentJsonLoader) -> None:
    (only,) = loader.parse(json.dumps([{"start": 1000, "end": 2000, "type": "Sex"}]))

    assert only.finish_ms == 2000


def test_accepts_an_object_wrapping_the_array(loader: SegmentJsonLoader) -> None:
    segments = loader.parse(json.dumps({"segments": SAMPLE}))

    assert len(segments) == 2


def test_missing_type_defaults_rather_than_failing(loader: SegmentJsonLoader) -> None:
    (only,) = loader.parse(json.dumps([{"start": 1000, "finish": 2000}]))

    assert only.type == "Unknown"


def test_zero_length_segments_are_discarded(loader: SegmentJsonLoader) -> None:
    payload = [{"start": 1000, "finish": 1000, "type": "Sex"}, SAMPLE[0]]

    assert len(loader.parse(json.dumps(payload))) == 1


def test_malformed_json_is_reported_clearly(loader: SegmentJsonLoader) -> None:
    with pytest.raises(InvalidSegmentsError, match="not valid JSON"):
        loader.parse("{not json")


def test_a_non_array_payload_is_rejected(loader: SegmentJsonLoader) -> None:
    with pytest.raises(InvalidSegmentsError, match="array of segment objects"):
        loader.parse(json.dumps({"unexpected": True}))


def test_an_entry_missing_times_names_its_position(loader: SegmentJsonLoader) -> None:
    with pytest.raises(InvalidSegmentsError, match="entry 1"):
        loader.parse(json.dumps([SAMPLE[0], {"type": "Sex"}]))


def test_an_empty_array_is_rejected(loader: SegmentJsonLoader) -> None:
    with pytest.raises(InvalidSegmentsError, match="positive duration"):
        loader.parse("[]")


def test_a_missing_file_is_reported(loader: SegmentJsonLoader, tmp_path: Path) -> None:
    with pytest.raises(InvalidSegmentsError, match="not found"):
        loader.load(SegmentSource.from_file(tmp_path / "nope.json"))


class TestSegmentSource:
    """A list is loaded identically whether it came from disk or was pasted in."""

    def test_a_file_source_is_read_from_disk(
        self, loader: SegmentJsonLoader, tmp_path: Path
    ) -> None:
        path = tmp_path / "segments.json"
        path.write_text(json.dumps(SAMPLE), encoding="utf-8")

        assert len(loader.load(SegmentSource.from_file(path))) == 2

    def test_an_inline_source_is_parsed_directly(self, loader: SegmentJsonLoader) -> None:
        assert len(loader.load(SegmentSource.from_text(json.dumps(SAMPLE)))) == 2

    def test_both_sources_produce_identical_segments(
        self, loader: SegmentJsonLoader, tmp_path: Path
    ) -> None:
        text = json.dumps(SAMPLE)
        path = tmp_path / "segments.json"
        path.write_text(text, encoding="utf-8")

        assert loader.load(SegmentSource.from_file(path)) == loader.load(
            SegmentSource.from_text(text)
        )

    def test_a_byte_order_mark_is_tolerated(self, loader: SegmentJsonLoader) -> None:
        """A BOM survives copy-paste from Windows editors and through a shell pipe."""
        pasted = "﻿" + json.dumps(SAMPLE)

        assert len(loader.load(SegmentSource.from_text(pasted))) == 2

    def test_surrounding_whitespace_is_tolerated(self, loader: SegmentJsonLoader) -> None:
        assert len(loader.load(SegmentSource.from_text(f"\n\n  {json.dumps(SAMPLE)}  \n"))) == 2

    def test_empty_pasted_text_is_rejected(self, loader: SegmentJsonLoader) -> None:
        with pytest.raises(InvalidSegmentsError, match="empty"):
            loader.load(SegmentSource.from_text("   \n  "))

    def test_errors_name_pasted_json_rather_than_a_path(
        self, loader: SegmentJsonLoader
    ) -> None:
        with pytest.raises(InvalidSegmentsError, match="pasted JSON"):
            loader.load(SegmentSource.from_text("{not json"))

    def test_a_source_must_be_exactly_one_of_path_or_text(self) -> None:
        with pytest.raises(ValueError, match="exactly one"):
            SegmentSource()
        with pytest.raises(ValueError, match="exactly one"):
            SegmentSource(path=Path("a.json"), text="[]")

    def test_labels_describe_where_the_list_came_from(self) -> None:
        assert SegmentSource.from_file(Path("x/Movie.json")).label == "Movie.json"
        assert SegmentSource.from_text("[]").label == "Pasted list"
        assert SegmentSource.from_text("[]").is_inline
        assert not SegmentSource.from_file(Path("x/Movie.json")).is_inline

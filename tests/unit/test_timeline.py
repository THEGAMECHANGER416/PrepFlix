"""Timeline math: filtering, padding, merging, inversion and the keep-map projection."""

from __future__ import annotations

import pytest

from prepflix.domain.errors import EmptyTimelineError, NothingToCutError
from prepflix.domain.models import Chapter, Interval, KeepMap, Segment
from prepflix.domain.timeline import TimelineBuilder, retime_chapters


def segment(start_ms: int, finish_ms: int, kind: str = "Sex", pending: bool = False) -> Segment:
    return Segment(id=1, start_ms=start_ms, finish_ms=finish_ms, type=kind, is_pending=pending)


@pytest.fixture
def builder() -> TimelineBuilder:
    return TimelineBuilder()


def test_single_cut_splits_the_file_in_two(builder: TimelineBuilder) -> None:
    timeline = builder.build([segment(10_000, 20_000)], duration=60.0)

    assert timeline.cuts == (Interval(10.0, 20.0),)
    assert timeline.keeps.intervals == (Interval(0.0, 10.0), Interval(20.0, 60.0))
    assert timeline.keeps.total_duration == pytest.approx(50.0)


def test_padding_widens_each_cut_on_both_sides(builder: TimelineBuilder) -> None:
    timeline = builder.build([segment(10_000, 20_000)], duration=60.0, padding_s=0.5)

    assert timeline.cuts == (Interval(9.5, 20.5),)


def test_padding_is_clamped_at_the_boundaries_of_the_file(builder: TimelineBuilder) -> None:
    edges = [segment(0, 5_000), segment(58_000, 60_000)]

    timeline = builder.build(edges, duration=60.0, padding_s=2.0)

    assert timeline.cuts[0].start == 0.0
    assert timeline.cuts[-1].end == 60.0


def test_overlapping_cuts_are_merged(builder: TimelineBuilder) -> None:
    timeline = builder.build([segment(10_000, 20_000), segment(15_000, 25_000)], duration=60.0)

    assert timeline.cuts == (Interval(10.0, 25.0),)


def test_cuts_separated_by_a_tiny_gap_are_merged(builder: TimelineBuilder) -> None:
    timeline = builder.build([segment(10_000, 20_000), segment(20_100, 25_000)], duration=60.0)

    assert timeline.cuts == (Interval(10.0, 25.0),)


def test_a_keep_too_short_to_play_is_folded_into_the_cut(builder: TimelineBuilder) -> None:
    # The 50ms gap between these two cuts is unplayable, so it is removed as well.
    timeline = builder.build([segment(10_000, 20_000), segment(20_050, 30_000)], duration=60.0)

    assert timeline.cuts == (Interval(10.0, 30.0),)
    assert all(keep.duration >= 0.1 for keep in timeline.keeps.intervals)


def test_pending_segments_are_excluded_by_default(builder: TimelineBuilder) -> None:
    timeline = builder.build(
        [segment(10_000, 20_000), segment(30_000, 40_000, pending=True)], duration=60.0
    )

    assert timeline.cuts == (Interval(10.0, 20.0),)


def test_pending_segments_are_included_on_request(builder: TimelineBuilder) -> None:
    timeline = builder.build(
        [segment(10_000, 20_000), segment(30_000, 40_000, pending=True)],
        duration=60.0,
        include_pending=True,
    )

    assert len(timeline.cuts) == 2


def test_disabled_categories_are_skipped(builder: TimelineBuilder) -> None:
    timeline = builder.build(
        [segment(10_000, 20_000, "Sex"), segment(30_000, 40_000, "Nudity")],
        duration=60.0,
        enabled_types=frozenset({"Nudity"}),
    )

    assert timeline.cuts == (Interval(30.0, 40.0),)


def test_no_surviving_segments_is_an_error(builder: TimelineBuilder) -> None:
    with pytest.raises(NothingToCutError):
        builder.build([segment(10_000, 20_000, pending=True)], duration=60.0)


def test_cutting_the_whole_file_is_an_error(builder: TimelineBuilder) -> None:
    with pytest.raises(EmptyTimelineError):
        builder.build([segment(0, 60_000)], duration=60.0)


class TestKeepMap:
    """`map_time` and `project` are what every downstream stage relies on."""

    @pytest.fixture
    def keeps(self) -> KeepMap:
        # Source 0-10 and 20-60 survive; 10-20 is cut.
        return KeepMap.from_intervals([Interval(0.0, 10.0), Interval(20.0, 60.0)])

    def test_offsets_are_cumulative(self, keeps: KeepMap) -> None:
        assert keeps.offsets == (0.0, 10.0)
        assert keeps.total_duration == pytest.approx(50.0)

    def test_time_before_the_cut_is_unchanged(self, keeps: KeepMap) -> None:
        assert keeps.map_time(5.0) == pytest.approx(5.0)

    def test_time_after_the_cut_is_shifted_back(self, keeps: KeepMap) -> None:
        assert keeps.map_time(25.0) == pytest.approx(15.0)

    def test_time_inside_the_cut_has_no_output_position(self, keeps: KeepMap) -> None:
        assert keeps.map_time(15.0) is None

    def test_range_inside_a_keep_is_shifted_whole(self, keeps: KeepMap) -> None:
        assert keeps.project(25.0, 28.0) == Interval(15.0, 18.0)

    def test_range_inside_a_cut_disappears(self, keeps: KeepMap) -> None:
        assert keeps.project(12.0, 15.0) is None

    def test_range_straddling_a_cut_is_clipped(self, keeps: KeepMap) -> None:
        assert keeps.project(8.0, 13.0) == Interval(8.0, 10.0)

    def test_range_spanning_a_cut_becomes_contiguous(self, keeps: KeepMap) -> None:
        # 8-10 and 20-22 survive and are spliced together, so the range shortens to 4s.
        assert keeps.project(8.0, 22.0) == Interval(8.0, 12.0)


def test_chapters_are_projected_and_pruned() -> None:
    keeps = KeepMap.from_intervals([Interval(0.0, 10.0), Interval(20.0, 60.0)])
    chapters = [
        Chapter(0.0, 8.0, "Opening"),
        Chapter(12.0, 18.0, "Cut away entirely"),
        Chapter(30.0, 50.0, "Finale"),
    ]

    survivors = retime_chapters(chapters, keeps)

    assert [c.title for c in survivors] == ["Opening", "Finale"]
    assert survivors[1].start == pytest.approx(20.0)

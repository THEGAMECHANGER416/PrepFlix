"""Subtitle retiming against a keep-map."""

from __future__ import annotations

import pytest

from prepflix.adapters.subtitles.retimer import SubtitleRetimer
from prepflix.domain.models import Cue, Interval, KeepMap


@pytest.fixture
def keeps() -> KeepMap:
    # Source 0-10 and 20-60 survive; 10-20 is cut.
    return KeepMap.from_intervals([Interval(0.0, 10.0), Interval(20.0, 60.0)])


@pytest.fixture
def retimer() -> SubtitleRetimer:
    return SubtitleRetimer()


def cue(start: float, end: float, text: str = "line") -> Cue:
    return Cue(start=start, end=end, text=text)


def test_cue_before_the_cut_keeps_its_timing(retimer: SubtitleRetimer, keeps: KeepMap) -> None:
    (result,) = retimer.retime([cue(2.0, 5.0)], keeps)

    assert (result.start, result.end) == (2.0, 5.0)


def test_cue_after_the_cut_is_shifted_back(retimer: SubtitleRetimer, keeps: KeepMap) -> None:
    (result,) = retimer.retime([cue(25.0, 28.0)], keeps)

    assert (result.start, result.end) == pytest.approx((15.0, 18.0))


def test_cue_inside_the_cut_is_dropped(retimer: SubtitleRetimer, keeps: KeepMap) -> None:
    assert retimer.retime([cue(12.0, 15.0)], keeps) == []


def test_cue_straddling_the_cut_is_clipped(retimer: SubtitleRetimer, keeps: KeepMap) -> None:
    (result,) = retimer.retime([cue(8.0, 13.0)], keeps)

    assert (result.start, result.end) == pytest.approx((8.0, 10.0))


def test_cue_left_too_short_after_clipping_is_dropped(
    retimer: SubtitleRetimer, keeps: KeepMap
) -> None:
    # Only 9.95-10.0 survives, which is below the readable minimum.
    assert retimer.retime([cue(9.95, 15.0)], keeps) == []


def test_cue_spanning_the_whole_cut_is_shortened_not_split(
    retimer: SubtitleRetimer, keeps: KeepMap
) -> None:
    (result,) = retimer.retime([cue(8.0, 22.0)], keeps)

    assert (result.start, result.end) == pytest.approx((8.0, 12.0))


def test_payload_survives_retiming(retimer: SubtitleRetimer, keeps: KeepMap) -> None:
    marker = object()
    (result,) = retimer.retime([Cue(25.0, 28.0, "styled", payload=marker)], keeps)

    assert result.payload is marker


def test_results_are_ordered_by_start(retimer: SubtitleRetimer, keeps: KeepMap) -> None:
    results = retimer.retime([cue(30.0, 32.0), cue(2.0, 4.0), cue(25.0, 26.0)], keeps)

    assert [round(r.start, 3) for r in results] == [2.0, 15.0, 20.0]

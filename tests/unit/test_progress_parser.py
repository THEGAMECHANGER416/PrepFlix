"""Parsing ffmpeg's `-progress` output."""

from __future__ import annotations

import pytest

from prepflix.adapters.ffmpeg.progress_parser import ProgressParser


def test_out_time_is_converted_to_a_fraction() -> None:
    parser = ProgressParser(total_s=100.0)

    assert parser.feed("out_time=00:00:25.000000") == pytest.approx(0.25)


def test_hours_and_minutes_are_included() -> None:
    parser = ProgressParser(total_s=7200.0)

    assert parser.feed("out_time=01:00:00.000000") == pytest.approx(0.5)


def test_microsecond_form_is_a_fallback() -> None:
    parser = ProgressParser(total_s=100.0)

    assert parser.feed("out_time_us=50000000") == pytest.approx(0.5)


def test_progress_never_moves_backwards() -> None:
    parser = ProgressParser(total_s=100.0)
    parser.feed("out_time=00:00:50.000000")

    assert parser.feed("out_time=00:00:25.000000") is None
    assert parser.fraction == pytest.approx(0.5)


def test_end_marker_completes_the_bar() -> None:
    parser = ProgressParser(total_s=100.0)

    assert parser.feed("progress=end") == pytest.approx(1.0)


def test_the_fraction_is_capped_at_one() -> None:
    parser = ProgressParser(total_s=10.0)

    assert parser.feed("out_time=00:01:00.000000") == pytest.approx(1.0)


def test_unrelated_lines_are_ignored() -> None:
    parser = ProgressParser(total_s=100.0)

    assert parser.feed("frame=1234") is None
    assert parser.feed("[libx264 @ 0x0] some warning") is None

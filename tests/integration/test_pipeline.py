"""
End-to-end tests against a real ffmpeg.

These prove the two things unit tests cannot: that the flagged footage is genuinely gone
from the output, and that what remains still lines up frame for frame with the source.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from prepflix.app import build_container
from prepflix.config import AppSettings
from prepflix.domain.models import CutEngine, JobSpec, SegmentSource
from prepflix.ports.progress import CancelToken, NullProgressSink
from tests.conftest import requires_ffmpeg

pytestmark = [pytest.mark.integration, requires_ffmpeg]

# Source 10-20s and 40-45s are flagged; with 0.5s padding the cuts become 9.5-20.5 and 39.5-45.5.
PADDING_S = 0.5


def frame_digest(video: Path, at: float) -> str:
    """Hash of the decoded frame at a timestamp; identical frames hash identically."""
    result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{at:.3f}", "-i", str(video),
         "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
        check=True,
        capture_output=True,
    )
    return hashlib.sha256(result.stdout).hexdigest()


def read_cues(video: Path, tmp_path: Path) -> list[tuple[float, float, str]]:
    """Pull the first subtitle track back out of a finished file."""
    from prepflix.adapters.subtitles.pysubs2_codec import Pysubs2Codec

    destination = tmp_path / "extracted.srt"
    subprocess.run(  # noqa: S603 - fixed arguments, no shell
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
         "-map", "0:s:0", "-c:s", "srt", str(destination)],
        check=True,
        capture_output=True,
    )
    return [(c.start, c.end, c.text) for c in Pysubs2Codec().read(destination)]


def run_job(clip: Path, output: Path, engine: CutEngine):
    container = build_container(AppSettings(padding_s=PADDING_S))
    spec = JobSpec(
        video_path=clip,
        segments=SegmentSource.from_file(clip.with_suffix(".json")),
        output_path=output,
        engine=engine,
        padding_s=PADDING_S,
    )
    return container.service.run(spec, NullProgressSink(), CancelToken())


@pytest.fixture(scope="module")
def fast_result(sample_clip: Path, tmp_path_factory: pytest.TempPathFactory):
    """Run the fast engine once and share the outcome across the whole class."""
    output = tmp_path_factory.mktemp("fast") / "Sample.clean.mkv"
    return run_job(sample_clip, output, CutEngine.FAST), output


@pytest.fixture(scope="module")
def precise_result(sample_clip: Path, tmp_path_factory: pytest.TempPathFactory):
    output = tmp_path_factory.mktemp("precise") / "Sample.clean.mkv"
    return run_job(sample_clip, output, CutEngine.PRECISE), output


class TestFastEngine:
    def test_the_output_file_is_written(self, fast_result) -> None:
        _, output = fast_result
        assert output.is_file()

    def test_the_output_matches_the_planned_length(self, fast_result) -> None:
        job, _ = fast_result
        assert job.output_duration == pytest.approx(job.expected_duration, abs=0.5)

    def test_roughly_the_flagged_time_is_removed(self, fast_result) -> None:
        job, _ = fast_result
        # 11s and 6s of padded cuts, plus up to one GOP snapped off each resume point.
        assert 17.0 <= job.removed_duration <= 21.0

    def test_no_warnings_were_raised(self, fast_result) -> None:
        job, _ = fast_result
        assert job.warnings == ()

    def test_the_subtitle_track_survives(self, fast_result) -> None:
        job, _ = fast_result
        assert job.subtitle_tracks == 1

    def test_kept_frames_still_match_the_source(self, fast_result, sample_clip: Path) -> None:
        """Sample the output and confirm each frame is the source frame the map predicts."""
        job, output = fast_result
        for offset in (2.0, 5.0, 12.0, 20.0, 30.0, 38.0):
            if offset >= job.output_duration - 1.0:
                continue
            source_time = source_time_for(job, offset)
            assert frame_digest(output, offset) == frame_digest(sample_clip, source_time), (
                f"output {offset}s should be source {source_time}s"
            )

    def test_flagged_footage_is_absent(self, fast_result, sample_clip: Path) -> None:
        """No frame from inside a cut may appear anywhere in the output."""
        job, output = fast_result
        removed = {frame_digest(sample_clip, t) for t in (12.0, 15.0, 19.0, 41.0, 43.0)}
        present = {
            frame_digest(output, t)
            for t in range(0, int(job.output_duration) - 1)
        }
        assert removed.isdisjoint(present)

    def test_cues_inside_a_cut_are_gone_and_the_rest_shift(self, fast_result, tmp_path) -> None:
        job, output = fast_result
        cues = read_cues(output, tmp_path)

        texts = [text for _, _, text in cues]
        assert "Entirely inside the first cut." not in texts
        assert texts[0] == "Before the first cut."
        assert cues[0][0] == pytest.approx(2.0, abs=0.05)
        # The last cue starts 19s of removed footage earlier than its 55s source position.
        assert cues[-1][0] == pytest.approx(55.0 - job.removed_duration, abs=0.6)


class TestPreciseEngine:
    def test_cuts_land_exactly_on_the_requested_times(self, precise_result) -> None:
        job, _ = precise_result
        # 60s source minus the two padded cuts of 11s and 6s, with no keyframe rounding.
        assert job.output_duration == pytest.approx(43.0, abs=0.3)

    def test_the_subtitle_track_survives(self, precise_result) -> None:
        job, _ = precise_result
        assert job.subtitle_tracks == 1


def source_time_for(job, output_time: float) -> float:
    """Invert the realized keep-map: which source timestamp produced this output timestamp."""
    keeps = job.realized_keeps
    for interval, offset in zip(keeps.intervals, keeps.offsets, strict=True):
        if output_time < offset + interval.duration:
            return interval.start + (output_time - offset)
    return keeps.intervals[-1].end

"""Shared fixtures. The synthetic clip is built once per session and reused."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

# Qt must run headless in CI and in any terminal without a desktop session.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CLIP_SECONDS = 60

# Two seconds at 25fps, so keyframes land on even seconds and snapping is predictable.
GOP_FRAMES = 50

SAMPLE_SRT = """1
00:00:02,000 --> 00:00:05,000
Before the first cut.

2
00:00:12,000 --> 00:00:15,000
Entirely inside the first cut.

3
00:00:08,000 --> 00:00:13,000
Straddles the start of the first cut.

4
00:00:25,000 --> 00:00:28,000
Between the two cuts.

5
00:00:44,000 --> 00:00:48,000
Straddles the end of the second cut.

6
00:00:55,000 --> 00:00:58,000
After both cuts.
"""

SAMPLE_SEGMENTS = [
    {"id": 1, "start": 10000, "finish": 20000, "type": "Sex", "isPending": False},
    {"id": 2, "start": 40000, "finish": 45000, "type": "Nudity", "isPending": False},
    {"id": 3, "start": 50000, "finish": 52000, "type": "Violence", "isPending": True},
]


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


requires_ffmpeg = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg is not on PATH")


@pytest.fixture(scope="session")
def sample_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 60s test pattern with a tone, encoded with a known keyframe interval."""
    directory = tmp_path_factory.mktemp("media")
    clip = directory / "Sample.mkv"
    subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=25:duration={CLIP_SECONDS}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={CLIP_SECONDS}",
            "-c:v", "libx264", "-preset", "ultrafast", "-g", str(GOP_FRAMES),
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip),
        ],
        check=True,
        capture_output=True,
    )

    (directory / "Sample.json").write_text(json.dumps(SAMPLE_SEGMENTS), encoding="utf-8")
    (directory / "Sample.en.srt").write_text(SAMPLE_SRT, encoding="utf-8")
    return clip

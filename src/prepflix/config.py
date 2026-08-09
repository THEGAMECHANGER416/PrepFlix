"""Application settings and well-known filesystem locations."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pydantic import BaseModel, Field

from prepflix import APP_NAME
from prepflix.domain.models import CutEngine

# Text subtitle codecs we can retime; anything else is bitmap and cannot be edited as text.
TEXT_SUBTITLE_CODECS = frozenset({"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"})
BITMAP_SUBTITLE_CODECS = frozenset({"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"})

VIDEO_EXTENSIONS = frozenset({".mkv", ".mp4", ".m4v", ".avi", ".mov", ".webm", ".ts", ".m2ts"})
SUBTITLE_EXTENSIONS = frozenset({".srt", ".ass", ".ssa", ".vtt"})

OUTPUT_SUFFIX = ".clean"
OUTPUT_CONTAINER = ".mkv"


def app_data_dir() -> Path:
    """Per-user writable directory for logs and scratch space."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_NAME


def log_dir() -> Path:
    return app_data_dir() / "logs"


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle rather than from source."""
    return getattr(sys, "frozen", False)


def bundle_dir() -> Path:
    """Directory that holds bundled resources, whether frozen or running from source."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


class AppSettings(BaseModel):
    """User-facing defaults. Constructed once at startup and passed down by injection."""

    engine: CutEngine = CutEngine.FAST
    padding_s: float = Field(default=0.5, ge=0.0, le=30.0)
    include_pending: bool = False

    min_keep_s: float = Field(default=0.10, gt=0.0)
    merge_gap_s: float = Field(default=0.25, ge=0.0)

    # How far past a cut boundary we scan for the next keyframe, in seconds.
    keyframe_probe_window_s: float = Field(default=30.0, gt=0.0)

    # Output duration may differ from the plan by this much before we warn.
    duration_tolerance_s: float = Field(default=1.5, gt=0.0)

    # Precise mode quality knobs.
    software_crf: int = Field(default=18, ge=0, le=51)
    software_preset: str = "medium"
    hardware_quality: int = Field(default=20, ge=0, le=51)
    prefer_hardware_encoder: bool = True
    audio_bitrate: str = "256k"

    temp_root: Path | None = None

    def scratch_root(self, output_path: Path) -> Path:
        """Temp files live on the output volume so the final concat never crosses drives."""
        return self.temp_root or output_path.parent


def default_output_path(video_path: Path) -> Path:
    """`Movie.mkv` -> `Movie.clean.mkv`, always MKV regardless of the input container."""
    return video_path.with_name(f"{video_path.stem}{OUTPUT_SUFFIX}{OUTPUT_CONTAINER}")

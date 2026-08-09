"""
Finds the ffmpeg and ffprobe binaries.

Resolution order is bundled-first so a packaged build is fully self-contained and can
never be broken by an unrelated change to the machine's PATH.
"""

from __future__ import annotations

import logging
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from prepflix.config import bundle_dir
from prepflix.domain.errors import FfmpegNotFoundError

logger = logging.getLogger(__name__)

_EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""


@dataclass(frozen=True, slots=True)
class FfmpegBinaries:
    """Resolved paths to the two executables the application shells out to."""

    ffmpeg: Path
    ffprobe: Path


class BinaryLocator:
    """Resolves ffmpeg/ffprobe once at startup so failures surface immediately."""

    def __init__(self, search_dirs: tuple[Path, ...] | None = None) -> None:
        self._search_dirs = search_dirs if search_dirs is not None else self._default_dirs()

    @staticmethod
    def _default_dirs() -> tuple[Path, ...]:
        root = bundle_dir()
        return (root / "ffmpeg", root / "vendor" / "ffmpeg", root)

    def locate(self) -> FfmpegBinaries:
        binaries = FfmpegBinaries(self._find("ffmpeg"), self._find("ffprobe"))
        logger.info("Using ffmpeg at %s", binaries.ffmpeg)
        return binaries

    def _find(self, name: str) -> Path:
        filename = f"{name}{_EXE_SUFFIX}"
        for directory in self._search_dirs:
            candidate = directory / filename
            if candidate.is_file():
                return candidate

        on_path = shutil.which(name)
        if on_path:
            return Path(on_path)

        raise FfmpegNotFoundError(
            f"Could not find {filename}. Install FFmpeg and add it to PATH, "
            f"or place {filename} in one of: "
            + ", ".join(str(d) for d in self._search_dirs)
        )

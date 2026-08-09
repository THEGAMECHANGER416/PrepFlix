"""Locating bundled assets, whether running from source or from a frozen build."""

from __future__ import annotations

import logging
from pathlib import Path

from prepflix.config import bundle_dir, is_frozen

logger = logging.getLogger(__name__)

ICON_FILENAME = "prepflix.ico"


def resource_dir() -> Path:
    """Where the packaged assets live. PyInstaller stages them under the bundle root."""
    if is_frozen():
        return bundle_dir() / "prepflix" / "resources"
    return Path(__file__).resolve().parent / "resources"


def icon_path() -> Path | None:
    """The application icon, or None if it was never generated. A missing icon is cosmetic."""
    candidate = resource_dir() / ICON_FILENAME
    if candidate.is_file():
        return candidate
    logger.warning("Application icon not found at %s; run tools/make_icon.py", candidate)
    return None

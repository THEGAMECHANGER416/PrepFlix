"""Human-readable time formatting, shared by the CLI and the GUI."""

from __future__ import annotations


def timecode(seconds: float) -> str:
    """`3742.5` -> `01:02:22`."""
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def duration(seconds: float) -> str:
    """`155` -> `2m 35s`, `45` -> `45s`."""
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"

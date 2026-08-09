"""Parses the key=value stream produced by `ffmpeg -progress pipe:1`."""

from __future__ import annotations

import re

# `out_time=00:01:23.456789` - the only progress key that is unambiguous across builds.
_OUT_TIME = re.compile(r"^out_time=(\d+):(\d{2}):(\d{2})\.(\d+)\s*$")

# Microsecond form, used as a fallback when out_time reports N/A near the start.
_OUT_TIME_US = re.compile(r"^out_time_us=(\d+)\s*$")

_PROGRESS_END = "progress=end"


class ProgressParser:
    """
    Converts progress lines into a monotonic 0.0-1.0 fraction of one ffmpeg pass.

    The fraction never moves backwards, because ffmpeg occasionally reports a stale
    timestamp for the first frames of a stream and a jittering bar looks broken.
    """

    def __init__(self, total_s: float) -> None:
        self._total_s = max(total_s, 1e-3)
        self._fraction = 0.0

    @property
    def fraction(self) -> float:
        return self._fraction

    def feed(self, line: str) -> float | None:
        """Consume one line; returns the new fraction only when it actually advanced."""
        seconds = self._seconds_from(line)
        if seconds is None:
            return None
        fraction = min(1.0, max(0.0, seconds / self._total_s))
        if fraction <= self._fraction:
            return None
        self._fraction = fraction
        return fraction

    def _seconds_from(self, line: str) -> float | None:
        if line.startswith(_PROGRESS_END):
            return self._total_s

        match = _OUT_TIME.match(line)
        if match:
            hours, minutes, secs, frac = match.groups()
            fractional = float(f"0.{frac}")
            return int(hours) * 3600 + int(minutes) * 60 + int(secs) + fractional

        micros = _OUT_TIME_US.match(line)
        if micros:
            return int(micros.group(1)) / 1_000_000
        return None

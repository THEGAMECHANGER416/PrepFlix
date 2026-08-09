"""
Picks a video encoder for Precise mode.

Availability is confirmed by actually encoding a handful of frames rather than by reading
`ffmpeg -encoders`, because the encoder can be compiled in while the hardware or driver
behind it is missing. The probe costs well under a second and is cached for the session.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.config import AppSettings
from prepflix.domain.errors import FfmpegFailedError
from prepflix.ports.progress import CancelToken

logger = logging.getLogger(__name__)

# Source codecs that should stay in the HEVC family so 10-bit and HDR survive.
_HEVC_FAMILY_SOURCES = frozenset({"hevc", "h265", "vp9", "av1"})

# Hardware encoders to try, in descending order of quality-per-second on typical hardware.
_HARDWARE_ORDER = ("nvenc", "qsv", "amf")

_PROBE_INPUT = ("-f", "lavfi", "-i", "nullsrc=s=320x240:r=25:d=0.2")


@dataclass(frozen=True, slots=True)
class EncoderChoice:
    """A concrete `-c:v ...` argument list plus a human-readable name."""

    name: str
    args: tuple[str, ...]
    is_hardware: bool


class EncoderSelector:
    """Chooses hardware when it works and falls back to libx264/libx265 when it does not."""

    def __init__(self, runner: FfmpegRunner, settings: AppSettings) -> None:
        self._runner = runner
        self._settings = settings
        self._probe_cache: dict[str, bool] = {}

    def select(self, source_codec: str) -> EncoderChoice:
        """Best available encoder for a source of the given codec."""
        family = "hevc" if source_codec.lower() in _HEVC_FAMILY_SOURCES else "h264"

        if self._settings.prefer_hardware_encoder:
            for vendor in _HARDWARE_ORDER:
                encoder = f"{family}_{vendor}"
                if self._works(encoder):
                    logger.info("Using hardware encoder %s", encoder)
                    return EncoderChoice(encoder, self._hardware_args(encoder, vendor), True)

        return self.software(family)

    def software(self, family: str) -> EncoderChoice:
        """The always-available fallback, also used when a hardware encode fails."""
        encoder = "libx265" if family == "hevc" else "libx264"
        args = (
            "-c:v",
            encoder,
            "-preset",
            self._settings.software_preset,
            "-crf",
            str(self._settings.software_crf),
        )
        return EncoderChoice(encoder, args, False)

    def _hardware_args(self, encoder: str, vendor: str) -> tuple[str, ...]:
        quality = str(self._settings.hardware_quality)
        if vendor == "nvenc":
            return ("-c:v", encoder, "-preset", "p5", "-rc", "vbr", "-cq", quality, "-b:v", "0")
        if vendor == "qsv":
            return ("-c:v", encoder, "-global_quality", quality, "-look_ahead", "1")
        return ("-c:v", encoder, "-rc", "cqp", "-qp_i", quality, "-qp_p", quality)

    def _works(self, encoder: str) -> bool:
        """Encode a fraction of a second to /dev/null to prove the encoder really runs."""
        cached = self._probe_cache.get(encoder)
        if cached is not None:
            return cached

        args = [*_PROBE_INPUT, "-c:v", encoder, "-f", "null", "-"]
        try:
            self._runner.run(args, cancel=CancelToken())
            available = True
        except FfmpegFailedError:
            available = False

        logger.debug("Encoder probe %s -> %s", encoder, available)
        self._probe_cache[encoder] = available
        return available

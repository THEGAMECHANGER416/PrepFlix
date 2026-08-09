"""
Precise engine: cut exactly on the requested timestamps by re-encoding.

A single ffmpeg pass builds a filtergraph that trims every keep interval out of the video
and each audio stream, then concatenates them. Because the frames are decoded and re-encoded,
cuts land exactly where the JSON says - at the cost of encoding time and one generation of
compression loss.

Audio is necessarily re-encoded too, since filtered audio cannot be stream-copied.
"""

from __future__ import annotations

import logging

from prepflix.adapters.ffmpeg.encoder_select import EncoderChoice, EncoderSelector
from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.config import AppSettings
from prepflix.domain.errors import EmptyTimelineError, FfmpegFailedError
from prepflix.domain.models import EditResult, KeepMap
from prepflix.ports.video_editor import CutRequest

logger = logging.getLogger(__name__)

_VIDEO_OUT = "outv"
_AUDIO_OUT = "outa"


class ReencodeEditor:
    """`VideoEditor` that trims frame-exactly by decoding and re-encoding."""

    def __init__(
        self, runner: FfmpegRunner, selector: EncoderSelector, settings: AppSettings
    ) -> None:
        self._runner = runner
        self._selector = selector
        self._settings = settings

    @property
    def name(self) -> str:
        return "precise"

    def cut(self, request: CutRequest) -> EditResult:
        request.cancel.raise_if_cancelled()
        if request.keeps.is_empty:
            raise EmptyTimelineError("Nothing to keep.")

        audio_count = len(request.source.audio_streams)
        source_codec = request.source.video_streams[0].codec
        choice = self._selector.select(source_codec)

        request.progress.on_stage(f"Re-encoding with {choice.name}")
        try:
            self._encode(request, choice, audio_count)
        except FfmpegFailedError:
            if not choice.is_hardware:
                raise
            fallback = self._selector.software("hevc" if "hevc" in choice.name else "h264")
            logger.warning("%s failed; retrying with %s", choice.name, fallback.name)
            request.progress.on_warning(
                f"Hardware encoder {choice.name} failed, falling back to {fallback.name}."
            )
            request.progress.on_stage(f"Re-encoding with {fallback.name}")
            self._encode(request, fallback, audio_count)

        request.progress.on_progress(1.0)
        # Nothing is snapped in this mode, so the realized map is the requested one.
        return EditResult(path=request.output, realized_keeps=request.keeps)

    def _encode(self, request: CutRequest, choice: EncoderChoice, audio_count: int) -> None:
        graph = self._build_graph(request.keeps, audio_count)
        args = [
            "-i",
            str(request.source.path),
            "-filter_complex",
            graph,
            "-map",
            f"[{_VIDEO_OUT}]",
        ]
        for index in range(audio_count):
            args += ["-map", f"[{_AUDIO_OUT}{index}]"]

        args += [*choice.args, "-c:a", "aac", "-b:a", self._settings.audio_bitrate]
        args += ["-map_chapters", "-1", "-f", "matroska", str(request.output)]

        self._runner.run(
            args,
            cancel=request.cancel,
            total_s=request.keeps.total_duration,
            on_progress=request.progress.on_progress,
            on_log=request.progress.on_log,
        )

    def _build_graph(self, keeps: KeepMap, audio_count: int) -> str:
        """
        Emit `trim`/`atrim` chains plus one `concat` that stitches them together.

        The concat filter expects its inputs grouped per segment - video then every audio
        stream of that segment - and emits one output label per stream.
        """
        chains: list[str] = []
        concat_inputs: list[str] = []

        for index, interval in enumerate(keeps.intervals):
            window = f"start={interval.start:.6f}:end={interval.end:.6f}"
            chains.append(f"[0:v:0]trim={window},setpts=PTS-STARTPTS[v{index}]")
            concat_inputs.append(f"[v{index}]")
            for track in range(audio_count):
                chains.append(
                    f"[0:a:{track}]atrim={window},asetpts=PTS-STARTPTS[a{index}_{track}]"
                )
                concat_inputs.append(f"[a{index}_{track}]")

        outputs = f"[{_VIDEO_OUT}]" + "".join(
            f"[{_AUDIO_OUT}{track}]" for track in range(audio_count)
        )
        concat = (
            "".join(concat_inputs)
            + f"concat=n={len(keeps.intervals)}:v=1:a={audio_count}"
            + outputs
        )
        chains.append(concat)
        return ";".join(chains)

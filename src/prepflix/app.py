"""
Composition root.

This is the only module that names concrete adapters. Everything else receives its
collaborators through its constructor, which is what makes the services testable with
fakes and what would let the ffmpeg backend be swapped without touching a single service.
"""

from __future__ import annotations

from dataclasses import dataclass

from prepflix.adapters.ffmpeg.copy_editor import StreamCopyEditor
from prepflix.adapters.ffmpeg.encode_editor import ReencodeEditor
from prepflix.adapters.ffmpeg.encoder_select import EncoderSelector
from prepflix.adapters.ffmpeg.locator import BinaryLocator
from prepflix.adapters.ffmpeg.muxer import Muxer
from prepflix.adapters.ffmpeg.probe import FfprobeMediaProbe
from prepflix.adapters.ffmpeg.runner import FfmpegRunner
from prepflix.adapters.parsing.segment_json import SegmentJsonLoader
from prepflix.adapters.subtitles.discovery import SubtitleDiscovery
from prepflix.adapters.subtitles.extractor import SubtitleExtractor
from prepflix.adapters.subtitles.pysubs2_codec import Pysubs2Codec
from prepflix.adapters.subtitles.retimer import SubtitleRetimer
from prepflix.config import AppSettings
from prepflix.domain.models import CutEngine
from prepflix.domain.timeline import TimelineBuilder
from prepflix.ports.video_editor import VideoEditor
from prepflix.services.edit_service import EditService
from prepflix.services.job_planner import JobPlanner
from prepflix.services.job_queue import JobQueue


@dataclass(frozen=True, slots=True)
class Container:
    """The fully wired object graph, built once per process."""

    settings: AppSettings
    service: EditService
    queue: JobQueue


def build_container(settings: AppSettings | None = None) -> Container:
    """Resolve binaries and wire every dependency. Raises if ffmpeg cannot be found."""
    resolved = settings or AppSettings()

    runner = FfmpegRunner(BinaryLocator().locate())
    probe = FfprobeMediaProbe(runner)

    planner = JobPlanner(
        probe=probe,
        loader=SegmentJsonLoader(),
        builder=TimelineBuilder(
            min_keep_s=resolved.min_keep_s, merge_gap_s=resolved.merge_gap_s
        ),
        discovery=SubtitleDiscovery(),
        settings=resolved,
    )

    editors: dict[CutEngine, VideoEditor] = {
        CutEngine.FAST: StreamCopyEditor(runner, probe, resolved),
        CutEngine.PRECISE: ReencodeEditor(runner, EncoderSelector(runner, resolved), resolved),
    }

    service = EditService(
        planner=planner,
        editors=editors,
        extractor=SubtitleExtractor(runner),
        codec=Pysubs2Codec(),
        retimer=SubtitleRetimer(),
        muxer=Muxer(runner),
        probe=probe,
        settings=resolved,
    )

    return Container(settings=resolved, service=service, queue=JobQueue(service))

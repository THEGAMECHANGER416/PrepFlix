"""
The pipeline that turns a planned job into a finished file.

    plan -> cut video/audio -> retime subtitles -> retime chapters -> mux -> verify

Every stage after the cut is driven by the keep-map the editor actually realized, which is
what keeps subtitles and chapters aligned with the picture in both Fast and Precise modes.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from prepflix.adapters.ffmpeg.muxer import Muxer
from prepflix.adapters.subtitles.extractor import SubtitleExtractor
from prepflix.adapters.subtitles.retimer import SubtitleRetimer
from prepflix.config import AppSettings
from prepflix.domain.models import (
    CutEngine,
    JobResult,
    JobSpec,
    KeepMap,
    SubtitleTrack,
)
from prepflix.domain.timeline import retime_chapters
from prepflix.ports.media_probe import MediaProbe
from prepflix.ports.progress import CancelToken, ProgressSink, ScaledProgressSink
from prepflix.ports.subtitle_codec import SubtitleCodec
from prepflix.ports.video_editor import CutRequest, VideoEditor
from prepflix.services.job_planner import EditPlan, JobPlanner

logger = logging.getLogger(__name__)

_WORKDIR_PREFIX = ".prepflix-"
_CUT_VIDEO_NAME = "cut.mkv"

# Progress bands for the three stages, chosen so the bar moves roughly linearly in time.
_VIDEO_BAND = (0.0, 0.88)
_SUBTITLE_BAND = (0.88, 0.94)
_MUX_BAND = (0.94, 1.0)


@dataclass(frozen=True, slots=True)
class _RetimedSubtitles:
    tracks: tuple[SubtitleTrack, ...]
    warnings: tuple[str, ...]


class EditService:
    """Runs one job end to end. Stateless, so a single instance serves the whole app."""

    def __init__(
        self,
        planner: JobPlanner,
        editors: Mapping[CutEngine, VideoEditor],
        extractor: SubtitleExtractor,
        codec: SubtitleCodec,
        retimer: SubtitleRetimer,
        muxer: Muxer,
        probe: MediaProbe,
        settings: AppSettings,
    ) -> None:
        self._planner = planner
        self._editors = editors
        self._extractor = extractor
        self._codec = codec
        self._retimer = retimer
        self._muxer = muxer
        self._probe = probe
        self._settings = settings

    def plan(self, spec: JobSpec) -> EditPlan:
        """Expose planning so the UI can preview a job without running it."""
        return self._planner.plan(spec)

    def run(
        self,
        spec: JobSpec,
        progress: ProgressSink,
        cancel: CancelToken,
        plan: EditPlan | None = None,
    ) -> JobResult:
        """Execute a job, reusing an already-computed plan when the UI has one."""
        progress.on_stage("Planning")
        resolved = plan or self._planner.plan(spec)
        for warning in resolved.warnings:
            progress.on_warning(warning)

        workdir = Path(
            tempfile.mkdtemp(
                prefix=_WORKDIR_PREFIX, dir=self._settings.scratch_root(spec.output_path)
            )
        )
        try:
            return self._execute(spec, resolved, workdir, progress, cancel)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _execute(
        self,
        spec: JobSpec,
        plan: EditPlan,
        workdir: Path,
        progress: ProgressSink,
        cancel: CancelToken,
    ) -> JobResult:
        editor = self._editors[spec.engine]
        cut_video = workdir / _CUT_VIDEO_NAME

        edit = editor.cut(
            CutRequest(
                source=plan.info,
                keeps=plan.timeline.keeps,
                workdir=workdir,
                output=cut_video,
                progress=ScaledProgressSink(progress, *_VIDEO_BAND),
                cancel=cancel,
            )
        )
        cancel.raise_if_cancelled()

        subtitle_progress = ScaledProgressSink(progress, *_SUBTITLE_BAND)
        subtitles = self._prepare_subtitles(
            plan, edit.realized_keeps, workdir, subtitle_progress, cancel
        )
        chapters = retime_chapters(plan.info.chapters, edit.realized_keeps)

        spec.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._muxer.mux(
            video=edit.path,
            subtitles=subtitles.tracks,
            chapters=chapters,
            output=spec.output_path,
            workdir=workdir,
            duration_s=edit.realized_keeps.total_duration,
            cancel=cancel,
            progress=ScaledProgressSink(progress, *_MUX_BAND),
        )

        progress.on_stage("Verifying")
        return self._verify(spec, plan, edit.realized_keeps, subtitles, progress)

    def _prepare_subtitles(
        self,
        plan: EditPlan,
        keeps: KeepMap,
        workdir: Path,
        progress: ProgressSink,
        cancel: CancelToken,
    ) -> _RetimedSubtitles:
        """Extract, retime and rewrite every text subtitle track we can handle."""
        progress.on_stage("Retiming subtitles")

        sources = list(plan.survey.external)
        sources += self._extractor.extract(plan.info, plan.survey.embedded_text, workdir, cancel)

        retimed: list[SubtitleTrack] = []
        warnings: list[str] = []

        for index, track in enumerate(sources):
            cancel.raise_if_cancelled()
            try:
                cues = self._codec.read(track.path)
            except Exception as exc:  # noqa: BLE001 - one bad file must not fail the job
                logger.warning("Could not read %s: %s", track.path.name, exc)
                warnings.append(f"Skipped unreadable subtitle file {track.path.name}.")
                continue

            survivors = self._retimer.retime(cues, keeps)
            if not survivors:
                warnings.append(f"Subtitle track '{track.label}' had no cues left after cutting.")
                continue

            destination = workdir / f"retimed_{index:02d}{track.path.suffix}"
            self._codec.write(survivors, destination)
            retimed.append(
                SubtitleTrack(
                    path=destination,
                    source=track.source,
                    language=track.language,
                    title=track.title,
                    is_default=track.is_default,
                    is_forced=track.is_forced,
                )
            )
            progress.on_progress((index + 1) / max(1, len(sources)))

        for warning in warnings:
            progress.on_warning(warning)
        return _RetimedSubtitles(tuple(retimed), tuple(warnings))

    def _verify(
        self,
        spec: JobSpec,
        plan: EditPlan,
        keeps: KeepMap,
        subtitles: _RetimedSubtitles,
        progress: ProgressSink,
    ) -> JobResult:
        """Confirm the output really is as long as the keep-map said it would be."""
        expected = keeps.total_duration
        warnings = list(plan.warnings) + list(subtitles.warnings)

        actual = expected
        try:
            actual = self._probe.describe(spec.output_path).duration
        except Exception as exc:  # noqa: BLE001 - a failed check is a warning, not a failure
            warnings.append(f"Could not verify the finished file: {exc}")
        else:
            drift = abs(actual - expected)
            if drift > self._settings.duration_tolerance_s:
                warnings.append(
                    f"Output is {actual:.1f}s long but {expected:.1f}s was expected "
                    f"({drift:.1f}s difference). Try Precise mode if playback looks wrong."
                )

        progress.on_progress(1.0)
        progress.on_stage("Done")
        return JobResult(
            output_path=spec.output_path,
            source_duration=plan.info.duration,
            output_duration=actual,
            expected_duration=expected,
            cuts=plan.timeline.cuts,
            realized_keeps=keeps,
            subtitle_tracks=len(subtitles.tracks),
            warnings=tuple(warnings),
        )

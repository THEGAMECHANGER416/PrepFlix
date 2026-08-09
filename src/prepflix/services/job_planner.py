"""
Turns a `JobSpec` into a fully resolved `EditPlan`.

Planning is deliberately separate from execution: the UI runs the planner as soon as both
files are chosen, so the segment table, the estimated output length and any warnings are
all visible before a single frame is touched.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from prepflix.adapters.parsing.segment_json import SegmentJsonLoader
from prepflix.adapters.subtitles.discovery import SubtitleDiscovery, SubtitleSurvey
from prepflix.config import AppSettings
from prepflix.domain.models import (
    JobSpec,
    MediaInfo,
    Segment,
    Timeline,
    TypeSummary,
    summarize_types,
)
from prepflix.domain.timeline import TimelineBuilder
from prepflix.ports.media_probe import MediaProbe

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EditPlan:
    """Everything execution needs, plus everything the UI wants to show beforehand."""

    spec: JobSpec
    info: MediaInfo
    timeline: Timeline
    survey: SubtitleSurvey
    all_segments: tuple[Segment, ...]
    warnings: tuple[str, ...] = ()

    @property
    def type_summaries(self) -> tuple[TypeSummary, ...]:
        """Every category found, with counts reflecting the isPending switch."""
        countable = [
            s for s in self.all_segments if self.spec.include_pending or not s.is_pending
        ]
        return summarize_types(self.all_segments, countable)

    @property
    def expected_duration(self) -> float:
        return self.timeline.keeps.total_duration


class JobPlanner:
    """Reads both inputs, builds the timeline and reports anything the user should know."""

    def __init__(
        self,
        probe: MediaProbe,
        loader: SegmentJsonLoader,
        builder: TimelineBuilder,
        discovery: SubtitleDiscovery,
        settings: AppSettings,
    ) -> None:
        self._probe = probe
        self._loader = loader
        self._builder = builder
        self._discovery = discovery
        self._settings = settings

    def plan(self, spec: JobSpec) -> EditPlan:
        segments = self._loader.load(spec.segments)
        info = self._probe.describe(spec.video_path)
        timeline = self._builder.build(
            segments,
            duration=info.duration,
            padding_s=spec.padding_s,
            enabled_types=spec.enabled_types,
            include_pending=spec.include_pending,
        )
        survey = self._discovery.survey(info)

        logger.info(
            "Planned %s: %d cut(s), %.1fs removed of %.1fs",
            spec.video_path.name,
            len(timeline.cuts),
            timeline.removed_duration,
            info.duration,
        )
        return EditPlan(
            spec=spec,
            info=info,
            timeline=timeline,
            survey=survey,
            all_segments=segments,
            warnings=self._warnings(survey),
        )

    def _warnings(self, survey: SubtitleSurvey) -> tuple[str, ...]:
        """Surface anything that will silently differ from the source in the output."""
        warnings = []

        if survey.embedded_bitmap:
            names = ", ".join(t.stream.label for t in survey.embedded_bitmap)
            warnings.append(
                f"Dropping {len(survey.embedded_bitmap)} image-based subtitle track(s) "
                f"({names}) - image subtitles cannot be retimed, only text ones can."
            )

        if survey.unsupported:
            names = ", ".join(t.stream.label for t in survey.unsupported)
            warnings.append(f"Ignoring unrecognised subtitle track(s): {names}.")

        return tuple(warnings)

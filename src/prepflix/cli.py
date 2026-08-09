"""
Headless entry point.

The CLI drives exactly the same `EditService` as the GUI, so it doubles as the smoke test
for the whole pipeline and as a way to script a season of episodes.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from prepflix import APP_NAME, __version__
from prepflix.app import build_container
from prepflix.config import AppSettings, default_output_path
from prepflix.domain.errors import PrepflixError
from prepflix.domain.models import CutEngine, JobSpec, SegmentSource
from prepflix.formatting import duration, timecode
from prepflix.logging_setup import configure_logging
from prepflix.ports.progress import CancelToken

logger = logging.getLogger(__name__)


class ConsoleProgress:
    """`ProgressSink` that renders a single rewritten line, plus warnings as they arrive."""

    def __init__(self, verbose: bool = False) -> None:
        self._verbose = verbose
        self._stage = ""
        self._fraction = 0.0

    def on_stage(self, stage: str) -> None:
        self._stage = stage
        self._draw(self._fraction)

    def on_progress(self, fraction: float) -> None:
        self._fraction = fraction
        self._draw(fraction)

    def on_log(self, line: str) -> None:
        if self._verbose:
            print(f"\r  {line}", flush=True)

    def on_warning(self, message: str) -> None:
        print(f"\r  ! {message}", flush=True)

    def _draw(self, fraction: float) -> None:
        filled = int(fraction * 30)
        bar = "#" * filled + "-" * (30 - filled)
        print(f"\r  [{bar}] {fraction * 100:5.1f}%  {self._stage:<32}", end="", flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prepflix",
        description=f"{APP_NAME} - remove flagged scenes from a movie or TV episode.",
    )
    parser.add_argument("--video", type=Path, help="Path to the source video file.")
    parser.add_argument(
        "--json",
        dest="segments",
        help="Path to the segment list, or '-' to read the JSON from stdin.",
    )
    parser.add_argument("--out", type=Path, help="Output path. Defaults to <name>.clean.mkv.")
    parser.add_argument(
        "--engine",
        choices=[engine.value for engine in CutEngine],
        default=CutEngine.FAST.value,
        help="fast copies streams (seconds); precise re-encodes for frame-exact cuts.",
    )
    parser.add_argument("--padding", type=float, default=0.5, help="Safety margin in seconds.")
    parser.add_argument(
        "--include-pending", action="store_true", help="Also cut entries marked isPending."
    )
    parser.add_argument("--types", help="Comma-separated list of types to cut. Default: all.")
    parser.add_argument("--dry-run", action="store_true", help="Plan and report, cut nothing.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show ffmpeg output.")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI, or hand off to the GUI when no input files were given."""
    args = build_parser().parse_args(argv)
    if not args.video or not args.segments:
        from prepflix.ui.main_window import run_gui

        return run_gui()

    configure_logging(logging.DEBUG if args.verbose else logging.INFO)

    spec = JobSpec(
        video_path=args.video.expanduser().resolve(),
        segments=_segment_source(args.segments),
        output_path=(args.out or default_output_path(args.video)).expanduser().resolve(),
        engine=CutEngine(args.engine),
        padding_s=args.padding,
        include_pending=args.include_pending,
        enabled_types=_parse_types(args.types),
    )

    try:
        return _run(spec, dry_run=args.dry_run, verbose=args.verbose)
    except PrepflixError as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


def _run(spec: JobSpec, *, dry_run: bool, verbose: bool) -> int:
    container = build_container(AppSettings(padding_s=spec.padding_s))
    plan = container.service.plan(spec)

    print(f"{spec.video_path.name}  ({timecode(plan.info.duration)})")
    for summary in plan.type_summaries:
        removed = duration(summary.total_duration)
        print(f"  {summary.type:<16} {summary.count:>3} segment(s)  {removed}")
    print(
        f"  Removing {len(plan.timeline.cuts)} region(s), "
        f"{duration(plan.timeline.removed_duration)} -> {timecode(plan.expected_duration)} output"
    )
    for warning in plan.warnings:
        print(f"  ! {warning}")

    if dry_run:
        return 0

    print(f"\nWriting {spec.output_path.name} using the {spec.engine.value} engine...")
    result = container.service.run(spec, ConsoleProgress(verbose), CancelToken(), plan=plan)

    print(f"\n\nDone: {result.output_path}")
    print(
        f"  {timecode(result.source_duration)} -> {timecode(result.output_duration)}  "
        f"({duration(result.removed_duration)} removed, {result.subtitle_tracks} subtitle track(s))"
    )
    for warning in result.warnings:
        print(f"  ! {warning}")
    return 0


def _segment_source(value: str) -> SegmentSource:
    """`-` reads the JSON from stdin, so a pasted list can be piped straight in."""
    if value == "-":
        return SegmentSource.from_text(sys.stdin.read())
    return SegmentSource.from_file(Path(value).expanduser().resolve())


def _parse_types(value: str | None) -> frozenset[str] | None:
    if not value:
        return None
    names = {name.strip() for name in value.split(",") if name.strip()}
    return frozenset(names) or None

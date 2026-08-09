"""
Headless checks that the window builds and reacts to a real file selection.

Qt runs on the offscreen platform (set in conftest), so these work without a desktop.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prepflix.app import build_container
from prepflix.config import AppSettings, default_output_path
from prepflix.ui.main_window import MainWindow
from tests.conftest import SAMPLE_SEGMENTS, requires_ffmpeg

pytestmark = [pytest.mark.integration, requires_ffmpeg]


@pytest.fixture
def window(qtbot) -> MainWindow:
    widget = MainWindow(build_container(AppSettings()))
    qtbot.addWidget(widget)
    return widget


def test_the_window_builds(window: MainWindow) -> None:
    assert window.windowTitle().startswith("PrepFlix")


def test_nothing_can_run_before_files_are_chosen(window: MainWindow) -> None:
    assert not window._add_button.isEnabled()


def test_choosing_a_video_fills_in_the_output_and_finds_the_json(
    window: MainWindow, sample_clip: Path
) -> None:
    window._video_zone.set_path(sample_clip)

    assert window._options.output_path == default_output_path(sample_clip)
    assert window._json_zone.path == sample_clip.with_suffix(".json")


def test_the_plan_populates_the_category_table(
    window: MainWindow, sample_clip: Path, qtbot
) -> None:
    window._video_zone.set_path(sample_clip)
    qtbot.waitUntil(lambda: window._segments.rowCount() > 0, timeout=15_000)

    categories = {
        window._segments.item(row, 0).text() for row in range(window._segments.rowCount())
    }
    assert categories == {"Sex", "Nudity", "Violence"}


class TestPastedSegments:
    """The paste path has to reach a real plan, not just populate a label."""

    def test_the_dialog_accepts_a_valid_list(self, qtbot) -> None:
        from prepflix.ui.widgets.paste_dialog import PasteJsonDialog

        dialog = PasteJsonDialog(initial=json.dumps(SAMPLE_SEGMENTS))
        qtbot.addWidget(dialog)

        assert dialog._ok.isEnabled()
        assert "3 segment(s)" in dialog._status.text()

    def test_the_dialog_blocks_malformed_json(self, qtbot) -> None:
        from prepflix.ui.widgets.paste_dialog import PasteJsonDialog

        dialog = PasteJsonDialog(initial="{not json")
        qtbot.addWidget(dialog)

        assert not dialog._ok.isEnabled()
        assert "not valid JSON" in dialog._status.text()

    def test_the_dialog_blocks_an_empty_list(self, qtbot) -> None:
        from prepflix.ui.widgets.paste_dialog import PasteJsonDialog

        dialog = PasteJsonDialog(initial="")
        qtbot.addWidget(dialog)

        assert not dialog._ok.isEnabled()

    def test_a_pasted_list_plans_exactly_like_the_file(
        self, window: MainWindow, sample_clip: Path, qtbot
    ) -> None:
        from prepflix.domain.models import SegmentSource

        window._video_zone.set_path(sample_clip)
        qtbot.waitUntil(lambda: window._segments.rowCount() > 0, timeout=15_000)
        from_file = window._plan.timeline

        pasted = SegmentSource.from_text(json.dumps(SAMPLE_SEGMENTS))
        window._json_zone._set_source(pasted)
        qtbot.waitUntil(lambda: window._plan is not None, timeout=15_000)
        qtbot.wait(1500)

        assert window._json_zone.source is not None
        assert window._json_zone.source.is_inline
        assert window._plan.timeline.cuts == from_file.cuts


def test_unticking_a_category_narrows_the_filter(
    window: MainWindow, sample_clip: Path, qtbot
) -> None:
    window._video_zone.set_path(sample_clip)
    qtbot.waitUntil(lambda: window._segments.rowCount() > 0, timeout=15_000)

    assert window._segments.enabled_types() is None

    from PySide6.QtCore import Qt

    window._segments.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    enabled = window._segments.enabled_types()

    assert enabled is not None and len(enabled) == 2

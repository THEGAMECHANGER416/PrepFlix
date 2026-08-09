"""Engine, padding, pending handling and the output path."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from prepflix.config import AppSettings
from prepflix.domain.models import CutEngine
from prepflix.ui.styling import Field

_ENGINE_LABELS = {
    CutEngine.FAST: "Fast - copy streams",
    CutEngine.PRECISE: "Precise - re-encode",
}

_ENGINE_HELP = {
    CutEngine.FAST: "Seconds per film, no quality loss. Cuts resume at the next keyframe, "
    "so a little extra may be removed.",
    CutEngine.PRECISE: "Frame-exact cuts, but re-encodes the whole film and takes far longer.",
}

_PADDING_HELP = "Extra margin trimmed from both ends of every flagged scene."

_FIELD_WIDTH = 120


class OptionsPanel(QFrame):
    """Everything that changes what gets cut, or where the result is written."""

    options_changed = Signal()
    output_changed = Signal()

    def __init__(self, settings: AppSettings) -> None:
        super().__init__()
        self.setProperty("role", "card")
        self._output: Path | None = None

        self._engine = QComboBox()
        for engine, label in _ENGINE_LABELS.items():
            self._engine.addItem(label, engine)
        self._engine.currentIndexChanged.connect(self._on_engine_changed)
        self._engine_field = Field("Engine", self._engine, _ENGINE_HELP[CutEngine.FAST])

        self._padding = QDoubleSpinBox()
        self._padding.setRange(0.0, 30.0)
        self._padding.setSingleStep(0.25)
        self._padding.setDecimals(2)
        self._padding.setSuffix(" s")
        self._padding.setValue(settings.padding_s)
        self._padding.setFixedWidth(_FIELD_WIDTH)
        self._padding.valueChanged.connect(lambda _: self.options_changed.emit())

        self._include_pending = QCheckBox("Also cut segments marked isPending")
        self._include_pending.setChecked(settings.include_pending)
        self._include_pending.toggled.connect(lambda _: self.options_changed.emit())

        self._output_label = QLabel("Choose a video first")
        self._output_label.setProperty("role", "muted")
        self._change_output = QPushButton("Change")
        self._change_output.clicked.connect(self._choose_output)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(16)
        layout.addWidget(self._engine_field)
        layout.addWidget(Field("Padding", self._padding_row(), _PADDING_HELP))
        layout.addWidget(self._include_pending)
        layout.addWidget(Field("Save to", self._output_row()))
        layout.addStretch(1)

    def _padding_row(self) -> QFrame:
        """Keeps the spin box at its natural width instead of stretching across the card."""
        row = QFrame()
        inner = QHBoxLayout(row)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)
        inner.addWidget(self._padding, alignment=Qt.AlignmentFlag.AlignLeft)
        inner.addStretch(1)
        return row

    def _output_row(self) -> QFrame:
        row = QFrame()
        inner = QHBoxLayout(row)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(10)
        inner.addWidget(self._output_label, stretch=1)
        inner.addWidget(self._change_output)
        return row

    @property
    def engine(self) -> CutEngine:
        value = self._engine.currentData()
        return value if isinstance(value, CutEngine) else CutEngine.FAST

    @property
    def padding_s(self) -> float:
        return float(self._padding.value())

    @property
    def include_pending(self) -> bool:
        return self._include_pending.isChecked()

    @property
    def output_path(self) -> Path | None:
        return self._output

    def set_output_path(self, path: Path) -> None:
        self._output = path
        self._output_label.setText(path.name)
        self._output_label.setToolTip(str(path))
        self._output_label.setProperty("role", "path")
        self.output_changed.emit()

    def set_busy(self, busy: bool) -> None:
        for widget in (self._engine, self._padding, self._include_pending, self._change_output):
            widget.setEnabled(not busy)

    def _on_engine_changed(self) -> None:
        self._engine_field.set_hint(_ENGINE_HELP[self.engine])
        self.options_changed.emit()

    def _choose_output(self) -> None:
        start = str(self._output) if self._output else ""
        title = "Save cleaned file as"
        chosen, _ = QFileDialog.getSaveFileName(self, title, start, "Matroska (*.mkv)")
        if chosen:
            self.set_output_path(Path(chosen))

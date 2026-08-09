"""Small helpers shared by the widgets."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


def restyle(*widgets: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed; Qt does not do this itself."""
    for widget in widgets:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
        widget.update()


def caption(text: str) -> QLabel:
    """A small upper-case label that sits above the control it describes."""
    label = QLabel(text.upper())
    label.setProperty("role", "caption")
    return label


class Field(QWidget):
    """
    A caption stacked above its control, with optional help text underneath.

    Reads better than a form layout here: the controls all line up on the left edge instead
    of being pushed around by the width of the longest label.
    """

    def __init__(self, text: str, control: QWidget, hint: str | None = None) -> None:
        super().__init__()
        self._hint = QLabel(hint or "")
        self._hint.setProperty("role", "hint")
        self._hint.setWordWrap(True)
        self._hint.setVisible(bool(hint))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(caption(text))
        layout.addWidget(control)
        layout.addWidget(self._hint)

    def set_hint(self, hint: str) -> None:
        self._hint.setText(hint)
        self._hint.setVisible(bool(hint))

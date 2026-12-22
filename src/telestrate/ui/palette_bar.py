from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QColorDialog, QHBoxLayout, QWidget

from telestrate.ui.palette import Palette

SWATCH_SIZE = 26


class PaletteBar(QWidget):
    def __init__(self, palette: Palette):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.setSpacing(3)
        for slot in range(len(palette)):
            layout.addWidget(Swatch(palette, slot))


class Swatch(QAbstractButton):
    """Click to draw in this colour; right-click to change what the colour is."""

    def __init__(self, palette: Palette, slot: int):
        super().__init__()
        self._palette = palette
        self._slot = slot
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(f"Color {slot + 1} ({slot + 1}) \N{EM DASH} right-click to change")
        self.clicked.connect(lambda: palette.select(slot))
        palette.changed.connect(self.update)

    def sizeHint(self) -> QSize:
        return QSize(SWATCH_SIZE, SWATCH_SIZE)

    def contextMenuEvent(self, event) -> None:
        color = QColorDialog.getColor(self._palette.color(self._slot), self.window())
        if color.isValid():
            self._palette.set_color(self._slot, color)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_selected = self._palette.selected == self._slot
        painter.setPen(QPen(QColor("#ffffff" if is_selected else "#374151"), 2))
        painter.setBrush(self._palette.color(self._slot))
        inset = 3 if is_selected else 5
        painter.drawRoundedRect(self.rect().adjusted(inset, inset, -inset, -inset), 5, 5)

"""The drawing colours, chosen by number key and remembered between runs."""

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QColor

DEFAULT_COLORS = (
    "#22c55e",  # green
    "#ef4444",  # red
    "#3b82f6",  # blue
    "#a855f7",  # purple
    "#facc15",  # yellow
    "#f97316",  # orange
    "#22d3ee",  # cyan
    "#ffffff",  # white
    "#000000",  # black
)
SETTINGS_KEY = "palette"


class Palette(QObject):
    changed = Signal()

    def __init__(self, settings: QSettings, parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings
        self._colors = _load_colors(settings)
        self._selected = 0

    def __len__(self) -> int:
        return len(self._colors)

    @property
    def selected(self) -> int:
        return self._selected

    @property
    def current(self) -> QColor:
        return self.color(self._selected)

    def color(self, slot: int) -> QColor:
        return QColor(self._colors[slot])

    def select(self, slot: int) -> None:
        self._selected = slot
        self.changed.emit()

    def set_color(self, slot: int, color: QColor) -> None:
        self._colors[slot] = color.name()
        self._settings.setValue(SETTINGS_KEY, self._colors)
        self.changed.emit()


def _load_colors(settings: QSettings) -> list[str]:
    saved = settings.value(SETTINGS_KEY)
    is_usable = (
        isinstance(saved, list)
        and len(saved) == len(DEFAULT_COLORS)
        and all(QColor.isValidColorName(name) for name in saved)
    )
    return list(saved if is_usable else DEFAULT_COLORS)

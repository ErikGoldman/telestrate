"""Line icons on a 24-unit grid, drawn from SVG so they stay sharp at any display scale."""

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

NORMAL_COLOR = "#d1d5db"
CHECKED_COLOR = "#38bdf8"
DISABLED_COLOR = "#4b5563"
RENDER_SIZE = 72

SHAPES = {
    "open": '<path d="M3 19V5h6l2 3h10v11z"/>',
    "pointer": '<path d="M5 3l14 8-6 2-3 6z"/>',
    "pencil": '<path d="M4 20l1-5L16 4l4 4L9 19z"/><path d="M13 7l4 4"/>',
    "eraser": '<path d="M8 20l-5-5L14 4l7 7-9 9z"/><path d="M8 10l7 7M8 20h13"/>',
    "stopwatch": '<circle cx="12" cy="14" r="7"/><path d="M12 14V10M9 3h6M12 3v4"/>',
    "crop": '<path d="M7 2v15h15M2 7h15v15"/>',
    "uncrop": '<path d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5"/>',
    "fit": '<circle cx="10" cy="10" r="6"/><path d="M15 15l6 6M7 10h6"/>',
    "undo": '<path d="M9 5L4 10l5 5"/><path d="M4 10h10a5 5 0 010 10h-3"/>',
    "redo": '<path d="M15 5l5 5-5 5"/><path d="M20 10H10a5 5 0 000 10h3"/>',
    "erase_last": '<path d="M3 17c4-9 6 3 10-6"/><path d="M15 13l6 6M21 13l-6 6"/>',
    "erase_all": '<path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7"/>',
    "play": '<path d="M7 4l13 8-13 8z" fill="COLOR"/>',
    "pause": '<path d="M7 4v16M17 4v16" stroke-width="4"/>',
    "step_back": '<path d="M15 5l-8 7 8 7"/>',
    "step_forward": '<path d="M9 5l8 7-8 7"/>',
    "previous_section": '<path d="M18 5l-8 7 8 7zM6 5v14"/>',
    "next_section": '<path d="M6 5l8 7-8 7zM18 5v14"/>',
    "stop_at_end": '<path d="M3 12h11M10 7l5 5-5 5M20 4v16"/>',
    "mark_start": '<path d="M10 4H6v16h4M12 12h8"/>',
    "mark_end": '<path d="M14 4h4v16h-4M12 12H4"/>',
    "delete_section": '<path d="M7 4H4v16h3M17 4h3v16h-3M9 9l6 6M15 9l-6 6"/>',
    "mute": '<path d="M4 9v6h4l5 4V5L8 9zM16 9l5 6M21 9l-5 6"/>',
}


def icon(name: str) -> QIcon:
    result = QIcon()
    result.addPixmap(_render(name, NORMAL_COLOR), QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(_render(name, CHECKED_COLOR), QIcon.Mode.Normal, QIcon.State.On)
    result.addPixmap(_render(name, DISABLED_COLOR), QIcon.Mode.Disabled, QIcon.State.Off)
    return result


def _render(name: str, color: str) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        f"{SHAPES[name]}</svg>"
    ).replace("COLOR", color)
    pixmap = QPixmap(QSize(RENDER_SIZE, RENDER_SIZE))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return pixmap

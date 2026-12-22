"""Mouse cursors drawn to size.

These are real system cursors, so they track the mouse without waiting for the canvas to repaint.
"""

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap

OUTLINE_WIDTH = 2
INVISIBLE_SIZE = 32


def disc_cursor(diameter: float, color: QColor, pixel_ratio: float) -> QCursor:
    """A disc outlined in white inside black, so that it shows on any picture."""
    radius = diameter / 2
    middle = math.ceil(radius + OUTLINE_WIDTH) + 1
    pixmap = _transparent_pixmap(2 * middle, pixel_ratio)
    center = QPointF(middle, middle)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(center, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for outline, grow in ((Qt.GlobalColor.white, 0.5), (Qt.GlobalColor.black, 1.5)):
            painter.setPen(QPen(outline, 1))
            painter.drawEllipse(center, radius + grow, radius + grow)
    return QCursor(pixmap, middle, middle)


def invisible_cursor() -> QCursor:
    """Stands in for Qt.BlankCursor, which WSLg displays as an ordinary arrow."""
    return QCursor(_transparent_pixmap(INVISIBLE_SIZE, 1))


def _transparent_pixmap(size: int, pixel_ratio: float) -> QPixmap:
    device_size = math.ceil(size * pixel_ratio)
    pixmap = QPixmap(device_size, device_size)
    pixmap.setDevicePixelRatio(pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    return pixmap

"""Marks drawn over the video. All geometry is in video pixels, so marks follow zoom and crop."""

from typing import Protocol

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
)


class Mark(Protocol):
    """`time` is the video position in seconds."""

    def is_visible(self, time: float) -> bool: ...
    def is_hit(self, point: QPointF, tolerance: float, time: float) -> bool: ...
    def paint(self, painter: QPainter, time: float) -> None: ...


class Stroke:
    # Round caps are not drawn for a zero-length path, so a single click needs a tiny segment.
    DOT_LENGTH = 0.01

    def __init__(self, start: QPointF, color: QColor, width: float):
        self._color = color
        self._width = width
        self._last = start
        self._path = QPainterPath(start)
        self._path.lineTo(start + QPointF(self.DOT_LENGTH, 0))

    def extend(self, point: QPointF) -> None:
        """Curve through segment midpoints, which rounds off the corners of raw mouse input."""
        self._path.quadTo(self._last, (self._last + point) / 2)
        self._last = point

    def finish(self) -> None:
        """Reach the last point, which `extend` always stops halfway short of."""
        self._path.lineTo(self._last)

    def is_visible(self, time: float) -> bool:
        return True

    def is_hit(self, point: QPointF, tolerance: float, time: float) -> bool:
        outliner = QPainterPathStroker()
        outliner.setWidth(self._width + 2 * tolerance)
        outliner.setCapStyle(Qt.PenCapStyle.RoundCap)
        outliner.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        outline = outliner.createStroke(self._path)
        outline.setFillRule(Qt.FillRule.WindingFill)
        return outline.contains(point)

    def paint(self, painter: QPainter, time: float) -> None:
        pen = QPen(self._color, self._width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self._path)


class Stopwatch:
    # Drawn at a fixed font size and scaled, because fonts only come in whole pixel sizes.
    FONT_PIXELS = 32
    PADDING_X, PADDING_Y = 12, 5
    BACKGROUND = QColor(0, 0, 0, 170)

    def __init__(self, center: QPointF, start_time: float, color: QColor, scale: float):
        self._center = center
        self._start_time = start_time
        self._color = color
        self._scale = scale
        self._font = QFont("monospace")
        self._font.setStyleHint(QFont.StyleHint.Monospace)
        self._font.setPixelSize(self.FONT_PIXELS)
        self._font.setBold(True)

    def text(self, time: float) -> str:
        hundredths = round((time - self._start_time) * 100)
        minutes, hundredths = divmod(hundredths, 6000)
        return f"{minutes}:{hundredths // 100:02}.{hundredths % 100:02}"

    def moved_by(self, delta: QPointF) -> "Stopwatch":
        return Stopwatch(self._center + delta, self._start_time, self._color, self._scale)

    def is_visible(self, time: float) -> bool:
        return time >= self._start_time

    def is_hit(self, point: QPointF, tolerance: float, time: float) -> bool:
        local = (point - self._center) / self._scale
        margin = tolerance / self._scale
        return self._box(time).adjusted(-margin, -margin, margin, margin).contains(local)

    def paint(self, painter: QPainter, time: float) -> None:
        painter.save()
        painter.translate(self._center)
        painter.scale(self._scale, self._scale)
        box = self._box(time)
        painter.setPen(QPen(self._color, 2))
        painter.setBrush(self.BACKGROUND)
        painter.drawRoundedRect(box, 8, 8)
        painter.setFont(self._font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.text(time))
        painter.restore()

    def _box(self, time: float) -> QRectF:
        metrics = QFontMetricsF(self._font)
        width = metrics.horizontalAdvance(self.text(time)) + 2 * self.PADDING_X
        height = metrics.height() + 2 * self.PADDING_Y
        return QRectF(-width / 2, -height / 2, width, height)


class AnnotationLayer(QObject):
    """Marks in the order they were made.

    Erasing only ever affects marks that are visible at the given time, so the user never
    loses a stopwatch they cannot currently see.
    """

    changed = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._marks: list[Mark] = []

    @property
    def marks(self) -> tuple[Mark, ...]:
        return tuple(self._marks)

    def restore(self, marks: tuple[Mark, ...]) -> None:
        self._marks = list(marks)
        self.changed.emit()

    def add(self, mark: Mark) -> None:
        self._marks.append(mark)
        self.changed.emit()

    def visible(self, time: float) -> list[Mark]:
        return [mark for mark in self._marks if mark.is_visible(time)]

    def topmost_at(self, point: QPointF, tolerance: float, time: float) -> Mark | None:
        hits = (m for m in reversed(self.visible(time)) if m.is_hit(point, tolerance, time))
        return next(hits, None)

    def replace(self, mark: Mark, replacement: Mark) -> None:
        self._marks[self._marks.index(mark)] = replacement
        self.changed.emit()

    def erase(self, mark: Mark) -> None:
        self._marks.remove(mark)
        self.changed.emit()

    def erase_last(self, time: float) -> None:
        if visible := self.visible(time):
            self.erase(visible[-1])

    def erase_visible(self, time: float) -> None:
        self._marks = [mark for mark in self._marks if not mark.is_visible(time)]
        self.changed.emit()

    def clear(self) -> None:
        self.restore(())

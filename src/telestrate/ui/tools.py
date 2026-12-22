"""What the left mouse button does over the video, one class per tool."""

from dataclasses import dataclass
from enum import Enum, auto

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen

from telestrate.annotations import AnnotationLayer, Stopwatch, Stroke
from telestrate.player import Player
from telestrate.ui.cursors import disc_cursor, invisible_cursor
from telestrate.ui.palette import Palette
from telestrate.viewport import Viewport

MIN_THICKNESS, MAX_THICKNESS = 1.0, 80.0
DEFAULT_THICKNESS = 6.0
THICKNESS_PER_NOTCH = 1.2
ERASER_REACH = 7


class Tool(Enum):
    POINTER = auto()
    PENCIL = auto()
    ERASER = auto()
    STOPWATCH = auto()
    CROP = auto()


@dataclass(frozen=True)
class Workspace:
    """The things tools act on."""

    viewport: Viewport
    marks: AnnotationLayer
    player: Player
    palette: Palette

    @property
    def screen_pixel(self) -> float:
        """The size of one screen pixel, in video pixels."""
        return 1 / self.viewport.scale


class MouseTool:
    """Positions are in widget pixels."""

    is_one_shot = False
    """Whether the previous tool comes back after a single use."""

    def __init__(self, workspace: Workspace):
        self._workspace = workspace

    def cursor(self, pixel_ratio: float) -> QCursor | Qt.CursorShape:
        raise NotImplementedError

    def press(self, at: QPointF) -> None:
        pass

    def drag(self, at: QPointF, moved: QPointF) -> None:
        pass

    def release(self, at: QPointF) -> None:
        pass

    def abandon(self) -> None:
        """Another tool was chosen, possibly in the middle of a drag."""

    def paint(self, painter: QPainter, mouse: QPointF) -> None:
        pass


class PointerTool(MouseTool):
    """Moves the picture, or a stopwatch if the drag starts on one."""

    def __init__(self, workspace: Workspace):
        super().__init__(workspace)
        self._stopwatch: Stopwatch | None = None

    def cursor(self, pixel_ratio: float) -> Qt.CursorShape:
        return Qt.CursorShape.OpenHandCursor

    def press(self, at: QPointF) -> None:
        work = self._workspace
        mark = work.marks.topmost_at(work.viewport.to_video(at), 0, work.player.time)
        self._stopwatch = mark if isinstance(mark, Stopwatch) else None

    def drag(self, at: QPointF, moved: QPointF) -> None:
        work = self._workspace
        if self._stopwatch is None:
            work.viewport.pan(moved)
        else:
            relocated = self._stopwatch.moved_by(moved * work.screen_pixel)
            work.marks.replace(self._stopwatch, relocated)
            self._stopwatch = relocated


class PencilTool(MouseTool):
    def __init__(self, workspace: Workspace):
        super().__init__(workspace)
        self._thickness = DEFAULT_THICKNESS
        self._stroke: Stroke | None = None

    @property
    def thickness(self) -> float:
        """In screen pixels."""
        return self._thickness

    def change_thickness(self, notches: float) -> None:
        thickness = self._thickness * THICKNESS_PER_NOTCH**notches
        self._thickness = max(MIN_THICKNESS, min(MAX_THICKNESS, thickness))

    def cursor(self, pixel_ratio: float) -> QCursor:
        return disc_cursor(self._thickness, self._workspace.palette.current, pixel_ratio)

    def press(self, at: QPointF) -> None:
        work = self._workspace
        width = self._thickness * work.screen_pixel
        self._stroke = Stroke(work.viewport.to_video(at), work.palette.current, width)
        work.marks.add(self._stroke)

    def drag(self, at: QPointF, moved: QPointF) -> None:
        self._stroke.extend(self._workspace.viewport.to_video(at))

    def release(self, at: QPointF) -> None:
        self._stroke.finish()


class EraserTool(MouseTool):
    COLOR = QColor(255, 255, 255, 90)

    def cursor(self, pixel_ratio: float) -> QCursor:
        return disc_cursor(2 * ERASER_REACH, self.COLOR, pixel_ratio)

    def press(self, at: QPointF) -> None:
        work = self._workspace
        point, reach = work.viewport.to_video(at), ERASER_REACH * work.screen_pixel
        if mark := work.marks.topmost_at(point, reach, work.player.time):
            work.marks.erase(mark)

    def drag(self, at: QPointF, moved: QPointF) -> None:
        self.press(at)


class StopwatchTool(MouseTool):
    """Carries a stopwatch on the cursor; clicking sets it down and starts it."""

    is_one_shot = True

    def cursor(self, pixel_ratio: float) -> QCursor:
        return invisible_cursor()

    def press(self, at: QPointF) -> None:
        self._workspace.marks.add(self._stopwatch_at(at))

    def paint(self, painter: QPainter, mouse: QPointF) -> None:
        painter.save()
        painter.setTransform(self._workspace.viewport.transform(), True)
        self._stopwatch_at(mouse).paint(painter, self._workspace.player.time)
        painter.restore()

    def _stopwatch_at(self, at: QPointF) -> Stopwatch:
        work = self._workspace
        center = work.viewport.to_video(at)
        return Stopwatch(center, work.player.time, work.palette.current, work.screen_pixel)


class CropTool(MouseTool):
    is_one_shot = True

    def __init__(self, workspace: Workspace):
        super().__init__(workspace)
        self._start: QPointF | None = None

    def cursor(self, pixel_ratio: float) -> Qt.CursorShape:
        return Qt.CursorShape.CrossCursor

    def press(self, at: QPointF) -> None:
        self._start = at

    def release(self, at: QPointF) -> None:
        to_video = self._workspace.viewport.to_video
        self._workspace.viewport.set_crop(QRectF(to_video(self._start), to_video(at)))
        self._start = None

    def abandon(self) -> None:
        self._start = None

    def paint(self, painter: QPainter, mouse: QPointF) -> None:
        if self._start is not None:
            painter.setBrush(QColor(255, 255, 255, 30))
            painter.setPen(QPen(Qt.GlobalColor.white, 1, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(self._start, mouse).normalized())

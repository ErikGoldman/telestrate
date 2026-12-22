"""The zoomable scrubber: a ruler to scrub on, a filmstrip to pan, and a lane of sections."""

from collections.abc import Iterator
from enum import Enum, auto

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from telestrate.media.session import MediaSession
from telestrate.player import Player
from telestrate.sections import Section, SectionList
from telestrate.ui.filmstrip import THUMBNAIL_HEIGHT, Filmstrip
from telestrate.ui.time_format import format_time
from telestrate.ui.timeline_view import TimelineView
from telestrate.ui.wheel import wheel_notches

RULER_HEIGHT = 28
SECTION_LANE_HEIGHT = 28
FILMSTRIP_TOP = RULER_HEIGHT
SECTION_LANE_TOP = FILMSTRIP_TOP + THUMBNAIL_HEIGHT
TOTAL_HEIGHT = SECTION_LANE_TOP + SECTION_LANE_HEIGHT

ZOOM_PER_NOTCH = 1.25
PAN_PIXELS_PER_NOTCH = 80
GRAB_DISTANCE = 6
CLICK_SLOP = 3
MIN_LABEL_SPACING = 90
TICKS_PER_LABEL = 5
TICK_SECONDS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600)

BACKGROUND = QColor("#14171c")
RULER_BACKGROUND = QColor("#1b1f26")
LANE_BACKGROUND = QColor("#101317")
TICK_COLOR = QColor("#4b5563")
LABEL_COLOR = QColor("#9ca3af")
PLAYHEAD_COLOR = QColor("#f43f5e")
SECTION_COLOR = QColor("#38bdf8")
PENDING_COLOR = QColor("#fbbf24")


class Drag(Enum):
    SCRUB = auto()
    PAN = auto()
    SECTION = auto()


class Timeline(QWidget):
    edited = Signal()
    """A mouse action that may have changed a section is complete."""

    def __init__(self, player: Player, sections: SectionList):
        super().__init__()
        self._player = player
        self._sections = sections
        self._session: MediaSession | None = None
        self._filmstrip: Filmstrip | None = None
        self._view = TimelineView()
        self._drag: Drag | None = None
        self._pressed_at = QPointF()
        self._last_mouse = QPointF()
        self._section_anchor = 0
        self._dragged_section: Section | None = None

        self.setFixedHeight(TOTAL_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        player.frame_changed.connect(self._on_frame_changed)
        sections.changed.connect(self.update)

    @property
    def view(self) -> TimelineView:
        return self._view

    def set_session(self, session: MediaSession | None) -> None:
        self._session = session
        self._filmstrip = None
        self._drag = None
        self._dragged_section = None
        if session:
            self._filmstrip = Filmstrip(session)
            self._view.set_frame_count(session.clip.frame_count)
            session.proxy.progressed.connect(self.update)
        self.update()

    def resizeEvent(self, event) -> None:
        self._view.set_width(self.width())

    # --- Painting ---

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), BACKGROUND)
        painter.fillRect(0, 0, self.width(), RULER_HEIGHT, RULER_BACKGROUND)
        painter.fillRect(0, SECTION_LANE_TOP, self.width(), SECTION_LANE_HEIGHT, LANE_BACKGROUND)
        if self._session is None:
            return
        self._paint_ruler(painter)
        if not self._filmstrip.paint(painter, self._view, FILMSTRIP_TOP):
            self.update()
        self._paint_sections(painter)
        self._paint_pending_section(painter)
        self._paint_playhead(painter)

    def _paint_ruler(self, painter: QPainter) -> None:
        label_step = self._seconds_between_labels()
        tick_step = label_step / TICKS_PER_LABEL
        clip = self._session.clip
        tick = int(clip.times[self._view.first_visible_frame] / tick_step)
        last_time = clip.times[self._view.last_visible_frame]
        while (seconds := tick * tick_step) <= last_time:
            x = self._view.x_of(clip.frame_at_time(seconds))
            is_labelled = tick % TICKS_PER_LABEL == 0
            painter.setPen(TICK_COLOR)
            painter.drawLine(
                QPointF(x, RULER_HEIGHT - (10 if is_labelled else 5)), QPointF(x, RULER_HEIGHT)
            )
            if is_labelled:
                painter.setPen(LABEL_COLOR)
                painter.drawText(QPointF(x + 4, RULER_HEIGHT - 11), format_time(seconds))
            tick += 1

    def _seconds_between_labels(self) -> float:
        clip = self._session.clip
        seconds_per_pixel = clip.duration / clip.frame_count / self._view.pixels_per_frame
        shortest = MIN_LABEL_SPACING * seconds_per_pixel
        return next((step for step in TICK_SECONDS if step >= shortest), TICK_SECONDS[-1])

    def _paint_sections(self, painter: QPainter) -> None:
        for section in self._sections:
            is_current = self._player.frame in section
            across_filmstrip = self._section_rect(section)
            across_filmstrip.setTop(FILMSTRIP_TOP)
            painter.fillRect(across_filmstrip, _with_alpha(SECTION_COLOR, 70 if is_current else 35))
            block = self._section_rect(section).adjusted(0, 4, 0, -4)
            painter.setPen(QPen(SECTION_COLOR, 1.5))
            painter.setBrush(_with_alpha(SECTION_COLOR, 200 if is_current else 90))
            painter.drawRoundedRect(block, 4, 4)

    def _section_rect(self, section: Section) -> QRectF:
        left, right = self._view.x_of(section.start), self._view.x_of(section.end + 1)
        return QRectF(left, SECTION_LANE_TOP, right - left, SECTION_LANE_HEIGHT)

    def _paint_pending_section(self, painter: QPainter) -> None:
        start = self._sections.pending_start
        if start is None:
            return
        x = self._view.x_of(start)
        painter.setPen(QPen(PENDING_COLOR, 2))
        painter.drawLine(QPointF(x, FILMSTRIP_TOP), QPointF(x, TOTAL_HEIGHT))
        end = self._view.x_of(self._player.frame + 1)
        lane = QRectF(QPointF(x, SECTION_LANE_TOP), QPointF(end, TOTAL_HEIGHT)).normalized()
        painter.fillRect(lane, _with_alpha(PENDING_COLOR, 60))

    def _paint_playhead(self, painter: QPainter) -> None:
        x = self._view.x_of(self._player.frame)
        frame_width = self._view.pixels_per_frame
        painter.fillRect(
            QRectF(x, FILMSTRIP_TOP, frame_width, TOTAL_HEIGHT), _with_alpha(PLAYHEAD_COLOR, 50)
        )
        painter.setPen(QPen(PLAYHEAD_COLOR, 2))
        painter.drawLine(QPointF(x, 12), QPointF(x, TOTAL_HEIGHT))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(PLAYHEAD_COLOR)
        handle = [(-7, 0), (7, 0), (7, 9), (0, 17), (-7, 9)]
        painter.drawPolygon(QPolygonF([QPointF(x + dx, y) for dx, y in handle]))

    # --- Following the playhead ---

    def _on_frame_changed(self, frame: int) -> None:
        if self._drag is not Drag.PAN:
            if self._player.is_playing and self._drag is None:
                self._view.page_to(frame)
            else:
                self._view.scroll_to(frame)
        self.update()

    # --- Mouse ---

    def mousePressEvent(self, event) -> None:
        if self._session is None or self._drag is not None:
            return
        self._pressed_at = self._last_mouse = event.position()
        if event.button() == Qt.MouseButton.MiddleButton:
            self._drag = Drag.PAN
        elif event.button() == Qt.MouseButton.LeftButton:
            self._begin_left_drag(event.position())
        self._update_cursor(event.position())

    def _begin_left_drag(self, position: QPointF) -> None:
        if self._is_on_scrub_handle(position):
            self._drag = Drag.SCRUB
            self._player.begin_scrub()
            self._scrub_to(position)
        elif position.y() < SECTION_LANE_TOP:
            self._drag = Drag.PAN
        else:
            self._drag = Drag.SECTION
            self._begin_section_drag(position)

    def _begin_section_drag(self, position: QPointF) -> None:
        """Grab the nearby edge of a section, or prepare to drag out a new one."""
        self._dragged_section = None
        if edge := self._edge_near(position):
            self._dragged_section, self._section_anchor = edge
        else:
            self._section_anchor = self._view.frame_at(position.x())

    def mouseMoveEvent(self, event) -> None:
        position = event.position()
        if self._drag is Drag.SCRUB:
            self._scrub_to(position)
        elif self._drag is Drag.PAN and not self._is_click(position):
            self._view.pan(position.x() - self._last_mouse.x())
            self._last_mouse = position
            self.update()
        elif self._drag is Drag.SECTION and not self._is_click(position):
            self._drag_section_to(self._view.frame_at(position.x()))
        self._update_cursor(position)

    def _drag_section_to(self, frame: int) -> None:
        if self._dragged_section:
            self._dragged_section = self._sections.reshape(
                self._dragged_section, self._section_anchor, frame
            )
        elif self._sections.at(self._section_anchor) is None:
            self._dragged_section = self._sections.add(self._section_anchor, frame)

    def mouseReleaseEvent(self, event) -> None:
        drag, self._drag = self._drag, None
        if drag is Drag.SCRUB:
            self._player.end_scrub()
        elif (
            drag is not None
            and event.button() == Qt.MouseButton.LeftButton
            and self._is_click(event.position())
        ):
            self._player.seek(self._view.frame_at(event.position().x()))
        self._dragged_section = None
        self.edited.emit()
        self._update_cursor(event.position())

    def wheelEvent(self, event) -> None:
        notches = wheel_notches(event)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._view.zoom_at(event.position().x(), ZOOM_PER_NOTCH**notches)
        else:
            self._view.pan(notches * PAN_PIXELS_PER_NOTCH)
        self.update()

    def _scrub_to(self, position: QPointF) -> None:
        frame = self._view.frame_at(position.x())
        if frame != self._player.frame:
            self._player.seek(frame)

    def _is_click(self, position: QPointF) -> bool:
        """Whether the mouse has stayed put since it was pressed."""
        return (
            self._last_mouse == self._pressed_at
            and self._dragged_section is None
            and abs(position.x() - self._pressed_at.x()) <= CLICK_SLOP
        )

    def _is_on_scrub_handle(self, position: QPointF) -> bool:
        distance = abs(position.x() - self._view.x_of(self._player.frame))
        is_on_playhead = distance <= GRAB_DISTANCE and position.y() < SECTION_LANE_TOP
        return position.y() < RULER_HEIGHT or is_on_playhead

    def _edge_near(self, position: QPointF) -> tuple[Section, int] | None:
        """The section whose edge is under the mouse, and the frame at its opposite edge."""
        nearest = min(self._edges(), key=lambda e: abs(e[0] - position.x()), default=None)
        if nearest is None or abs(nearest[0] - position.x()) > GRAB_DISTANCE:
            return None
        _, section, opposite = nearest
        return section, opposite

    def _edges(self) -> Iterator[tuple[float, Section, int]]:
        for section in self._sections:
            yield self._view.x_of(section.start), section, section.end
            yield self._view.x_of(section.end + 1), section, section.start

    def _update_cursor(self, position: QPointF) -> None:
        self.setCursor(self._cursor_at(position))

    def _cursor_at(self, position: QPointF) -> Qt.CursorShape:
        if self._session is None:
            return Qt.CursorShape.ArrowCursor
        if self._drag is Drag.PAN:
            return Qt.CursorShape.ClosedHandCursor
        if self._drag is Drag.SCRUB or self._is_on_scrub_handle(position):
            return Qt.CursorShape.SizeHorCursor
        if position.y() < SECTION_LANE_TOP:
            return Qt.CursorShape.OpenHandCursor
        if self._dragged_section or self._edge_near(position):
            return Qt.CursorShape.SplitHCursor
        return Qt.CursorShape.CrossCursor


def _with_alpha(color: QColor, alpha: int) -> QColor:
    return QColor(color.red(), color.green(), color.blue(), alpha)

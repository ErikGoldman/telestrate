"""The video picture with its marks, under the mouse tool in use."""

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QSurfaceFormat, QTransform
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from telestrate.annotations import AnnotationLayer
from telestrate.media.clip import Clip
from telestrate.media.session import MediaSession
from telestrate.player import Player
from telestrate.ui.palette import Palette
from telestrate.ui.tools import (
    CropTool,
    EraserTool,
    MouseTool,
    PencilTool,
    PointerTool,
    StopwatchTool,
    Tool,
    Workspace,
)
from telestrate.ui.video_renderer import VideoRenderer
from telestrate.ui.wheel import wheel_notches
from telestrate.viewport import Viewport

BACKGROUND = QColor("#0b0d10")
ZOOM_PER_NOTCH = 1.2
MULTISAMPLES = 4


class Canvas(QOpenGLWidget):
    tool_changed = Signal(Tool)
    thickness_changed = Signal(float)
    edited = Signal()
    """A mouse action that may have changed the marks or the crop is complete."""

    def __init__(self, player: Player, marks: AnnotationLayer, palette: Palette):
        super().__init__()
        self._player = player
        self._marks = marks
        self._viewport = Viewport()
        self._session: MediaSession | None = None
        self._renderer: VideoRenderer | None = None
        self._picture = None
        self._mouse: QPointF | None = None
        workspace = Workspace(self._viewport, marks, player, palette)
        self._pencil = PencilTool(workspace)
        self._tools: dict[Tool, MouseTool] = {
            Tool.POINTER: PointerTool(workspace),
            Tool.PENCIL: self._pencil,
            Tool.ERASER: EraserTool(workspace),
            Tool.STOPWATCH: StopwatchTool(workspace),
            Tool.CROP: CropTool(workspace),
        }
        self._tool = self._tool_after_one_shot = Tool.POINTER
        self._is_using_tool = False

        surface = QSurfaceFormat.defaultFormat()
        surface.setSamples(MULTISAMPLES)
        self.setFormat(surface)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 180)
        self._update_cursor()
        player.frame_changed.connect(self._on_frame_changed)
        marks.changed.connect(self.update)
        palette.changed.connect(self._update_cursor)

    @property
    def tool(self) -> Tool:
        return self._tool

    @property
    def thickness(self) -> float:
        """Pencil width in screen pixels."""
        return self._pencil.thickness

    @property
    def viewport(self) -> Viewport:
        return self._viewport

    def set_session(self, session: MediaSession | None) -> None:
        self._session = session
        self._picture = None
        if session:
            self._viewport.set_video_size(*session.clip.display_size)
            session.frames.frame_ready.connect(self._on_frame_ready)
            session.proxy.progressed.connect(self._on_proxy_progressed)
        self.update()

    def set_tool(self, tool: Tool) -> None:
        self._tools[self._tool].abandon()
        if self._is_using_tool:
            self._is_using_tool = False
            self.edited.emit()
        if not self._tools[tool].is_one_shot:
            self._tool_after_one_shot = tool
        self._tool = tool
        self._update_cursor()
        self.tool_changed.emit(tool)

    def reset_zoom(self) -> None:
        self._viewport.reset_zoom()
        self.update()

    def reset_crop(self) -> None:
        self._viewport.reset_crop()
        self.update()

    def _update_cursor(self) -> None:
        self.setCursor(self._tools[self._tool].cursor(self.devicePixelRatioF()))
        self.update()

    # --- Painting ---

    def initializeGL(self) -> None:
        self._renderer = VideoRenderer()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._viewport.set_widget_size(QSizeF(self.size()))

    def paintGL(self) -> None:
        # Raw OpenGL and QPainter each assume the GL state is theirs, so they take turns.
        self._renderer.clear(BACKGROUND)
        if self._session:
            self._draw_picture(self._session)
        with QPainter(self) as painter:
            if self._session:
                self._cover_outside_crop(painter)
                self._paint_marks(painter)
                if self._mouse is not None:
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                    self._tools[self._tool].paint(painter, self._mouse)

    def _visible_crop(self) -> QRectF:
        crop_on_screen = self._viewport.transform().mapRect(self._viewport.crop)
        return crop_on_screen.intersected(QRectF(self.rect()))

    def _draw_picture(self, session: MediaSession) -> None:
        # Keep showing the previous picture when neither source has the new one yet.
        self._picture = session.best_picture(self._player.frame) or self._picture
        if self._picture:
            picture_to_widget = _unit_square_to_video(session.clip) * self._viewport.transform()
            self._renderer.draw(
                self._picture, session.clip.colorspace, picture_to_widget * self._to_clip_space()
            )

    def _cover_outside_crop(self, painter: QPainter) -> None:
        crop = self._visible_crop()
        width, height = self.width(), self.height()
        for border in (
            QRectF(0, 0, width, crop.top()),
            QRectF(0, crop.bottom(), width, height - crop.bottom()),
            QRectF(0, 0, crop.left(), height),
            QRectF(crop.right(), 0, width - crop.right(), height),
        ):
            painter.fillRect(border, BACKGROUND)

    def _to_clip_space(self) -> QTransform:
        return QTransform().translate(-1, 1).scale(2 / self.width(), -2 / self.height())

    def _paint_marks(self, painter: QPainter) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(self._visible_crop())
        painter.setTransform(self._viewport.transform(), True)
        for mark in self._marks.visible(self._player.time):
            mark.paint(painter, self._player.time)
        painter.restore()

    # --- Updates from the player and decoders ---

    def _on_frame_changed(self, frame: int) -> None:
        if self._session:
            self._session.frames.request(frame)
        self.update()

    def _on_frame_ready(self, frame: int) -> None:
        if frame == self._player.frame:
            self.update()

    def _on_proxy_progressed(self, _frames_built: int) -> None:
        if self._picture is None:
            self.update()

    # --- Mouse ---

    def mousePressEvent(self, event) -> None:
        self._mouse = event.position()
        if self._session and event.button() == Qt.MouseButton.LeftButton:
            self._is_using_tool = True
            self._tools[self._tool].press(self._mouse)

    def mouseMoveEvent(self, event) -> None:
        moved = event.position() - (self._mouse or event.position())
        self._mouse = event.position()
        if event.buttons() & Qt.MouseButton.MiddleButton:
            self._viewport.pan(moved)
        elif self._is_using_tool:
            self._tools[self._tool].drag(self._mouse, moved)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._is_using_tool:
            return
        self._is_using_tool = False
        used = self._tools[self._tool]
        used.release(event.position())
        if used.is_one_shot:
            self.set_tool(self._tool_after_one_shot)
        self.edited.emit()
        self.update()

    def leaveEvent(self, event) -> None:
        self._mouse = None
        self.update()

    def wheelEvent(self, event) -> None:
        notches = wheel_notches(event)
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._pencil.change_thickness(notches)
            self.thickness_changed.emit(self._pencil.thickness)
            self._update_cursor()
        else:
            self._viewport.zoom_at(event.position(), ZOOM_PER_NOTCH**notches)
        self.update()


def _unit_square_to_video(clip: Clip) -> QTransform:
    """Place the coded picture upright in display coordinates."""
    width, height = clip.display_size
    turned_about_middle = QTransform().rotate(-clip.rotation)
    return (
        QTransform().translate(-0.5, -0.5)
        * turned_about_middle
        * QTransform().translate(0.5, 0.5)
        * QTransform().scale(width, height)
    )

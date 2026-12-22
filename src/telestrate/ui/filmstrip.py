"""Thumbnails along the timeline, created a few at a time as they come into view."""

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainter, QPixmap

from telestrate.media.picture import thumbnail
from telestrate.media.session import MediaSession
from telestrate.ui.timeline_view import TimelineView

THUMBNAIL_HEIGHT = 54
# Creating all visible thumbnails in one paint would stall scrubbing while zooming.
MAX_CREATED_PER_PAINT = 2
MAX_KEPT = 600


class Filmstrip:
    def __init__(self, session: MediaSession):
        self._session = session
        width, height = session.clip.display_size
        self._thumbnail_width = THUMBNAIL_HEIGHT * width / height
        self._pixmaps: dict[int, QPixmap] = {}

    def paint(self, painter: QPainter, view: TimelineView, top: float) -> bool:
        """Paint the visible thumbnails; return False if another paint would add more."""
        budget = MAX_CREATED_PER_PAINT
        step = self._frames_between_thumbnails(view)
        first = view.first_visible_frame // step * step
        for frame in range(first, view.last_visible_frame + 1, step):
            if frame not in self._pixmaps and frame < self._session.proxy.frames_built:
                if budget == 0:
                    return False
                budget -= 1
                self._create(frame)
            if pixmap := self._pixmaps.get(frame):
                painter.drawPixmap(QPointF(view.x_of(frame), top), pixmap)
        return True

    def _frames_between_thumbnails(self, view: TimelineView) -> int:
        """The widest spacing that leaves no gaps; thumbnails overlap to make up the difference.

        Always a power of two, so that zooming in reuses the thumbnails already made.
        """
        step = 1
        while 2 * step * view.pixels_per_frame <= self._thumbnail_width:
            step *= 2
        return step

    def _create(self, frame: int) -> None:
        if len(self._pixmaps) >= MAX_KEPT:
            self._pixmaps.pop(next(iter(self._pixmaps)))
        picture = self._session.proxy.picture(frame)
        image = thumbnail(picture, self._session.clip, THUMBNAIL_HEIGHT)
        self._pixmaps[frame] = QPixmap.fromImage(image)

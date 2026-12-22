"""Which part of the video is on screen, and where."""

from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QTransform

MAX_ZOOM = 40.0
MIN_CROP_SIDE = 16.0


class Viewport:
    """Maps video pixels to widget pixels.

    The crop is the part of the video that exists as far as viewing is concerned. At zoom 1 it
    exactly fits the widget; zooming and panning never leave it.
    """

    def __init__(self):
        self._widget = QSizeF(1, 1)
        self._video = QRectF(0, 0, 1, 1)
        self._crop = QRectF(self._video)
        self._zoom = 1.0
        self._center = self._crop.center()

    @property
    def crop(self) -> QRectF:
        return QRectF(self._crop)

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def scale(self) -> float:
        """Widget pixels per video pixel."""
        fit = min(
            self._widget.width() / self._crop.width(),
            self._widget.height() / self._crop.height(),
        )
        return fit * self._zoom

    def set_video_size(self, width: float, height: float) -> None:
        self._video = QRectF(0, 0, width, height)
        self.reset_crop()

    def set_widget_size(self, size: QSizeF) -> None:
        self._widget = QSizeF(max(1, size.width()), max(1, size.height()))
        self._keep_inside_crop()

    def set_crop(self, rect: QRectF) -> None:
        """Crop to `rect`, ignoring rectangles too small to have been intended."""
        crop = rect.normalized().intersected(self._crop)
        if min(crop.width(), crop.height()) >= MIN_CROP_SIDE:
            self._crop = crop
            self.reset_zoom()

    def reset_crop(self) -> None:
        self._crop = QRectF(self._video)
        self.reset_zoom()

    def restore_crop(self, crop: QRectF) -> None:
        """Go back to an earlier crop, leaving the zoom alone if that changes nothing."""
        if crop != self._crop:
            self._crop = QRectF(crop)
            self.reset_zoom()

    def reset_zoom(self) -> None:
        self._zoom = 1.0
        self._center = self._crop.center()

    def zoom_at(self, widget_point: QPointF, factor: float) -> None:
        """Zoom while keeping the video point under `widget_point` in place."""
        fixed = self.to_video(widget_point)
        self._zoom = max(1.0, min(MAX_ZOOM, self._zoom * factor))
        self._center += fixed - self.to_video(widget_point)
        self._keep_inside_crop()

    def pan(self, widget_delta: QPointF) -> None:
        self._center -= widget_delta / self.scale
        self._keep_inside_crop()

    def transform(self) -> QTransform:
        """Video pixels to widget pixels."""
        return (
            QTransform()
            .translate(self._widget.width() / 2, self._widget.height() / 2)
            .scale(self.scale, self.scale)
            .translate(-self._center.x(), -self._center.y())
        )

    def to_video(self, widget_point: QPointF) -> QPointF:
        middle = QPointF(self._widget.width() / 2, self._widget.height() / 2)
        return self._center + (widget_point - middle) / self.scale

    def _keep_inside_crop(self) -> None:
        self._center = QPointF(
            _clamp_center(
                self._center.x(),
                self._crop.left(),
                self._crop.right(),
                self._widget.width() / self.scale,
            ),
            _clamp_center(
                self._center.y(),
                self._crop.top(),
                self._crop.bottom(),
                self._widget.height() / self.scale,
            ),
        )


def _clamp_center(center: float, low: float, high: float, visible: float) -> float:
    if visible >= high - low:
        return (low + high) / 2
    return max(low + visible / 2, min(high - visible / 2, center))

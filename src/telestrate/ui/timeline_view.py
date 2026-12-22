"""Which stretch of the clip the timeline shows, and at what magnification."""

MAX_PIXELS_PER_FRAME = 48.0
# Where the playhead lands after playback runs off the edge and the view turns the page.
PAGE_MARGIN = 0.1


class TimelineView:
    def __init__(self):
        self._width = 1.0
        self._frame_count = 1
        self._start = 0.0
        self._pixels_per_frame = 1.0

    @property
    def pixels_per_frame(self) -> float:
        return self._pixels_per_frame

    @property
    def first_visible_frame(self) -> int:
        return int(self._start)

    @property
    def last_visible_frame(self) -> int:
        return min(self._frame_count - 1, int(self._start + self._visible_frames))

    @property
    def _visible_frames(self) -> float:
        return self._width / self._pixels_per_frame

    @property
    def _min_pixels_per_frame(self) -> float:
        return self._width / self._frame_count

    def set_frame_count(self, frame_count: int) -> None:
        self._frame_count = frame_count
        self._start = 0.0
        self._pixels_per_frame = self._min_pixels_per_frame

    def set_width(self, width: float) -> None:
        """Resize, keeping the same stretch of the clip in view."""
        width = max(1.0, width)
        self._pixels_per_frame *= width / self._width
        self._width = width
        self._keep_in_bounds()

    def x_of(self, frame: float) -> float:
        return (frame - self._start) * self._pixels_per_frame

    def frame_at(self, x: float) -> int:
        frame = int(self._start + x / self._pixels_per_frame)
        return max(0, min(self._frame_count - 1, frame))

    def zoom_at(self, x: float, factor: float) -> None:
        """Magnify while keeping the moment under `x` in place."""
        fixed = self._start + x / self._pixels_per_frame
        self._pixels_per_frame *= factor
        self._keep_in_bounds()
        self._start = fixed - x / self._pixels_per_frame
        self._keep_in_bounds()

    def pan(self, pixels: float) -> None:
        self._start -= pixels / self._pixels_per_frame
        self._keep_in_bounds()

    def scroll_to(self, frame: int) -> None:
        """Move the view as little as possible to show `frame`."""
        self._start = max(frame + 1 - self._visible_frames, min(frame, self._start))
        self._keep_in_bounds()

    def page_to(self, frame: int) -> None:
        """If `frame` is out of view, move it near the left edge."""
        if not self._start <= frame < self._start + self._visible_frames:
            self._start = frame - PAGE_MARGIN * self._visible_frames
            self._keep_in_bounds()

    def _keep_in_bounds(self) -> None:
        lowest = self._min_pixels_per_frame
        highest = max(lowest, MAX_PIXELS_PER_FRAME)
        self._pixels_per_frame = max(lowest, min(highest, self._pixels_per_frame))
        self._start = max(0.0, min(self._frame_count - self._visible_frames, self._start))

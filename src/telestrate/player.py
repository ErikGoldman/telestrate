"""The transport: which frame we are on and how it advances."""

import time
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from telestrate.media.clip import Clip
from telestrate.sections import Section, SectionList

SPEED_STEP = 25
MIN_SPEED, MAX_SPEED = 25, 100
# Finer than any display's refresh, so a frame change never waits a full refresh for the timer.
TICK_MS = 4


class Player(QObject):
    frame_changed = Signal(int)
    speed_changed = Signal(int)
    stop_at_section_end_changed = Signal(bool)
    started = Signal(float, float)
    """Playback began, or jumped, to (seconds, speed factor)."""
    stopped = Signal()

    def __init__(
        self,
        sections: SectionList,
        clock: Callable[[], float] = time.perf_counter,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._sections = sections
        self._clock = clock
        self._clip: Clip | None = None
        self._frame = 0
        self._speed = MAX_SPEED
        self._stop_at_section_end = False
        self._is_scrubbing = False
        self._started_at = 0.0
        self._started_from = 0.0
        self._timer = QTimer(self, interval=TICK_MS, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.advance)

    @property
    def frame(self) -> int:
        return self._frame

    @property
    def time(self) -> float:
        """Video position of the current frame, in seconds."""
        return float(self._clip.times[self._frame]) if self._clip else 0.0

    @property
    def is_playing(self) -> bool:
        return self._timer.isActive()

    @property
    def speed(self) -> int:
        """Percentage of normal speed."""
        return self._speed

    @property
    def stop_at_section_end(self) -> bool:
        return self._stop_at_section_end

    def set_clip(self, clip: Clip | None) -> None:
        self.pause()
        self._clip = clip
        self._is_scrubbing = False
        self._show(0)

    def toggle_play(self) -> None:
        if self.is_playing:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        """Play on, or replay if we are already where playback would stop."""
        if self._clip is None:
            return
        first, last = self._playable_range()
        if self._frame >= last:
            self._show(first)
        self._start()

    def pause(self) -> None:
        if self.is_playing:
            self._timer.stop()
            self.stopped.emit()

    def seek(self, frame: int) -> None:
        if self._clip is None:
            return
        self._show(self._clip.clamp(frame))
        self._restart_if_playing()

    def step(self, frames: int) -> None:
        self.pause()
        self.seek(self._frame + frames)

    def begin_scrub(self) -> None:
        """Hold playback while the user drags the playhead; `end_scrub` resumes it."""
        self._is_scrubbing = True
        if self.is_playing:
            self.stopped.emit()

    def end_scrub(self) -> None:
        self._is_scrubbing = False
        self._restart_if_playing()

    def go_to_next_section(self) -> None:
        if section := self._sections.next_after(self._frame):
            self.seek(section.start)

    def go_to_previous_section(self) -> None:
        if section := self._sections.previous_before(self._frame):
            self.seek(section.start)

    def change_speed(self, steps: int) -> None:
        self._speed = max(MIN_SPEED, min(MAX_SPEED, self._speed + steps * SPEED_STEP))
        self.speed_changed.emit(self._speed)
        self._restart_if_playing()

    def set_stop_at_section_end(self, enabled: bool) -> None:
        self._stop_at_section_end = enabled
        self.stop_at_section_end_changed.emit(enabled)

    def advance(self) -> None:
        """Show whichever frame is due now, stopping at the end of the playable range."""
        if self._is_scrubbing:
            return
        _, last = self._playable_range()
        elapsed = (self._clock() - self._started_at) * self._speed / 100
        due = min(last, self._clip.frame_at_time(self._started_from + elapsed))
        if due != self._frame:
            self._show(due)
        if due == last:
            self.pause()

    def _playable_range(self) -> tuple[int, int]:
        """Where to replay from, and where to stop."""
        if self._stop_at_section_end and (section := self._current_or_next_section()):
            return section.start, section.end
        return 0, self._clip.last_frame

    def _current_or_next_section(self) -> Section | None:
        return self._sections.at(self._frame) or self._sections.next_after(self._frame)

    def _restart_if_playing(self) -> None:
        if self.is_playing and not self._is_scrubbing:
            self._start()

    def _start(self) -> None:
        """(Re)start the clock at the current frame."""
        self._started_at = self._clock()
        self._started_from = self.time
        self._timer.start()
        self.started.emit(self._started_from, self._speed / 100)

    def _show(self, frame: int) -> None:
        self._frame = frame
        self.frame_changed.emit(frame)

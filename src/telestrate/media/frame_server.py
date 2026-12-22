"""Full-resolution frames around the playhead, decoded on a background thread."""

import threading
from itertools import chain

import av
from PySide6.QtCore import QObject, Signal

from telestrate.media.clip import Clip
from telestrate.media.decoder import ClipDecoder
from telestrate.media.picture import for_gpu

CACHE_BYTES = 1_500_000_000
MAX_LOOKAHEAD = 60
MAX_LOOKBEHIND = 30


class FrameServer(QObject):
    frame_ready = Signal(int)
    """The most recently requested frame has arrived."""

    def __init__(self, clip: Clip):
        super().__init__()
        self._clip = clip
        bytes_per_frame = clip.coded_width * clip.coded_height * 3 // 2
        self._capacity = max(3, CACHE_BYTES // bytes_per_frame)
        # Eviction keeps the frames nearest the target, so the whole lookahead distance must
        # fit on both sides or prefetching would evict its own work forever.
        self._lookahead = min(MAX_LOOKAHEAD, (self._capacity - 1) // 2)
        self._lookbehind = min(MAX_LOOKBEHIND, self._lookahead)
        self._cache: dict[int, av.VideoFrame] = {}
        self._target = 0
        self._closing = False
        self._changed = threading.Condition()
        self._thread = threading.Thread(target=self._run, name="frame-server", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        with self._changed:
            self._closing = True
            self._changed.notify()
        self._thread.join()

    def request(self, frame: int) -> None:
        with self._changed:
            self._target = frame
            self._changed.notify()

    def picture(self, frame: int) -> av.VideoFrame | None:
        with self._changed:
            return self._cache.get(frame)

    def _run(self) -> None:
        decoder = ClipDecoder(self._clip)
        pictures = iter(())
        position = None
        sought = None
        while (wanted := self._wait_for_missing_frame()) is not None:
            keyframe = self._clip.keyframe_at_or_before(wanted)
            is_behind = position is not None and position < wanted
            # Seeking can land well before the keyframe asked for. Having sought it once, keep
            # decoding towards it: seeking again would only land in the same place.
            if not is_behind or (keyframe > position + 1 and keyframe != sought):
                pictures = decoder.decode_from(wanted)
                sought = keyframe
            entry = next(pictures, None)
            if entry is None:
                break
            position, picture = entry
            self._store(position, for_gpu(picture, self._clip))
        decoder.close()

    def _wait_for_missing_frame(self) -> int | None:
        with self._changed:
            while not self._closing:
                missing = self._first_missing_frame()
                if missing is not None:
                    return missing
                self._changed.wait()
            return None

    def _first_missing_frame(self) -> int | None:
        end = min(self._clip.frame_count, self._target + self._lookahead + 1)
        start = max(0, self._target - self._lookbehind)
        by_priority = chain(range(self._target, end), range(start, self._target))
        return next((frame for frame in by_priority if frame not in self._cache), None)

    def _store(self, frame: int, picture: av.VideoFrame) -> None:
        with self._changed:
            self._cache[frame] = picture
            if len(self._cache) > self._capacity:
                del self._cache[max(self._cache, key=lambda key: abs(key - self._target))]
            is_target = frame == self._target
        if is_target:
            self.frame_ready.emit(frame)

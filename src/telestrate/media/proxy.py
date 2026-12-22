"""A small copy of the clip in which every frame decodes independently and instantly.

Long-GOP video can need hundreds of frames decoded to show one. The proxy makes any frame
available in under a millisecond, so scrubbing can draw it synchronously.
"""

import threading
from functools import lru_cache

import av
from PySide6.QtCore import QObject, Signal

from telestrate.media.clip import Clip
from telestrate.media.decoder import ClipDecoder
from telestrate.media.picture import shrink
from telestrate.media.spool import Spool

MAX_WIDTH, MAX_HEIGHT = 960, 540
JPEG_QUANTIZER = 4
FRAMES_PER_PROGRESS_SIGNAL = 30
DECODED_FRAMES_KEPT = 64


class Proxy(QObject):
    progressed = Signal(int)
    """Number of frames built so far."""

    def __init__(self, clip: Clip):
        super().__init__()
        self._clip = clip
        self._spool = Spool()
        self._offsets = [0]
        self._closing = threading.Event()
        self._jpeg_decoder = av.CodecContext.create("mjpeg", "r")
        self._jpeg_decoder.thread_count = 1
        self._decode_cached = lru_cache(DECODED_FRAMES_KEPT)(self._decode)
        self._thread = threading.Thread(target=self._build, name="proxy", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._closing.set()
        self._thread.join()
        self._spool.close()

    @property
    def frames_built(self) -> int:
        return len(self._offsets) - 1

    def picture(self, frame: int) -> av.VideoFrame | None:
        return self._decode_cached(frame) if frame < self.frames_built else None

    def _decode(self, frame: int) -> av.VideoFrame:
        start, end = self._offsets[frame], self._offsets[frame + 1]
        return self._jpeg_decoder.decode(av.Packet(self._spool.read(start, end - start)))[0]

    def _build(self) -> None:
        width, height = _proxy_size(self._clip)
        encoder = self._create_encoder(width, height)
        decoder = ClipDecoder(self._clip)
        for frame, picture in decoder.decode_from(0):
            if self._closing.is_set():
                break
            small = shrink(picture, self._clip, width, height)
            small.pts = frame
            self._spool.append(b"".join(bytes(packet) for packet in encoder.encode(small)))
            self._offsets.append(self._spool.size)
            if self.frames_built % FRAMES_PER_PROGRESS_SIGNAL == 0:
                self.progressed.emit(self.frames_built)
        decoder.close()
        self.progressed.emit(self.frames_built)

    def _create_encoder(self, width: int, height: int) -> av.VideoCodecContext:
        encoder = av.CodecContext.create("mjpeg", "w")
        encoder.width, encoder.height = width, height
        encoder.pix_fmt = "yuvj420p"
        encoder.time_base = self._clip.time_base
        encoder.qmin = encoder.qmax = JPEG_QUANTIZER
        # Frame threading would delay packets and break the one-append-per-frame bookkeeping.
        encoder.thread_count = 1
        return encoder


def _proxy_size(clip: Clip) -> tuple[int, int]:
    scale = min(1, MAX_WIDTH / clip.coded_width, MAX_HEIGHT / clip.coded_height)
    return _even(clip.coded_width * scale), _even(clip.coded_height * scale)


def _even(length: float) -> int:
    return max(2, round(length / 2) * 2)

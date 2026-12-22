"""Frame-accurate decoding, addressed by frame number."""

from collections.abc import Iterator
from itertools import chain

import av

from telestrate.media.clip import Clip


class ClipDecoder:
    def __init__(self, clip: Clip):
        self._clip = clip
        self._container = av.open(clip.path)
        self._stream = self._container.streams.video[0]
        self._stream.codec_context.thread_type = "AUTO"
        self._stream.codec_context.thread_count = 0

    def close(self) -> None:
        self._container.close()

    def decode_from(self, frame: int) -> Iterator[tuple[int, av.VideoFrame]]:
        """Yield (number, picture) from some point at or before `frame` to the end of the clip.

        No number is ever skipped: where the file has an undecodable frame, the preceding
        picture stands in for it. Callers waiting for a specific frame therefore always get it.
        """
        pictures = self._pictures_from_keyframe_before(frame)
        first = next(pictures, None)
        if first is None:
            return
        previous = first
        expected = min(self._number_of(first), frame)
        for picture in chain([first], pictures):
            number = self._number_of(picture)
            for missing in range(expected, number):
                yield missing, previous
            if number >= expected:
                yield number, picture
                expected = number + 1
            previous = picture
        for missing in range(expected, self._clip.frame_count):
            yield missing, previous

    def _pictures_from_keyframe_before(self, frame: int) -> Iterator[av.VideoFrame]:
        clip_start = int(self._clip.pts[0])
        seek_to = int(self._clip.pts[self._clip.keyframe_at_or_before(frame)])
        step_back = round(1 / self._clip.time_base)
        while True:
            self._container.seek(seek_to, stream=self._stream)
            pictures = self._decode_skipping_errors()
            first = next(pictures, None)
            # Some demuxers, notably MPEG-TS, land after the keyframe, and decoding then only
            # gets going at the following one.
            landed_late = first is None or self._number_of(first) > frame
            if not landed_late or seek_to < clip_start:
                break
            seek_to -= step_back
            step_back *= 2
        if first is not None:
            yield first
            yield from pictures

    def _decode_skipping_errors(self) -> Iterator[av.VideoFrame]:
        for packet in self._container.demux(self._stream):
            try:
                pictures = packet.decode()
            except av.error.InvalidDataError:
                continue
            for picture in pictures:
                if self._timestamp(picture) is not None:
                    yield picture

    def _number_of(self, picture: av.VideoFrame) -> int:
        return self._clip.frame_at_pts(self._timestamp(picture))

    @staticmethod
    def _timestamp(picture: av.VideoFrame) -> int | None:
        return picture.pts if picture.pts is not None else picture.dts

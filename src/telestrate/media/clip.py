"""An immutable description of a video file, indexed by frame number."""

from dataclasses import dataclass
from fractions import Fraction

import av
import numpy as np
from av.video.reformatter import Colorspace

SMPTE_HD_HEIGHT = 720


class ClipError(Exception):
    """The file cannot be used as a video clip."""


@dataclass(frozen=True, eq=False)
class Clip:
    path: str
    pts: np.ndarray
    """Presentation timestamp of every frame, ascending, in `time_base` units."""
    keyframes: np.ndarray
    """Ascending frame numbers at which decoding can start."""
    time_base: Fraction
    times: np.ndarray
    """Seconds from the first frame to each frame."""
    duration: float
    coded_width: int
    coded_height: int
    pixel_aspect: float
    rotation: int
    """Counter-clockwise degrees to turn the coded picture for display: 0, 90, 180 or 270."""
    colorspace: Colorspace
    has_audio: bool

    @property
    def frame_count(self) -> int:
        return len(self.pts)

    @property
    def last_frame(self) -> int:
        return self.frame_count - 1

    @property
    def start_time(self) -> float:
        return float(self.pts[0] * self.time_base)

    @property
    def is_sideways(self) -> bool:
        return self.rotation in (90, 270)

    @property
    def display_size(self) -> tuple[float, float]:
        width, height = self.coded_width * self.pixel_aspect, float(self.coded_height)
        return (height, width) if self.is_sideways else (width, height)

    def clamp(self, frame: int) -> int:
        return max(0, min(self.last_frame, frame))

    def frame_at_time(self, seconds: float) -> int:
        return self.clamp(int(np.searchsorted(self.times, seconds, side="right")) - 1)

    def frame_at_pts(self, pts: int) -> int:
        return self.clamp(int(np.searchsorted(self.pts, pts, side="right")) - 1)

    def keyframe_at_or_before(self, frame: int) -> int:
        position = int(np.searchsorted(self.keyframes, frame, side="right")) - 1
        return int(self.keyframes[max(0, position)])


def load_clip(path: str) -> Clip:
    try:
        with av.open(path) as container:
            if not container.streams.video:
                raise ClipError("This file has no video track.")
            stream = container.streams.video[0]
            pts, keyframes = _index_frames(container, stream)
            container.seek(int(pts[0]), stream=stream)
            first = next(container.decode(stream), None)
            if first is None:
                raise ClipError("No frame of this video could be decoded.")
            return _describe(path, container, stream, first, pts, keyframes)
    except (av.FFmpegError, OSError) as error:
        raise ClipError(str(error)) from error


def _index_frames(container, stream) -> tuple[np.ndarray, np.ndarray]:
    keyframe_by_pts: dict[int, bool] = {}
    for packet in container.demux(stream):
        # Containers such as AVI store only decode timestamps.
        pts = packet.pts if packet.pts is not None else packet.dts
        if packet.size and pts is not None and not packet.is_discard:
            keyframe_by_pts[pts] = packet.is_keyframe
    if not keyframe_by_pts:
        raise ClipError("This video has no usable timestamps.")
    pts = np.array(sorted(keyframe_by_pts), dtype=np.int64)
    is_key = np.array([keyframe_by_pts[value] for value in pts.tolist()])
    is_key[0] = True
    return pts, np.flatnonzero(is_key)


def _describe(path, container, stream, first, pts, keyframes) -> Clip:
    times = (pts - pts[0]) * float(stream.time_base)
    typical_frame_time = float(np.median(np.diff(times))) if len(times) > 1 else 1 / 30
    return Clip(
        path=path,
        pts=pts,
        keyframes=keyframes,
        time_base=stream.time_base,
        times=times,
        duration=float(times[-1]) + typical_frame_time,
        coded_width=first.width,
        coded_height=first.height,
        pixel_aspect=float(stream.sample_aspect_ratio or 1),
        rotation=round(first.rotation / 90) * 90 % 360,
        colorspace=_colorspace(first),
        has_audio=bool(container.streams.audio),
    )


def _colorspace(frame: av.VideoFrame) -> Colorspace:
    """The tagged YUV matrix, or the conventional guess by picture height if untagged."""
    tagged = {
        1: Colorspace.ITU709,
        5: Colorspace.ITU601,
        6: Colorspace.ITU601,
        9: Colorspace.BT2020,
    }
    guess = Colorspace.ITU709 if frame.height >= SMPTE_HD_HEIGHT else Colorspace.ITU601
    return tagged.get(int(frame.colorspace), guess)

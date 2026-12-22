"""Conversions of decoded pictures into the formats the UI can draw."""

import av
from av.video.reformatter import ColorRange, Interpolation
from PySide6.QtGui import QImage, QTransform

from telestrate.media.clip import Clip

GPU_FORMATS = ("yuv420p", "yuvj420p")


def is_full_range(picture: av.VideoFrame) -> bool:
    return picture.format.name.startswith("yuvj") or picture.color_range == ColorRange.JPEG


def for_gpu(picture: av.VideoFrame, clip: Clip) -> av.VideoFrame:
    """The picture as 8-bit planar 4:2:0, which is the only layout the shader reads."""
    if picture.format.name in GPU_FORMATS:
        return picture
    return _to_full_range_yuv(picture, clip, picture.width, picture.height)


def shrink(picture: av.VideoFrame, clip: Clip, width: int, height: int) -> av.VideoFrame:
    return _to_full_range_yuv(picture, clip, width, height)


def _to_full_range_yuv(picture, clip, width, height) -> av.VideoFrame:
    return picture.reformat(
        width,
        height,
        "yuvj420p",
        src_colorspace=clip.colorspace,
        dst_colorspace=clip.colorspace,
        interpolation=Interpolation.BILINEAR,
        src_color_range=ColorRange.JPEG if is_full_range(picture) else ColorRange.MPEG,
        dst_color_range=ColorRange.JPEG,
    )


def thumbnail(picture: av.VideoFrame, clip: Clip, height: int) -> QImage:
    display_width, display_height = clip.display_size
    width = max(1, round(height * display_width / display_height))
    coded_width, coded_height = (height, width) if clip.is_sideways else (width, height)
    rgb = picture.reformat(coded_width, coded_height, "rgb24", src_colorspace=clip.colorspace)
    plane = rgb.planes[0]
    image = QImage(
        bytes(plane), rgb.width, rgb.height, plane.line_size, QImage.Format.Format_RGB888
    )
    return image.transformed(QTransform().rotate(-clip.rotation))

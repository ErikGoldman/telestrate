"""Draws decoded YUV pictures with OpenGL, converting colour on the GPU."""

import ctypes

import av
import numpy as np
from av.video.reformatter import Colorspace
from OpenGL import GL
from OpenGL.GL import shaders
from PySide6.QtGui import QColor, QTransform

from telestrate.media.picture import is_full_range

VERTEX_SHADER = """
#version 330 core
uniform mat3 pictureToScreen;
out vec2 position;
void main() {
    position = vec2(gl_VertexID & 1, gl_VertexID >> 1);
    vec3 screen = pictureToScreen * vec3(position, 1.0);
    gl_Position = vec4(screen.xy, 0.0, 1.0);
}
"""

FRAGMENT_SHADER = """
#version 330 core
uniform sampler2D planes[3];
uniform vec3 offset;
uniform mat3 yuvToRgb;
in vec2 position;
out vec4 color;
void main() {
    vec3 yuv = vec3(
        texture(planes[0], position).r,
        texture(planes[1], position).r,
        texture(planes[2], position).r
    );
    color = vec4(yuvToRgb * (yuv - offset), 1.0);
}
"""

# The (red, blue) luma weights that define each YUV matrix.
LUMA_WEIGHTS = {
    Colorspace.ITU709: (0.2126, 0.0722),
    Colorspace.ITU601: (0.299, 0.114),
    Colorspace.BT2020: (0.2627, 0.0593),
}


class VideoRenderer:
    """Requires a current OpenGL 3.3 context for every call, including construction."""

    def __init__(self):
        # Core profiles refuse to validate or draw without a vertex array bound.
        self._vertex_array = GL.glGenVertexArrays(1)
        GL.glBindVertexArray(self._vertex_array)
        self._program = shaders.compileProgram(
            shaders.compileShader(VERTEX_SHADER, GL.GL_VERTEX_SHADER),
            shaders.compileShader(FRAGMENT_SHADER, GL.GL_FRAGMENT_SHADER),
            validate=False,
        )
        self._textures = GL.glGenTextures(3)
        self._texture_sizes = [None, None, None]
        self._uploaded: av.VideoFrame | None = None
        GL.glBindVertexArray(0)

    def clear(self, color: QColor) -> None:
        GL.glClearColor(color.redF(), color.greenF(), color.blueF(), 1)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)

    def draw(
        self, picture: av.VideoFrame, colorspace: Colorspace, picture_to_screen: QTransform
    ) -> None:
        """`picture_to_screen` maps the unit square to OpenGL clip space."""
        GL.glDisable(GL.GL_BLEND)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glUseProgram(self._program)
        GL.glBindVertexArray(self._vertex_array)
        self._bind_planes(picture)
        self._set_color_conversion(colorspace, is_full_range(picture))
        self._set_transform(picture_to_screen)
        GL.glDrawArrays(GL.GL_TRIANGLE_STRIP, 0, 4)
        GL.glBindVertexArray(0)
        GL.glUseProgram(0)
        GL.glActiveTexture(GL.GL_TEXTURE0)

    def _uniform(self, name: str) -> int:
        return GL.glGetUniformLocation(self._program, name)

    def _bind_planes(self, picture: av.VideoFrame) -> None:
        for unit, texture in enumerate(self._textures):
            GL.glActiveTexture(GL.GL_TEXTURE0 + unit)
            GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
            if picture is not self._uploaded:
                self._upload(unit, picture.planes[unit])
        self._uploaded = picture
        GL.glUniform1iv(self._uniform("planes"), 3, np.arange(3, dtype=np.int32))

    def _upload(self, unit: int, plane) -> None:
        size = (plane.width, plane.height)
        if self._texture_sizes[unit] != size:
            self._allocate(*size)
            self._texture_sizes[unit] = size
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        GL.glPixelStorei(GL.GL_UNPACK_ROW_LENGTH, plane.line_size)
        pixels = ctypes.c_void_p(plane.buffer_ptr)
        GL.glTexSubImage2D(GL.GL_TEXTURE_2D, 0, 0, 0, *size, GL.GL_RED, GL.GL_UNSIGNED_BYTE, pixels)
        # QPainter uploads through the same context and assumes the defaults.
        GL.glPixelStorei(GL.GL_UNPACK_ROW_LENGTH, 0)
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 4)
        GL.glGenerateMipmap(GL.GL_TEXTURE_2D)

    @staticmethod
    def _allocate(width: int, height: int) -> None:
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            0,
            GL.GL_R8,
            width,
            height,
            0,
            GL.GL_RED,
            GL.GL_UNSIGNED_BYTE,
            None,
        )
        for parameter, value in (
            (GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR),
            (GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR),
            (GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE),
            (GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE),
        ):
            GL.glTexParameteri(GL.GL_TEXTURE_2D, parameter, value)

    def _set_color_conversion(self, colorspace: Colorspace, full_range: bool) -> None:
        offset, matrix = yuv_to_rgb(colorspace, full_range)
        GL.glUniform3fv(self._uniform("offset"), 1, offset)
        GL.glUniformMatrix3fv(self._uniform("yuvToRgb"), 1, GL.GL_TRUE, matrix)

    def _set_transform(self, transform: QTransform) -> None:
        # Qt multiplies row vectors, so its row order is already GL's column order.
        matrix = np.array(
            [
                [transform.m11(), transform.m12(), transform.m13()],
                [transform.m21(), transform.m22(), transform.m23()],
                [transform.m31(), transform.m32(), transform.m33()],
            ],
            dtype=np.float32,
        )
        GL.glUniformMatrix3fv(self._uniform("pictureToScreen"), 1, GL.GL_FALSE, matrix)


def yuv_to_rgb(colorspace: Colorspace, full_range: bool) -> tuple[np.ndarray, np.ndarray]:
    """The (offset, matrix) for which rgb = matrix @ (yuv - offset), all in 0..1."""
    red, blue = LUMA_WEIGHTS[colorspace]
    green = 1 - red - blue
    luma_scale, chroma_scale = (1, 1) if full_range else (255 / 219, 255 / 224)
    matrix = np.array(
        [
            [1, 0, 2 * (1 - red)],
            [1, -2 * blue * (1 - blue) / green, -2 * red * (1 - red) / green],
            [1, 2 * (1 - blue), 0],
        ]
    ) * [luma_scale, chroma_scale, chroma_scale]
    offset = np.array([0 if full_range else 16 / 255, 128 / 255, 128 / 255])
    return offset.astype(np.float32), matrix.astype(np.float32)

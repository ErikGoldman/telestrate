import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import av
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from telestrate.ui.garbage import collect_only_on_ui_thread

FRAME_COUNT = 90
WIDTH, HEIGHT = 320, 180


@pytest.fixture(scope="session")
def app():
    app = QApplication([])
    collect_only_on_ui_thread(app)
    return app


def write_video(path, pts=range(FRAME_COUNT), audio=False):
    """A clip with long GOPs and B-frames, where every frame looks different."""
    noise = np.random.default_rng(0)
    with av.open(str(path), "w") as container:
        stream = container.add_stream("libx264", rate=30, options={"bf": "3", "g": "40"})
        encoder = stream.codec_context
        encoder.width, encoder.height, encoder.pix_fmt = WIDTH, HEIGHT, "yuv420p"
        sound = container.add_stream("aac", rate=48_000, layout="stereo") if audio else None
        for number, timestamp in enumerate(pts):
            pixels = noise.integers(0, 60, (HEIGHT, WIDTH, 3), dtype=np.uint8)
            pixels[:, : 1 + number * 3] += 150
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = timestamp
            container.mux(stream.encode(frame))
        container.mux(stream.encode())
        if sound:
            tone = np.sin(np.arange(48_000 * 3) * 440 * 2 * np.pi / 48_000)
            stereo = np.repeat((tone * 9000).astype(np.int16), 2).reshape(1, -1)
            samples = av.AudioFrame.from_ndarray(stereo, format="s16", layout="stereo")
            samples.sample_rate = 48_000
            container.mux(sound.encode(samples))
            container.mux(sound.encode())
    return str(path)


@pytest.fixture(scope="session")
def video(tmp_path_factory):
    return write_video(tmp_path_factory.mktemp("clips") / "clip.mp4", audio=True)

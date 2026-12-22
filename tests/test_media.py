import time
from pathlib import Path

import av
import numpy as np
import pytest
from av.video.reformatter import Colorspace
from conftest import FRAME_COUNT, write_video

from telestrate.media.audio import BYTES_PER_SAMPLE, SAMPLE_RATE, Soundtrack, stretch
from telestrate.media.clip import ClipError, load_clip
from telestrate.media.decoder import ClipDecoder
from telestrate.media.frame_server import FrameServer
from telestrate.media.proxy import Proxy
from telestrate.ui.video_renderer import yuv_to_rgb


def luma(picture):
    plane = picture.planes[0]
    rows = np.frombuffer(plane, np.uint8).reshape(-1, plane.line_size)
    return rows[: picture.height, : picture.width].copy()


def decode_sequentially(path):
    with av.open(path) as container:
        return [luma(picture) for picture in container.decode(video=0)]


def wait_until(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


@pytest.fixture(scope="module", params=["mp4", "mkv", "ts", "avi"])
def any_container(request, tmp_path_factory):
    return write_video(tmp_path_factory.mktemp("containers") / f"clip.{request.param}")


def test_every_seek_is_frame_accurate(any_container):
    clip = load_clip(any_container)
    expected = decode_sequentially(any_container)
    assert clip.frame_count == len(expected) == FRAME_COUNT
    decoder = ClipDecoder(clip)
    for target in (0, 57, 41, 40, 39, 3, 89, 80, 1):
        picture = next(p for number, p in decoder.decode_from(target) if number == target)
        assert np.array_equal(luma(picture), expected[target]), target
    decoder.close()


def test_decode_yields_every_number_in_order(video):
    clip = load_clip(video)
    decoder = ClipDecoder(clip)
    numbers = [number for number, _ in decoder.decode_from(50)]
    decoder.close()
    assert numbers == list(range(numbers[0], FRAME_COUNT))
    assert numbers[0] <= 50


def test_variable_frame_rate_times(tmp_path):
    path = write_video(tmp_path / "vfr.mkv", pts=[0, 1, 2, 10, 11, 30])
    clip = load_clip(path)
    assert clip.frame_count == 6
    assert clip.frame_at_time(9 / 30) == 2
    assert clip.frame_at_time(10.5 / 30) == 3
    assert [clip.frame_at_time(t) for t in clip.times] == list(range(6))


def test_damaged_video_still_yields_every_frame(video, tmp_path):
    data = bytearray(Path(video).read_bytes())
    middle = len(data) // 2
    data[middle : middle + 4000] = bytes(4000)
    damaged = tmp_path / "damaged.mp4"
    damaged.write_bytes(data)
    clip = load_clip(str(damaged))
    decoder = ClipDecoder(clip)
    assert [n for n, _ in decoder.decode_from(0)] == list(range(clip.frame_count))
    decoder.close()


def test_unusable_files_are_reported(tmp_path):
    text = tmp_path / "notes.mp4"
    text.write_text("not a video")
    for path in (text, tmp_path / "missing.mp4"):
        with pytest.raises(ClipError):
            load_clip(str(path))


def test_frame_server_delivers_requested_and_neighbouring_frames(app, video):
    expected = decode_sequentially(video)
    server = FrameServer(load_clip(video))
    server.start()
    for target in (70, 5, 89, 44):
        server.request(target)
        wait_until(lambda t=target: server.picture(t))
        assert np.array_equal(luma(server.picture(target)), expected[target])
    wait_until(lambda: server.picture(43) and server.picture(45))
    server.close()


def test_frame_server_copes_with_seeks_landing_early(app, video, monkeypatch):
    """iPhone clips land a keyframe before the one asked for, which once caused endless seeking."""
    accurate = ClipDecoder.decode_from
    monkeypatch.setattr(ClipDecoder, "decode_from", lambda self, frame: accurate(self, 0))
    server = FrameServer(load_clip(video))
    server.start()
    for target in (85, 20, 60):
        server.request(target)
        wait_until(lambda t=target: server.picture(t))
    server.close()


def test_frame_server_settles_when_the_cache_is_tiny(app, video, monkeypatch):
    monkeypatch.setattr("telestrate.media.frame_server.CACHE_BYTES", 1)
    server = FrameServer(load_clip(video))
    server.start()
    server.request(60)
    wait_until(lambda: all(server.picture(f) for f in (59, 60, 61)))
    server.close()


def test_proxy_frames_match_the_originals(app, video):
    originals = decode_sequentially(video)
    proxy = Proxy(load_clip(video))
    proxy.start()
    wait_until(lambda: proxy.frames_built == FRAME_COUNT)
    for frame in (0, 33, 89, 12):
        limited_range = luma(proxy.picture(frame)) * (219 / 255) + 16
        assert abs(limited_range - originals[frame]).mean() < 4
    proxy.close()


def test_soundtrack_covers_the_clip_and_seeks(app, video):
    soundtrack = Soundtrack(load_clip(video))
    soundtrack.start()
    soundtrack._thread.join()
    whole = b"".join(soundtrack.chunks_from(0))
    half = b"".join(soundtrack.chunks_from(1.5))
    assert len(whole) / BYTES_PER_SAMPLE / SAMPLE_RATE == pytest.approx(3, abs=0.05)
    assert whole.endswith(half)
    soundtrack.close()


@pytest.mark.parametrize("speed", [0.25, 0.5, 0.75, 1])
def test_stretching_changes_length_but_not_pitch(speed):
    tone = np.sin(np.arange(SAMPLE_RATE * 2) * 440 * 2 * np.pi / SAMPLE_RATE)
    pcm = np.repeat((tone * 9000).astype(np.int16), 2).tobytes()
    chunks = (pcm[i : i + 4096] for i in range(0, len(pcm), 4096))
    result = np.frombuffer(b"".join(stretch(chunks, speed)), np.int16)[::2]
    assert len(result) / SAMPLE_RATE == pytest.approx(2 / speed, rel=0.05)
    spectrum = np.abs(np.fft.rfft(result))
    assert spectrum.argmax() * SAMPLE_RATE / len(result) == pytest.approx(440, abs=5)


@pytest.mark.parametrize("full_range", [True, False])
def test_color_conversion_maps_reference_levels(full_range):
    offset, matrix = yuv_to_rgb(Colorspace.ITU709, full_range)
    black, white = (0, 255) if full_range else (16, 235)
    for luma_level, expected in ((black, 0), (white, 1)):
        rgb = matrix @ (np.array([luma_level, 128, 128]) / 255 - offset)
        assert rgb == pytest.approx([expected] * 3, abs=1e-5)

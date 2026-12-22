"""Soundtrack playback at reduced speed without lowering the pitch."""

import threading
from collections.abc import Iterator

import av
import av.filter
import numpy as np
from PySide6.QtCore import QObject, QTimer
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

from telestrate.media.clip import Clip
from telestrate.media.spool import Spool

SAMPLE_RATE = 48_000
CHANNELS = 2
BYTES_PER_SAMPLE = 2 * CHANNELS
CHUNK_SAMPLES = 1024
SINK_BUFFER_SECONDS = 0.08
REFILL_INTERVAL_MS = 10
# FFmpeg's atempo filter cannot slow down by more than this in one pass.
MIN_ATEMPO = 0.5


class Soundtrack:
    """The clip's audio as 16-bit PCM whose first sample coincides with the first frame."""

    def __init__(self, clip: Clip):
        self._clip = clip
        self._spool = Spool()
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._decode, name="soundtrack", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._closing.set()
        self._thread.join()
        self._spool.close()

    def chunks_from(self, seconds: float) -> Iterator[bytes]:
        offset = round(seconds * SAMPLE_RATE) * BYTES_PER_SAMPLE
        while chunk := self._spool.read(offset, CHUNK_SAMPLES * BYTES_PER_SAMPLE):
            yield chunk
            offset += len(chunk)

    def _decode(self) -> None:
        if not self._clip.has_audio:
            return
        resampler = av.AudioResampler("s16", "stereo", SAMPLE_RATE)
        lead_in_to_drop = None
        with av.open(self._clip.path) as container:
            for packet in container.demux(container.streams.audio[0]):
                if self._closing.is_set():
                    return
                for frame in _decode_or_skip(packet):
                    if lead_in_to_drop is None:
                        lead_in_to_drop = self._align_start(frame.time or 0.0)
                    for resampled in resampler.resample(frame):
                        pcm = resampled.to_ndarray().tobytes()
                        self._spool.append(pcm[lead_in_to_drop:])
                        lead_in_to_drop = max(0, lead_in_to_drop - len(pcm))

    def _align_start(self, audio_start: float) -> int:
        """Pad a late soundtrack with silence; return how many bytes of an early one to drop."""
        delay = round((audio_start - self._clip.start_time) * SAMPLE_RATE) * BYTES_PER_SAMPLE
        self._spool.append(bytes(max(0, delay)))
        return max(0, -delay)


def _decode_or_skip(packet: av.Packet) -> list[av.AudioFrame]:
    try:
        return packet.decode()
    except av.error.InvalidDataError:
        return []


def stretch(chunks: Iterator[bytes], speed: float) -> Iterator[bytes]:
    if speed == 1:
        yield from chunks
        return
    graph = _tempo_graph(speed)
    position = 0
    for chunk in chunks:
        samples = np.frombuffer(chunk, dtype=np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="stereo")
        frame.sample_rate = SAMPLE_RATE
        frame.pts = position
        position += frame.samples
        graph.push(frame)
        yield from _drain(graph)


def _tempo_graph(speed: float) -> av.filter.Graph:
    graph = av.filter.Graph()
    nodes = [graph.add_abuffer(format="s16", sample_rate=SAMPLE_RATE, layout="stereo")]
    while speed < MIN_ATEMPO:
        nodes.append(graph.add("atempo", str(MIN_ATEMPO)))
        speed /= MIN_ATEMPO
    nodes.append(graph.add("atempo", str(speed)))
    nodes.append(graph.add("aformat", "sample_fmts=s16:channel_layouts=stereo"))
    nodes.append(graph.add("abuffersink"))
    graph.link_nodes(*nodes).configure()
    return graph


def _drain(graph: av.filter.Graph) -> Iterator[bytes]:
    while True:
        try:
            yield graph.pull().to_ndarray().tobytes()
        except (av.error.BlockingIOError, av.error.EOFError):
            return


class AudioPlayer(QObject):
    def __init__(self, soundtrack: Soundtrack, parent: QObject | None = None):
        super().__init__(parent)
        self._soundtrack = soundtrack
        self._sink = self._create_sink()
        self._output = None
        self._pcm: Iterator[bytes] = iter(())
        self._unwritten = b""
        self._refill_timer = QTimer(self, interval=REFILL_INTERVAL_MS)
        self._refill_timer.timeout.connect(self._refill)

    def play(self, seconds: float, speed: float) -> None:
        self.stop()
        if self._sink is None:
            return
        self._pcm = stretch(self._soundtrack.chunks_from(seconds), speed)
        self._output = self._sink.start()
        self._refill()
        self._refill_timer.start()

    def stop(self) -> None:
        self._refill_timer.stop()
        if self._sink is not None:
            self._sink.reset()
        self._unwritten = b""

    def set_muted(self, muted: bool) -> None:
        if self._sink is not None:
            self._sink.setVolume(0.0 if muted else 1.0)

    def _create_sink(self) -> QAudioSink | None:
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            return None
        pcm_format = QAudioFormat()
        pcm_format.setSampleRate(SAMPLE_RATE)
        pcm_format.setChannelCount(CHANNELS)
        pcm_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        sink = QAudioSink(device, pcm_format, self)
        sink.setBufferSize(round(SINK_BUFFER_SECONDS * SAMPLE_RATE) * BYTES_PER_SAMPLE)
        return sink

    def _refill(self) -> None:
        free = self._sink.bytesFree()
        while len(self._unwritten) < free and (chunk := next(self._pcm, None)):
            self._unwritten += chunk
        written = self._output.write(self._unwritten[:free])
        self._unwritten = self._unwritten[max(0, written) :]

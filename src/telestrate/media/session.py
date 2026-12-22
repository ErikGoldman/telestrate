"""Everything running in the background for the clip that is currently open."""

import av

from telestrate.media.audio import Soundtrack
from telestrate.media.clip import Clip
from telestrate.media.frame_server import FrameServer
from telestrate.media.proxy import Proxy


class MediaSession:
    def __init__(self, clip: Clip):
        self.clip = clip
        self.frames = FrameServer(clip)
        self.proxy = Proxy(clip)
        self.soundtrack = Soundtrack(clip)

    def start(self) -> None:
        self.frames.start()
        self.proxy.start()
        self.soundtrack.start()

    def close(self) -> None:
        self.frames.close()
        self.proxy.close()
        self.soundtrack.close()

    def best_picture(self, frame: int) -> av.VideoFrame | None:
        return self.frames.picture(frame) or self.proxy.picture(frame)

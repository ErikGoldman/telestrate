import threading

from PySide6.QtCore import QObject, Signal

from telestrate.media.clip import Clip, ClipError, load_clip


class ClipLoader(QObject):
    """Indexes files off the UI thread. Starting a new load abandons the previous one."""

    loaded = Signal(object)
    failed = Signal(str, str)
    _finished = Signal(int, str, object)

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._latest = 0
        self._finished.connect(self._report)

    def load(self, path: str) -> None:
        self._latest += 1
        threading.Thread(target=self._run, args=(self._latest, path), daemon=True).start()

    def _run(self, load_id: int, path: str) -> None:
        try:
            result = load_clip(path)
        except ClipError as error:
            result = error
        self._finished.emit(load_id, path, result)

    def _report(self, load_id: int, path: str, result: Clip | ClipError) -> None:
        if load_id != self._latest:
            return
        if isinstance(result, ClipError):
            self.failed.emit(path, str(result))
        else:
            self.loaded.emit(result)

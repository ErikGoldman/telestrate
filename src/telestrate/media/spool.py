"""Append-only byte storage shared by one writer thread and one reader thread."""

import tempfile
import threading


class Spool:
    """Lives in an unnamed temporary file, so the OS page cache decides what stays in RAM."""

    def __init__(self):
        self._file = tempfile.TemporaryFile(prefix="telestrate-")  # noqa: SIM115
        self._lock = threading.Lock()
        self._size = 0

    @property
    def size(self) -> int:
        return self._size

    def append(self, data: bytes) -> None:
        with self._lock:
            self._file.seek(self._size)
            self._file.write(data)
            self._size += len(data)

    def read(self, offset: int, length: int) -> bytes:
        with self._lock:
            self._file.seek(offset)
            return self._file.read(length)

    def close(self) -> None:
        with self._lock:
            self._file.close()

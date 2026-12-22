"""Confines Python's cyclic garbage collection to the UI thread.

Python normally collects on whichever thread happens to allocate. When that is a decoding
thread and the garbage includes Qt objects, they are destroyed off the UI thread, which
crashes at random.
"""

import gc

from PySide6.QtCore import QObject, QTimer

INTERVAL_MS = 1000
# Skips the oldest objects, whose full scan could cause a visible hitch.
ROUTINE_GENERATION = 1


def collect_only_on_ui_thread(parent: QObject) -> None:
    gc.disable()
    timer = QTimer(parent, interval=INTERVAL_MS)
    timer.timeout.connect(lambda: gc.collect(ROUTINE_GENERATION))
    timer.start()

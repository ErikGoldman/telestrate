import os
import platform
import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from telestrate.ui.garbage import collect_only_on_ui_thread
from telestrate.ui.main_window import MainWindow

STYLE = """
QMainWindow, QToolBar, QMessageBox { background: #181b21; color: #d1d5db; }
QToolBar { border: none; spacing: 3px; padding: 4px; }
QToolBar::separator { background: #2d333d; width: 1px; margin: 4px 6px; }
QToolButton { padding: 5px; border-radius: 6px; }
QToolButton:hover { background: #2a303a; }
QToolButton:checked { background: #1e3a4c; }
QLabel { color: #d1d5db; padding: 0 6px; }
QLabel#message { padding: 14px; color: #9ca3af; }
QToolTip { background: #2a303a; color: #f3f4f6; border: 1px solid #4b5563; padding: 3px; }
"""


def main() -> None:
    if "microsoft" in platform.release().lower():
        _use_gpu_under_wsl()
    _request_modern_opengl()
    app = QApplication(sys.argv)
    collect_only_on_ui_thread(app)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = MainWindow(QSettings("telestrate", "telestrate"))
    window.show()
    if len(sys.argv) > 1:
        window.open_path(str(Path(sys.argv[1]).resolve()))
    sys.exit(app.exec())


def _use_gpu_under_wsl() -> None:
    """Mesa picks its software renderer under WSL unless told about the Direct3D driver."""
    os.environ.setdefault("GALLIUM_DRIVER", "d3d12")
    # Qt prefers X11 there, which needs a library that Ubuntu does not install by default.
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")


def _request_modern_opengl() -> None:
    surface = QSurfaceFormat()
    surface.setVersion(3, 3)
    surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(surface)


if __name__ == "__main__":
    main()

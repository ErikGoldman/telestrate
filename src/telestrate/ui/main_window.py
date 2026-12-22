from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from telestrate.annotations import AnnotationLayer
from telestrate.history import History
from telestrate.media.audio import AudioPlayer
from telestrate.media.clip import Clip
from telestrate.media.clip_loader import ClipLoader
from telestrate.media.session import MediaSession
from telestrate.player import Player
from telestrate.sections import SectionList
from telestrate.ui.canvas import Canvas
from telestrate.ui.icons import icon
from telestrate.ui.palette import Palette
from telestrate.ui.palette_bar import PaletteBar
from telestrate.ui.time_format import format_time
from telestrate.ui.timeline import Timeline
from telestrate.ui.tools import Tool

VIDEO_FILTER = (
    "Videos (*.mp4 *.mov *.m4v *.mkv *.webm *.avi *.mts *.m2ts *.ts *.mpg *.mpeg *.wmv *.flv)"
    ";;All files (*)"
)
LAST_FOLDER_KEY = "last_folder"


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings):
        super().__init__()
        self._settings = settings
        self._session: MediaSession | None = None
        self._audio: AudioPlayer | None = None
        self._sections = SectionList(self)
        self._marks = AnnotationLayer(self)
        self._player = Player(self._sections, parent=self)
        self._palette = Palette(settings, self)
        self._loader = ClipLoader(self)
        self._canvas = Canvas(self._player, self._marks, self._palette)
        self._timeline = Timeline(self._player, self._sections)
        self._history = History(self._marks, self._sections, self._canvas.viewport, self)
        self._message = QLabel()
        self._thickness_label = QLabel()
        self._position_label = QLabel()
        self._speed_label = QLabel()

        self.setWindowTitle("Telestrate")
        self.setAcceptDrops(True)
        self.resize(1280, 860)
        self._build_drawing_toolbar()
        self._build_layout(self._build_transport_bar())
        self._add_color_shortcuts()
        self._connect_signals()
        self._show_message("Open a video, or drop one here")
        self._show_thickness(self._canvas.thickness)
        self._show_speed(self._player.speed)
        self._show_undo_availability()

    def open_path(self, path: str) -> None:
        self._show_message(f"Opening {Path(path).name}\N{HORIZONTAL ELLIPSIS}")
        self._loader.load(path)

    # --- Construction ---

    def _build_drawing_toolbar(self) -> None:
        bar = self._create_toolbar()
        self.addToolBar(bar)
        bar.addAction(self._action("Open video", "open", ["Ctrl+O"], self._choose_file))
        bar.addSeparator()
        self._add_tool_actions(bar)
        bar.addSeparator()
        self._undo_action = self._action(
            "Undo", "undo", ["Ctrl+Z"], self._history.undo, repeat=True
        )
        self._redo_action = self._action(
            "Redo", "redo", ["Ctrl+Shift+Z", "Ctrl+Y"], self._history.redo, repeat=True
        )
        bar.addActions([self._undo_action, self._redo_action])
        bar.addAction(self._edit("Erase last mark", "erase_last", ["Ctrl+E"], self._erase_last))
        bar.addAction(
            self._edit("Erase everything on screen", "erase_all", ["Shift+E"], self._erase_visible)
        )
        bar.addSeparator()
        bar.addWidget(PaletteBar(self._palette))
        self._thickness_label.setToolTip("Pencil thickness (Shift+wheel over the video)")
        bar.addWidget(self._thickness_label)
        bar.addSeparator()
        bar.addAction(self._action("Reset zoom", "fit", ["F"], self._canvas.reset_zoom))
        bar.addAction(self._edit("Remove crop", "uncrop", ["Shift+C"], self._canvas.reset_crop))

    def _add_tool_actions(self, bar: QToolBar) -> None:
        group = QActionGroup(self)
        self._tool_actions = {}
        for tool, name, icon_name, shortcut in (
            (Tool.POINTER, "Move around", "pointer", "V"),
            (Tool.PENCIL, "Pencil", "pencil", "Q"),
            (Tool.ERASER, "Eraser", "eraser", "E"),
            (Tool.STOPWATCH, "Stopwatch", "stopwatch", "S"),
            (Tool.CROP, "Crop", "crop", "C"),
        ):
            action = self._action(
                name, icon_name, [shortcut], lambda t=tool: self._canvas.set_tool(t)
            )
            action.setCheckable(True)
            action.setChecked(tool is self._canvas.tool)
            group.addAction(action)
            bar.addAction(action)
            self._tool_actions[tool] = action

    def _build_transport_bar(self) -> QToolBar:
        player = self._player
        bar = self._create_toolbar()
        self._position_label.setMinimumWidth(260)
        bar.addWidget(self._position_label)
        bar.addWidget(_spacer())
        bar.addAction(
            self._action(
                "Previous section",
                "previous_section",
                ["Shift+A", "Up"],
                player.go_to_previous_section,
            )
        )
        bar.addAction(
            self._action(
                "Back one frame", "step_back", ["A", "Left"], lambda: player.step(-1), repeat=True
            )
        )
        self._play_action = self._action("Play", "play", ["Space"], player.toggle_play)
        bar.addAction(self._play_action)
        bar.addAction(
            self._action(
                "Forward one frame",
                "step_forward",
                ["D", "Right"],
                lambda: player.step(1),
                repeat=True,
            )
        )
        bar.addAction(
            self._action(
                "Next section", "next_section", ["Shift+D", "Down"], player.go_to_next_section
            )
        )
        bar.addSeparator()
        bar.addAction(
            self._toggle(
                "Stop at end of any section", "stop_at_end", ["R"], player.set_stop_at_section_end
            )
        )
        self._speed_label.setToolTip("Playback speed (Shift+W / Shift+S, or Shift+Up / Shift+Down)")
        bar.addWidget(self._speed_label)
        self._mute_action = self._toggle("Mute", "mute", ["G"], self._set_muted)
        bar.addAction(self._mute_action)
        bar.addWidget(_spacer())
        bar.addAction(
            self._edit("Start section here", "mark_start", ["Z"], self._mark_section_start)
        )
        bar.addAction(self._edit("End section here", "mark_end", ["X"], self._mark_section_end))
        bar.addAction(
            self._edit(
                "Delete this section", "delete_section", ["Shift+X", "Delete"], self._delete_section
            )
        )
        return bar

    def _create_toolbar(self) -> QToolBar:
        bar = QToolBar()
        bar.setMovable(False)
        bar.setIconSize(QSize(22, 22))
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        return bar

    def _build_layout(self, transport_bar: QToolBar) -> None:
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setObjectName("message")
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._message)
        layout.addWidget(self._canvas, 1)
        layout.addWidget(transport_bar)
        layout.addWidget(self._timeline)
        self.setCentralWidget(content)

    def _add_color_shortcuts(self) -> None:
        for slot in range(len(self._palette)):
            shortcut = QShortcut(QKeySequence(str(slot + 1)), self)
            shortcut.activated.connect(lambda s=slot: self._palette.select(s))

    def _connect_signals(self) -> None:
        self._loader.loaded.connect(self._start_session)
        self._loader.failed.connect(self._report_load_failure)
        self._canvas.tool_changed.connect(lambda tool: self._tool_actions[tool].setChecked(True))
        self._canvas.thickness_changed.connect(self._show_thickness)
        self._player.frame_changed.connect(self._show_position)
        self._player.speed_changed.connect(self._show_speed)
        self._player.started.connect(self._on_playback_started)
        self._player.stopped.connect(self._on_playback_stopped)

        self._canvas.edited.connect(self._history.commit)
        self._timeline.edited.connect(self._history.commit)
        self._history.changed.connect(self._show_undo_availability)

        for keys, steps in (("Shift+W", 1), ("Shift+Up", 1), ("Shift+S", -1), ("Shift+Down", -1)):
            QShortcut(QKeySequence(keys), self, lambda s=steps: self._player.change_speed(s))
        QShortcut(QKeySequence("Escape"), self, lambda: self._canvas.set_tool(Tool.POINTER))

    def _action(
        self,
        name: str,
        icon_name: str,
        shortcuts: list[str],
        on_trigger: Callable[[], object],
        repeat: bool = False,
    ) -> QAction:
        action = QAction(icon(icon_name), name, self)
        action.setShortcuts([QKeySequence(keys) for keys in shortcuts])
        action.setAutoRepeat(repeat)
        action.setToolTip(f"{name} ({' or '.join(shortcuts)})")
        action.triggered.connect(lambda _checked: on_trigger())
        return action

    def _edit(
        self, name: str, icon_name: str, shortcuts: list[str], change: Callable[[], object]
    ) -> QAction:
        """An action whose effect can be undone."""

        def change_and_commit() -> None:
            change()
            self._history.commit()

        return self._action(name, icon_name, shortcuts, change_and_commit)

    def _toggle(
        self, name: str, icon_name: str, shortcuts: list[str], on_toggle: Callable[[bool], object]
    ) -> QAction:
        action = self._action(name, icon_name, shortcuts, lambda: None)
        action.setCheckable(True)
        action.toggled.connect(on_toggle)
        return action

    # --- Opening and closing clips ---

    def _choose_file(self) -> None:
        folder = self._settings.value(LAST_FOLDER_KEY, str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open video", folder, VIDEO_FILTER)
        if path:
            self.open_path(path)

    def dragEnterEvent(self, event) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.open_path(next(u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()))

    def _start_session(self, clip: Clip) -> None:
        self._end_session()
        self._session = MediaSession(clip)
        self._audio = AudioPlayer(self._session.soundtrack, self)
        self._audio.set_muted(self._mute_action.isChecked())
        self._canvas.set_session(self._session)
        self._timeline.set_session(self._session)
        self._player.set_clip(clip)
        self._history.reset()
        self._session.start()
        self._message.hide()
        self._settings.setValue(LAST_FOLDER_KEY, str(Path(clip.path).parent))
        self.setWindowTitle(f"{Path(clip.path).name} \N{EM DASH} Telestrate")

    def _end_session(self) -> None:
        self._player.set_clip(None)
        self._sections.clear()
        self._marks.clear()
        self._canvas.set_session(None)
        self._timeline.set_session(None)
        if self._audio:
            self._audio.stop()
            self._audio.deleteLater()
            self._audio = None
        if self._session:
            self._session.close()
            self._session = None

    def _report_load_failure(self, path: str, reason: str) -> None:
        self._message.setVisible(self._session is None)
        self._message.setText("Open a video, or drop one here")
        QMessageBox.warning(self, "Cannot open video", f"{Path(path).name}\n\n{reason}")

    def closeEvent(self, event) -> None:
        self._end_session()
        super().closeEvent(event)

    # --- Commands ---

    def _erase_last(self) -> None:
        self._marks.erase_last(self._player.time)

    def _erase_visible(self) -> None:
        self._marks.erase_visible(self._player.time)

    def _mark_section_start(self) -> None:
        if self._session:
            self._sections.mark_start(self._player.frame)

    def _mark_section_end(self) -> None:
        if self._session:
            self._sections.mark_end(self._player.frame)

    def _delete_section(self) -> None:
        if section := self._sections.at(self._player.frame):
            self._sections.remove(section)

    def _set_muted(self, muted: bool) -> None:
        if self._audio:
            self._audio.set_muted(muted)

    # --- Reflecting state ---

    def _on_playback_started(self, seconds: float, speed: float) -> None:
        self._play_action.setIcon(icon("pause"))
        self._audio.play(seconds, speed)

    def _on_playback_stopped(self) -> None:
        self._play_action.setIcon(icon("play"))
        self._audio.stop()

    def _show_undo_availability(self) -> None:
        self._undo_action.setEnabled(self._history.can_undo)
        self._redo_action.setEnabled(self._history.can_redo)

    def _show_message(self, text: str) -> None:
        self._message.setText(text)
        self._message.show()

    def _show_position(self, frame: int) -> None:
        if self._session:
            clip = self._session.clip
            position, total = format_time(self._player.time), format_time(clip.duration)
            self._position_label.setText(
                f"{position} / {total}   frame {frame + 1} of {clip.frame_count}"
            )

    def _show_speed(self, speed: int) -> None:
        self._speed_label.setText(f"{speed}%")

    def _show_thickness(self, thickness: float) -> None:
        self._thickness_label.setText(f"{thickness:.0f} px")


def _spacer() -> QWidget:
    spacer = QWidget()
    spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return spacer

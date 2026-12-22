"""Drives the real window with synthetic keyboard and mouse input."""

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEventLoop, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QShortcut, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from telestrate.ui.main_window import MainWindow
from telestrate.ui.palette import Palette
from telestrate.ui.timeline import RULER_HEIGHT, SECTION_LANE_TOP
from telestrate.ui.tools import Tool

LEFT = Qt.MouseButton.LeftButton
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier


def wait_until(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        run_event_loop(milliseconds=5)


def run_event_loop(milliseconds):
    # QTest.qWait would hold the GIL and starve the decoding threads.
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


@pytest.fixture
def window(app, video, settings):
    window = MainWindow(settings)
    window.show()
    window.open_path(video)
    wait_until(lambda: window._session and window._session.proxy.frames_built == 90)
    yield window
    window.close()


def drag(widget, *points):
    points = [QPoint(*point) for point in points]
    QTest.mousePress(widget, LEFT, NONE, points[0])
    for point in points[1:]:
        QTest.mouseMove(widget, point)
    QTest.mouseRelease(widget, LEFT, NONE, points[-1])


def wheel(widget, notches, modifiers, position=(100, 60)):
    at = QPointF(*position)
    event = QWheelEvent(
        at, widget.mapToGlobal(at), QPoint(), QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(widget, event)


def marks(window):
    return window._marks.visible(window._player.time)


def place_stopwatch(window):
    QTest.keyClick(window, Qt.Key.Key_S)
    QTest.mouseClick(window._canvas, LEFT, NONE, QPoint(400, 260))


def test_frame_and_speed_keys(window):
    for key in (Qt.Key.Key_Right, Qt.Key.Key_D, Qt.Key.Key_D, Qt.Key.Key_A):
        QTest.keyClick(window, key)
    assert window._player.frame == 2
    QTest.keyClick(window, Qt.Key.Key_Down, SHIFT)
    assert (window._player.speed, window._player.frame) == (75, 2)


def test_section_keys_and_playback(window):
    player = window._player
    player.seek(20)
    QTest.keyClick(window, Qt.Key.Key_Z)
    player.seek(26)
    QTest.keyClick(window, Qt.Key.Key_X)
    QTest.keyClick(window, Qt.Key.Key_R)
    player.seek(0)
    QTest.keyClick(window, Qt.Key.Key_Down)
    assert player.frame == 20
    for _ in range(2):
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert player.is_playing
        wait_until(lambda: not player.is_playing)
        assert player.frame == 26


def test_timeline_scrub_pan_zoom_and_section_drag(window):
    timeline, player = window._timeline, window._player
    width = timeline.width()
    drag(timeline, (10, 10), (width // 2, 10))
    assert player.frame == pytest.approx(45, abs=1)

    lane = SECTION_LANE_TOP + 10
    drag(timeline, (width // 10, lane), (width // 5, lane), (width * 3 // 10, lane))
    (section,) = window._sections
    assert (section.start, section.end) == pytest.approx((9, 27), abs=1)
    assert player.frame == pytest.approx(45, abs=1)

    wheel(timeline, 6, CTRL)
    first = timeline.view.first_visible_frame
    film = RULER_HEIGHT + 20
    drag(timeline, (800, film), (600, film), (300, film))
    assert timeline.view.first_visible_frame > first
    before = player.frame
    QTest.mouseClick(timeline, LEFT, NONE, QPoint(200, film))
    assert player.frame == timeline.view.frame_at(200) != before


def test_drawing_and_erasing(window):
    canvas = window._canvas
    QTest.keyClick(window, Qt.Key.Key_Q)
    assert canvas.tool is Tool.PENCIL
    QTest.keyClick(window, Qt.Key.Key_2)
    assert window._palette.selected == 1
    for y in (200, 260, 320):
        drag(canvas, (300, y), (400, y), (500, y))
    assert len(marks(window)) == 3
    QTest.keyClick(window, Qt.Key.Key_E)
    QTest.mouseClick(canvas, LEFT, NONE, QPoint(400, 260))
    assert len(marks(window)) == 2
    QTest.keyClick(window, Qt.Key.Key_E, CTRL)
    assert len(marks(window)) == 1
    place_stopwatch(window)
    assert len(marks(window)) == 2
    assert canvas.tool is Tool.ERASER
    QTest.keyClick(window, Qt.Key.Key_E, SHIFT)
    assert marks(window) == []
    QTest.keyClick(window, Qt.Key.Key_Z, CTRL)
    assert len(marks(window)) == 2
    for _ in range(6):
        QTest.keyClick(window, Qt.Key.Key_Z, CTRL)
    assert marks(window) == []
    for _ in range(3):
        QTest.keyClick(window, Qt.Key.Key_Z, CTRL | SHIFT)
    assert len(marks(window)) == 3


def test_stopwatch_hides_before_placement(window):
    window._player.seek(30)
    QTest.keyClick(window, Qt.Key.Key_S)
    assert marks(window) == []
    QTest.mouseClick(window._canvas, LEFT, NONE, QPoint(400, 260))
    assert len(marks(window)) == 1
    QTest.keyClick(window, Qt.Key.Key_Left)
    assert marks(window) == []


def test_wheel_over_video(window):
    canvas = window._canvas
    start = canvas.thickness
    wheel(canvas, 1, SHIFT)
    assert canvas.thickness > start
    wheel(canvas, -40, SHIFT)
    assert canvas.thickness == 1
    wheel(canvas, 1, SHIFT)
    assert canvas.thickness > 1
    wheel(canvas, 3, NONE)
    assert canvas.viewport.zoom > 1


def test_crop_tool(window):
    canvas = window._canvas
    QTest.keyClick(window, Qt.Key.Key_C)
    drag(canvas, (400, 200), (500, 300), (700, 400))
    assert canvas.viewport.crop.width() < 320
    assert canvas.tool is Tool.POINTER
    QTest.keyClick(window, Qt.Key.Key_C, SHIFT)
    assert canvas.viewport.crop.width() == 320


def test_every_tool_shows_its_shortcut(window):
    actions = [a for a in window.actions() + window.findChildren(type(window._play_action))]
    with_icons = [a for a in actions if a.text() and not a.icon().isNull()]
    assert len(with_icons) > 15
    for action in with_icons:
        assert action.shortcut().toString() in action.toolTip()


def test_palette_is_remembered(window, settings):
    window._palette.set_color(0, QColor("white"))
    assert Palette(settings).color(0).name() == "#ffffff"


def test_opening_another_clip_starts_fresh(window, video):
    window._player.seek(10)
    place_stopwatch(window)
    QTest.keyClick(window, Qt.Key.Key_Space)
    first = window._session
    window.open_path(video)
    wait_until(lambda: window._session is not first)
    assert (window._player.frame, window._player.is_playing, marks(window)) == (0, False, [])


def test_open_dialog_starts_in_the_last_opened_folder(window, video, settings, monkeypatch):
    offered = []

    def cancel(_parent, _title, folder, _filter):
        offered.append(folder)
        return "", ""

    monkeypatch.setattr("telestrate.ui.main_window.QFileDialog.getOpenFileName", cancel)
    MainWindow(settings)._choose_file()
    assert offered == [str(Path(video).parent)]


def test_dragging_a_section_is_one_undo_step(window):
    lane = SECTION_LANE_TOP + 10
    drag(window._timeline, (100, lane), (200, lane), (300, lane), (400, lane))
    assert len(window._sections) == 1
    QTest.keyClick(window, Qt.Key.Key_Z, CTRL)
    assert len(window._sections) == 0


def test_no_shortcut_is_used_twice(window):
    actions = window.findChildren(type(window._play_action))
    keys = [k.toString() for a in actions for k in a.shortcuts()]
    keys += [s.key().toString() for s in window.findChildren(QShortcut)]
    assert len(keys) == len(set(keys))

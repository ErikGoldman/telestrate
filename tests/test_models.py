from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF
from PySide6.QtGui import QColor

from telestrate.annotations import AnnotationLayer, Stopwatch, Stroke
from telestrate.history import History
from telestrate.media.clip import Clip
from telestrate.player import Player
from telestrate.sections import Section, SectionList
from telestrate.ui.timeline_view import TimelineView
from telestrate.viewport import Viewport

GREEN = QColor("green")


def spans(sections):
    return [(section.start, section.end) for section in sections]


@pytest.fixture
def sections(app):
    result = SectionList()
    result.add(10, 19)
    result.add(30, 39)
    return result


class TestSections:
    def test_new_section_stops_at_neighbours(self, sections):
        sections.add(25, 35)
        sections.add(24, 0)
        assert spans(sections) == [(10, 19), (20, 24), (25, 29), (30, 39)]

    def test_reshape_can_cross_its_own_anchor(self, sections):
        reshaped = sections.reshape(sections.at(35), 30, 22)
        assert reshaped == Section(22, 30)

    def test_marking_start_and_end(self, sections):
        sections.mark_start(50)
        assert sections.pending_start == 50
        sections.mark_end(60)
        assert spans(sections)[-1] == (50, 60)
        assert sections.pending_start is None

    def test_marking_inside_a_section_trims_it(self, sections):
        sections.mark_start(12)
        sections.mark_end(15)
        assert spans(sections)[0] == (12, 15)

    def test_previous_is_the_current_section_until_at_its_start(self, sections):
        assert sections.previous_before(35) == Section(30, 39)
        assert sections.previous_before(30) == Section(10, 19)
        assert sections.previous_before(10) is None
        assert sections.next_after(15) == Section(30, 39)


class TestPlayer:
    @pytest.fixture
    def clock(self):
        return SimpleNamespace(now=0.0)

    @pytest.fixture
    def player(self, sections, clock):
        player = Player(sections, clock=lambda: clock.now)
        times = np.arange(100) / 10
        clip = Clip(
            path="", pts=np.arange(100), keyframes=np.array([0]), time_base=None, times=times,
            duration=10.0, coded_width=1, coded_height=1, pixel_aspect=1, rotation=0,
            colorspace=None, has_audio=False,
        )  # fmt: skip
        player.set_clip(clip)
        return player

    @staticmethod
    def wait(player, clock, seconds):
        clock.now += seconds
        player.advance()

    def test_stops_at_section_end_then_replays_it(self, player, clock):
        player.set_stop_at_section_end(True)
        player.seek(15)
        player.toggle_play()
        self.wait(player, clock, 5)
        assert (player.frame, player.is_playing) == (19, False)
        player.toggle_play()
        assert (player.frame, player.is_playing) == (10, True)

    def test_plays_through_sections_when_option_is_off(self, player, clock):
        player.seek(15)
        player.play()
        self.wait(player, clock, 1.05)
        assert (player.frame, player.is_playing) == (25, True)

    @pytest.mark.parametrize(("start", "stop"), [(5, 19), (22, 39), (50, 99)])
    def test_stops_at_the_end_of_any_section_it_runs_into(self, player, clock, start, stop):
        player.set_stop_at_section_end(True)
        player.seek(start)
        player.play()
        self.wait(player, clock, 0.1)
        assert player.frame == start + 1
        self.wait(player, clock, 20)
        assert (player.frame, player.is_playing) == (stop, False)

    def test_section_added_during_playback_is_respected(self, player, clock, sections):
        player.set_stop_at_section_end(True)
        player.seek(50)
        player.play()
        sections.add(60, 65)
        self.wait(player, clock, 20)
        assert player.frame == 65

    def test_play_at_clip_end_restarts(self, player):
        player.seek(99)
        player.play()
        assert player.frame == 0

    def test_speed_is_applied_and_capped(self, player, clock):
        player.change_speed(1)
        assert player.speed == 100
        for _ in range(5):
            player.change_speed(-1)
        assert player.speed == 25
        player.play()
        self.wait(player, clock, 4.02)
        assert player.frame == 10

    def test_scrubbing_holds_playback_then_resumes_from_there(self, player, clock):
        player.play()
        player.begin_scrub()
        player.seek(50)
        self.wait(player, clock, 3)
        assert player.frame == 50
        player.end_scrub()
        self.wait(player, clock, 0.51)
        assert player.frame == 55

    def test_step_pauses_and_stays_in_clip(self, player):
        player.play()
        player.step(-1)
        assert (player.frame, player.is_playing) == (0, False)

    def test_section_navigation(self, player):
        visited = []
        for move in (*[player.go_to_next_section] * 3, player.go_to_previous_section):
            move()
            visited.append(player.frame)
        assert visited == [10, 30, 30, 10]


class TestAnnotations:
    @pytest.fixture
    def marks(self, app):
        layer = AnnotationLayer()
        line = Stroke(QPointF(0, 0), GREEN, 4)
        for x in range(0, 101, 10):
            line.extend(QPointF(x, 0))
        layer.add(line)
        layer.add(Stopwatch(QPointF(300, 300), 2.0, GREEN, 1))
        return layer

    def test_click_hits_only_the_ink(self, marks):
        assert isinstance(marks.topmost_at(QPointF(50, 3), 2, 0), Stroke)
        assert marks.topmost_at(QPointF(50, 30), 2, 0) is None

    def test_a_curved_stroke_is_not_hit_in_its_hollow(self):
        bend = Stroke(QPointF(0, 0), GREEN, 4)
        for point in ((0, 100), (100, 100), (100, 0)):
            for _ in range(3):
                bend.extend(QPointF(*point))
        assert not bend.is_hit(QPointF(50, 30), 2, 0)

    def test_dot_is_hittable(self):
        assert Stroke(QPointF(5, 5), GREEN, 6).is_hit(QPointF(6, 6), 0, 0)

    def test_stopwatch_hidden_before_placement(self, marks):
        assert len(marks.visible(1.9)) == 1
        assert len(marks.visible(2.0)) == 2

    def test_stopwatch_text(self):
        watch = Stopwatch(QPointF(), 2.0, GREEN, 1)
        assert [watch.text(t) for t in (2.0, 3.25, 65.999)] == ["0:00.00", "0:01.25", "1:04.00"]

    def test_erasing_last_walks_back_through_marks(self, marks):
        marks.erase_last(5)
        assert [type(m) for m in marks.visible(5)] == [Stroke]
        marks.erase_last(5)
        marks.erase_last(5)
        assert marks.visible(5) == []

    def test_erasing_spares_hidden_stopwatches(self, marks):
        marks.erase_visible(0)
        assert [type(m) for m in marks.visible(5)] == [Stopwatch]


class TestViewport:
    @pytest.fixture
    def viewport(self):
        result = Viewport()
        result.set_widget_size(QSizeF(800, 800))
        result.set_video_size(1600, 900)
        return result

    def test_transform_agrees_with_inverse(self, viewport):
        viewport.zoom_at(QPointF(100, 300), 3)
        point = QPointF(123, 456)
        back = viewport.transform().map(viewport.to_video(point))
        assert (back - point).manhattanLength() < 1e-6

    def test_zoom_keeps_point_under_cursor(self, viewport):
        cursor = QPointF(500, 420)
        viewport.zoom_at(cursor, 4)
        before = viewport.to_video(cursor)
        viewport.zoom_at(cursor, 1.5)
        assert (viewport.to_video(cursor) - before).manhattanLength() < 1e-6

    def test_cannot_pan_out_of_crop(self, viewport):
        viewport.set_crop(QRectF(400, 100, 400, 400))
        assert viewport.scale == 2
        viewport.zoom_at(QPointF(400, 400), 2)
        viewport.pan(QPointF(1e6, 1e6))
        corner = viewport.to_video(QPointF(0, 0))
        assert (corner.x(), corner.y()) == pytest.approx((400, 100))

    def test_accidental_crop_is_ignored(self, viewport):
        viewport.set_crop(QRectF(10, 10, 2, 2))
        assert viewport.crop == QRectF(0, 0, 1600, 900)


class TestHistory:
    @pytest.fixture
    def marks(self, app):
        return AnnotationLayer()

    @pytest.fixture
    def viewport(self):
        result = Viewport()
        result.set_video_size(1600, 900)
        return result

    @pytest.fixture
    def history(self, marks, sections, viewport):
        return History(marks, sections, viewport)

    def test_walks_back_and_forth_through_every_kind_of_edit(
        self, history, marks, sections, viewport
    ):
        def state():
            return marks.marks, spans(sections), sections.pending_start, viewport.crop

        states = [state()]
        for edit in (
            lambda: marks.add(Stroke(QPointF(1, 1), GREEN, 4)),
            lambda: marks.add(Stopwatch(QPointF(300, 300), 2.0, GREEN, 1)),
            lambda: marks.replace(marks.marks[1], marks.marks[1].moved_by(QPointF(5, 5))),
            lambda: marks.erase_visible(5),
            lambda: sections.mark_start(50),
            lambda: sections.mark_end(60),
            lambda: sections.remove(sections.at(35)),
            lambda: viewport.set_crop(QRectF(100, 100, 300, 300)),
        ):
            edit()
            history.commit()
            states.append(state())
        for expected in reversed(states[:-1]):
            history.undo()
            assert state() == expected
        assert not history.can_undo
        for expected in states[1:]:
            history.redo()
            assert state() == expected
        assert not history.can_redo

    def test_new_edit_discards_redo(self, history, sections):
        sections.add(50, 55)
        history.commit()
        history.undo()
        sections.add(70, 75)
        history.commit()
        assert not history.can_redo
        history.undo()
        assert spans(sections) == [(10, 19), (30, 39)]

    def test_commit_without_a_change_records_nothing(self, history):
        history.commit()
        assert not history.can_undo


class TestTimelineView:
    @pytest.fixture
    def view(self):
        result = TimelineView()
        result.set_width(1000)
        result.set_frame_count(5000)
        return result

    def test_zoom_keeps_frame_under_cursor(self, view):
        assert view.frame_at(700) == 3500
        view.zoom_at(700, 10)
        assert view.frame_at(700) == 3500

    def test_zoom_and_pan_stay_in_clip(self, view):
        view.zoom_at(500, 8)
        view.pan(1e9)
        assert view.first_visible_frame == 0
        view.zoom_at(500, 1e-9)
        assert (view.x_of(0), view.x_of(5000)) == (0, 1000)

    def test_page_and_scroll_bring_frame_into_view(self, view):
        view.zoom_at(0, 10)
        view.page_to(600)
        assert view.x_of(600) == pytest.approx(100)
        view.scroll_to(4999)
        assert view.x_of(5000) == pytest.approx(1000)

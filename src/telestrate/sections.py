"""Non-overlapping, ordered stretches of the clip that the user has marked."""

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal


@dataclass(frozen=True)
class Section:
    start: int
    end: int
    """The last frame of the section, inclusive."""

    def __contains__(self, frame: int) -> bool:
        return self.start <= frame <= self.end


class SectionList(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._sections: list[Section] = []
        self._pending_start: int | None = None

    def __iter__(self):
        return iter(self._sections)

    def __len__(self) -> int:
        return len(self._sections)

    @property
    def pending_start(self) -> int | None:
        """Where a section has been started but not yet ended."""
        return self._pending_start

    def restore(self, sections: tuple[Section, ...], pending_start: int | None) -> None:
        self._sections = list(sections)
        self._pending_start = pending_start
        self.changed.emit()

    def clear(self) -> None:
        self.restore((), None)

    def at(self, frame: int) -> Section | None:
        return next((section for section in self._sections if frame in section), None)

    def next_after(self, frame: int) -> Section | None:
        return next((section for section in self._sections if section.start > frame), None)

    def previous_before(self, frame: int) -> Section | None:
        """The nearest section starting before `frame`, which may be the one containing it."""
        return next((s for s in reversed(self._sections) if s.start < frame), None)

    def add(self, anchor: int, other: int) -> Section:
        """Mark anchor..other, cut short where it would run into a neighbour.

        `anchor` must not already be inside a section.
        """
        return self._put(anchor, other, replacing=None)

    def reshape(self, section: Section, anchor: int, other: int) -> Section:
        """Replace `section` by anchor..other; `anchor` must lie inside `section`."""
        return self._put(anchor, other, replacing=section)

    def remove(self, section: Section) -> None:
        self._sections.remove(section)
        self.changed.emit()

    def mark_start(self, frame: int) -> None:
        """Start a new section here, or move the start of the one we are in."""
        if section := self.at(frame):
            self.reshape(section, section.end, frame)
        else:
            self._pending_start = frame
            self.changed.emit()

    def mark_end(self, frame: int) -> None:
        """End the section started earlier, or move the end of the one we are in."""
        if self._pending_start is not None:
            anchor, self._pending_start = self._pending_start, None
            self.add(anchor, frame)
        elif section := self.at(frame):
            self.reshape(section, section.start, frame)

    def _put(self, anchor: int, other: int, replacing: Section | None) -> Section:
        others = [section for section in self._sections if section != replacing]
        lowest = max((s.end + 1 for s in others if s.end < anchor), default=0)
        highest = min((s.start - 1 for s in others if s.start > anchor), default=max(anchor, other))
        start, end = sorted((anchor, max(lowest, min(highest, other))))
        section = Section(start, end)
        self._sections = sorted([*others, section], key=lambda s: s.start)
        self._drop_covered_pending_start()
        self.changed.emit()
        return section

    def _drop_covered_pending_start(self) -> None:
        if self._pending_start is not None and self.at(self._pending_start):
            self._pending_start = None

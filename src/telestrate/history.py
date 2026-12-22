"""Undo and redo for everything the user makes: marks, sections and the crop."""

from dataclasses import dataclass

from PySide6.QtCore import QObject, QRectF, Signal

from telestrate.annotations import AnnotationLayer, Mark
from telestrate.sections import Section, SectionList
from telestrate.viewport import Viewport


@dataclass(frozen=True)
class Snapshot:
    marks: tuple[Mark, ...]
    sections: tuple[Section, ...]
    pending_start: int | None
    crop: QRectF


class History(QObject):
    """Records whole states instead of individual changes, so no kind of edit can be missed.

    `commit` belongs at the end of each user action. A drag is thus one step, however many
    changes it made along the way.
    """

    changed = Signal()

    def __init__(
        self,
        marks: AnnotationLayer,
        sections: SectionList,
        viewport: Viewport,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._marks = marks
        self._sections = sections
        self._viewport = viewport
        self.reset()

    @property
    def can_undo(self) -> bool:
        return self._position > 0

    @property
    def can_redo(self) -> bool:
        return self._position < len(self._snapshots) - 1

    def reset(self) -> None:
        self._snapshots = [self._capture()]
        self._position = 0
        self.changed.emit()

    def commit(self) -> None:
        current = self._capture()
        if current != self._snapshots[self._position]:
            self._snapshots[self._position + 1 :] = [current]
            self._position += 1
            self.changed.emit()

    def undo(self) -> None:
        self.commit()
        if self.can_undo:
            self._go_to(self._position - 1)

    def redo(self) -> None:
        self.commit()
        if self.can_redo:
            self._go_to(self._position + 1)

    def _capture(self) -> Snapshot:
        return Snapshot(
            marks=self._marks.marks,
            sections=tuple(self._sections),
            pending_start=self._sections.pending_start,
            crop=self._viewport.crop,
        )

    def _go_to(self, position: int) -> None:
        self._position = position
        snapshot = self._snapshots[position]
        self._viewport.restore_crop(snapshot.crop)
        self._sections.restore(snapshot.sections, snapshot.pending_start)
        self._marks.restore(snapshot.marks)
        self.changed.emit()

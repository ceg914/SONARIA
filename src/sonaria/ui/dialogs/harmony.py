"""코드 트랙 편집과 패턴 창."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox,
                               QVBoxLayout)

from ...commands.harmony import chords_text, parse_chord
from ...core.strings import tr
from ...model.timebase import MeterMap, TimeMapError
from .timing import parse_position


def parse_chords(text: str, meter: MeterMap) -> tuple[list, str]:
    """한 줄에 '마디[:박[:tick]] 코드'. (코드 목록, 오류 문구)."""
    out = {}
    for no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split(None, 1)
        try:
            tick = parse_position(parts[0], meter)
        except TimeMapError as e:
            return [], tr("chords.line", line=no, reason=tr(e.code, **e.params))
        c = parse_chord(parts[1], tick) if len(parts) == 2 else None
        if c is None:
            return [], tr("chords.line", line=no, reason=tr("error.chords.name", name=parts[1].strip() if len(parts) == 2 else ""))
        if tick in out:
            return [], tr("chords.line", line=no, reason=tr("error.timing.order", position=parts[0]))
        out[tick] = c
    return [out[t] for t in sorted(out)], ""


class ChordsDialog(QDialog):
    def __init__(self, chords, meter: MeterMap, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("chords.title"))
        self.resize(380, 420)
        self.meter, self.chords = meter, None
        v = QVBoxLayout(self)
        hint = QLabel(tr("chords.hint"))
        hint.setWordWrap(True)
        v.addWidget(hint)
        self.edit = QPlainTextEdit(chords_text(chords, meter))
        self.edit.setAccessibleName(tr("chords.title"))
        v.addWidget(self.edit)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        v.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def accept(self) -> None:
        got, err = parse_chords(self.edit.toPlainText(), self.meter)
        self.error.setText(err)
        if not err:
            self.chords = got
            super().accept()


class PatternsDialog(QDialog):
    """패턴 목록. 편집은 controller(EditorController)가 명령으로 한다."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.c = controller
        self.setWindowTitle(tr("patterns.title"))
        v = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("patterns.title"))
        v.addWidget(self.list)
        f = QFormLayout()
        self.repeats, self.transpose = QSpinBox(), QSpinBox()
        self.repeats.setRange(1, 256)
        self.transpose.setRange(-48, 48)
        for key, w in (("repeats", self.repeats), ("transpose", self.transpose)):
            w.setAccessibleName(tr(f"patterns.{key}"))
            f.addRow(tr(f"patterns.{key}"), w)
        v.addLayout(f)
        self.buttons = {}
        for key, slot in (("save", self.c.save_pattern), ("insert", self._insert), ("delete", self._delete)):
            b = self.buttons[key] = QPushButton(tr(f"patterns.{key}"))
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, s=slot: (s(), self.refresh()))
            v.addWidget(b)
        self.list.currentRowChanged.connect(lambda _r: self._enable())
        self.refresh()

    def current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def refresh(self) -> None:
        row = self.list.currentRow()
        self.list.clear()
        for p in self.c.doc.extensions.composition.patterns if self.c.doc else ():
            it = QListWidgetItem(tr("patterns.item", name=p.name, count=len(p.notes), beats=f"{p.length_tick / 960:g}"))
            it.setData(Qt.UserRole, p.id)
            self.list.addItem(it)
        self.list.setCurrentRow(min(max(row, 0), self.list.count() - 1))
        self._enable()

    def _enable(self) -> None:
        self.buttons["save"].setEnabled(bool(self.c.w.sel_notes))
        self.buttons["insert"].setEnabled(self.current() is not None and self.c.w.sel_clip is not None)
        self.buttons["delete"].setEnabled(self.current() is not None)

    def _insert(self) -> None:
        self.c.insert_pattern(self.current(), self.repeats.value(), self.transpose.value())

    def _delete(self) -> None:
        self.c.delete_pattern(self.current())

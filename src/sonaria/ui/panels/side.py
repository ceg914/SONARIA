"""보조 패널: 악기 라이브러리, 인스펙터, AI. 아직 없는 기능은 '개발 예정(STEP n)'으로 표시하고 비활성으로 둔다."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFormLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from ...core.strings import tr
from ...model.document import ProjectDocument
from ...model.timebase import format_bbt
from .piano_roll import pitch_name


def planned_label(step: int, what_key: str) -> QLabel:
    lb = QLabel(tr("planned.panel", what=tr(what_key), step=step))
    lb.setObjectName("planned")
    lb.setWordWrap(True)
    return lb


def planned_button(step: int, label_key: str) -> QPushButton:
    b = QPushButton(tr(label_key))
    b.setEnabled(False)
    b.setToolTip(tr("planned.tooltip", step=step))
    return b


class LibraryPanel(QWidget):
    open_manager = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        title = QLabel(tr("library.project_instruments"))
        title.setObjectName("title")
        lay.addWidget(title)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("library.project_instruments"))
        lay.addWidget(self.list, 1)
        self.btn_manager = QPushButton(tr("library.open_manager"))
        self.btn_manager.clicked.connect(lambda _c=False: self.open_manager.emit())
        lay.addWidget(self.btn_manager)

    def set_document(self, doc: ProjectDocument | None) -> None:
        self.list.clear()
        if doc is None:
            return
        for inst in sorted(doc.instruments.values(), key=lambda i: i.name):
            it = QListWidgetItem(tr("library.item", name=inst.name, engine=inst.engine))
            it.setToolTip(tr("library.item_tip", source=inst.source or "-", metric=inst.latency.metric))
            self.list.addItem(it)


class InspectorPanel(QWidget):
    """선택한 트랙·클립·음표의 값을 보여 준다. 인스펙터에서 바로 고치는 기능은 STEP 4."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.title = QLabel(tr("inspector.empty"))
        self.title.setObjectName("title")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        self.form.setLabelAlignment(Qt.AlignRight)
        lay.addWidget(self.form_host)
        lay.addStretch(1)
        lay.addWidget(planned_label(4, "inspector.editing"))

    def _clear(self):
        while self.form.rowCount():
            self.form.removeRow(0)

    def _row(self, key: str, value: str) -> None:
        v = QLabel(value)
        v.setObjectName("mono")
        v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.form.addRow(tr(key), v)

    def show_selection(self, doc: ProjectDocument | None, track_id: str | None, clip_id: str | None,
                       note_ids: list[str]) -> None:
        self._clear()
        if doc is None:
            self.title.setText(tr("inspector.empty"))
            return
        meter = doc.meter_map
        if note_ids:
            notes = [doc.notes[i] for i in note_ids if i in doc.notes]
            if len(notes) == 1:
                n = notes[0]
                self.title.setText(tr("inspector.note"))
                self._row("inspector.pitch", f"{pitch_name(n.pitch)} ({n.pitch})")
                self._row("inspector.position", format_bbt(meter, doc.absolute_tick(n)))
                self._row("inspector.length", tr("unit.ticks", value=n.length_tick))
                self._row("inspector.velocity", str(n.velocity))
                self._row("inspector.protected", tr("bool.yes") if n.protected else tr("bool.no"))
                e = doc.expressions.get(n.id)
                self._row("inspector.expression", tr("inspector.expression_value", offset=e.timing_offset_ms,
                                                      scale=e.length_scale) if e else tr("inspector.none"))
            else:
                self.title.setText(tr("inspector.notes", count=len(notes)))
                if notes:
                    self._row("inspector.pitch_range", f"{pitch_name(min(n.pitch for n in notes))} – "
                                                       f"{pitch_name(max(n.pitch for n in notes))}")
            return
        if clip_id and clip_id in doc.clips:
            c = doc.clips[clip_id]
            self.title.setText(tr("inspector.clip"))
            self._row("inspector.name", c.name or "-")
            self._row("inspector.position", format_bbt(meter, c.start_tick))
            self._row("inspector.length", tr("unit.ticks", value=c.length_tick))
            self._row("inspector.note_count", str(len(doc.notes_by_clip.get(c.id, ()))))
            return
        if track_id and track_id in doc.tracks:
            t = doc.tracks[track_id]
            s = doc.mix.get(t.id)
            self.title.setText(tr("inspector.track"))
            self._row("inspector.name", t.name)
            self._row("inspector.kind", tr(f"track.kind.{t.kind}"))
            self._row("inspector.category", tr(f"track.category.{t.category}"))
            inst = doc.instruments.get(t.instrument_id) if t.instrument_id else None
            self._row("inspector.instrument", inst.name if inst else tr("inspector.none"))
            if s:
                self._row("inspector.gain", tr("unit.db", value=f"{s.gain_db:+.1f}"))
                self._row("inspector.pan", f"{s.pan:+.2f}")
            return
        self.title.setText(tr("inspector.empty"))


class AIPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        title = QLabel(tr("ai.title"))
        title.setObjectName("title")
        lay.addWidget(title)
        lay.addWidget(planned_label(7, "ai.feature"))
        info = QLabel(tr("ai.policy"))
        info.setWordWrap(True)
        info.setObjectName("muted")
        lay.addWidget(info)
        for key in ("ai.mode.teacher", "ai.mode.performer", "ai.mode.arranger", "ai.mode.composer", "ai.mode.director"):
            lay.addWidget(planned_button(7, key))
        lay.addStretch(1)

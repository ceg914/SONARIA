"""보조 패널: 악기 라이브러리, 인스펙터, AI. 아직 없는 기능은 '개발 예정(STEP n)'으로 표시하고 비활성으로 둔다."""
from __future__ import annotations

import re
from fractions import Fraction

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFormLayout, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ...commands.arrange import SetExpressions, SetNotes
from ...commands.edits import MoveNotes
from ...commands.frets import parse_pitch
from ...core.strings import tr
from ...model.document import ProjectDocument
from ...model.timebase import PPQ, TimeMapError, format_bbt, parse_position
from .express import ExpressionTools, SimpleTools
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


def parse_length(text: str) -> int | None:
    """tick 수나 '1/8', '3/16' 같은 음 길이(온음표가 1)."""
    m = re.fullmatch(r"\s*(\d{1,9})\s*(?:/\s*(\d{1,3}))?\s*", text)
    if m is None or (m[2] and int(m[2]) == 0):
        return None
    v = Fraction(int(m[1]) * (4 * PPQ if m[2] else 1), int(m[2] or 1))
    return int(v) if v.denominator == 1 and v > 0 else None


def _number(lo: float, hi: float, kind=float):
    def parse(text: str):
        try:
            v = kind(text.replace("ms", "").replace("×", "").strip())
        except ValueError:
            return None
        return v if lo <= v <= hi else None
    return parse


class InspectorPanel(QWidget):
    """선택한 트랙·클립·음표의 값. 음표와 연주 표현은 여기서 바로 고친다(STEP 4 4-09, STEP 5).

    칸을 지우고 새로 만들지 않는다. 값을 적용하는 동안 그 칸이 사라지면 안 되기 때문이다.
    """
    edit_requested = Signal(object)        # 명령
    message = Signal(str)

    def sizeHint(self) -> QSize:
        return QSize(230, 300)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer, area, body = QVBoxLayout(self), QScrollArea(), QWidget()   # 고른 것에 따라 도크 크기가 바뀌지 않게 스크롤 안에 둔다
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setFocusPolicy(Qt.NoFocus)
        area.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        self.title = QLabel(tr("inspector.empty"))
        self.title.setObjectName("title")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        self.form.setLabelAlignment(Qt.AlignRight)
        lay.addWidget(self.form_host)
        self.note_host = QWidget()
        nf = QFormLayout(self.note_host)
        nf.setLabelAlignment(Qt.AlignRight)
        self._doc, self._ids, self._shown = None, [], {}
        self.parsers = {"pitch": parse_pitch, "position": None, "length": parse_length, "velocity": _number(1, 127, int),
                        "offset": _number(-500, 500), "scale": _number(0.01, 4), "expr_velocity": _number(1, 127, int)}
        self.fields: dict[str, QLineEdit] = {}
        for key in self.parsers:
            if key == "offset":
                head = QLabel(tr("inspector.expression"))
                head.setObjectName("title")
                nf.addRow(head)
            w = self.fields[key] = QLineEdit()
            w.setAccessibleName(tr(f"inspector.{key}"))
            w.setToolTip(tr(f"inspector.tip.{key}"))
            w.setMinimumWidth(40)
            w.editingFinished.connect(lambda k=key: self._apply(k))
            nf.addRow(tr(f"inspector.{key}"), w)
        self.info = QLabel()
        self.info.setWordWrap(True)
        nf.addRow(self.info)
        self.reset = QPushButton(tr("inspector.reset"))
        self.reset.setToolTip(tr("inspector.tip.reset"))
        self.reset.clicked.connect(lambda _=False: self.edit_requested.emit(SetExpressions(
            [i for i in self._ids if i in self._doc.expressions], SetExpressions.RESET)))
        nf.addRow(self.reset)
        self.tools, self.simple = ExpressionTools(), SimpleTools()
        nf.addRow(self.tools)
        for x in (self.tools, self.simple):
            x.edit_requested.connect(self._send)
        self.simple.hide()
        self.note_host.hide()
        lay.addWidget(self.note_host)
        lay.addWidget(self.simple)
        self._simple = False
        lay.addStretch(1)

    def set_simple(self, on: bool) -> None:
        self._simple = on
        self._swap()

    def _swap(self) -> None:
        self.note_host.setVisible(bool(self._ids) and not self._simple)
        self.simple.setVisible(bool(self._ids) and self._simple)

    def _send(self, cmd) -> None:
        self.edit_requested.emit(cmd)
        if self._ids:
            self._show_notes()

    # ---- 음표
    def _values(self, key: str) -> set:
        """고른 음표들의 값. 둘째 값이 나오면 멈춘다."""
        out = set()
        for i in self._ids:
            out.add(self._value(key, self._doc.notes[i], self._doc.expressions.get(i)))
            if len(out) > 1:
                break
        return out

    def _value(self, key: str, n, e) -> str:
        if key == "position":
            return format_bbt(self._doc.meter_map, self._doc.absolute_tick(n))
        if key == "pitch":
            return pitch_name(n.pitch)
        if key == "length":
            return str(n.length_tick)
        if key == "velocity":
            return str(n.velocity)
        if key == "offset":
            return f"{e.timing_offset_ms:g}" if e else "0"
        if key == "scale":
            return f"{e.length_scale:g}" if e else "1"
        return str(e.velocity) if e and e.velocity is not None else ""

    def _show_notes(self) -> None:
        for key, w in self.fields.items():
            vs = self._values(key)
            text = next(iter(vs)) if len(vs) == 1 else ""
            self._shown[key] = text
            if w.text() != text:
                w.setText(text)
            w.setPlaceholderText(tr("inspector.mixed") if len(vs) > 1 else tr("inspector.as_note") if key == "expr_velocity" else "")
        self.fields["position"].setEnabled(len(self._ids) == 1)
        prot = sum(self._doc.notes[i].protected for i in self._ids)
        self.info.setText(tr("inspector.protected_count", count=prot) if prot else "")
        self.tools.show_notes(self._doc, self._ids)
        self.simple.show_notes(self._doc, self._ids)
        self.reset.setEnabled(any(i in self._doc.expressions for i in self._ids))

    def _apply(self, key: str) -> None:
        w = self.fields[key]
        text = w.text().strip()
        if not self._ids or self._doc is None or text == self._shown.get(key):
            return
        if text == "" and key == "expr_velocity":     # 비우면 원본 세기를 따른다
            cmd = SetExpressions(self._ids, {"velocity": None})
        elif text == "":                              # 비워 두면 바꾸지 않는다
            return self._show_notes()
        else:
            cmd = self._command(key, text)
        if cmd is None:
            self.message.emit(tr("inspector.bad_value", field=tr(f"inspector.{key}"), value=text))
        else:
            self.edit_requested.emit(cmd)
        if self._ids:
            self._show_notes()                        # 거절됐으면 원래 값으로 돌아간다

    def _command(self, key: str, text: str):
        if key == "position":
            try:
                t = parse_position(text, self._doc.meter_map)
            except TimeMapError:
                return None
            return MoveNotes(self._ids, t - self._doc.absolute_tick(self._doc.notes[self._ids[0]]))
        v = self.parsers[key](text)
        if v is None:
            return None
        if key in ("pitch", "length", "velocity"):
            return SetNotes(self._ids, **{"length_tick" if key == "length" else key: v})
        return SetExpressions(self._ids, {{"offset": "timing_offset_ms", "scale": "length_scale", "expr_velocity": "velocity"}[key]: v})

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
        self._doc, self._ids = doc, []
        self._clear()
        if doc is None or not note_ids:
            self._swap()
            self.form_host.show()
        if doc is None:
            self.title.setText(tr("inspector.empty"))
            return
        meter = doc.meter_map
        if note_ids:
            self._ids = [i for i in note_ids if i in doc.notes]
            if self._ids:
                self.title.setText(tr("inspector.note") if len(self._ids) == 1 else tr("inspector.notes", count=len(self._ids)))
                self._show_notes()
                self.form_host.hide()
                self._swap()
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
    open_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        title = QLabel(tr("ai.title"))
        title.setObjectName("title")
        lay.addWidget(title)
        info = QLabel(tr("ai.policy"))
        info.setWordWrap(True)
        info.setObjectName("muted")
        lay.addWidget(info)
        self.button = QPushButton(tr("ai.button.open"))
        self.button.setEnabled(False)
        self.button.clicked.connect(lambda _=False: self.open_requested.emit())
        lay.addWidget(self.button)
        lay.addStretch(1)

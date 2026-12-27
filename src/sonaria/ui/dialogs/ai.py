"""AI Studio 창: 요청(무엇을 어디로 보내는지), 제안(차이·A/B·골라서 적용), 프로젝트 기억."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ...ai.context import Target
from ...ai.providers import LABELS, PROVIDERS
from ...ai.schema import MODES
from ...core.errors import SonariaError, ValidationFailed
from ...core.strings import tr
from ...model.entities import ProjectMemory
from ..panels.piano_roll import pitch_name
from .simple import TextDialog

PRESETS = ("explain", "expression", "accompany", "variation_battle", "variation_calm", "melody", "critic")
PRESET_MODE = {"explain": "teacher", "expression": "performer", "accompany": "arranger", "variation_battle": "arranger", "variation_calm": "arranger",
               "melody": "composer", "critic": "director"}


class DiffView(QWidget):
    """음표의 전과 후. 지우는 음은 점선, 새로 생기거나 바뀐 음은 채운 네모."""

    def __init__(self, palette):
        super().__init__()
        self.palette_ = palette
        self.setMinimumHeight(110)
        self.setAccessibleName(tr("ai.diff"))
        self.rows: list[tuple] = []

    def set_rows(self, rows) -> None:
        self.rows = [r for r in rows if r[0] or r[1]]
        self.update()

    def paintEvent(self, _ev):
        p, pal = QPainter(self), self.palette_()
        p.fillRect(self.rect(), pal.background)
        xs = [n for r in self.rows for n in r if n]
        if not xs:
            return
        a, b = min(n[1] for n in xs), max(n[1] + n[2] for n in xs)
        lo, hi = min(n[3] for n in xs) - 1, max(n[3] for n in xs) + 1
        w, h = self.width() - 8, self.height() - 8

        def box(n):
            return (4 + int((n[1] - a) / max(1, b - a) * w), 4 + int((hi - n[3]) / (hi - lo + 1) * h), max(3, int(n[2] / max(1, b - a) * w)), max(3, h // (hi - lo + 1)))
        for before, after in self.rows:
            if after:
                p.fillRect(*box(after), pal.accent)
            if before and before != after:
                p.setPen(QPen(pal.text, 1, Qt.DashLine))
                p.drawRect(*box(before))


class AIDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.c = controller
        self.setWindowTitle(tr("ai.title"))
        self.resize(780, 700)
        self._shown, self._recheck, self._chars, self._filling = None, False, 0, False
        self.b: dict[str, QPushButton] = {}
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)              # 자리가 있어도 탭 이름이 잘렸다
        for key, page in (("ask", self._ask_tab()), ("proposals", self._proposal_tab()), ("memory", self._memory_tab())):
            self.tabs.addTab(page, tr(f"ai.tab.{key}"))
        v.addWidget(self.tabs, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)          # 서버가 준 글을 서식으로 읽지 않는다
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.message)
        self.set_running(False)
        self._provider_changed()
        self.load_memory()
        self.refresh()

    def _button(self, key: str, fn, row) -> QPushButton:
        x = self.b[key] = QPushButton(tr(f"ai.button.{key}"))
        x.setAutoDefault(False)
        x.clicked.connect(lambda _=False: fn())
        row.addWidget(x)
        return x

    # ------------------------------------------------------------ 요청
    def _ask_tab(self) -> QWidget:
        page, f = QWidget(), QFormLayout()
        lay = QVBoxLayout(page)
        lay.addLayout(f)
        self.mode, self.preset, self.provider, self.model = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for m in MODES:
            self.mode.addItem(tr(f"ai.mode.{m}"), m)
        self.preset.addItem(tr("ai.preset.none"), "")
        for k in PRESETS:
            self.preset.addItem(tr(f"ai.preset.{k}"), k)
        self.preset.activated.connect(self._use_preset)
        for p in PROVIDERS:
            self.provider.addItem(LABELS[p], p)
        self.model.setEditable(True)
        row = QHBoxLayout()
        row.addWidget(self.provider)
        row.addWidget(self.model, 1)
        self._button("models", lambda: self.c.list_models(self.provider.currentData()), row)
        self._button("key", self._edit_key, row)
        f.addRow(tr("ai.role"), self.mode)
        f.addRow(tr("ai.provider"), row)
        self.key_state = QLabel()
        f.addRow("", self.key_state)
        self.tracks = QListWidget()
        self.tracks.setMaximumHeight(110)
        f.addRow(tr("ai.tracks"), self.tracks)
        self.bar_from, self.bar_to = QSpinBox(), QSpinBox()
        row = QHBoxLayout()
        for s in (self.bar_from, self.bar_to):
            s.setRange(1, 99999)
            row.addWidget(s)
        row.addStretch(1)
        f.addRow(tr("ai.bars"), row)
        f.addRow(tr("ai.preset"), self.preset)
        self.instruction = QPlainTextEdit()
        self.instruction.setMaximumHeight(90)
        f.addRow(tr("ai.instruction"), self.instruction)
        self.use_memory = QCheckBox(tr("ai.use_memory"))
        self.use_memory.setChecked(True)
        f.addRow("", self.use_memory)
        self.outgoing = QLabel()
        self.outgoing.setWordWrap(True)
        lay.addWidget(self.outgoing)
        row = QHBoxLayout()
        self._button("preview", self._preview, row)
        row.addStretch(1)
        self._button("cancel", self._cancel, row)
        self._button("send", self._send, row)
        lay.addLayout(row)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        lay.addWidget(self.output, 1)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        self.instruction.textChanged.connect(self._outgoing)
        self.tracks.itemChanged.connect(self._outgoing)
        self.use_memory.toggled.connect(self._outgoing)
        self.mode.currentIndexChanged.connect(self._outgoing)
        self.bar_from.valueChanged.connect(self._outgoing)
        self.bar_to.valueChanged.connect(self._outgoing)
        return page

    def take_selection(self) -> None:
        """창을 열 때 고른 트랙과 클립을 범위로 잡는다."""
        doc, w = self.c.doc, self.c.w
        self._filling = True
        self._fill_tracks({w.sel_track} if w.sel_track else set(doc.track_order))
        c = doc.clips.get(w.sel_clip) if w.sel_clip else None
        a, b = (c.start_tick, c.start_tick + c.length_tick) if c else (0, max((x.start_tick + x.length_tick for x in doc.clips.values()), default=3840))
        self.bar_from.setValue(doc.meter_map.tick_to_bbt(a)[0])
        self.bar_to.setValue(doc.meter_map.tick_to_bbt(max(a, b - 1))[0])
        self._filling = False
        self._outgoing()

    def _fill_tracks(self, on: set[str]) -> None:
        self.tracks.clear()
        for tid in self.c.doc.track_order:
            it = QListWidgetItem(self.c.doc.tracks[tid].name)
            it.setData(Qt.UserRole, tid)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if tid in on else Qt.Unchecked)
            self.tracks.addItem(it)

    def _checked_tracks(self) -> set[str]:
        return {self.tracks.item(i).data(Qt.UserRole) for i in range(self.tracks.count()) if self.tracks.item(i).checkState() == Qt.Checked}

    def target(self) -> Target:
        mm = self.c.doc.meter_map
        ids = self._checked_tracks()
        return Target(self.mode.currentData(), tuple(t for t in self.c.doc.track_order if t in ids), mm.bar_start_tick(self.bar_from.value()),
                      mm.bar_start_tick(self.bar_to.value() + 1), self.instruction.toPlainText()[:8000], self.use_memory.isChecked())

    def _outgoing(self, *_a) -> None:
        """무엇을 어디로 보내는지 늘 보여 준다."""
        if self._filling or self.c.doc is None:
            return
        try:
            ctx, text = self.c.prepare(self.target())
            kinds = [k for k, _ in ctx.aliases.values()]
            self.outgoing.setText(tr("ai.outgoing", provider=self.provider.currentText(), tracks=kinds.count("track"), notes=kinds.count("note"), kb=f"{len(text.encode()) / 1024:.1f}"))
        except SonariaError as e:
            self.outgoing.setText(e.message)

    def _preview(self) -> None:
        try:
            TextDialog(tr("ai.button.preview"), self.c.prepare(self.target())[1], self).exec()
        except SonariaError as e:
            self.say(e.message, True)

    def _use_preset(self, *_a) -> None:
        if k := self.preset.currentData():
            self.instruction.setPlainText(tr(f"ai.preset_text.{k}"))
            self.mode.setCurrentIndex(self.mode.findData(PRESET_MODE[k]))

    def _provider_changed(self, *_a) -> None:
        p = self.provider.currentData()
        self.model.clear()
        self.model.setEditText(self.c.w.ctx.settings.data.ai_models.get(p, ""))
        self.key_state.setText(tr("ai.key_present" if self.c.keys.get(p) else "ai.key_absent"))
        self._outgoing()

    def set_models(self, provider: str, rows: list[dict]) -> None:
        if provider != self.provider.currentData():
            return
        now = self.model.currentText()
        self.model.clear()
        self.model.addItems([r["id"] for r in rows if r["structured"] is not False])
        self.model.setEditText(now)
        self.say(tr("ai.models_loaded", count=self.model.count()))

    def _edit_key(self) -> None:
        p = self.provider.currentData()
        text, ok = QInputDialog.getText(self, tr("ai.button.key"), tr("ai.key_prompt" if self.c.keys.can_save else "ai.key_prompt_session", provider=LABELS[p]), QLineEdit.Password)
        if not ok:
            return
        if not text.strip():
            self.c.keys.clear(p)
        else:
            try:
                saved = self.c.keys.set(p, text, True)
                self.say(tr("ai.key_saved" if saved else "ai.key_session"))
            except ValueError:
                self.say(tr("ai.key_bad"), True)
        self.key_state.setText(tr("ai.key_present" if self.c.keys.get(p) else "ai.key_absent"))

    def _send(self) -> None:
        p, m = self.provider.currentData(), self.model.currentText().strip()
        self.output.clear()
        self._chars = 0
        if self.c.send(p, m, self.target()):
            self.c.w.ctx.settings.update(ai_models={**self.c.w.ctx.settings.data.ai_models, p: m})

    def _cancel(self) -> None:
        self.c.cancel()
        self.b["cancel"].setEnabled(False)

    def set_running(self, on: bool) -> None:
        self.b["cancel"].setEnabled(on)
        self.b["send"].setEnabled(not on)
        if on:
            self.say(tr("ai.waiting"))

    def add_text(self, text: str) -> None:
        """교사의 설명은 오는 대로 보인다. 다른 역할은 편집 자료라 다 받아 검증할 때까지 글자 수만 센다."""
        self._chars += len(text)
        if self.mode.currentData() == "teacher":
            self.output.moveCursor(self.output.textCursor().MoveOperation.End)
            self.output.insertPlainText(text)
        else:
            self.say(tr("ai.receiving", count=self._chars))

    def say(self, text: str, warn: bool = False) -> None:
        self.message.setText(("⚠ " if warn else "") + text)

    # ------------------------------------------------------------ 제안
    def _proposal_tab(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._select)
        v.addWidget(self.combo)
        self.reason = QPlainTextEdit()
        self.reason.setReadOnly(True)
        self.reason.setMaximumHeight(120)
        v.addWidget(self.reason)
        self.diff = DiffView(lambda: self.c.w.ctx.palette)
        v.addWidget(self.diff)
        self.changes = QListWidget()
        self.changes.setAccessibleName(tr("ai.changes"))
        self.changes.itemChanged.connect(self._toggled)
        v.addWidget(self.changes, 1)
        row = QHBoxLayout()
        self._button("all", lambda: self._check_all(True), row)
        self._button("none", lambda: self._check_all(False), row)
        self._button("recheck", self._do_recheck, row)
        row.addStretch(1)
        self.match = QCheckBox(tr("ai.match"))
        self.match.toggled.connect(lambda _on: self.c.listen(None))
        row.addWidget(self.match)
        self._button("a", lambda: self.c.listen(None), row)
        self._button("b", self._listen_b, row)
        v.addLayout(row)
        self.ab = QLabel()
        v.addWidget(self.ab)
        row = QHBoxLayout()
        self._button("delete", lambda: self.current and self.c.delete(self.current), row)
        self._button("reject", lambda: self.current and self.c.reject(self.current), row)
        row.addStretch(1)
        self._button("undo", self.c.w.undo, row)
        self._button("apply", self._apply, row)
        v.addLayout(row)
        return page

    @property
    def current(self):
        return next((p for p in self.c.proposals if p.id == self.combo.currentData()), None)

    def show_proposal(self, p) -> None:
        self._shown = None
        self.refresh(p.id)
        if p.suggestion is not None:
            self.tabs.setCurrentIndex(1)

    def refresh(self, pick: str | None = None) -> None:
        if self.c.doc is None:
            return
        pick = pick or self.combo.currentData()
        self.combo.blockSignals(True)
        self.combo.clear()
        applied = self.c.applied()
        for p in self.c.proposals:
            self.combo.addItem(tr("ai.item", time=time.strftime("%m-%d %H:%M", time.localtime(p.created_at)), mode=tr(f"ai.mode.{p.mode}"), provider=LABELS.get(p.provider, p.provider),
                                  state=tr(f"ai.state.{self.c.state(p, applied, p.id == pick)}")), p.id)
        self.combo.setCurrentIndex(max(0, self.combo.findData(pick)) if self.c.proposals else -1)
        self.combo.blockSignals(False)
        on = self._checked_tracks()
        self._filling = True
        self._fill_tracks(on)
        self._filling = False
        self._outgoing()
        self.load_memory()
        self._select()

    def chosen(self) -> set[int]:
        return {self.changes.item(i).data(Qt.UserRole) for i in range(self.changes.count()) if self.changes.item(i).checkState() == Qt.Checked}

    def _select(self, *_a) -> None:
        p = self.current
        if p is None or p.id != self._shown:
            self._recheck = False
            keep = None
        else:
            keep = self.chosen()
        state = self.c.state(p) if p else ""
        self.changes.blockSignals(True)
        self.changes.clear()
        self.diff.set_rows([])
        note, usable = "", False
        if p is not None and p.suggestion is not None and state in ("open", "stale", "rejected") and p.suggestion.operations:
            try:
                r = self.c.checked(p, None, self._recheck)
                for ch in r.changes:
                    it = QListWidgetItem(self.describe(ch))
                    it.setData(Qt.UserRole, ch.index)
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Checked if keep is None or not self._shown or ch.index in keep else Qt.Unchecked)
                    self.changes.addItem(it)
                self.diff.set_rows([(ch.before, ch.after) for ch in r.changes])
                usable = True
                if self._recheck:
                    note = tr("ai.rechecked", kept=len(r.changes), dropped=len(r.dropped)) + (" " + tr("ai.timing_changed") if r.timing_changed else "")
            except ValidationFailed as e:
                note = "\n".join(e.messages()[:5])
        self.changes.blockSignals(False)
        self._shown = p.id if p and usable else None
        lines = [note] if note else []
        if p is not None and p.suggestion is not None:
            lines += [p.suggestion.reason, *(f"⚠ {x}" for x in p.suggestion.warnings)]
        elif p is not None:
            lines.append(p.text)
        self.reason.setPlainText("\n".join(lines))
        for k in ("apply", "b", "all", "none"):
            self.b[k].setEnabled(usable)
        self.b["a"].setEnabled(usable)
        self.b["recheck"].setEnabled(state == "stale" and not self._recheck)
        self.b["reject"].setEnabled(state in ("open", "stale"))
        self.b["delete"].setEnabled(p is not None and state != "applied")
        self.b["undo"].setEnabled(self.c.w.session is not None and self.c.w.session.history.can_undo())
        self.show_ab()

    def describe(self, ch) -> str:
        doc = self.c.doc

        def at(tick):
            bar, beat, rest = doc.meter_map.tick_to_bbt(tick)
            return f"{bar}.{beat}.{rest}"

        def one(n):
            return tr("ai.note", pitch=pitch_name(n[3]), at=at(n[1]), length=f"{n[2] / 960:.2f}", velocity=n[4])
        head = tr(f"ai.op.{ch.op}")
        x = ch.text
        tail = [f"{tr(f'ai.field.{k}')} {at(v) if k == 'start_tick' else v if v is not None else '-'}" for k, v in x.items() if k != "name"]
        name = [x["name"]] if x.get("name") else []
        notes = [one(ch.before) if ch.before == ch.after else " → ".join(one(n) for n in (ch.before, ch.after) if n)] if ch.before or ch.after else []
        return f"{ch.index + 1}. {head}: " + ", ".join(name + notes + tail)

    def _toggled(self, it) -> None:
        """끄면 그 클립·트랙을 쓰는 항목도 끄고, 켜면 필요한 항목도 켠다."""
        p = self.current
        try:
            ch = {c.index: c for c in self.c.checked(p, None, self._recheck).changes}
        except (ValidationFailed, AttributeError):
            return
        on, i = self.chosen(), it.data(Qt.UserRole)
        if i in on:
            todo = [i]
            while todo:
                on |= ch[(k := todo.pop())].depends
                todo += ch[k].depends
        else:
            gone = {i}
            while more := {k for k in on if ch[k].depends & gone} - gone:
                gone |= more
            on -= gone
        self._set_checks(on)
        self.c.listen(None)

    def _set_checks(self, on: set[int]) -> None:
        self.changes.blockSignals(True)
        for k in range(self.changes.count()):
            x = self.changes.item(k)
            x.setCheckState(Qt.Checked if x.data(Qt.UserRole) in on else Qt.Unchecked)
        self.changes.blockSignals(False)

    def _check_all(self, on: bool) -> None:
        self._set_checks({self.changes.item(i).data(Qt.UserRole) for i in range(self.changes.count())} if on else set())
        self.c.listen(None)

    def _do_recheck(self) -> None:
        self._recheck = True
        if self.current is not None:
            self._shown = None
            pid, self._shown = self.current.id, self.current.id
            self.changes.clear()
            self._select()
            if self._shown == pid:
                self._check_all(True)

    def _listen_b(self) -> None:
        p, on = self.current, self.chosen()
        if not on:
            return self.say(tr("ai.nothing_chosen"), True)
        if not self.match.isChecked():
            return self.c.listen(p, on, self._recheck)

        def put(a, b):
            if self.current is not p or self.chosen() != on:
                return
            if a is None or b is None:
                self.say(tr("ai.match_silent"), True)
                self.c.listen(p, on, self._recheck)
                return
            self.c.listen(p, on, self._recheck, a - b)
            self.say(tr("ai.matched", a=f"{a:.1f}", b=f"{b:.1f}", db=f"{a - b:+.1f}"))
        if self.c.match_loudness(p, on, self._recheck, put):
            self.say(tr("ai.measuring"))

    def show_ab(self) -> None:
        self.ab.setText(tr("ai.hearing_b" if self.c.branch else "ai.hearing_a"))

    def _apply(self) -> None:
        on = self.chosen()
        if not on:
            return self.say(tr("ai.nothing_chosen"), True)
        self.c.apply(self.current, on, self._recheck)

    # ------------------------------------------------------------ 기억
    def _memory_tab(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        self.mem: dict[str, QPlainTextEdit] = {}
        for k in ("summary", "purpose", "constraints", "themes"):
            v.addWidget(QLabel(tr(f"ai.memory.{k}")))
            self.mem[k] = QPlainTextEdit()
            v.addWidget(self.mem[k])
        row = QHBoxLayout()
        row.addStretch(1)
        self._button("memory_save", self.save_memory, row)
        v.addLayout(row)
        self._mem_seen = None
        return page

    def load_memory(self) -> None:
        m = self.c.doc.extensions.memory
        if m == self._mem_seen:                 # 적고 있던 글을 다른 편집 때문에 지우지 않는다
            return
        self._mem_seen = m
        for k, x in self.mem.items():
            val = getattr(m, k)
            x.setPlainText(val if isinstance(val, str) else "\n".join(val))

    def save_memory(self) -> None:
        lines = lambda k: tuple(s.strip() for s in self.mem[k].toPlainText().splitlines() if s.strip())
        try:
            m = ProjectMemory(summary=self.mem["summary"].toPlainText(), purpose=self.mem["purpose"].toPlainText(), constraints=lines("constraints"), themes=lines("themes"))
        except ValueError:
            return self.say(tr("ai.memory_long"), True)
        if self.c.set_memory(m):
            self.say(tr("ai.memory_saved"))

    def done(self, r):
        self.c.listen(None)
        super().done(r)

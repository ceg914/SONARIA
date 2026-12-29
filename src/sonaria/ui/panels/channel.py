"""믹서에서 고른 채널의 출력, 센드, 이펙터 랙, 프리즈. 문서를 읽어 그리고, 고칠 때는 편집 명령을 신호로 낸다."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ...commands.edits import AddEffect, DeleteTrack, RemoveEffect, ReorderEffect, SetEffectEnabled, SetEffectParam, SetOutput, SetSend
from ...commands.mixing import SetEffectAsset, SetEffects
from ...core.strings import tr
from ...model import fx_presets
from ...model.document import route_cycle
from ...model.effects_registry import EFFECT_REGISTRY, MAX_CHAIN_EFFECTS, default_params
from ...model.entities import ChannelStrip, EffectInstance, new_id

MASTER = ""


def fx_label(type_id: str) -> str:
    info = EFFECT_REGISTRY.get(type_id)
    return tr(info.label_key) if info else tr("effect.type.unknown", type_id=type_id)


def decimals(d) -> int:
    span = d.max - d.min
    return 0 if span >= 500 else 1 if span >= 20 else 2


class ChannelPanel(QScrollArea):
    edit_requested = Signal(object)
    ir_requested = Signal(str, str)      # 트랙 ID("" = 마스터), 인스턴스 ID
    freeze_requested = Signal(str)       # 프리즈하거나, 하는 중이면 취소
    unfreeze_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMinimumWidth(180)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.doc, self.track, self._shape, self._fx_sel = None, None, None, None
        self.ir_note = lambda tid, inst: ""     # 화면을 만드는 쪽이 넣는다
        self.freeze_state = lambda tid: "none"
        self.freezing = lambda tid: False
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(6, 6, 6, 6)
        self.title = QLabel(tr("channel.none"))
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.body = QWidget()
        lay.addWidget(self.body)
        lay.addStretch(1)
        v = QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)

        def button(key, slot, row=None):
            b = QPushButton(tr(key))
            b.clicked.connect(lambda _=False: slot())
            (row or v).addWidget(b)
            return b

        def combo(key, row):
            c = QComboBox()
            c.setAccessibleName(tr(key))
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(6)
            row.addWidget(c, 1)
            return c
        self.route = QWidget()
        rv = QVBoxLayout(self.route)
        rv.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("channel.output")))
        self.output = combo("channel.output", row)
        self.output.activated.connect(lambda _i: self._send_output())
        rv.addLayout(row)
        rv.addWidget(QLabel(tr("channel.sends")))
        self.send_box = QVBoxLayout()
        rv.addLayout(self.send_box)
        self.sends: dict[str, tuple[QDoubleSpinBox, QCheckBox, QPushButton]] = {}
        row = QHBoxLayout()
        self.send_target = combo("channel.send_add", row)
        self.send_add = button("channel.send_add", lambda: self.edit_requested.emit(SetSend(self.track, self.send_target.currentData(), -12.0)), row)
        rv.addLayout(row)
        self.no_return = QLabel(tr("channel.no_return"))
        self.no_return.setWordWrap(True)
        rv.addWidget(self.no_return)
        self.freeze_btn = button("channel.freeze", self._freeze, rv)
        self.freeze_note = QLabel()
        self.freeze_note.setWordWrap(True)
        rv.addWidget(self.freeze_note)
        self.delete_btn = button("channel.delete", lambda: self.edit_requested.emit(DeleteTrack(self.track)), rv)
        v.addWidget(self.route)

        v.addWidget(QLabel(tr("channel.fx")))
        self.list = QListWidget()
        self.list.setAccessibleName(tr("channel.fx"))
        self.list.setMaximumHeight(130)
        self.list.currentRowChanged.connect(self._pick)
        v.addWidget(self.list)
        row = QHBoxLayout()
        self.up = button("effect.move_up", lambda: self._move(-1), row)
        self.down = button("effect.move_down", lambda: self._move(1), row)
        self.remove = button("effect.remove", lambda: self._fx_cmd(RemoveEffect), row)
        v.addLayout(row)
        self.enabled = QCheckBox(tr("effect.enabled"))
        self.enabled.clicked.connect(lambda on: self._fx_cmd(SetEffectEnabled, bool(on)))
        v.addWidget(self.enabled)
        self.params_box = QWidget()
        self.form = QFormLayout(self.params_box)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.params: dict[str, QDoubleSpinBox] = {}
        v.addWidget(self.params_box)
        self.ir_label = QLabel()
        self.ir_label.setWordWrap(True)
        v.addWidget(self.ir_label)
        row = QHBoxLayout()
        self.ir_pick = button("channel.ir", lambda: self.ir_requested.emit(self.track, self._fx_sel), row)
        self.ir_clear = button("channel.ir_clear", lambda: self.edit_requested.emit(SetEffectAsset(self.owner, self._fx_sel, None)), row)
        v.addLayout(row)
        row = QHBoxLayout()
        self.kind = combo("effect.add", row)
        for info in EFFECT_REGISTRY.values():
            if info.type_id != "builtin.soft_clip":       # 체인 구조 검증용. 진단 대화 상자에만 둔다
                self.kind.addItem(tr(info.label_key), info.type_id)
        self.add = button("effect.add", self._add, row)
        v.addLayout(row)
        self.capacity = QLabel()
        v.addWidget(self.capacity)
        row = QHBoxLayout()
        self.preset = combo("channel.preset", row)
        for k in fx_presets.CHAINS:
            self.preset.addItem(tr(f"channel.preset.{k}"), k)
        self.preset_btn = button("channel.preset_apply", lambda: self.edit_requested.emit(SetEffects(self.owner, fx_presets.chain(self.preset.currentData()))), row)
        v.addLayout(row)
        self.body.hide()

    # ------------------------------------------------------------ 문서 → 화면
    @property
    def owner(self) -> str | None:
        return self.track or None

    def effects(self) -> tuple[EffectInstance, ...]:
        if self.track == MASTER:
            return self.doc.master.insert_effects
        m = self.doc.mix.get(self.track)
        return m.insert_effects if m else ()

    def show_channel(self, doc, track: str | None) -> None:
        self.doc = doc
        if doc is None or (track and track not in doc.tracks):
            track = None
        if track != self.track:
            self._fx_sel, self._shape = None, None
        self.track = track
        self.body.setVisible(track is not None)
        if track is None:
            self.title.setText(tr("channel.none"))
            return
        t = doc.tracks.get(track)
        self.title.setText(t.name if t else tr("mixer.master"))
        self.route.setVisible(t is not None)
        if t is not None:
            self._show_route(t)
        self._show_fx()

    def _show_route(self, t) -> None:
        doc, m = self.doc, self.doc.mix.get(t.id) or ChannelStrip(track_id=t.id)
        ok = lambda x: x.id != t.id and not route_cycle(doc, (t.id, x.id))  # noqa: E731 - 되돌아오는 곳은 목록에 넣지 않는다
        tracks = [doc.tracks[i] for i in doc.track_order]
        self._fill(self.output, [(tr("mixer.master"), None)] + [(x.name, x.id) for x in tracks if x.kind == "group" and (x.id == m.output or ok(x))], m.output)
        names = {x.id: x.name for x in tracks if x.kind == "return"}
        free = [(n, i) for i, n in names.items() if i not in {s.target_track_id for s in m.sends} and ok(doc.tracks[i])]
        self._fill(self.send_target, free, self.send_target.currentData())
        for w in (self.send_target, self.send_add):
            w.setEnabled(bool(free))
        self.no_return.setVisible(not names)
        if list(self.sends) != [s.target_track_id for s in m.sends]:
            for ws in self.sends.values():
                for w in ws:
                    w.hide()
                    w.deleteLater()
            while self.send_box.count():
                it = self.send_box.takeAt(0)
                if it.layout() is not None:
                    it.layout().deleteLater()
            self.sends = {}
            for s in m.sends:
                self._send_row(s.target_track_id)
        for s in m.sends:
            level, pre, off = self.sends[s.target_track_id]
            level.setAccessibleName(tr("channel.send_level", name=names.get(s.target_track_id, "")))
            level.setPrefix(f"{names.get(s.target_track_id, '')}  ")
            self._put(level, s.level_db)
            pre.setChecked(s.pre_fader)
        busy, st = self.freezing(t.id), self.freeze_state(t.id)
        can = t.kind in ("instrument", "audio")
        self.freeze_btn.setVisible(can)
        self.freeze_btn.setText(tr("mastering.cancel" if busy else "channel.unfreeze" if t.freeze else "channel.freeze"))
        self.freeze_note.setVisible(can and st != "none")
        self.freeze_note.setText(tr(f"channel.freeze_{st}") if st != "none" else "")

    def _send_row(self, rid: str) -> None:
        level, pre, off = QDoubleSpinBox(), QCheckBox(tr("channel.pre")), QPushButton(tr("effect.remove"))
        level.setRange(-96.0, 12.0)
        level.setDecimals(1)
        level.setSuffix(" dB")
        level.setKeyboardTracking(False)
        level.valueChanged.connect(lambda v: self.edit_requested.emit(SetSend(self.track, rid, v, pre.isChecked())))
        pre.clicked.connect(lambda on: self.edit_requested.emit(SetSend(self.track, rid, level.value(), bool(on))))
        off.clicked.connect(lambda _=False: self.edit_requested.emit(SetSend(self.track, rid, None)))
        row = QHBoxLayout()
        row.addWidget(level, 1)
        row.addWidget(pre)
        row.addWidget(off)
        self.send_box.addLayout(row)
        self.sends[rid] = (level, pre, off)

    def _show_fx(self) -> None:
        fx = self.effects()
        shape = tuple((f.instance_id, f.enabled) for f in fx)
        if shape != self._shape:
            self._shape = shape
            self.list.blockSignals(True)
            self.list.clear()
            for f in fx:
                label = fx_label(f.type_id)
                self.list.addItem(QListWidgetItem(label if f.enabled else tr("effect.bypassed", label=label)))
            ids = [f.instance_id for f in fx]
            if self._fx_sel not in ids:
                self._fx_sel = ids[-1] if ids else None
            self.list.setCurrentRow(ids.index(self._fx_sel) if self._fx_sel else -1)
            self.list.blockSignals(False)
            self._build_params()
        cur = self.current()
        for w in (self.up, self.down, self.remove, self.enabled):
            w.setEnabled(cur is not None)
        if cur is not None:
            self.enabled.setChecked(cur.enabled)
            i = [f.instance_id for f in fx].index(cur.instance_id)
            self.up.setEnabled(i > 0)
            self.down.setEnabled(i < len(fx) - 1)
            for name, w in self.params.items():
                self._put(w, cur.params.get(name, w.property("default")))
        cab = cur is not None and cur.type_id == "builtin.cabinet"
        for w in (self.ir_label, self.ir_pick, self.ir_clear):
            w.setVisible(cab)
        if cab:
            self.ir_label.setText(self.ir_note(self.track, cur.instance_id))
            self.ir_clear.setEnabled(cur.asset_id is not None)
        self.capacity.setText(tr("effect.capacity", count=len(fx), max=MAX_CHAIN_EFFECTS))
        self.add.setEnabled(len(fx) < MAX_CHAIN_EFFECTS)

    def _build_params(self) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self.params = {}
        cur = self.current()
        info = EFFECT_REGISTRY.get(cur.type_id) if cur else None
        for d in (info.params if info else ()):
            w = QDoubleSpinBox()
            w.setRange(d.min, d.max)
            w.setDecimals(decimals(d))
            w.setSingleStep((d.max - d.min) / 100 if d.max - d.min < 500 else 10)
            w.setProperty("default", d.default)
            w.setKeyboardTracking(False)
            w.setAccessibleName(tr(f"effect.param.{d.name}"))
            self._put(w, cur.params.get(d.name, d.default))
            w.valueChanged.connect(lambda v, n=d.name: self._fx_cmd(SetEffectParam, n, float(v)))
            self.form.addRow(tr(f"effect.param.{d.name}"), w)
            self.params[d.name] = w

    # ------------------------------------------------------------ 화면 → 명령
    def current(self) -> EffectInstance | None:
        return next((f for f in self.effects() if f.instance_id == self._fx_sel), None) if self.track is not None else None

    def _pick(self, row: int) -> None:
        fx = self.effects()
        if 0 <= row < len(fx):
            self._fx_sel = fx[row].instance_id
            self._build_params()
            self._show_fx()

    def _fx_cmd(self, cls, *args) -> None:
        if self._fx_sel is not None:
            self.edit_requested.emit(cls(self.owner, self._fx_sel, *args))
            self._show_fx()        # 거절되면 문서의 값으로 되돌린다

    def _move(self, d: int) -> None:
        ids = [f.instance_id for f in self.effects()]
        i = ids.index(self._fx_sel) + d if self._fx_sel in ids else -1
        if 0 <= i < len(ids):
            self._fx_cmd(ReorderEffect, i)

    def _add(self) -> None:
        kind = self.kind.currentData()
        fx = EffectInstance(instance_id=new_id(), type_id=kind, params=default_params(kind))
        self._fx_sel, old = fx.instance_id, self._fx_sel
        self.edit_requested.emit(AddEffect(self.owner, fx))
        if self.current() is None:
            self._fx_sel = old

    def _send_output(self) -> None:
        if self.output.currentData() != (self.doc.mix[self.track].output if self.track in self.doc.mix else None):
            self.edit_requested.emit(SetOutput(self.track, self.output.currentData()))

    def _freeze(self) -> None:
        t = self.doc.tracks[self.track]
        (self.unfreeze_requested if t.freeze and not self.freezing(t.id) else self.freeze_requested).emit(self.track)

    @staticmethod
    def _put(w: QDoubleSpinBox, v: float) -> None:
        w.blockSignals(True)
        w.setValue(float(v))
        w.blockSignals(False)

    @staticmethod
    def _fill(c: QComboBox, items: list, cur) -> None:
        if [(c.itemText(i), c.itemData(i)) for i in range(c.count())] != items:
            c.clear()
            for n, d in items:
                c.addItem(n, d)
        i = next((k for k, (_, d) in enumerate(items) if d == cur), 0)
        c.setCurrentIndex(i if items else -1)

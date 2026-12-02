"""인서트 이펙터 체인 진단 대화 상자(STEP 2 ADDENDUM).

트랙·마스터 인서트 체인을 추가·삭제·순서바꿈·파라미터·바이패스로 확인하기 위한 최소 화면이다. 실제
음색을 다듬는 제품 기능이 아니라 체인 구조(ADDENDUM 0장)와 엔진 동작을 눈으로 확인하는 용도다. Soft
Clip은 레지스트리(audio.effects.EFFECT_REGISTRY)의 라벨 자체가 "구조 검증용"이라고 적는다. 레지스트리에
없는(미래) 효과는 이 화면에 나타나지 않는다(STEP 8에서 레지스트리에 추가되면 자동으로 뜬다).

대화 상자는 문서를 직접 읽거나 쓰지 않는다. 호출자(컨트롤러)가 `set_chain()`으로 현재 상태를 넣고,
사용자가 건드리면 신호만 낸다(ChannelStripWidget과 같은 관례: 밀어넣기/신호 내보내기).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from ...audio.effects import EFFECT_REGISTRY, MAX_CHAIN_EFFECTS
from ...core.strings import tr

MASTER = ""  # Qt 신호는 None을 못 보내므로 빈 문자열로 마스터를 가리킨다(MixerPanel.MASTER와 같은 관례)


class EffectChainDialog(QDialog):
    target_changed = Signal(str)                  # track_id(마스터면 "")
    add_requested = Signal(str, str)               # track_id, type_id
    remove_requested = Signal(str, str)            # track_id, instance_id
    reorder_requested = Signal(str, str, int)       # track_id, instance_id, new_index(0부터)
    param_requested = Signal(str, str, str, float)  # track_id, instance_id, param, value
    enabled_requested = Signal(str, str, bool)      # track_id, instance_id, enabled

    def __init__(self, track_names: dict[str, str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.effect_chain"))
        self.setObjectName("effect_chain_dialog")
        self.setMinimumWidth(420)
        self._chain: list[dict] = []

        lay = QVBoxLayout(self)
        notice = QLabel(tr("dialog.effect_chain_notice"))
        notice.setWordWrap(True)
        lay.addWidget(notice)

        top = QHBoxLayout()
        top.addWidget(QLabel(tr("effect.target")))
        self.target = QComboBox()
        self.target.setAccessibleName(tr("effect.target"))
        self.target.addItem(tr("mixer.master"), MASTER)
        for tid, name in track_names.items():
            self.target.addItem(name, tid)
        self.target.currentIndexChanged.connect(lambda _i: self.target_changed.emit(self.target.currentData()))
        top.addWidget(self.target, 1)
        lay.addLayout(top)

        self.list = QListWidget()
        self.list.setAccessibleName(tr("dialog.effect_chain"))
        self.list.currentRowChanged.connect(self._select)
        lay.addWidget(self.list, 1)

        add_row = QHBoxLayout()
        self.type_combo = QComboBox()
        self.type_combo.setAccessibleName(tr("effect.add"))
        for info in EFFECT_REGISTRY.values():
            self.type_combo.addItem(tr(info.label_key), info.type_id)
        add_row.addWidget(self.type_combo, 1)
        self.add_btn = QPushButton(tr("effect.add"))
        self.add_btn.clicked.connect(self._add_clicked)
        add_row.addWidget(self.add_btn)
        lay.addLayout(add_row)
        self.capacity_label = QLabel()
        lay.addWidget(self.capacity_label)

        order_row = QHBoxLayout()
        self.up_btn = QPushButton(tr("effect.move_up"))
        self.up_btn.clicked.connect(lambda: self._reorder(-1))
        self.down_btn = QPushButton(tr("effect.move_down"))
        self.down_btn.clicked.connect(lambda: self._reorder(1))
        self.remove_btn = QPushButton(tr("effect.remove"))
        self.remove_btn.clicked.connect(self._remove_clicked)
        self.enabled_box = QCheckBox(tr("effect.enabled"))
        self.enabled_box.toggled.connect(self._enabled_toggled)
        order_row.addWidget(self.up_btn)
        order_row.addWidget(self.down_btn)
        order_row.addWidget(self.remove_btn)
        order_row.addWidget(self.enabled_box)
        lay.addLayout(order_row)

        self._params_box = QWidget()
        self.params_form = QFormLayout(self._params_box)
        lay.addWidget(self._params_box)
        self.param_spins: dict[str, QDoubleSpinBox] = {}

        self._set_row_controls_enabled(False)

    # ------------------------------------------------------------ 밀어넣기(컨트롤러 → 화면)
    def current_target(self) -> str:
        return self.target.currentData() or MASTER

    def set_chain(self, effects: list[dict]) -> None:
        """effects: [{"instance_id", "type_id", "enabled", "params": {name: value}}, ...] 순서가 처리 순서."""
        self._chain = effects
        sel = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for fx in effects:
            info = EFFECT_REGISTRY.get(fx["type_id"])
            label = tr(info.label_key) if info else tr("effect.type.unknown", type_id=fx["type_id"])
            if not fx["enabled"]:
                label = tr("effect.bypassed", label=label)
            self.list.addItem(QListWidgetItem(label))
        self.list.blockSignals(False)
        if effects:
            self.list.setCurrentRow(min(sel, len(effects) - 1) if sel >= 0 else 0)
        else:
            self._select(-1)
        self.capacity_label.setText(tr("effect.capacity", count=len(effects), max=MAX_CHAIN_EFFECTS))
        self.add_btn.setEnabled(len(effects) < MAX_CHAIN_EFFECTS)

    # ------------------------------------------------------------ 화면 → 신호
    def _set_row_controls_enabled(self, on: bool) -> None:
        for w in (self.up_btn, self.down_btn, self.remove_btn, self.enabled_box):
            w.setEnabled(on)
        self._params_box.setEnabled(on)

    def _select(self, row: int) -> None:
        self._set_row_controls_enabled(0 <= row < len(self._chain))
        for name, spin in self.param_spins.items():
            spin.valueChanged.disconnect()
        self.param_spins.clear()
        while self.params_form.rowCount():
            self.params_form.removeRow(0)
        if not (0 <= row < len(self._chain)):
            return
        fx = self._chain[row]
        self.enabled_box.blockSignals(True)
        self.enabled_box.setChecked(fx["enabled"])
        self.enabled_box.blockSignals(False)
        info = EFFECT_REGISTRY.get(fx["type_id"])
        for decl in (info.params if info else ()):
            spin = QDoubleSpinBox()
            spin.setRange(decl.min, decl.max)
            spin.setDecimals(1)
            spin.setValue(float(fx["params"].get(decl.name, decl.default)))
            spin.valueChanged.connect(lambda v, n=decl.name: self._param_changed(n, v))
            self.params_form.addRow(tr(f"effect.param.{decl.name}"), spin)
            self.param_spins[decl.name] = spin

    def _add_clicked(self) -> None:
        self.add_requested.emit(self.current_target(), self.type_combo.currentData())

    def _remove_clicked(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._chain):
            self.remove_requested.emit(self.current_target(), self._chain[row]["instance_id"])

    def _reorder(self, delta: int) -> None:
        row = self.list.currentRow()
        new_row = row + delta
        if 0 <= row < len(self._chain) and 0 <= new_row < len(self._chain):
            self.reorder_requested.emit(self.current_target(), self._chain[row]["instance_id"], new_row)

    def _enabled_toggled(self, on: bool) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._chain):
            self.enabled_requested.emit(self.current_target(), self._chain[row]["instance_id"], on)

    def _param_changed(self, name: str, value: float) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._chain):
            self.param_requested.emit(self.current_target(), self._chain[row]["instance_id"], name, float(value))

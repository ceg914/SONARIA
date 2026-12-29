"""마스터링 창: 프리셋 5종, 자동 게인, 재기, 음량을 맞춘 A/B. 재기는 곡 전체를 렌더해서 한다."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ...core.strings import tr
from ...model import fx_presets


class MasteringDialog(QDialog):
    preset_requested = Signal(str)
    auto_requested = Signal(bool)
    measure_requested = Signal()
    cancel_requested = Signal()
    ab_requested = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("mastering.title"))
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        note = QLabel(tr("mastering.note"))
        note.setWordWrap(True)
        lay.addWidget(note)
        row = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.setAccessibleName(tr("mastering.preset"))
        for k, (lufs, tp, _) in fx_presets.MASTERS.items():
            self.preset.addItem(tr("mastering.item", name=tr(f"mastering.preset.{k}"), lufs=f"{lufs:g}", tp=f"{tp:g}"), k)
        row.addWidget(self.preset, 1)
        self.apply_btn = QPushButton(tr("mastering.apply"))
        self.apply_btn.clicked.connect(lambda _=False: self.preset_requested.emit(self.preset.currentData()))
        row.addWidget(self.apply_btn)
        lay.addLayout(row)
        self.keep = QCheckBox(tr("mastering.keep"))
        self.keep.setChecked(True)
        lay.addWidget(self.keep)
        row = QHBoxLayout()
        self.auto = QPushButton(tr("mastering.auto"))
        self.auto.clicked.connect(lambda _=False: self.auto_requested.emit(self.keep.isChecked()))
        self.measure = QPushButton(tr("mastering.measure"))
        self.measure.clicked.connect(lambda _=False: self.measure_requested.emit())
        self.cancel = QPushButton(tr("mastering.cancel"))
        self.cancel.clicked.connect(lambda _=False: self.cancel_requested.emit())
        for b in (self.auto, self.measure, self.cancel):
            row.addWidget(b)
        lay.addLayout(row)
        self.ab = QCheckBox(tr("mastering.ab"))
        self.ab.clicked.connect(lambda on: self.ab_requested.emit(bool(on)))
        lay.addWidget(self.ab)
        self.text = QLabel()
        self.text.setWordWrap(True)
        lay.addWidget(self.text)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)
        lay.addStretch(1)
        self.set_busy(False)

    def set_busy(self, on: bool) -> None:
        for w in (self.apply_btn, self.auto, self.measure, self.ab):
            w.setEnabled(not on)
        self.cancel.setEnabled(on)
        if on:
            self.text.setText(tr("mastering.busy"))
            self.warn.setText("")

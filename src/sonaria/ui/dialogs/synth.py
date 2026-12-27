"""신시사이저 음색 창(STEP 5). 값 하나를 바꿀 때마다 되돌릴 수 있는 편집 하나가 된다."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QDoubleSpinBox, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ...commands.express import SetSynth
from ...core.strings import tr
from ...model.synth import PRESETS, SynthPatch, bounds

CHOICES = {"osc1": 4, "osc2": 4, "filter": 3}


class SynthDialog(QDialog):
    def __init__(self, window, track_id: str):
        super().__init__(window)
        self.w, self.track_id = window, track_id
        self.setWindowTitle(tr("synth.title"))
        self.resize(560, 560)
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.preset = QComboBox()
        self.preset.setAccessibleName(tr("synth.preset"))
        self.preset.setPlaceholderText(tr("synth.preset"))
        for k in PRESETS:
            self.preset.addItem(tr(f"synth.preset.{k}"), k)
        self.preset.activated.connect(lambda _i: self._run(PRESETS[self.preset.currentData()], self.preset.currentText()))
        lay.addWidget(self.preset)
        area, body = QScrollArea(), QWidget()
        area.setWidgetResizable(True)
        area.setWidget(body)
        lay.addWidget(area)
        grid = QGridLayout(body)
        self.fields: dict[str, QWidget] = {}
        for i, k in enumerate(SynthPatch.model_fields):
            lo, hi = bounds(k)
            if k in CHOICES:
                w = QComboBox()
                for n in range(CHOICES[k]):
                    w.addItem(tr(f"synth.{'filter' if k == 'filter' else 'wave'}.{n}"), n)
                w.activated.connect(lambda _i, k=k: self._edit(k, self.fields[k].currentData()))
            else:
                w = QDoubleSpinBox()
                w.setKeyboardTracking(False)
                w.setDecimals(2 if hi <= 40 else 1)
                w.setRange(lo, hi)
                w.setSingleStep(0.05 if hi <= 1 else 0.5 if hi <= 12 else 1 if hi <= 100 else 10)
                w.valueChanged.connect(lambda v, k=k: self._edit(k, v))
            w.setAccessibleName(tr(f"synth.{k}"))
            self.fields[k] = w
            grid.addWidget(QLabel(tr(f"synth.{k}")), i // 2, i % 2 * 2, Qt.AlignRight)
            grid.addWidget(w, i // 2, i % 2 * 2 + 1)
        self.refresh()

    def patch(self) -> SynthPatch | None:
        doc = self.w.session.doc if self.w.session else None
        t = doc.tracks.get(self.track_id) if doc else None
        inst = doc.instruments.get(t.instrument_id or "") if t else None
        return (inst.synth or SynthPatch()) if inst is not None and inst.engine == "synth" else None

    def refresh(self) -> None:
        doc = self.w.session.doc if self.w.session else None
        if doc is None or self.track_id not in doc.tracks:
            self.close()
            return
        p = self.patch()
        self.info.setText(tr("synth.editing" if p else "synth.replace", track=doc.tracks[self.track_id].name))
        for k, w in self.fields.items():
            w.setEnabled(p is not None)
            v = getattr(p or SynthPatch(), k)
            w.blockSignals(True)
            w.setCurrentIndex(v) if k in CHOICES else w.setValue(v)
            w.blockSignals(False)
        self.preset.setCurrentIndex(next((i for i, q in enumerate(PRESETS.values()) if q == p), -1))

    def _edit(self, key: str, value) -> None:
        p = self.patch()
        if p is not None and getattr(p, key) != value:
            doc = self.w.session.doc
            self._run(SynthPatch.model_validate({**p.model_dump(), key: value}), doc.instruments[doc.tracks[self.track_id].instrument_id].name)

    def _run(self, patch: SynthPatch, name: str) -> None:
        self.w.run_command(SetSynth(self.track_id, patch, name))
        self.refresh()

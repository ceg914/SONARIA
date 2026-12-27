"""참고 음원 분석 창. 구간 고르기, 추정값과 확실한 정도, 고치기, 프로젝트에 적용."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ...commands.analysis import EDIT_KEYS, ApplyOptions, chord_lines, effective, parse_chord_lines
from ...core.strings import tr
from ...model.timebase import BPM_MAX, BPM_MIN
from ..midi_ui import losses_text

TONIC_CHOICES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
GRIDS = (0, 960, 480, 240, 120, 320, 160)


def read_peaks(path: Path, check=lambda: None, n: int = 800) -> np.ndarray:
    import soundfile as sf

    out = []
    with sf.SoundFile(str(path)) as f:
        for b in f.blocks(max(1, -(-f.frames // n)), dtype="float32"):
            check()
            out.append(float(np.abs(b).max()) if len(b) else 0.0)
    return np.array(out)


def seconds_of(path: Path) -> float:
    import soundfile as sf

    try:
        i = sf.info(str(path))
        return i.frames / i.samplerate
    except (sf.LibsndfileError, RuntimeError, OSError):       # 음원이 없거나 깨졌으면 그림 없이 연다. 분석하면 이유가 나온다
        return 0.0


class RangeView(QWidget):
    """소리 크기 그림에서 끌어서 구간을 고른다."""
    changed = Signal(float, float)

    def __init__(self, palette):
        super().__init__()
        self.palette_ = palette                              # 테마가 바뀌어도 그릴 때마다 지금 색을 얻는다
        self.setMinimumHeight(70)
        self.setAccessibleName(tr("analysis.range"))
        self.peaks, self.seconds, self.range, self._from = np.zeros(0), 0.0, (0.0, 0.0), None

    def set_audio(self, peaks, seconds: float) -> None:
        self.peaks, self.seconds = peaks, seconds
        self.update()

    def set_range(self, a: float, b: float) -> None:
        self.range = (a, b)
        self.update()

    def _sec(self, x: float) -> float:
        return min(1.0, max(0.0, x / max(1, self.width()))) * self.seconds

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.seconds:
            self._from = self._sec(ev.position().x())

    def mouseMoveEvent(self, ev):
        if self._from is not None:
            a, b = sorted((self._from, self._sec(ev.position().x())))
            if b - a >= 0.5:
                self.set_range(a, b)
                self.changed.emit(a, b)

    def mouseReleaseEvent(self, _ev):
        self._from = None

    def mouseDoubleClickEvent(self, _ev):
        self._from = None
        self.set_range(0.0, self.seconds)
        self.changed.emit(0.0, self.seconds)

    def paintEvent(self, _ev):
        p, pal = QPainter(self), self.palette_()
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), pal.background)
        if not self.seconds:
            return
        a, b = (int(v / self.seconds * w) for v in self.range)
        p.fillRect(a, 0, max(1, b - a), h, pal.panel)
        for x in range(w):
            i = x * len(self.peaks) // w
            v = int(min(1.0, self.peaks[i]) * (h - 6) / 2) if i < len(self.peaks) else 0
            p.setPen(pal.accent if a <= x < b else pal.text.darker(220))
            p.drawLine(x, h // 2 - v, x, h // 2 + v)


class AnalysisDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.c = controller
        self.setWindowTitle(tr("analysis.title"))
        self.resize(760, 720)
        self._loading, self._shown, self._peaks_for = False, None, None
        v = QVBoxLayout(self)
        hint = QLabel(tr("analysis.rights"))
        hint.setWordWrap(True)
        v.addWidget(hint)
        row = QHBoxLayout()
        self.source, self.history = QComboBox(), QComboBox()
        self.buttons: dict[str, QPushButton] = {}
        row.addWidget(self._named(self.source, "analysis.source"), 1)
        row.addWidget(self._button("open", self.c.import_dialog))
        v.addLayout(row)
        self.view = RangeView(lambda: self.c.w.ctx.palette)
        v.addWidget(self.view)
        row = QHBoxLayout()
        self.start, self.end, self.method = QDoubleSpinBox(), QDoubleSpinBox(), QComboBox()
        for w, k in ((self.start, "start"), (self.end, "end")):
            w.setRange(0, 86400)
            w.setDecimals(2)
            w.setSuffix(tr("analysis.sec"))
            row.addWidget(QLabel(tr(f"analysis.{k}")))
            row.addWidget(self._named(w, f"analysis.{k}"))
        for m in ("mono", "poly", "none"):
            self.method.addItem(tr(f"analysis.method.{m}"), m)
        row.addWidget(self._named(self.method, "analysis.method"), 1)
        row.addWidget(self._button("run", self._run))
        row.addWidget(self._button("cancel", self.c.cancel))
        v.addLayout(row)
        self.poly_hint = QLabel(tr("analysis.poly_missing"))
        self.poly_hint.setWordWrap(True)
        v.addWidget(self.poly_hint)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setAccessibleName(tr("task.analysis"))
        v.addWidget(self.progress)
        row = QHBoxLayout()
        row.addWidget(self._named(self.history, "analysis.history"), 1)
        for k, f in (("remove", self._remove), ("export", self._export), ("import", self._import), ("clear", self._clear)):
            row.addWidget(self._button(k, f))
        v.addLayout(row)
        self.state = QLabel()
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        # 추정과 고치기
        self.box = QGroupBox(tr("analysis.result"))
        f = QFormLayout(self.box)
        self.bpm, self.downbeat, self.meter, self.key, self.cands = QDoubleSpinBox(), QDoubleSpinBox(), QSpinBox(), QComboBox(), QComboBox()
        self.bpm.setRange(BPM_MIN - 1, BPM_MAX)
        self.bpm.setSpecialValueText(tr("analysis.unknown"))
        self.bpm.setDecimals(2)
        self.downbeat.setRange(0, 86400)
        self.downbeat.setDecimals(3)
        self.downbeat.setSuffix(tr("analysis.sec"))
        self.meter.setRange(0, 32)
        self.meter.setSpecialValueText(tr("analysis.unknown"))
        self.key.addItem(tr("analysis.unknown"), "")
        for m in ("major", "minor"):
            for t in TONIC_CHOICES:
                self.key.addItem(f"{t} {tr(f'key.mode.{m}')}", f"{t} {m}")
        self.notes = {k: QLabel() for k in ("tempo", "meter", "key", "chords", "melody", "sound", "sections")}
        for k, ws in (("tempo", (self.bpm, self.cands)), ("downbeat", (self.downbeat,)), ("meter", (self.meter,)), ("key", (self.key,))):
            r = QHBoxLayout()
            for w in ws:
                r.addWidget(self._named(w, "analysis.candidates" if w is self.cands else f"analysis.{k}"))
            if k in self.notes:
                r.addWidget(self.notes[k], 1)
            f.addRow(tr(f"analysis.{k}"), r)
        self.chords = QPlainTextEdit()
        self.chords.setMaximumHeight(90)
        f.addRow(tr("analysis.chords"), self._named(self.chords, "analysis.chords"))
        for k in ("chords", "melody", "sound", "sections"):
            self.notes[k].setWordWrap(True)
            f.addRow("" if k == "chords" else tr(f"analysis.{k}"), self.notes[k])
        r = QHBoxLayout()
        r.addWidget(self._button("save", self._save))
        r.addWidget(self._button("reset", self._reset))
        r.addStretch(1)
        f.addRow(r)
        v.addWidget(self.box)
        # 적용
        self.apply_box = QGroupBox(tr("analysis.apply_title"))
        g = QGridLayout(self.apply_box)
        self.checks: dict[str, QCheckBox] = {}
        for i, (k, on) in enumerate((("tempo", True), ("follow", False), ("key", True), ("chords", True), ("melody", True), ("only_clear", False), ("cents", False))):
            c = self.checks[k] = QCheckBox(tr(f"analysis.opt.{k}"))
            c.setChecked(on)
            c.toggled.connect(self._preview)
            g.addWidget(c, i // 3, i % 3)
        self.grid = QComboBox()
        for t in GRIDS:
            self.grid.addItem(tr(f"analysis.grid.{t}"), t)
        self.grid.currentIndexChanged.connect(self._preview)
        g.addWidget(self._named(self.grid, "analysis.grid"), 2, 1)
        self.losses = QPlainTextEdit()
        self.losses.setReadOnly(True)
        self.losses.setMaximumHeight(110)
        g.addWidget(QLabel(tr("analysis.losses")), 3, 0, 1, 3)
        g.addWidget(self._named(self.losses, "analysis.losses"), 4, 0, 1, 3)
        g.addWidget(self._button("apply", self._apply), 5, 2)
        v.addWidget(self.apply_box)

        self.source.currentIndexChanged.connect(lambda _i: self._loading or self._source_changed())
        self.history.currentIndexChanged.connect(lambda _i: self._loading or self._load())
        self.view.changed.connect(self._range_from_view)
        for w in (self.start, self.end):
            w.valueChanged.connect(lambda _v: self.view.set_range(self.start.value(), self.end.value()))
        self.cands.activated.connect(lambda _i: self.bpm.setValue(float(self.cands.currentData() or self.bpm.value())))
        for w in (self.bpm, self.downbeat, self.meter):
            w.valueChanged.connect(self._preview)
        self.key.currentIndexChanged.connect(self._preview)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._preview)
        self.chords.textChanged.connect(self._timer.start)
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(lambda: self._task and self.progress.setValue(int(self._task.progress * 100)))
        self._task = None
        self.set_running(None)

    def _named(self, w, key: str):
        w.setAccessibleName(tr(key))
        return w

    def _button(self, key: str, slot) -> QPushButton:
        b = self.buttons[key] = QPushButton(tr(f"analysis.btn.{key}"))
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: slot())
        return b

    # ------------------------------------------------------------ 목록
    def refresh(self, asset_id: str | None = None, item_id: str | None = None, force: bool = False) -> None:
        doc = self.c.doc
        if doc is None:
            return
        want = asset_id if asset_id in doc.assets or force else self.source.currentData()
        item = item_id or self.history.currentData()
        self._loading = True
        self.source.clear()
        names = {c.asset_id: c.name for c in doc.clips.values() if c.asset_id}
        for a in doc.assets.values():
            if a.kind == "audio":
                self.source.addItem(names.get(a.id) or Path(a.path).name, a.id)
        if self.c.items(None):
            self.source.addItem(tr("analysis.no_source"), None)
        i = next((k for k in range(self.source.count()) if self.source.itemData(k) == want), 0)
        self.source.setCurrentIndex(i if self.source.count() else -1)
        self._loading = False
        self._source_changed(item)

    def _source_changed(self, item_id=None) -> None:
        aid = self.source.currentData()
        if aid != self._peaks_for:
            self._peaks_for = aid
            a = self.c.doc.assets.get(aid) if aid else None
            path = self.c.w.session.root / a.path if a else None
            sec = seconds_of(path) if path else 0.0
            self.view.set_audio(np.zeros(0), sec)
            self._range_from_view(0.0, sec)
            if sec:
                self.c.waveform(path, lambda p: aid == self._peaks_for and self.view.set_audio(p, sec))
        self._loading = True
        self.history.clear()
        for it in reversed(self.c.items(aid) if self.source.count() else []):
            p = it.params
            text = tr("analysis.history_item", start=p.get("start", "?"), end=p.get("end", "?"), method=tr(f"analysis.method_short.{p.get('melody', 'none')}"))
            self.history.addItem(text + (f" · {tr(f'analysis.state.{s}')}" if (s := self.c.state(it)) != "ok" else ""), it.id)
        i = self.history.findData(item_id) if item_id else 0
        self.history.setCurrentIndex(max(0, i) if self.history.count() else -1)
        self._loading = False
        self._load()

    def _range_from_view(self, a: float, b: float) -> None:
        for w, x in ((self.start, a), (self.end, b)):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)
        self.view.set_range(a, b)

    @property
    def item(self):
        return self.c.item(self.history.currentData())

    # ------------------------------------------------------------ 결과
    def _load(self) -> None:
        it = self.item
        r = self.c.result(it) if it else None
        self.res = r
        st = self.c.state(it) if it else ""
        self.state.setText(tr(f"analysis.state_long.{st}") if st and st != "ok" else "")
        self.state.setVisible(bool(self.state.text()))
        self.box.setEnabled(r is not None)
        self._enable()
        if r is None:
            self._shown = None
            self.losses.setPlainText("")
            for lb in self.notes.values():
                lb.setText("")
            return
        self._fill({k: v for k, v in it.params.items() if k in EDIT_KEYS})
        self._shown = it

    def _fill(self, edits: dict[str, str]) -> None:
        r = self.res
        ef = self.base = effective(r, {})
        ed = effective(r, edits)
        self._loading = True
        self.bpm.setValue(ed.bpm if ed.bpm is not None else self.bpm.minimum())
        self.downbeat.setValue(ed.downbeat)
        self.meter.setValue(ed.numerator or 0)
        self.key.setCurrentIndex(max(0, self.key.findData(" ".join(ed.key)) if ed.key else 0))
        self.chords.setPlainText(edits.get("chords") if "chords" in ed.edited else chord_lines(r.chords))
        self.cands.clear()
        self.cands.addItem(tr("analysis.candidates"), None)
        for c in r.tempo.candidates:
            self.cands.addItem(tr("analysis.candidate", bpm=c.value, score=f"{c.score:.2f}"), ef.bpm if ef.bpm and abs(float(c.value) / ef.bpm - 1) < 0.01 else float(c.value))
        sure = lambda c: tr(f"analysis.certainty.{c}")
        n = self.notes
        n["tempo"].setText(sure(r.tempo.certainty) + (tr("analysis.drift", percent=f"{r.tempo.drift * 100:.1f}") if r.tempo.drift else ""))
        n["meter"].setText(sure(r.meter.certainty))
        n["key"].setText(sure(r.key.certainty) + "  " + ", ".join(self.key.itemText(max(0, self.key.findData(c.value))) for c in r.key.candidates[:3]))
        n["chords"].setText(tr("analysis.chords_hint", count=len(r.chords), unsure=sum(c.certainty != "clear" for c in r.chords)))
        m, s = r.melody, r.sound
        n["melody"].setText(tr("analysis.melody_text", certainty=sure(m.certainty), count=len(m.notes), unsure=sum(x.certainty != "clear" for x in m.notes),
                               method=tr(f"analysis.method_short.{m.method}")))
        dash = tr("analysis.unknown")
        n["sound"].setText(tr("analysis.sound_text", kind=tr(f"analysis.kind.{s.kind}"), certainty=sure(s.certainty), lufs=dash if s.lufs is None else f"{s.lufs:.1f}",
                              peak=dash if s.peak_db is None else f"{s.peak_db:.1f}", low=round(s.bands[0] * 100), mid=round(s.bands[1] * 100), high=round(s.bands[2] * 100)))
        n["sections"].setText("  ".join(f"{x.label} {x.start_s:.1f}" for x in r.sections[:40]) or tr("analysis.no_sections"))
        self._loading = False
        self._preview()

    def edits(self) -> dict[str, str]:
        """화면의 값 가운데 처음 추정과 다른 것."""
        b, out = self.base, {}
        if self.bpm.value() >= BPM_MIN and (b.bpm is None or abs(self.bpm.value() - b.bpm) > 0.006):
            out["bpm"] = f"{self.bpm.value():.2f}"
        if abs(self.downbeat.value() - b.downbeat) > 0.0006:
            out["downbeat"] = f"{self.downbeat.value():.3f}"
        if self.meter.value() and self.meter.value() != b.numerator:
            out["meter"] = str(self.meter.value())
        if self.key.currentData() and self.key.currentData() != (" ".join(b.key) if b.key else ""):
            out["key"] = self.key.currentData()
        t = self.chords.toPlainText().strip()
        if t != chord_lines(self.res.chords):
            out["chords"] = t
        return out

    def options(self) -> ApplyOptions:
        return ApplyOptions(**{k: c.isChecked() for k, c in self.checks.items()}, grid=self.grid.currentData())

    def _preview(self, *_a) -> None:
        if self._loading or self.item is None or self.res is None:
            return
        bad = parse_chord_lines(self.chords.toPlainText())[1]
        self._ready = False
        if bad is not None:
            self.losses.setPlainText(tr("analysis.bad_chord_line", line=bad))
        else:
            cmd, losses = self.c.plan(self.item, self.edits(), self.options())
            self._ready = cmd is not None
            self.losses.setPlainText(losses_text(losses))
        self._enable()

    _ready = False

    def _enable(self) -> None:
        busy, has = self._task is not None, self.item is not None
        b = self.buttons
        poly_ok = bool(self.c.w.ctx.settings.data.analysis_python)
        self.poly_hint.setVisible(self.method.currentData() == "poly" and not poly_ok)
        b["run"].setEnabled(not busy and bool(self.source.currentData()))
        b["cancel"].setEnabled(busy)
        for k in ("remove", "export"):
            b[k].setEnabled(has and (k == "remove" or self.res is not None))
        for k in ("save", "reset"):
            b[k].setEnabled(has and self.res is not None)
        b["apply"].setEnabled(has and self.res is not None and self._ready and not busy)

    def set_running(self, task) -> None:
        self._task = task if task is not None and task.active else None
        self.progress.setValue(0)
        self.progress.setVisible(self._task is not None)
        self._poll.start() if self._task else self._poll.stop()
        self._enable()

    # ------------------------------------------------------------ 버튼
    def _run(self) -> None:
        if self.method.currentData() == "poly" and not self.c.w.ctx.settings.data.analysis_python:
            path, _ = QFileDialog.getOpenFileName(self, tr("analysis.pick_python"))
            if not path:
                self._enable()
                return
            self.c.w.ctx.settings.update(analysis_python=path)
        a, b = self.start.value(), self.end.value()
        whole = a < 0.01 and b >= self.view.seconds - 0.01
        self.c.analyze(self.source.currentData(), 0.0 if whole else a, None if whole else b, self.method.currentData())

    def _save(self) -> None:
        self.c.save_edits(self.item, self.edits())

    def _reset(self) -> None:
        self.c.save_edits(self.item, {})
        self._fill({})

    def _apply(self) -> None:
        self.c.apply(self.item, self.edits(), self.options())

    def _remove(self) -> None:
        self.c.remove(self.item)

    def _clear(self) -> None:
        n = self.c.clear_cache()
        self.state.setText(tr("analysis.clear_blocked") if n < 0 else tr("analysis.cleared", count=n))
        self.state.setVisible(True)

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("analysis.btn.export"), str(Path(self.c.w._default_dir()) / "analysis.json"), tr("analysis.json_filter"))
        if path:
            self.c.export_file(self.item, Path(path))

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("analysis.btn.import"), self.c.w._default_dir(), tr("analysis.json_filter"))
        if path:
            self.c.import_file(Path(path))

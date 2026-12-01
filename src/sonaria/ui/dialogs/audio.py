"""오디오 환경 설정 대화 상자와 렌더(내보내기) 대화 상자."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ...audio import devices as D
from ...core.strings import tr


class AudioSettingsDialog(QDialog):
    """장치·샘플레이트·버퍼 선택. 실제로 열린 값과 장치가 지원하는 샘플레이트를 함께 보여 준다(S2-05c)."""
    apply_requested = Signal(object)  # DeviceSettings

    def __init__(self, devices: list[dict], probe_fn, current, actual: dict | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.audio_settings"))
        self.setObjectName("audio_settings_dialog")
        self.setMinimumWidth(560)
        self.probe_fn = probe_fn
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.device = QComboBox()
        self.device.setAccessibleName(tr("audio.device"))
        self.device.addItem(tr("audio.device_default"), ("", ""))
        for d in devices:
            if d.get("max_output_channels", 0) >= 2:
                self.device.addItem(f"{d['name']} ({d['host_api']})", (d["host_api"], d["name"]))
        self.device.addItem(tr("audio.device_null"), ("", D.NULL_DEVICE))
        i = self.device.findText("", Qt.MatchContains)
        for k in range(self.device.count()):
            if self.device.itemData(k) == (current.host_api, current.device_name):
                i = k
                break
        self.device.setCurrentIndex(max(0, i))
        self.rate = QComboBox()
        self.rate.setAccessibleName(tr("audio.sample_rate"))
        for r in D.ALLOWED_RATES:
            self.rate.addItem(tr("audio.rate_item", rate=r), r)
        self.rate.setCurrentIndex(max(0, self.rate.findData(int(current.sample_rate))))
        self.buffer = QComboBox()
        self.buffer.setAccessibleName(tr("audio.buffer"))
        for b in D.ALLOWED_BUFFERS:
            self.buffer.addItem(tr("audio.buffer_item", frames=b, ms=f"{1000.0 * b / 48000:.1f}"), b)
        self.buffer.setCurrentIndex(max(0, self.buffer.findData(int(current.buffer_frames))))
        f.addRow(tr("audio.device"), self.device)
        f.addRow(tr("audio.sample_rate"), self.rate)
        f.addRow(tr("audio.buffer"), self.buffer)
        lay.addLayout(f)
        self.actual = QLabel()
        self.actual.setObjectName("mono")
        self.actual.setWordWrap(True)
        self.set_actual(actual)
        lay.addWidget(QLabel(tr("audio.actual")))
        lay.addWidget(self.actual)
        lay.addWidget(QLabel(tr("audio.formats")))
        self.formats = QTableWidget(0, 2)
        self.formats.setHorizontalHeaderLabels([tr("audio.sample_rate"), tr("audio.supported")])
        self.formats.verticalHeader().setVisible(False)
        self.formats.setMaximumHeight(130)
        lay.addWidget(self.formats)
        self.error = QLabel("")
        self.error.setObjectName("planned")
        self.error.setWordWrap(True)
        lay.addWidget(self.error)
        bb = QDialogButtonBox()
        self.apply_btn = bb.addButton(tr("button.apply"), QDialogButtonBox.ApplyRole)
        close = bb.addButton(tr("button.close"), QDialogButtonBox.RejectRole)
        self.apply_btn.clicked.connect(self._apply)
        close.clicked.connect(self.reject)
        lay.addWidget(bb)
        self.device.currentIndexChanged.connect(self._probe)
        self.buffer.currentIndexChanged.connect(self._probe)
        self._probe()

    def settings(self):
        from ...audio.service import DeviceSettings

        host, name = self.device.currentData()
        return DeviceSettings(host, name, int(self.rate.currentData()), int(self.buffer.currentData()))

    def _probe(self):
        host, name = self.device.currentData()
        self.formats.setRowCount(0)
        if name == D.NULL_DEVICE:
            rows = [{"sample_rate": r, "supported": True, "error": ""} for r in D.ALLOWED_RATES]
        else:
            try:
                rows = self.probe_fn(host, name, int(self.buffer.currentData()))
            except Exception as ex:  # noqa: BLE001
                self.error.setText(tr("audio.probe_failed", detail=str(ex)[:120]))
                return
        for r in rows:
            i = self.formats.rowCount()
            self.formats.insertRow(i)
            self.formats.setItem(i, 0, QTableWidgetItem(tr("audio.rate_item", rate=int(r["sample_rate"]))))
            self.formats.setItem(i, 1, QTableWidgetItem(tr("audio.yes") if r["supported"] else
                                                        tr("audio.no_detail", detail=r.get("error", ""))))

    def _apply(self):
        self.error.setText("")
        self.apply_requested.emit(self.settings())

    def set_actual(self, st: dict | None) -> None:
        if not st:
            self.actual.setText(tr("audio.actual_none"))
            return
        host = st.get("host_api", "")
        self.actual.setText(tr("audio.actual_value", device=st.get("device_name", ""), host=host if host not in ("", "none") else "-",
                               rate=int(st.get("actual_sample_rate", 0)), buffer=int(st.get("requested_frames", 0)),
                               latency=f"{1000.0 * st.get('reported_output_latency', 0.0):.1f}"))

    def show_error(self, text: str) -> None:
        self.error.setText(text)


class RenderDialog(QDialog):
    """내보내기 설정. 시작하면 진행률과 취소 버튼을 보인다(S2-11e)."""
    start_requested = Signal(object)   # RenderSettings

    def __init__(self, default_path: Path, has_selection: bool, has_loop: bool, quality: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.render"))
        self.setObjectName("render_dialog")
        self.setMinimumWidth(620)
        self.cancel_event = threading.Event()
        lay = QVBoxLayout(self)
        f = QFormLayout()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.path = QLineEdit(str(default_path))
        self.path.setMinimumWidth(380)
        self.path.setAccessibleName(tr("render.path"))
        browse = QPushButton(tr("button.browse"))
        browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        w = QWidget()
        w.setLayout(row)
        f.addRow(tr("render.path"), w)
        self.fmt = QComboBox()
        for key, fmt, bits in (("render.fmt.wav24", "wav", 24), ("render.fmt.wav16", "wav", 16), ("render.fmt.wav32", "wav", 32),
                               ("render.fmt.flac24", "flac", 24), ("render.fmt.flac16", "flac", 16),
                               ("render.fmt.mp3", "mp3", 24), ("render.fmt.ogg", "ogg", 24)):
            self.fmt.addItem(tr(key), (fmt, bits))
        self.fmt.setAccessibleName(tr("render.format"))
        self.fmt.currentIndexChanged.connect(self._fmt_changed)
        f.addRow(tr("render.format"), self.fmt)
        self.quality = QComboBox()
        self.quality.addItem(tr("export.quality.standard"), "standard")
        self.quality.addItem(tr("export.quality.high"), "high")
        self.quality.setCurrentIndex(0 if quality == "standard" else 1)
        f.addRow(tr("settings.export_quality"), self.quality)
        self.range = QComboBox()
        self.range.addItem(tr("render.range.project"), "project")
        if has_selection:
            self.range.addItem(tr("render.range.selection"), "selection")
        if has_loop:
            self.range.addItem(tr("render.range.loop"), "loop")
        f.addRow(tr("render.range"), self.range)
        self.stems = QCheckBox(tr("render.stems"))
        f.addRow("", self.stems)
        self.tail = QDoubleSpinBox()
        self.tail.setRange(0.0, 60.0)
        self.tail.setValue(10.0)
        self.tail.setSuffix(tr("unit.seconds_suffix"))
        f.addRow(tr("render.tail_max"), self.tail)
        self.metronome = QCheckBox(tr("render.include_metronome"))
        f.addRow("", self.metronome)
        lay.addLayout(f)
        note = QLabel(tr("render.note_mastering"))
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        bb = QDialogButtonBox()
        self.start_btn = bb.addButton(tr("render.start"), QDialogButtonBox.AcceptRole)
        self.cancel_btn = bb.addButton(tr("button.cancel"), QDialogButtonBox.RejectRole)
        self.start_btn.clicked.connect(self._start)
        self.cancel_btn.clicked.connect(self._cancel)
        lay.addWidget(bb)
        self.running = False

    def _fmt_changed(self, _i: int) -> None:
        fmt, _ = self.fmt.currentData()
        p = Path(self.path.text())
        if p.suffix.lower() != "." + fmt:
            self.path.setText(str(p.with_suffix("." + fmt)))

    def _browse(self):
        fmt, _ = self.fmt.currentData()
        path, _ = QFileDialog.getSaveFileName(self, tr("dialog.render"), self.path.text(), f"*.{fmt}")
        if path:
            self.path.setText(path)

    def settings(self):
        from ...audio.render import RenderSettings

        fmt, bits = self.fmt.currentData()
        return RenderSettings(path=Path(self.path.text()), format=fmt, bit_depth=bits, quality=self.quality.currentData(),
                              range=self.range.currentData(), stems=self.stems.isChecked(), tail_max_s=self.tail.value(),
                              include_metronome=self.metronome.isChecked())

    def _start(self):
        if self.running:
            return
        self.running = True
        self.cancel_event.clear()
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.start_btn.setEnabled(False)
        self.status.setText(tr("render.running"))
        self.start_requested.emit(self.settings())

    def _cancel(self):
        if self.running:
            self.cancel_event.set()
            self.status.setText(tr("render.cancelling"))
        else:
            self.reject()

    def set_progress(self, frac: float) -> None:
        self.progress.setValue(int(frac * 1000))

    def finished_with(self, text: str, ok: bool) -> None:
        self.running = False
        self.start_btn.setEnabled(True)
        self.progress.setVisible(ok)
        if ok:
            self.progress.setValue(1000)
        self.status.setText(text)
        self.cancel_btn.setText(tr("button.close"))

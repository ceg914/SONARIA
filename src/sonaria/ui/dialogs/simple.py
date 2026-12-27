"""간단한 대화 상자: 새 프로젝트, 설정, 진단 정보, 변경 내역, 작업 관리자, 정보."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import __version__
from ...core.settings import AppSettings
from ...core.strings import tr
from ...model.timebase import MODES, TONICS

METERS = [(2, 4), (3, 4), (4, 4), (5, 4), (6, 8), (7, 8), (9, 8), (12, 8)]


def _buttons(dlg: QDialog) -> QDialogButtonBox:
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(tr("button.ok"))
    bb.button(QDialogButtonBox.Cancel).setText(tr("button.cancel"))
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


def mode_label(mode: str) -> str:
    return tr(f"key.mode.{mode}")


class NewProjectDialog(QDialog):
    def __init__(self, default_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.new_project"))
        f = QFormLayout(self)
        self.name = QLineEdit(tr("project.default_name"))
        self.dir = QLineEdit(default_dir)
        browse = QPushButton(tr("button.browse"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.dir, 1)
        row.addWidget(browse)
        host = QWidget()
        host.setLayout(row)
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(20.0, 400.0)
        self.bpm.setDecimals(2)
        self.bpm.setValue(96.0)
        self.meter = QComboBox()
        for n, d in METERS:
            self.meter.addItem(f"{n}/{d}", f"{n}/{d}")
        self.meter.setCurrentIndex(2)
        self.tonic = QComboBox()
        self.tonic.addItems(list(TONICS))
        self.tonic.setCurrentText("D")
        self.mode = QComboBox()
        for m in MODES:
            self.mode.addItem(mode_label(m), m)
        self.mode.setCurrentIndex(MODES.index("dorian"))
        f.addRow(tr("field.project_name"), self.name)
        f.addRow(tr("field.location"), host)
        f.addRow(tr("field.tempo"), self.bpm)
        f.addRow(tr("field.meter"), self.meter)
        f.addRow(tr("field.key_tonic"), self.tonic)
        f.addRow(tr("field.key_mode"), self.mode)
        f.addRow(_buttons(self))

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, tr("dialog.choose_folder"), self.dir.text())
        if d:
            self.dir.setText(d)

    def values(self) -> dict:
        n, d = (int(x) for x in self.meter.currentData().split("/"))
        return {"name": self.name.text().strip(), "dir": self.dir.text().strip(), "bpm": self.bpm.value(),
                "meter": (n, d), "tonic": self.tonic.currentText(), "mode": self.mode.currentData()}


class SettingsDialog(QDialog):
    def __init__(self, s: AppSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.settings"))
        f = QFormLayout(self)
        self.autosave = QSpinBox()
        self.autosave.setRange(10, 3600)
        self.autosave.setSuffix(tr("unit.seconds_suffix"))
        self.autosave.setValue(s.autosave_interval_s)
        self.undo = QSpinBox()
        self.undo.setRange(50, 100000)
        self.undo.setValue(s.undo_limit)
        self.keep = QSpinBox()
        self.keep.setRange(2, 200)
        self.keep.setValue(s.revisions_keep)
        self.quality = QComboBox()
        self.quality.addItem(tr("export.quality.standard"), "standard")
        self.quality.addItem(tr("export.quality.high"), "high")
        self.quality.setCurrentIndex(0 if s.export_quality == "standard" else 1)
        self.engine_dir = QLineEdit(s.engine_build_dir)
        self.engine_dir.setPlaceholderText(tr("settings.engine_dir_placeholder"))
        self.start = QCheckBox(tr("settings.show_start"))
        self.start.setChecked(s.show_start_page)
        f.addRow(tr("settings.autosave"), self.autosave)
        f.addRow(tr("settings.undo_limit"), self.undo)
        f.addRow(tr("settings.revisions_keep"), self.keep)
        f.addRow(tr("settings.export_quality"), self.quality)
        note = QLabel(tr("settings.export_quality_note"))
        note.setWordWrap(True)
        note.setObjectName("muted")
        f.addRow("", note)
        f.addRow(tr("settings.engine_dir"), self.engine_dir)
        f.addRow("", self.start)
        f.addRow(_buttons(self))

    def values(self) -> dict:
        return {"autosave_interval_s": self.autosave.value(), "undo_limit": self.undo.value(),
                "revisions_keep": self.keep.value(), "export_quality": self.quality.currentData(),
                "engine_build_dir": self.engine_dir.text().strip(), "show_start_page": self.start.isChecked()}


class TextDialog(QDialog):
    """진단 정보처럼 긴 글을 보여 주고 복사할 수 있게 한다."""

    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(680, 520)
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        self.text.setObjectName("mono")
        lay.addWidget(self.text, 1)
        row = QHBoxLayout()
        copy = QPushButton(tr("button.copy"))
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.text.toPlainText()))
        close = QPushButton(tr("button.close"))
        close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(copy)
        row.addWidget(close)
        lay.addLayout(row)


class HistoryDialog(QDialog):
    def __init__(self, entries, parent=None, saved=()):
        """entries: 아직 저장하지 않은 편집. saved: 파일에 남은 내역(storage/edit_log.py)."""
        super().__init__(parent)
        self.setWindowTitle(tr("dialog.history"))
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        for e in reversed(entries):
            when = time.strftime("%H:%M:%S", time.localtime(e.at))
            self.list.addItem(tr("history.item", seq=e.seq, time=when, action=tr(f"history.action.{e.action}"),
                                 label=tr(e.label_key, **e.label_params)))
        for n, d in reversed(list(enumerate(saved, 1))):
            try:
                label = tr(d["label"], **d["params"])
            except (KeyError, IndexError, ValueError):
                label = d["label"]
            self.list.addItem(tr("history.saved_item", seq=n, time=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(d["at"])),
                                 action=tr(f"history.action.{d['action']}"), label=label))
        lay.addWidget(self.list, 1)
        if not entries and not saved:
            lay.addWidget(QLabel(tr("history.empty")))
        close = QPushButton(tr("button.close"))
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)


class TasksDialog(QDialog):
    STATES = ("queued", "running", "done", "cancelled", "failed")

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.setWindowTitle(tr("dialog.tasks"))
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("tasks.col.name"), tr("tasks.col.state"), tr("tasks.col.progress")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.btn_cancel = QPushButton(tr("tasks.cancel"))
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_clear = QPushButton(tr("tasks.clear"))
        self.btn_clear.clicked.connect(self._clear)
        close = QPushButton(tr("button.close"))
        close.clicked.connect(self.accept)
        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_clear)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        bridge.task_changed.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        tasks = self.bridge.manager.tasks()
        self.table.setRowCount(len(tasks))
        for r, t in enumerate(tasks):
            for c, v in enumerate((tr(t.name_key), tr(f"tasks.state.{t.state}"), f"{t.progress * 100:.0f}%")):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, t.id)
                self.table.setItem(r, c, it)

    def _cancel(self):
        it = self.table.item(self.table.currentRow(), 0)
        if it is not None:
            self.bridge.manager.cancel(it.data(Qt.UserRole))

    def _clear(self):
        self.bridge.manager.clear_finished()
        self.refresh()


def about_text(fonts) -> str:
    lines = [tr("about.title", version=__version__), "", tr("about.step"), "", tr("about.licenses")]
    for key in ("about.lic.pretendard", "about.lic.jetbrains", "about.lic.cinzel", "about.lic.pyside",
                "about.lic.pydantic", "about.lic.fluidsynth", "about.lic.sfizz", "about.lic.liquidsfz",
                "about.lic.portaudio"):
        lines.append("· " + tr(key))
    if fonts is not None and fonts.missing:
        lines += ["", tr("about.fonts_missing", fonts=", ".join(fonts.missing))]
    return "\n".join(lines)

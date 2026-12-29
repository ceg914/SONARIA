"""시작 화면: 새 프로젝트, 열기, 예제 프로젝트, 최근 프로젝트(없어진 경로 표시)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
                               QWidget)

from .. import __version__
from ..core.settings import RecentProject
from ..core.strings import tr


class StartPage(QWidget):
    new_requested = Signal()
    open_requested = Signal()
    sample_requested = Signal()
    workspace_requested = Signal()
    recent_requested = Signal(str)
    recent_remove_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("start_page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 40, 48, 32)
        brand = QLabel("SONARIA")
        brand.setObjectName("display")
        outer.addWidget(brand)
        sub = QLabel(tr("start.subtitle", version=__version__))
        sub.setObjectName("muted")
        outer.addWidget(sub)
        outer.addSpacing(16)
        row = QHBoxLayout()
        self.btn_new = QPushButton(tr("start.new"))
        self.btn_open = QPushButton(tr("start.open"))
        self.btn_sample = QPushButton(tr("start.sample"))
        for b, sig in ((self.btn_new, self.new_requested), (self.btn_open, self.open_requested),
                       (self.btn_sample, self.sample_requested)):
            b.clicked.connect(sig)
            b.setMinimumHeight(34)
            row.addWidget(b)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addSpacing(20)
        t = QLabel(tr("start.recent"))
        t.setObjectName("title")
        row = QHBoxLayout()
        row.addWidget(t, 1)
        self.btn_workspace = QPushButton(tr("start.workspace"))
        self.btn_workspace.clicked.connect(self.workspace_requested)
        row.addWidget(self.btn_workspace)
        outer.addLayout(row)
        self.recent = QListWidget()
        self.recent.setAccessibleName(tr("start.recent"))
        self.recent.itemActivated.connect(self._activate)
        outer.addWidget(self.recent, 1)
        bottom = QHBoxLayout()
        self.btn_open_recent = QPushButton(tr("start.open_selected"))
        self.btn_open_recent.clicked.connect(lambda: self._activate(self.recent.currentItem()))
        self.btn_remove = QPushButton(tr("start.remove_recent"))
        self.btn_remove.clicked.connect(self._remove)
        bottom.addWidget(self.btn_open_recent)
        bottom.addWidget(self.btn_remove)
        bottom.addStretch(1)
        outer.addLayout(bottom)

    def set_recent(self, items: list[RecentProject]) -> None:
        self.recent.clear()
        for r in items:
            exists = Path(r.path).exists()
            label = tr("start.recent_item", name=r.name or Path(r.path).name, path=r.path)
            if not exists:
                label += "  " + tr("start.missing")
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, r.path)
            it.setToolTip(r.path)
            if not exists:
                it.setForeground(self.palette().mid())
            self.recent.addItem(it)
        has = bool(items)
        self.btn_open_recent.setEnabled(has)
        self.btn_remove.setEnabled(has)
        if has:
            self.recent.setCurrentRow(0)

    def _activate(self, item) -> None:
        if item is not None:
            self.recent_requested.emit(item.data(Qt.UserRole))

    def _remove(self) -> None:
        it = self.recent.currentItem()
        if it is not None:
            self.recent_remove_requested.emit(it.data(Qt.UserRole))

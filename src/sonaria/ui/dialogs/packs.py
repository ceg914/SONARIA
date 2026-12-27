"""음원 팩 관리(STEP 3). 화면만 맡고 동작은 신호로 낸다."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...core.strings import tr


class PackDialog(QDialog):
    install_requested = Signal()
    download_requested = Signal(str, str)   # 주소, SHA-256
    verify_requested = Signal(dict)
    move_requested = Signal(dict)
    remove_requested = Signal(dict)
    folder_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("library.pack.title"))
        self.setObjectName("pack_dialog")
        self.resize(820, 460)
        self.rows: list[dict] = []
        self.busy = False
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.folder = QLabel()
        self.folder.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.folder.setWordWrap(True)
        self.btn_folder = self._button("library.pack.folder", self.folder_requested.emit)
        top.addWidget(self.folder, 1)
        top.addWidget(self.btn_folder)
        lay.addLayout(top)

        self.table = QTableWidget(0, 5)
        self.table.setAccessibleName(tr("library.pack.title"))
        self.table.setHorizontalHeaderLabels([tr(f"library.pack.col.{k}") for k in ("name", "version", "size", "redistribution", "path")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._buttons)
        lay.addWidget(self.table, 1)

        net = QGridLayout()
        self.url, self.sha = QLineEdit(), QLineEdit()
        for i, (w, key) in enumerate(((self.url, "library.pack.url"), (self.sha, "library.pack.sha"))):
            net.addWidget(QLabel(tr(key)), i, 0)
            w.setAccessibleName(tr(key))
            w.textChanged.connect(lambda _t: self._buttons())
            net.addWidget(w, i, 1)
        self.btn_download = self._button("library.pack.download", lambda: self.download_requested.emit(self.url.text(), self.sha.text()))
        net.addWidget(self.btn_download, 0, 2, 2, 1)
        lay.addLayout(net)

        bottom = QHBoxLayout()
        self.btn_install = self._button("library.pack.install", self.install_requested.emit)
        self.btn_verify = self._button("library.pack.verify", lambda: self.verify_requested.emit(self.current()))
        self.btn_move = self._button("library.pack.move", lambda: self.move_requested.emit(self.current()))
        self.btn_remove = self._button("library.pack.remove", lambda: self.remove_requested.emit(self.current()))
        self.btn_cancel = self._button("library.pack.cancel", self.cancel_requested.emit)
        for b in (self.btn_install, self.btn_verify, self.btn_move, self.btn_remove, self.btn_cancel):
            bottom.addWidget(b)
        lay.addLayout(bottom)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self._buttons()

    def _button(self, key: str, fn) -> QPushButton:
        b = QPushButton(tr(key))
        b.setAutoDefault(False)
        b.clicked.connect(lambda _c=False: fn())
        return b

    def set_folder(self, path: str) -> None:
        self.folder.setText(tr("library.pack.folder_is", path=path))

    def set_rows(self, rows: list[dict]) -> None:
        keep = (self.current() or {}).get("key")
        self.rows = rows
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            path = r["path"] if r["present"] else tr("library.pack.absent", path=r["path"])
            for c, v in enumerate((r["name"], r["version"], f"{r['size'] / 1e6:.1f} MB", tr(f"library.redistribution.{r['redistribution']}"), path)):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.table.setItem(i, c, it)
        self.table.blockSignals(False)
        i = next((i for i, r in enumerate(rows) if r["key"] == keep), -1)
        if i >= 0:
            self.table.selectRow(i)
        self._buttons()

    def set_busy(self, busy: bool, value: float = 0.0) -> None:
        self.bar.setValue(int(value * 1000) if busy else 0)
        if busy != self.busy:
            self.busy = busy
            self._buttons()

    def current(self) -> dict | None:
        i = self.table.currentRow()
        return self.rows[i] if self.table.selectionModel().hasSelection() and 0 <= i < len(self.rows) else None

    def _buttons(self) -> None:
        r, free = self.current(), not self.busy
        for b in (self.btn_install, self.btn_folder):
            b.setEnabled(free)
        self.btn_download.setEnabled(free and bool(self.url.text().strip()) and bool(self.sha.text().strip()))
        self.btn_verify.setEnabled(free and r is not None and r["present"])
        self.btn_move.setEnabled(free and r is not None and r["present"])
        self.btn_remove.setEnabled(free and r is not None)
        self.btn_cancel.setEnabled(self.busy)

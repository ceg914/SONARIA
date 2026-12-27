"""악기 라이브러리 관리자(STEP 3). 화면만 맡는다. 자료는 컨트롤러가 set_rows로 넣고, 사용자의 동작은 신호로 낸다."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...core.strings import tr
from ...library.targets import STAGES
from ..panels.piano_roll import pitch_name


def caps_text(caps: dict) -> str:
    unknown = tr("library.unknown")
    lo, hi = caps.get("key_low"), caps.get("key_high")
    sw = [f"{pitch_name(k)} {name}".strip() for k, name in caps.get("keyswitches", ())]
    return "\n".join([
        tr("library.caps.range", value=unknown if lo is None else f"{pitch_name(lo)}–{pitch_name(hi)}"),
        tr("library.caps.layers", value=caps.get("velocity_layers") or unknown),
        tr("library.caps.keyswitch", value=", ".join(sw) or unknown),
        tr("library.caps.cc", value=", ".join(map(str, caps.get("ccs") or ())) or unknown), tr("library.caps.pedal")])


class TargetDialog(QDialog):
    """목표 악기마다 어디까지 됐는지 나눠 보인다. 이름만 있는 항목은 모든 칸이 비어 있다."""

    def __init__(self, rows: list[dict], total: dict, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(tr("library.targets.title"))
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        self.summary = QLabel(tr("library.targets.summary", **total))
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.table = QTableWidget(len(rows), 2 + len(STAGES))
        self.table.setAccessibleName(tr("library.targets.title"))
        self.table.setHorizontalHeaderLabels([tr("library.targets.pack"), tr("library.targets.name"), *(tr(f"library.targets.{s}") for s in STAGES)])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        for i, r in enumerate(rows):
            for c, v in enumerate((r["pack"], r["name"], *(tr("library.targets.yes" if r[s] else "library.targets.no") for s in STAGES))):
                self.table.setItem(i, c, QTableWidgetItem(v))
        lay.addWidget(self.table, 1)


class LibraryDialog(QDialog):
    filter_changed = Signal(str, str, str)     # 검색어, 엔진, 상태
    add_file = Signal()
    add_folder = Signal()
    preview_requested = Signal(dict)
    assign_requested = Signal(dict)
    relink_requested = Signal(dict)
    remove_requested = Signal(dict)
    profile_changed = Signal(dict, str)
    mode_changed = Signal(str)
    project_relink_requested = Signal()
    packs_requested = Signal()
    targets_requested = Signal()

    def __init__(self, profiles: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("library.manager_title"))
        self.setObjectName("library_dialog")
        self.resize(880, 560)
        self.rows: list[dict] = []
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("library.search"))
        self.search.setAccessibleName(tr("library.search"))
        self.engine = QComboBox()
        self.engine.setAccessibleName(tr("library.filter.engine"))
        for k, v in (("library.filter.engine_all", ""), ("library.filter.sf", "fluidsynth"), ("library.filter.sfz", "sfizz")):
            self.engine.addItem(tr(k), v)
        self.state = QComboBox()
        self.state.setAccessibleName(tr("library.filter.state"))
        for k, v in (("library.filter.state_all", ""), ("library.filter.ready", "ready"), ("library.filter.problem", "problem")):
            self.state.addItem(tr(k), v)
        self._typing = QTimer(self, singleShot=True, interval=150)
        self._typing.timeout.connect(self.emit_filter)
        self.search.textChanged.connect(lambda _t: self._typing.start())
        self.engine.currentIndexChanged.connect(lambda _i: self.emit_filter())
        self.state.currentIndexChanged.connect(lambda _i: self.emit_filter())
        top.addWidget(self.search, 1)
        top.addWidget(self.engine)
        top.addWidget(self.state)
        self.btn_file, self.btn_folder = self._button("library.add_file", self.add_file.emit), self._button("library.add_folder", self.add_folder.emit)
        top.addWidget(self.btn_file)
        top.addWidget(self.btn_folder)
        self.btn_packs = self._button("library.pack.open", self.packs_requested.emit)
        top.addWidget(self.btn_packs)
        self.btn_targets = self._button("library.targets.open", self.targets_requested.emit)
        top.addWidget(self.btn_targets)
        lay.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName(tr("library.manager_title"))
        self.table.setHorizontalHeaderLabels([tr(f"library.col.{k}") for k in ("name", "engine", "state", "file")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._selected)
        lay.addWidget(self.table, 1)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.detail)

        prof = QHBoxLayout()
        prof.addWidget(QLabel(tr("library.profile")))
        self.profile = QComboBox()
        self.profile.setAccessibleName(tr("library.profile"))
        self.profile.addItem(tr("library.profile_none"), "")
        for pid, name in profiles:
            self.profile.addItem(name, pid)
        self.profile.activated.connect(lambda _i: self.current() and self.profile_changed.emit(self.current(), self.profile.currentData()))
        prof.addWidget(self.profile, 1)
        prof.addWidget(QLabel(tr("library.mode")))
        self.mode = QComboBox()
        self.mode.setAccessibleName(tr("library.mode"))
        for m in ("realistic", "free"):
            self.mode.addItem(tr(f"library.mode.{m}"), m)
        self.mode.activated.connect(lambda _i: self.mode_changed.emit(self.mode.currentData()))
        prof.addWidget(self.mode)
        lay.addLayout(prof)

        bottom = QHBoxLayout()
        self.btn_preview = self._button("library.preview", lambda: self.preview_requested.emit(self.current()))
        self.btn_assign = self._button("library.assign", lambda: self.assign_requested.emit(self.current()))
        self.btn_relink = self._button("library.relink", lambda: self.relink_requested.emit(self.current()))
        self.btn_remove = self._button("library.remove", lambda: self.remove_requested.emit(self.current()))
        self.btn_project = self._button("library.project_relink", self.project_relink_requested.emit)
        for b in (self.btn_preview, self.btn_assign, self.btn_relink, self.btn_remove, self.btn_project):
            bottom.addWidget(b)
        lay.addLayout(bottom)
        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.track_ok = False
        self._selected()

    def _button(self, key: str, fn) -> QPushButton:
        b = QPushButton(tr(key))
        b.setAutoDefault(False)
        b.clicked.connect(lambda _c=False: fn())
        return b

    def emit_filter(self) -> None:
        self.filter_changed.emit(self.search.text(), self.engine.currentData(), self.state.currentData())

    def set_project(self, mode: str | None, track_ok: bool) -> None:
        self.track_ok = track_ok
        self.mode.setEnabled(mode is not None)
        self.btn_project.setEnabled(mode is not None)
        self.mode.setCurrentIndex(max(0, self.mode.findData(mode or "realistic")))
        self._selected()

    def set_rows(self, rows: list[dict]) -> None:
        keep = (self.current() or {}).get("id")
        self.rows = rows
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for c, v in enumerate((r["name"], r["engine"], tr(f"library.state.{r['state']}"), r["path"])):
                it = QTableWidgetItem(v)
                it.setToolTip(v)
                self.table.setItem(i, c, it)
        self.table.blockSignals(False)
        i = next((i for i, r in enumerate(rows) if r["id"] == keep), -1)
        if i >= 0:
            self.table.selectRow(i)
        self._selected()

    def current(self) -> dict | None:
        i = self.table.currentRow()
        return self.rows[i] if self.table.selectionModel().hasSelection() and 0 <= i < len(self.rows) else None

    def _selected(self) -> None:
        r = self.current()
        self.btn_preview.setEnabled(r is not None and r["state"] != "missing_file")
        self.btn_assign.setEnabled(r is not None and r["state"] != "missing_file" and self.track_ok)
        self.btn_relink.setEnabled(r is not None and r["state"] == "missing_file")
        self.btn_remove.setEnabled(r is not None and not r["pack_id"])   # 팩의 음원은 팩 관리에서 지운다
        self.profile.setEnabled(r is not None)
        self.profile.setCurrentIndex(max(0, self.profile.findData(r["profile_id"])) if r else 0)
        if r is None:
            self.detail.setText(tr("library.select_hint"))
            return
        lines = [caps_text(r["caps"]), tr("library.license", value=r["license"] or tr("library.unknown"),
                                         redistribution=tr(f"library.redistribution.{r['redistribution']}")),
                 tr(f"library.listening.{r['listening']}")]
        lines += [tr(w) for w in r["warnings"]]
        if r["missing_samples"]:
            lines.append(tr("library.missing_samples", count=len(r["missing_samples"]), first=r["missing_samples"][0]))
        self.detail.setText("\n".join(lines))

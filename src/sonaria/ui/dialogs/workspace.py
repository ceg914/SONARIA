"""OST 작업 공간 창: 곡 목록, 공유 자료, 이 곡의 버전, 세계관. 그리기와 신호만 맡고 일은 WorkspaceController가 한다."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ...core.strings import tr
from ...model.entities import STATUSES
from ...storage.workspace import order_songs

SORTS = ("order", "name", "saved", "length", "bpm")


def _table(cols, name: str) -> QTableWidget:
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels([tr(f"workspace.col.{c}") for c in cols])
    t.setAccessibleName(tr(name))
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    return t


def _fill(t: QTableWidget, rows) -> None:
    """rows: (데이터, 칸들). 고르고 있던 줄은 데이터가 남아 있으면 다시 고른다."""
    keep = _current(t)
    t.blockSignals(True)
    t.setRowCount(len(rows))
    t.setCurrentItem(None)
    for r, (data, cells) in enumerate(rows):
        for c, x in enumerate(cells):
            it = QTableWidgetItem(x)
            it.setToolTip(x)
            it.setData(Qt.UserRole, data)
            t.setItem(r, c, it)
        if data == keep:
            t.selectRow(r)
    if rows and t.currentRow() < 0:
        t.selectRow(0)
    for c in range(1, t.columnCount()):
        t.resizeColumnToContents(c)
        t.setColumnWidth(c, t.columnWidth(c) + 14)      # 고른 줄의 테두리 몫
    t.blockSignals(False)


def _current(t: QTableWidget):
    it = t.item(t.currentRow(), 0) if t.currentRow() >= 0 else None
    return it.data(Qt.UserRole) if it else None


def _when(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else ""


class WorkspaceDialog(QDialog):
    act = Signal(str)       # 단추 이름. 컨트롤러가 처리한다

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("workspace.title"))
        self.resize(900, 560)
        self.songs_, self.buttons = [], {}
        v = QVBoxLayout(self)
        self.head = QLabel()
        self.head.setWordWrap(True)
        v.addWidget(self.head)
        self._row(v, "create", "open_ws", "refresh")
        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self._songs_tab()
        self._shared_tab()
        self._versions_tab()
        self._world_tab()

    def _row(self, box, *names) -> None:
        h = QHBoxLayout()
        for n in names:
            b = self.buttons[n] = QPushButton(tr(f"workspace.btn.{n}"))
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, n=n: self.act.emit(n))
            h.addWidget(b)
        h.addStretch(1)
        box.addLayout(h)

    def _tab(self, key: str) -> QVBoxLayout:
        w = QWidget()
        self.tabs.addTab(w, tr(f"workspace.tab.{key}"))
        return QVBoxLayout(w)

    def _combo(self, keys, prefix: str, name: str) -> QComboBox:
        c = QComboBox()
        c.setAccessibleName(tr(name))
        for k in keys:
            c.addItem(tr(f"{prefix}.{k or 'all'}"), k)
        return c

    # ---- 곡
    def _songs_tab(self) -> None:
        v = self._tab("songs")
        h = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("workspace.search"))
        self.search.setAccessibleName(tr("workspace.search"))
        self.filter = self._combo(("", *STATUSES), "workspace.status", "workspace.filter")
        self.sort = self._combo(SORTS, "workspace.sort", "workspace.sort_by")
        for w in (self.search, self.filter, self.sort):
            h.addWidget(w, 1 if w is self.search else 0)
        v.addLayout(h)
        self.table = _table(("name", "status", "tags", "bpm", "key", "length", "tracks", "versions", "saved"), "workspace.tab.songs")
        self.table.itemDoubleClicked.connect(lambda _: self.act.emit("open_song"))
        self.table.itemSelectionChanged.connect(self._song_picked)
        v.addWidget(self.table, 1)
        h = QHBoxLayout()
        h.addWidget(QLabel(tr("workspace.set_status")))
        self.state = self._combo(STATUSES, "workspace.status", "workspace.set_status")
        self.state.activated.connect(lambda _: self.act.emit("set_status"))
        h.addWidget(self.state)
        h.addWidget(QLabel(tr("workspace.col.tags")))
        self.tags = QLineEdit()
        self.tags.setPlaceholderText(tr("workspace.tags_hint"))
        self.tags.setAccessibleName(tr("workspace.col.tags"))
        self.tags.editingFinished.connect(lambda: self.act.emit("set_tags"))
        h.addWidget(self.tags, 1)
        v.addLayout(h)
        self._row(v, "open_song", "new_song", "add_song", "add_current", "relink", "up", "down", "remove_song")
        self.search.textChanged.connect(lambda _: self.show_songs())
        self.filter.currentIndexChanged.connect(lambda _: self.show_songs())
        self.sort.currentIndexChanged.connect(lambda _: self.show_songs())

    def set_songs(self, songs) -> None:
        self.songs_ = songs
        self.show_songs()

    def show_songs(self) -> None:
        rows = []
        for s in order_songs(self.songs_, self.search.text(), self.sort.currentData(), self.filter.currentData()):
            ok = s.state == "ok"
            st = tr(f"workspace.status.{s.entry.status}") if ok else tr(f"workspace.state.{s.state}")
            key = tr("workspace.key", tonic=s.key[0], mode=tr(f"key.mode.{s.key[1]}")) if ok and s.key else ""
            length = tr("workspace.length", m=int(s.seconds) // 60, s=f"{int(s.seconds) % 60:02d}") if ok else ""
            rows.append((s.entry.project_id, [s.name, st, ", ".join(s.entry.tags), f"{s.bpm:g}" if ok else "", key, length, str(s.tracks) if ok else "",
                                              str(s.versions) if ok else "", _when(s.saved_at)]))
        _fill(self.table, rows)
        self._song_picked()

    def song(self):
        pid = _current(self.table)
        return next((s for s in self.songs_ if s.entry.project_id == pid), None)

    def _song_picked(self) -> None:
        s = self.song()
        for n in ("open_song", "relink", "remove_song"):
            self.buttons[n].setEnabled(s is not None)
        free = s is not None and self.sort.currentData() == "order" and not self.search.text() and not self.filter.currentData()
        for n in ("up", "down"):
            self.buttons[n].setEnabled(free)
        for w in (self.state, self.tags):
            w.setEnabled(s is not None)
        self.tags.setText(", ".join(s.entry.tags) if s else "")
        if s:
            self.state.setCurrentIndex(self.state.findData(s.entry.status))

    # ---- 공유 자료
    def _shared_tab(self) -> None:
        v = self._tab("shared")
        h = QHBoxLayout()
        self.kind = self._combo(("motif", "chain"), "workspace.kind", "workspace.kind_label")
        self.kind.currentIndexChanged.connect(lambda _: self.act.emit("kind"))
        self.source = QComboBox()       # 등록할 음형이나 체인, 체인을 놓을 자리
        self.source.setAccessibleName(tr("workspace.source"))
        h.addWidget(self.kind)
        h.addWidget(QLabel(tr("workspace.source")))
        h.addWidget(self.source, 1)
        v.addLayout(h)
        self.shared = _table(("name", "relation", "used"), "workspace.tab.shared")
        self.shared.itemSelectionChanged.connect(lambda: self.act.emit("picked"))
        v.addWidget(self.shared, 2)
        self.impact = QLabel()
        self.impact.setWordWrap(True)
        v.addWidget(self.impact)
        self._row(v, "publish", "place_link", "place_copy", "rename", "relate", "delete_shared")
        v.addWidget(QLabel(tr("workspace.links")))
        self.links = _table(("name", "place", "link_state"), "workspace.links")
        self.links.itemSelectionChanged.connect(lambda: self.act.emit("picked"))
        v.addWidget(self.links, 1)
        self._row(v, "pull", "push", "unlink")

    def set_shared(self, rows) -> None:
        _fill(self.shared, rows)

    def set_links(self, rows) -> None:
        _fill(self.links, rows)

    def set_sources(self, rows) -> None:
        keep = self.source.currentData()
        self.source.clear()
        for data, name in rows:
            self.source.addItem(name, data)
        self.source.setCurrentIndex(max(0, self.source.findData(keep)) if rows else -1)

    def shared_id(self):
        return _current(self.shared)

    def link_key(self):
        return _current(self.links)

    # ---- 버전, 세계관
    def _versions_tab(self) -> None:
        v = self._tab("versions")
        self.ver_note = QLabel()
        self.ver_note.setWordWrap(True)
        v.addWidget(self.ver_note)
        self.versions = _table(("name", "saved"), "workspace.tab.versions")
        v.addWidget(self.versions, 1)
        self._row(v, "save_version", "restore_version", "delete_version")

    def set_versions(self, branches) -> None:
        _fill(self.versions, [(b.id, [b.name, _when(b.created_at)]) for b in reversed(branches)])

    def version_id(self):
        return _current(self.versions)

    def _world_tab(self) -> None:
        v = self._tab("world")
        self.world = {}
        for k in ("story", "characters", "places"):
            v.addWidget(QLabel(tr(f"workspace.world.{k}")))
            e = self.world[k] = QPlainTextEdit()
            e.setAccessibleName(tr(f"workspace.world.{k}"))
            e.setTabChangesFocus(True)
            v.addWidget(e, 1)
        self._row(v, "save_world")

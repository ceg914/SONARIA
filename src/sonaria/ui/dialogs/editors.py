"""단축키 편집, 테마 편집기(만들기·색 편집·저장·삭제·가져오기·내보내기·대비 경고)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (QColorDialog, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QKeySequenceEdit,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...core.shortcuts import ShortcutManager, normalize
from ...core.strings import tr
from ...themes.manager import ThemeError, ThemeManager
from ...themes.tokens import COLOR_TOKENS, HEX, TRACK_TOKENS, contrast_problems
from ..actions import ACTIONS


class ShortcutsDialog(QDialog):
    def __init__(self, manager: ShortcutManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle(tr("dialog.shortcuts"))
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        self.table = QTableWidget(len(ACTIONS), 2)
        self.table.setHorizontalHeaderLabels([tr("shortcuts.col.action"), tr("shortcuts.col.keys")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.edits: dict[str, QKeySequenceEdit] = {}
        for r, a in enumerate(ACTIONS):
            label = tr(a.label_key) + (("  " + tr("planned.suffix", step=a.planned_step)) if a.planned_step else "")
            it = QTableWidgetItem(label)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, 0, it)
            ed = QKeySequenceEdit(QKeySequence(manager.get(a.id)))
            ed.setObjectName(f"shortcut:{a.id}")
            inner = ed.findChild(QLineEdit)
            if inner is not None:
                inner.setPlaceholderText(tr("shortcuts.placeholder"))  # Qt 기본 문구("Press shortcut")를 한국어로
            self.edits[a.id] = ed
            self.table.setCellWidget(r, 1, ed)
        lay.addWidget(self.table, 1)
        self.message = QLabel("")
        self.message.setObjectName("planned")
        self.message.setWordWrap(True)
        lay.addWidget(self.message)
        row = QHBoxLayout()
        reset = QPushButton(tr("shortcuts.reset_all"))
        reset.clicked.connect(self._reset)
        ok = QPushButton(tr("button.apply"))
        ok.clicked.connect(self._apply)
        cancel = QPushButton(tr("button.cancel"))
        cancel.clicked.connect(self.reject)
        row.addWidget(reset)
        row.addStretch(1)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _reset(self):
        for a in ACTIONS:
            self.edits[a.id].setKeySequence(QKeySequence(normalize(a.shortcut)))

    def proposed(self) -> dict[str, str]:
        return {aid: normalize(ed.keySequence().toString(QKeySequence.PortableText)) for aid, ed in self.edits.items()}

    def _apply(self):
        prop = self.proposed()
        clash = self.manager.conflicts(prop)
        if clash:
            seq, a, b = clash[0]
            self.message.setText(tr("shortcuts.conflict", keys=seq, a=tr(next(x.label_key for x in ACTIONS if x.id == a)),
                                    b=tr(next(x.label_key for x in ACTIONS if x.id == b))))
            return
        self.manager.reset()
        for aid, seq in prop.items():
            self.manager.set(aid, seq)
        self.accept()


class _Swatch(QPushButton):
    def __init__(self, color: str):
        super().__init__()
        self.setFixedSize(28, 22)
        self.set_color(color)

    def set_color(self, color: str):
        self.color = color
        self.setStyleSheet(f"background: {color}; border: 1px solid #888;")


class ThemeEditorDialog(QDialog):
    theme_applied = Signal(str)

    def __init__(self, manager: ThemeManager, current_id: str, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle(tr("dialog.theme_editor"))
        self.resize(820, 640)
        outer = QHBoxLayout(self)
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentItemChanged.connect(lambda *_: self._load_selected())
        left.addWidget(self.list, 1)
        for key, fn in (("theme.btn.new", self._new), ("theme.btn.delete", self._delete), ("theme.btn.import", self._import),
                        ("theme.btn.export", self._export)):
            b = QPushButton(tr(key))
            b.clicked.connect(fn)
            b.setObjectName(key)
            left.addWidget(b)
        outer.addLayout(left, 1)
        right = QVBoxLayout()
        self.header = QLabel("")
        self.header.setObjectName("title")
        right.addWidget(self.header)
        self.readonly_note = QLabel(tr("theme.builtin_note"))
        self.readonly_note.setObjectName("muted")
        self.readonly_note.setWordWrap(True)
        right.addWidget(self.readonly_note)
        grid_host = QWidget()
        self.grid = QGridLayout(grid_host)
        self.fields: dict[tuple[str, str], tuple[_Swatch, QLineEdit]] = {}
        r = 0
        for group, tokens in (("colors", COLOR_TOKENS), ("track_colors", TRACK_TOKENS)):
            for tok in tokens:
                sw = _Swatch("#000000")
                ed = QLineEdit()
                ed.setObjectName("mono")
                ed.setMaxLength(7)
                ed.setAccessibleName(tr(f"theme.token.{tok}"))
                sw.clicked.connect(lambda _=False, g=group, t=tok: self._pick(g, t))
                ed.editingFinished.connect(lambda g=group, t=tok: self._typed(g, t))
                self.grid.addWidget(QLabel(tr(f"theme.token.{tok}")), r, 0)
                self.grid.addWidget(sw, r, 1)
                self.grid.addWidget(ed, r, 2)
                self.fields[(group, tok)] = (sw, ed)
                r += 1
        scroll = QScrollArea()
        scroll.setWidget(grid_host)
        scroll.setWidgetResizable(True)
        right.addWidget(scroll, 1)
        self.warnings = QListWidget()
        self.warnings.setMaximumHeight(120)
        right.addWidget(QLabel(tr("theme.warnings")))
        right.addWidget(self.warnings)
        row = QHBoxLayout()
        self.btn_apply = QPushButton(tr("theme.btn.apply"))
        self.btn_apply.clicked.connect(lambda: self.theme_applied.emit(self._sel()))
        close = QPushButton(tr("button.close"))
        close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(self.btn_apply)
        row.addWidget(close)
        right.addLayout(row)
        outer.addLayout(right, 3)
        self._fill(current_id)

    # ---- 목록
    def _fill(self, select: str):
        self.list.blockSignals(True)
        self.list.clear()
        for tid in self.manager.ids():
            t = self.manager.get(tid)
            label = t["name"] + ("  " + tr("theme.builtin") if self.manager.is_builtin(tid) else "")
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, tid)
            self.list.addItem(it)
            if tid == select:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self._load_selected()

    def _sel(self) -> str:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else "eclipse_cathedral"

    def _load_selected(self):
        tid = self._sel()
        t = self.manager.get(tid)
        ro = self.manager.is_builtin(tid)
        self.header.setText(t["name"])
        self.readonly_note.setVisible(ro)
        for (g, tok), (sw, ed) in self.fields.items():
            sw.set_color(t[g][tok])
            ed.setText(t[g][tok])
            sw.setEnabled(not ro)
            ed.setReadOnly(ro)
        self.findChild(QPushButton, "theme.btn.delete").setEnabled(not ro)
        self._show_warnings(t, self.manager.load_warnings.get(tid, []))

    def _show_warnings(self, theme: dict, warns: list) -> None:
        self.warnings.clear()
        items = [tr(k, **p) for k, p in warns if k == "theme.warning.contrast"]
        if not items:
            items = [tr("theme.warning.contrast", fg=p["fg"], bg=p["bg"], ratio=p["ratio"], target=p["target"])
                     for p in contrast_problems(theme)]
        for s in items or [tr("theme.contrast_ok")]:
            self.warnings.addItem(s)

    # ---- 편집
    def _set(self, group: str, tok: str, value: str):
        tid = self._sel()
        if self.manager.is_builtin(tid):
            return
        warns = self.manager.set_color(tid, group, tok, value)
        self._load_selected()
        self._show_warnings(self.manager.get(tid), warns)

    def _pick(self, group: str, tok: str):
        sw, _ = self.fields[(group, tok)]
        c = QColorDialog.getColor(QColor(sw.color), self, tr("theme.pick_color"))
        if c.isValid():
            self._set(group, tok, c.name().upper())

    def _typed(self, group: str, tok: str):
        _, ed = self.fields[(group, tok)]
        v = ed.text().strip()
        if HEX.match(v):
            self._set(group, tok, v.upper())
        else:
            ed.setText(self.manager.get(self._sel())[group][tok])

    def _new(self):
        name, ok = QInputDialog.getText(self, tr("theme.btn.new"), tr("theme.new_name"))
        if not ok or not name.strip():
            return
        base = self._sel()
        n = 1
        while f"user-{n}" in self.manager.user:
            n += 1
        t = self.manager.create_from(base, f"user-{n}", name.strip()[:64])
        self._fill(t["id"])

    def _delete(self):
        tid = self._sel()
        if self.manager.is_builtin(tid):
            return
        if QMessageBox.question(self, tr("theme.btn.delete"), tr("theme.confirm_delete", name=self.manager.get(tid)["name"])) \
                == QMessageBox.Yes:
            self.manager.delete_user(tid)
            self._fill("eclipse_cathedral")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("theme.btn.import"), "", tr("theme.file_filter"))
        if not path:
            return
        try:
            t, warns = self.manager.import_file(Path(path))
        except ThemeError as e:
            QMessageBox.warning(self, tr("theme.btn.import"), tr(e.code, **e.params))
            return
        self._fill(t["id"])
        self._show_warnings(t, warns)

    def _export(self):
        tid = self._sel()
        path, _ = QFileDialog.getSaveFileName(self, tr("theme.btn.export"), f"{tid}.json", tr("theme.file_filter"))
        if path:
            self.manager.export_file(tid, Path(path))

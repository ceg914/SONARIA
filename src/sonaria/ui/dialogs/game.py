"""게임 음악 창: 구간, 층, 전환, 내보내기. 고친 칸은 바로 문서에 넣는다. 일은 GameController가 한다."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ...core.strings import tr

USAGES = ("bgm", "ambience", "stinger", "jingle", "other")
SYNCS = ("now", "beat", "bar", "end")


def _table(cols, name: str) -> QTableWidget:
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels([tr(f"game.col.{c}") for c in cols])
    t.setAccessibleName(tr(name))
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    return t


class GameDialog(QDialog):
    act = Signal(str)       # 단추 이름. 컨트롤러가 처리한다
    edited = Signal()       # 칸을 고쳤다

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("game.title"))
        self.resize(820, 520)
        self.buttons: dict[str, QPushButton] = {}
        self._filling = False
        v = QVBoxLayout(self)
        f = QFormLayout()
        self.cue = QLineEdit(maxLength=128)
        self.cue.editingFinished.connect(self._edited)
        self.usage = QComboBox()
        for u in USAGES:
            self.usage.addItem(tr(f"game.usage.{u}"), u)
        self.usage.currentIndexChanged.connect(self._edited)
        f.addRow(tr("game.cue"), self.cue)
        f.addRow(tr("game.usage"), self.usage)
        v.addLayout(f)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        self.segs = _table(("name", "start", "end", "loop"), "game.tab.segments")
        self._tab("segments", self.segs, "from_loop", "seg_add", "seg_remove", "audition")
        self.layers = _table(("track", "layer"), "game.tab.layers")
        self._tab("layers", self.layers)
        self.rules = _table(("source", "target", "sync", "fade", "via"), "game.tab.transitions")
        self._tab("transitions", self.rules, "rule_add", "rule_remove")
        self.segs.itemChanged.connect(self._edited)
        self.layers.itemChanged.connect(self._edited)
        self._export_tab()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.status)

    def _button(self, name: str) -> QPushButton:
        b = QPushButton(tr(f"game.btn.{name}"), autoDefault=False)
        b.clicked.connect(lambda: self.act.emit(name))
        self.buttons[name] = b
        return b

    def _tab(self, name: str, body: QWidget, *buttons) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        hint = QLabel(tr(f"game.hint.{name}"))
        hint.setWordWrap(True)
        v.addWidget(hint)
        v.addWidget(body, 1)
        if buttons:
            h = QHBoxLayout()
            for b in buttons:
                h.addWidget(self._button(b))
            h.addStretch(1)
            v.addLayout(h)
        self.tabs.addTab(w, tr(f"game.tab.{name}"))

    def _export_tab(self) -> None:
        body = QWidget()
        f = QFormLayout(body)
        self.format = QComboBox()
        for fmt, bits in (("wav", 24), ("wav", 16), ("wav", 32), ("flac", 24), ("flac", 16)):
            self.format.addItem(tr("game.format", format=fmt.upper(), bits=bits), (fmt, bits))
        self.with_layers = QCheckBox(tr("game.with_layers"), checked=True)
        self.previews = QCheckBox(tr("game.previews"))
        self.progress = QProgressBar(maximum=100)
        f.addRow(tr("game.format_label"), self.format)
        f.addRow(self.with_layers)
        f.addRow(self.previews)
        f.addRow(self.progress)
        self._tab("export", body, "export", "cancel")
        self.set_running(False)

    def set_running(self, on: bool) -> None:
        self.buttons["export"].setEnabled(not on)
        self.buttons["cancel"].setEnabled(on)
        self.progress.setValue(0)

    def _edited(self, *_a) -> None:
        if not self._filling:
            self.edited.emit()

    # ------------------------------------------------------------ 채우기와 읽기
    def fill(self, cue: str, usage: str, segs, layers, rules) -> None:
        """segs: (이름, 시작, 끝, 반복), layers: (트랙 ID, 트랙 이름, 층), rules: (source, target, sync, fade, via)."""
        self._filling = True
        try:
            rows = [t.currentRow() for t in (self.segs, self.layers, self.rules)]
            self.cue.setText(cue)
            self.usage.setCurrentIndex(USAGES.index(usage))
            self.segs.setRowCount(len(segs))
            for r, (name, a, b, loop) in enumerate(segs):
                for c, x in enumerate((name, a, b)):
                    self.segs.setItem(r, c, QTableWidgetItem(x))
                it = QTableWidgetItem()
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if loop else Qt.Unchecked)
                self.segs.setItem(r, 3, it)
            self.layers.setRowCount(len(layers))
            for r, (tid, name, layer) in enumerate(layers):
                it = QTableWidgetItem(name)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                it.setData(Qt.UserRole, tid)
                self.layers.setItem(r, 0, it)
                self.layers.setItem(r, 1, QTableWidgetItem(layer))
            names = [s[0] for s in segs]
            self.rules.setRowCount(len(rules))
            for r, (src, dst, sync, fade, via) in enumerate(rules):
                self._combo(r, 0, [(n, n) for n in names], src)
                self._combo(r, 1, [(n, n) for n in names], dst)
                self._combo(r, 2, [(tr(f"game.sync.{s}"), s) for s in SYNCS], sync)
                sp = QSpinBox(maximum=10000, singleStep=50, suffix=tr("game.ms"))
                sp.setKeyboardTracking(False)
                sp.setValue(fade)
                sp.setAccessibleName(tr("game.col.fade"))
                sp.valueChanged.connect(self._edited)
                self.rules.setCellWidget(r, 3, sp)
                self._combo(r, 4, [(tr("game.via.none"), None), *((n, n) for n in names)], via)
            for t, r in zip((self.segs, self.layers, self.rules), rows):
                if t.rowCount():
                    t.setCurrentCell(min(max(r, 0), t.rowCount() - 1), 0)
        finally:
            self._filling = False

    def _combo(self, r: int, c: int, items, value) -> None:
        w = QComboBox()
        for text, data in items:
            w.addItem(text, data)
        w.setCurrentIndex(max(0, w.findData(value)) if value is not None else 0)
        w.setAccessibleName(self.rules.horizontalHeaderItem(c).text())
        w.currentIndexChanged.connect(self._edited)
        self.rules.setCellWidget(r, c, w)

    def segment_rows(self) -> list[tuple[str, str, str, bool]]:
        t = self.segs
        return [(*(t.item(r, c).text().strip() for c in range(3)), t.item(r, 3).checkState() == Qt.Checked) for r in range(t.rowCount())]

    def layer_rows(self) -> list[tuple[str, str]]:
        t = self.layers
        return [(t.item(r, 0).data(Qt.UserRole), t.item(r, 1).text().strip()) for r in range(t.rowCount())]

    def rule_rows(self) -> list[tuple]:
        t = self.rules
        return [tuple(t.cellWidget(r, c).value() if c == 3 else t.cellWidget(r, c).currentData() for c in range(5)) for r in range(t.rowCount())]

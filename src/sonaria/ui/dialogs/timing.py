"""템포·박자·조성이 바뀌는 지점 편집(STEP 4 4-04).

박자 지점은 마디 번호로, 템포와 조성 지점은 마디:박:tick으로 적는다. 박자를 고치면 뒤 박자 지점은 마디 번호를 지키며 옮기고,
고치지 않은 템포·조성 지점은 tick을 지킨다(음표도 tick을 지킨다).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ...core.strings import tr
from ...model.entities import Timing
from ...model.timebase import (BPM_MAX, BPM_MIN, DENOMINATORS, MODES, TONICS, KeyPoint, MeterMap, MeterPoint, TempoPoint, TimeMapError, format_bbt)
from .simple import mode_label

KINDS = ("tempo", "meter", "key")


def meter_points(rows: list[tuple[int, int, int]]) -> tuple[MeterPoint, ...]:
    """(마디 번호, 분자, 분모) 목록 → 박자 지점. 마디 번호는 1부터 커져야 한다."""
    out: list[MeterPoint] = []
    tick, last = 0, None
    for bar, n, d in rows:
        if last is None:
            if bar != 1:
                raise TimeMapError("error.time.first_not_zero", map="meter")
        elif bar <= last[0]:
            raise TimeMapError("error.timing.order", position=bar)
        else:
            tick += (bar - last[0]) * last[1] * 3840 // last[2]
        out.append(MeterPoint(tick=tick, numerator=n, denominator=d))
        last = (bar, n, d)
    if not out:
        raise TimeMapError("error.time.empty_map", map="meter")
    return tuple(out)


def parse_position(text: str, meter: MeterMap) -> int:
    """'마디', '마디:박', '마디:박:tick'."""
    try:
        parts = [int(x) for x in text.strip().split(":")]
    except ValueError:
        parts = []
    if not 1 <= len(parts) <= 3:
        raise TimeMapError("error.timing.position", position=text.strip())
    return meter.bbt_to_tick(*(parts + [1, 0][len(parts) - 1:]))


class TimingDialog(QDialog):
    def __init__(self, timing: Timing, at_tick: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("timing.title"))
        self.resize(480, 380)
        self.timing, self.at_tick = timing, at_tick
        self.map = MeterMap(list(timing.meter))
        self.result_timing: Timing | None = None
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs)
        self.tables: dict[str, QTableWidget] = {}
        for kind in KINDS:
            page = QWidget()
            pv = QVBoxLayout(page)
            pv.addWidget(QLabel(tr(f"timing.hint.{kind}")))
            t = self.tables[kind] = QTableWidget(0, 3 if kind != "tempo" else 2)
            t.setHorizontalHeaderLabels([tr(f"timing.col.{c}") for c in {"tempo": ("position", "bpm"), "meter": ("bar", "beats", "unit"),
                                                                        "key": ("position", "tonic", "mode")}[kind]])
            t.setAccessibleName(tr(f"timing.tab.{kind}"))
            t.setSelectionBehavior(QTableWidget.SelectRows)
            t.horizontalHeader().setStretchLastSection(True)
            pv.addWidget(t)
            row = QHBoxLayout()
            for key, slot in (("add", self.add_here), ("remove", self.remove)):
                b = QPushButton(tr(f"timing.{key}"))
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, k=kind, f=slot: f(k))
                row.addWidget(b)
            row.addStretch(1)
            pv.addLayout(row)
            self.tabs.addTab(page, tr(f"timing.tab.{kind}"))
        for p in timing.tempo:
            self._row("tempo", p.tick, p.bpm)
        for p in timing.meter:
            self._row("meter", p.tick, p.numerator, p.denominator)
        for p in timing.key:
            self._row("key", p.tick, p.tonic, p.mode)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        v.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _row(self, kind: str, tick: int, *vals) -> int:
        t = self.tables[kind]
        r = next((i for i in range(t.rowCount()) if t.item(i, 0).data(Qt.UserRole)[0] > tick), t.rowCount())
        t.insertRow(r)
        text = str(self.map.tick_to_bbt(tick)[0]) if kind == "meter" else format_bbt(self.map, tick)
        it = QTableWidgetItem(text)
        it.setData(Qt.UserRole, (tick, text))
        t.setItem(r, 0, it)
        if kind == "tempo":
            w = QDoubleSpinBox()
            w.setRange(BPM_MIN, BPM_MAX)
            w.setDecimals(3)
            w.setValue(vals[0])
            w.setProperty("original", vals[0])
            ws = [w]
        elif kind == "meter":
            a, b = QSpinBox(), QComboBox()
            a.setRange(1, 32)
            a.setValue(vals[0])
            for d in DENOMINATORS:
                b.addItem(str(d), d)
            b.setCurrentIndex(b.findData(vals[1]))
            ws = [a, b]
        else:
            a, b = QComboBox(), QComboBox()
            a.addItems(list(TONICS))
            a.setCurrentText(vals[0])
            for m in MODES:
                b.addItem(mode_label(m), m)
            b.setCurrentIndex(b.findData(vals[1]))
            ws = [a, b]
        for i, w in enumerate(ws):
            w.setAccessibleName(t.horizontalHeaderItem(i + 1).text())
            t.setCellWidget(r, i + 1, w)
        return r

    def add_here(self, kind: str) -> None:
        """재생 위치에 지점을 더한다(박자는 그 마디의 처음). 값은 그 자리의 값에서 시작한다."""
        tk = self.at_tick
        if kind == "meter":
            tk = self.map.bar_start_tick(self.map.tick_to_bbt(tk)[0])
        pts = getattr(self.timing, kind)
        p = [x for x in pts if x.tick <= tk][-1]
        vals = {"tempo": lambda: (p.bpm,), "meter": lambda: (p.numerator, p.denominator), "key": lambda: (p.tonic, p.mode)}[kind]()
        self.tables[kind].setCurrentCell(self._row(kind, tk, *vals), 0)

    def remove(self, kind: str) -> None:
        t = self.tables[kind]
        for r in sorted({i.row() for i in t.selectedIndexes()} or {t.currentRow()} - {-1}, reverse=True):
            if t.rowCount() > 1:
                t.removeRow(r)

    def values(self) -> Timing:
        """표의 내용. 잘못된 칸이 있으면 TimeMapError."""
        t = self.tables["meter"]
        rows = []
        for r in range(t.rowCount()):
            try:
                rows.append((int(t.item(r, 0).text()), t.cellWidget(r, 1).value(), t.cellWidget(r, 2).currentData()))
            except ValueError:
                raise TimeMapError("error.timing.position", position=t.item(r, 0).text()) from None
        rows.sort(key=lambda x: x[0])
        meter = meter_points(rows)
        mm = MeterMap(list(meter))

        def ticks(kind):
            tb = self.tables[kind]
            out = {}
            for r in range(tb.rowCount()):
                it = tb.item(r, 0)
                tick, text = it.data(Qt.UserRole)
                tk = tick if it.text() == text else parse_position(it.text(), mm)
                if tk in out:
                    raise TimeMapError("error.timing.order", position=it.text())
                out[tk] = r
            if 0 not in out:
                raise TimeMapError("error.time.first_not_zero", map=kind)
            return sorted(out.items())

        def bpm(w):
            o = w.property("original")          # 손대지 않은 값은 소수 셋째 자리로 깎지 않는다(MIDI에서 온 템포)
            return o if abs(w.value() - o) < 0.0006 else w.value()
        tb, kb = self.tables["tempo"], self.tables["key"]
        return self.timing.model_copy(update={
            "meter": meter, "tempo": tuple(TempoPoint(tick=k, bpm=bpm(tb.cellWidget(r, 1))) for k, r in ticks("tempo")),
            "key": tuple(KeyPoint(tick=k, tonic=kb.cellWidget(r, 1).currentText(), mode=kb.cellWidget(r, 2).currentData()) for k, r in ticks("key"))})

    def accept(self) -> None:
        try:
            self.result_timing = self.values()
        except TimeMapError as e:
            self.error.setText(tr(e.code, **e.params))
            return
        self.error.clear()
        super().accept()

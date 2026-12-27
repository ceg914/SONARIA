"""연주 표현 화면(STEP 5): 인스펙터의 주법·휴머나이즈·스트럼, 초보자 조절, 타임라인 아래의 자동화 레인."""
from __future__ import annotations

import random

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget

from ...audio.compile import switches_of
from ...commands.arrange import SetExpressions
from ...commands.express import HumanizeNotes, SetAutomation, StrumNotes, lane_of
from ...core.strings import tr
from ...model.articulation import ARTICULATIONS, support
from .timeline import HEADER_W, PX_PER_TICK


class ExpressionTools(QWidget):
    """고른 음의 주법과 흩기. 전문가 모드에서 보인다."""
    edit_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ids: list[str] = []
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        self.art = QComboBox()
        self.art.setMinimumWidth(40)
        self.art.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.art.setPlaceholderText(tr("inspector.mixed"))
        self.art.setAccessibleName(tr("express.articulation"))
        self.art.setToolTip(tr("express.tip.articulation"))
        self.art.activated.connect(lambda _i: self.edit_requested.emit(SetExpressions(self.ids, {"articulation": self.art.currentData()})))
        f.addRow(tr("express.articulation"), self.art)
        self.amount, self.seed, self.ms = QSpinBox(), QSpinBox(), QSpinBox()
        for w, key, hi, v, suffix in ((self.amount, "amount", 100, 50, " %"), (self.seed, "seed", 2**31 - 1, 1, ""), (self.ms, "strum_ms", 80, 15, " ms")):
            w.setRange(1 if w is self.amount else 0, hi)
            w.setValue(v)
            w.setSuffix(suffix)
            w.setMinimumWidth(40)
            w.setAccessibleName(tr(f"express.{key}"))
            w.setToolTip(tr(f"express.tip.{key}"))
            f.addRow(tr(f"express.{key}"), w)
        self.buttons = {}
        for row in (("humanize", "reseed"), ("strum_down", "strum_up")):
            box = QHBoxLayout()
            for key in row:
                b = self.buttons[key] = QPushButton(tr(f"express.{key}"))
                b.setMinimumWidth(20)
                b.setToolTip(tr(f"express.tip.{key}"))
                b.clicked.connect(lambda _=False, k=key: self._press(k))
                box.addWidget(b)
            f.addRow(box)

    def _press(self, key: str) -> None:
        if key == "reseed":
            self.seed.setValue(random.randrange(1, 100000))
        if key in ("humanize", "reseed"):
            cmd = HumanizeNotes(self.ids, self.seed.value(), self.amount.value() / 100)
        else:
            cmd = StrumNotes(self.ids, self.ms.value(), down=key == "strum_down")
        self.edit_requested.emit(cmd)

    def show_notes(self, doc, ids: list[str]) -> None:
        self.ids = ids
        sw = switches_of(doc, doc.clips[doc.notes[ids[0]].clip_id].track_id)
        ex = [doc.expressions.get(i) for i in ids]
        now = {e.articulation if e else None for e in ex}
        self.art.clear()
        self.art.addItem(tr("express.none"), None)
        for _k, name in sw:
            self.art.addItem(tr("express.from_source", name=name), name)
        for a in ARTICULATIONS:
            self.art.addItem(tr("express.item", name=tr(f"articulation.{a}"), how=tr(f"express.how.{support(a, sw)}")), a)
        for a in sorted(x for x in now if x and self.art.findData(x) < 0):
            self.art.addItem(tr("express.item", name=a, how=tr("express.how.none")), a)
        self.art.setCurrentIndex(self.art.findData(next(iter(now))) if len(now) == 1 else -1)
        seeds = {e.humanize_seed for e in ex if e and e.humanize_seed is not None}
        if len(seeds) == 1:
            self.seed.setValue(seeds.pop())


class SimpleTools(QWidget):
    """초보자 모드: 몇 개의 조절만 보인다. 전문가 모드와 같은 표현 값을 바꾸고, 손대기 전에는 아무것도 바꾸지 않는다."""
    edit_requested = Signal(object)
    RANGE = {"strength": (1, 127), "smooth": (30, 130), "natural": (0, 100)}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ids: list[str] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.sliders: dict[str, QSlider] = {}
        for key in ("strength", "smooth", "natural", "reverb", "space"):
            lay.addWidget(QLabel(tr(f"simple.{key}")))
            s = QSlider(Qt.Horizontal)
            s.setAccessibleName(tr(f"simple.{key}"))
            s.setToolTip(tr(f"simple.tip.{key}"))
            if key in self.RANGE:
                s.setRange(*self.RANGE[key])
                s.sliderReleased.connect(lambda k=key: self._apply(k))
                self.sliders[key] = s
            else:
                s.setEnabled(False)
            lay.addWidget(s)
            note = QLabel(tr(f"simple.tip.{key}"))
            note.setObjectName("muted")
            note.setWordWrap(True)
            lay.addWidget(note)

    def _apply(self, key: str) -> None:
        v = self.sliders[key].value()
        if key == "natural":
            cmd = HumanizeNotes(self.ids, 1, v / 100) if v else SetExpressions(self.ids, {"timing_offset_ms": 0.0, "humanize_seed": None})
        else:
            cmd = SetExpressions(self.ids, {"velocity": v} if key == "strength" else {"length_scale": v / 100})
        self.edit_requested.emit(cmd)

    def show_notes(self, doc, ids: list[str]) -> None:
        self.ids = ids
        n, e = doc.notes[ids[0]], doc.expressions.get(ids[0])
        self.sliders["strength"].setValue(e.velocity if e and e.velocity else n.velocity)
        self.sliders["smooth"].setValue(round((e.length_scale if e else 1.0) * 100))
        if not (e and e.humanize_seed is not None):
            self.sliders["natural"].setValue(0)


class AutomationStrip(QWidget):
    """고른 트랙의 음량·팬 자동화. 누르면 지점을 넣거나 잡아 끌고, 오른쪽 단추로 지운다. 놓을 때 한 번의 편집으로 기록한다."""
    edit_requested = Signal(object)
    GRID, NEAR, TOP = 240, 7, 5

    def __init__(self, scroll):
        super().__init__()
        self.scroll, self.canvas = scroll, scroll.canvas
        self.setFixedHeight(84)
        self.setAccessibleName(tr("panel.automation"))
        self.setToolTip(tr("automation.tip"))
        self.choose, self.shape = QComboBox(self), QComboBox(self)
        for w, items, y in ((self.choose, ("gain_db", "pan"), 4), (self.shape, ("linear", "step"), 32)):
            for k in items:
                w.addItem(tr(f"automation.{k}"), k)
            w.setAccessibleName(tr("panel.automation"))
            w.setGeometry(4, y, HEADER_W - 8, 24)
        self.choose.currentIndexChanged.connect(self.refresh)
        self.shape.activated.connect(lambda _i: self.points() and self._commit(self.points()))
        self.drag: dict[int, float] | None = None
        self._at = 0
        scroll.horizontalScrollBar().valueChanged.connect(self.update)

    def refresh(self) -> None:
        a = lane_of(self.canvas.doc, self.canvas.sel_track, self.choose.currentData()) if self.canvas.doc else None
        if a is not None:
            self.shape.setCurrentIndex(self.shape.findData(a.interpolation))
        self.update()

    def points(self) -> dict[int, float]:
        a = lane_of(self.canvas.doc, self.canvas.sel_track, self.choose.currentData()) if self.canvas.doc else None
        return {p.tick: p.value for p in a.points} if a is not None else {}

    def _x(self, tick: int) -> int:
        return self.canvas._x(tick) - self.scroll.horizontalScrollBar().value()

    def _tick(self, x: int) -> int:
        t = (x + self.scroll.horizontalScrollBar().value() - HEADER_W) / PX_PER_TICK
        return max(0, round(t / self.GRID) * self.GRID)

    def _span(self) -> tuple[float, float]:
        return (-1.0, 1.0) if self.choose.currentData() == "pan" else (-60.0, 12.0)      # 맨 아래는 -96 dB로 본다

    def _y(self, v: float) -> int:
        lo, hi = self._span()
        h = self.height() - 2 * self.TOP
        return self.TOP + round((hi - max(lo, min(hi, v))) / (hi - lo) * h)

    def _v(self, y: int) -> float:
        lo, hi = self._span()
        f = min(1.0, max(0.0, (y - self.TOP) / (self.height() - 2 * self.TOP)))
        v = hi - f * (hi - lo)
        if self.choose.currentData() == "pan":
            return 0.0 if abs(v) < 0.06 else round(v, 2)
        return -96.0 if f >= 1.0 else 0.0 if abs(v) < 1.0 else round(v, 1)

    def paintEvent(self, ev):
        p, pal = QPainter(self), self.canvas.palette_
        p.fillRect(self.rect(), pal.background)
        p.setPen(QPen(pal.border, 1, Qt.DashLine))
        p.drawLine(HEADER_W, self._y(0), self.width(), self._y(0))
        pts = sorted((self.drag if self.drag is not None else self.points()).items())
        if not pts:
            return
        p.setClipRect(HEADER_W, 0, self.width() - HEADER_W, self.height())
        p.setPen(QPen(pal.accent, 2))
        step = self.shape.currentData() == "step"
        xy = [(self._x(t), self._y(v)) for t, v in pts]
        p.drawLine(0, xy[0][1], xy[0][0], xy[0][1])
        for (x0, y0), (x1, y1) in zip(xy, [*xy[1:], (max(self.width(), xy[-1][0]), xy[-1][1])]):
            p.drawLine(x0, y0, x1, y0 if step else y1)
            if step:
                p.drawLine(x1, y0, x1, y1)
        for x, y in xy:
            p.fillRect(x - 3, y - 3, 7, 7, pal.accent)

    def mousePressEvent(self, ev):
        q = ev.position().toPoint()
        if self.canvas.doc is None or self.canvas.sel_track is None or q.x() < HEADER_W or ev.button() not in (Qt.LeftButton, Qt.RightButton):
            return
        pts = self.points()
        near = min(pts, key=lambda t: abs(self._x(t) - q.x()), default=None)
        hit = near is not None and abs(self._x(near) - q.x()) <= self.NEAR
        if ev.button() == Qt.RightButton:
            if hit:
                del pts[near]
                self._commit(pts)
            return
        self._at = near if hit else self._tick(q.x())
        self.drag = {**pts, self._at: self._v(q.y())}
        self.update()

    def mouseMoveEvent(self, ev):
        if self.drag is not None:
            q = ev.position().toPoint()
            self.drag.pop(self._at)
            others = self.points()
            t = self._tick(q.x())
            self._at = t if t not in others or t == self._at else self._at      # 다른 지점을 덮어쓰지 않는다
            self.drag[self._at] = self._v(q.y())
            self.update()

    def mouseReleaseEvent(self, ev):
        if self.drag is not None:
            pts, self.drag = self.drag, None
            if pts != self.points():
                self._commit(pts)
            self.update()

    def _commit(self, pts: dict[int, float]) -> None:
        self.edit_requested.emit(SetAutomation(self.canvas.sel_track, self.choose.currentData(), pts, self.shape.currentData() == "linear"))

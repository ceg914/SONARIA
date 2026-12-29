"""연주 표현 화면(STEP 5): 인스펙터의 주법·휴머나이즈·스트럼, 초보자 조절, 타임라인 아래의 자동화 레인."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget

from ...audio.compile import switches_of
from ...commands.arrange import SetExpressions
from ...commands.express import HumanizeNotes, SetAutomation, StrumNotes, lane_of
from ...core.strings import tr
from ...model.automation import effects_of, split_fx, targets, value_range
from ...model.effects_registry import EFFECT_REGISTRY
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
        self._targets: list = []
        for w, items, y in ((self.choose, (), 4), (self.shape, ("linear", "step"), 32)):
            for k in items:
                w.addItem(tr(f"automation.{k}"), k)
            w.setAccessibleName(tr("panel.automation"))
            w.setGeometry(4, y, HEADER_W - 8, 24)
        self._master, self._want = False, "gain_db"   # 마스터 레인을 직접 골랐는가, 마지막으로 고른 대상
        self.choose.currentIndexChanged.connect(self._chosen)
        self.shape.activated.connect(lambda _i: self.points() and self._commit(self.points()))
        self.drag: dict[int, float] | None = None
        self._at = 0
        scroll.horizontalScrollBar().valueChanged.connect(self.update)

    def refresh(self) -> None:
        self._fill()
        a = lane_of(self.canvas.doc, *self.target()) if self.canvas.doc else None
        if a is not None:
            self.shape.setCurrentIndex(self.shape.findData(a.interpolation))
        self.update()

    def _fill(self) -> None:
        """고른 트랙과 마스터에서 자동화할 수 있는 것. 지점이 있는 대상은 앞에 표시를 둔다."""
        doc, tid = self.canvas.doc, self.canvas.sel_track
        if doc is None:
            return
        tid = tid if tid in doc.tracks else None
        has = {(a.track_id, a.parameter) for a in doc.automation.values()}
        items = [((t, p), ("● " if (t, p) in has else "") + self._label(doc, t, p)) for t in ([tid] if tid else []) + [None] for p in targets(doc, t)]
        if items == self._targets:
            return
        cur = self.target()
        if not self._master:
            cur = (tid, self._want)          # 트랙을 고르지 않아 마스터만 보이던 동안에도 고른 대상을 기억한다
        self._targets = items
        self.choose.blockSignals(True)
        self.choose.clear()
        for k, (_, text) in enumerate(items):
            self.choose.addItem(text, k)
        keys = [k for k, _ in items]
        same = next((i for i, k in enumerate(keys) if k == cur), next((i for i, k in enumerate(keys) if k[1] == cur[1]), 0))
        self.choose.setCurrentIndex(same)
        self.choose.blockSignals(False)

    def _chosen(self, _i: int) -> None:
        t, self._want = self.target()
        self._master = t is None
        self.refresh()

    @staticmethod
    def _label(doc, t: str | None, p: str) -> str:
        if p == "gain_db" and t is None:
            return tr("automation.master")
        if p in ("gain_db", "pan"):
            return tr(f"automation.{p}")
        if p.startswith("send:"):
            return tr("automation.send", name=doc.tracks[p[5:]].name)
        inst, name = split_fx(p)
        fx = next(f for f in effects_of(doc, t) if f.instance_id == inst)
        text = tr("automation.fx", fx=tr(EFFECT_REGISTRY[fx.type_id].label_key), param=tr(f"effect.param.{name}"))
        return text if t is not None else f"{tr('automation.on_master')} · {text}"

    def target(self) -> tuple[str | None, str]:
        i = self.choose.currentIndex()
        return self._targets[i][0] if 0 <= i < len(self._targets) else (self.canvas.sel_track, "gain_db")

    def points(self) -> dict[int, float]:
        a = lane_of(self.canvas.doc, *self.target()) if self.canvas.doc else None
        return {p.tick: p.value for p in a.points} if a is not None else {}

    def _x(self, tick: int) -> int:
        return self.canvas._x(tick) - self.scroll.horizontalScrollBar().value()

    def _tick(self, x: int) -> int:
        t = (x + self.scroll.horizontalScrollBar().value() - HEADER_W) / PX_PER_TICK
        return max(0, round(t / self.GRID) * self.GRID)

    def _span(self) -> tuple[float, float]:
        t, p = self.target()
        if self._fader(p):
            return -60.0, 12.0      # 맨 아래는 -96 dB로 본다
        return (self.canvas.doc and value_range(self.canvas.doc, t, p)) or (0.0, 1.0)

    @staticmethod
    def _fader(p: str) -> bool:
        return p == "gain_db" or p.startswith("send:")

    def _y(self, v: float) -> int:
        lo, hi = self._span()
        h = self.height() - 2 * self.TOP
        v = max(lo, min(hi, v))
        if self.target()[1].endswith("_hz"):      # 주파수는 로그 눈금
            lo, hi, v = math.log(lo), math.log(hi), math.log(v)
        return self.TOP + round((hi - v) / (hi - lo) * h)

    def _v(self, y: int) -> float:
        lo, hi = self._span()
        f = min(1.0, max(0.0, (y - self.TOP) / (self.height() - 2 * self.TOP)))
        v = hi - f * (hi - lo)
        t, p = self.target()
        if p == "pan":
            return 0.0 if abs(v) < 0.06 else round(v, 2)
        if not self._fader(p):
            if p.endswith("_hz"):
                v = math.exp(math.log(hi) - f * (math.log(hi) - math.log(lo)))
            return max(lo, min(hi, float(f"{v:.3g}")))
        if t is None and f >= 1.0:
            return -24.0            # 마스터 음량의 아래 끝
        if t is None:
            v = max(-24.0, v)
        return -96.0 if f >= 1.0 else 0.0 if abs(v) < 1.0 else round(v, 1)

    def paintEvent(self, ev):
        p, pal = QPainter(self), self.canvas.palette_
        p.fillRect(self.rect(), pal.background)
        p.setPen(QPen(pal.border, 1, Qt.DashLine))
        if self._span()[0] <= 0 <= self._span()[1]:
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
        if self.canvas.doc is None or (self.canvas.sel_track is None and self.target()[0] is not None) or q.x() < HEADER_W or ev.button() not in (Qt.LeftButton, Qt.RightButton):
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
        self.edit_requested.emit(SetAutomation(*self.target(), pts, self.shape.currentData() == "linear"))

"""벨로시티 레인: 피아노 롤 아래에서 음의 세기를 막대로 보이고, 끌어서 고친다(STEP 4 4-05).

오른쪽 위 목록에서 CC나 피치 벤드를 고르면 그 값을 그린다(STEP 5). 왼쪽 단추로 그리고 오른쪽 단추로 지운다.
피아노 롤의 가로 위치와 배율을 그대로 따른다. 음을 골라 두면 고른 음만 바뀐다. 놓을 때 한 번의 편집으로 기록한다.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QWidget

from ...audio.compile import CONTROL_REST
from ...commands.arrange import SetControl
from ...core.strings import tr

NEAR = 6   # 막대에서 이만큼(px) 안을 잡는다
TOP = 4
TARGETS = ("cc1", "cc11", "cc64", "bend")


class VelocityLane(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel, self.canvas = panel, panel.canvas
        self.setFixedHeight(72)
        self.setAccessibleName(tr("panel.velocity_lane"))
        self.setToolTip(tr("velocity.tip"))
        self.pending: dict[str, int] = {}
        self._last: tuple[int, int] | None = None
        self.target: str | None = None              # None이면 벨로시티
        self.points: dict[int, int] | None = None   # 끄는 동안의 레인
        self._erase = False
        self.choose = QComboBox(self)
        self.choose.setAccessibleName(tr("lane.choose"))
        self.choose.addItem(tr("editor.velocity"), None)
        for t in TARGETS:
            self.choose.addItem(tr(f"lane.{t}"), t)
        self.choose.currentIndexChanged.connect(self._chosen)
        self.canvas.view_changed.connect(self._list_lanes)
        panel.horizontalScrollBar().valueChanged.connect(self.update)
        self.canvas.view_changed.connect(self.update)
        self.canvas.selection_changed.connect(self.update)

    # ---- CC·벤드
    def resizeEvent(self, ev):
        self.choose.setGeometry(max(0, self.width() - 154), 2, 150, 24)
        super().resizeEvent(ev)

    def _chosen(self, _i: int) -> None:
        self.target = self.choose.currentData()
        self.setToolTip(tr("lane.tip") if self.target else tr("velocity.tip"))
        self.update()

    def _list_lanes(self) -> None:
        """클립에 다른 CC 레인이 있으면 목록에 더한다."""
        c = self.canvas.clip()
        for x in c.controls if c is not None else ():
            if self.choose.findData(x.target) < 0:
                self.choose.addItem(x.target.upper(), x.target)

    def lane_points(self) -> dict[int, int]:
        c = self.canvas.clip()
        x = next((x for x in c.controls if x.target == self.target), None) if c is not None else None
        return {p.tick: p.value for p in x.points} if x is not None else {}

    def _span(self) -> tuple[int, int]:
        return (-8192, 8191) if self.target == "bend" else (0, 127)

    def _cy(self, v: int) -> int:
        lo, hi = self._span()
        h = self.height() - TOP - 2
        return TOP + h - round((v - lo) / (hi - lo) * h)

    def _cv(self, y: int) -> int:
        lo, hi = self._span()
        h = self.height() - TOP - 2
        v = max(lo, min(hi, round(lo + (TOP + h - y) / h * (hi - lo))))
        return 0 if self.target == "bend" and abs(v) < 500 else v      # 가운데 근처는 0에 붙인다

    def _draw(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """x0에서 x1까지 끈 자리의 지점을 새 값으로 바꾼다. 지점 간격은 스냅의 1/4이다."""
        c, off = self.canvas.clip(), self.panel.horizontalScrollBar().value()
        g = max(30, self.canvas.snap // 4)
        if x1 < x0:
            x0, y0, x1, y1 = x1, y1, x0, y0
        a = self.canvas._tick_at(x0 + off) // g * g
        b = min(self.canvas._tick_at(x1 + off) // g * g, (c.length_tick - 1) // g * g)
        for t in [t for t in self.points if a <= t < b + g]:
            del self.points[t]
        if not self._erase:
            for t in range(a, b + 1, g):
                self.points[t] = self._cv(round(y0 + (y1 - y0) * ((t - a) / (b - a) if b > a else 1)))
        self.update()

    def _paint_control(self, p, pal, c, base) -> None:
        off, w = self.panel.horizontalScrollBar().value(), self.width()
        ps = sorted((self.points if self.points is not None else self.lane_points()).items())
        rest = CONTROL_REST.get(self.target)
        if rest is not None:
            p.setPen(QPen(pal.border, 1, Qt.DashLine))
            p.drawLine(0, self._cy(rest), w, self._cy(rest))
        p.setPen(QPen(base, 2))
        for i, (t, v) in enumerate(ps):
            x0 = self.canvas._x(t) - off
            x1 = self.canvas._x(ps[i + 1][0] if i + 1 < len(ps) else c.length_tick) - off
            if x1 < 0 or x0 > w:
                continue
            p.drawLine(x0, self._cy(v), x1, self._cy(v))
            if i + 1 < len(ps):
                p.drawLine(x1, self._cy(v), x1, self._cy(ps[i + 1][1]))

    def _x(self, n) -> int:
        return self.canvas._x(n.start_tick) - self.panel.horizontalScrollBar().value()

    def _between(self, x0: int, x1: int):
        """화면 x0~x1에서 시작하는 음."""
        c = self.canvas.clip()
        if c is None:
            return []
        off = self.panel.horizontalScrollBar().value()
        starts, ordered, _ = self.canvas._notes_by_start(c)
        a, b = self.canvas._tick_at(x0 + off), self.canvas._tick_at(x1 + off + 1)
        return ordered[bisect_left(starts, a):bisect_right(starts, b)]

    def _value(self, y: int) -> int:
        h = self.height() - TOP
        return max(1, min(127, round((h - (y - TOP)) / h * 127)))

    def paintEvent(self, ev):
        p = QPainter(self)
        pal = self.canvas.palette_
        p.fillRect(self.rect(), pal.background)
        c = self.canvas.clip()
        if c is None:
            return
        track = self.canvas.doc.tracks[c.track_id]
        base = QColor(track.color) if track.color else pal.track.get(track.category, pal.accent)
        if self.target is not None:
            return self._paint_control(p, pal, c, base)
        h, sel = self.height() - TOP, self.canvas.selected
        for picked in (False, True):                 # 고른 음을 위에 그린다
            p.setPen(QPen(pal.selection_border if picked else base, 3))
            for n in self._between(ev.rect().left() - 4, ev.rect().right() + 4):
                if (n.id in sel) == picked:
                    x, v = self._x(n), self.pending.get(n.id, n.velocity)
                    p.drawLine(x, self.height(), x, TOP + h - round(v / 127 * h))

    # ---- 입력
    def _touch(self, x0: int, y0: int, x1: int, y1: int) -> None:
        sel = self.canvas.selected
        lo, hi = min(x0, x1) - NEAR, max(x0, x1) + NEAR
        for n in self._between(lo, hi):
            if sel and n.id not in sel:
                continue
            x = max(min(x0, x1), min(max(x0, x1), self._x(n)))
            y = y1 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)   # 빨리 끌어도 사이의 음을 빠뜨리지 않는다
            self.pending[n.id] = self._value(y)
        self.update()

    def mousePressEvent(self, ev):
        if self.target is not None and self.canvas.clip() is not None and ev.button() in (Qt.LeftButton, Qt.RightButton):
            q = ev.position().toPoint()
            self.points, self._last, self._erase = self.lane_points(), (q.x(), q.y()), ev.button() == Qt.RightButton
            return self._draw(q.x(), q.y(), q.x(), q.y())
        if ev.button() == Qt.LeftButton:
            q = ev.position().toPoint()
            self.pending, self._last = {}, (q.x(), q.y())
            self._touch(q.x(), q.y(), q.x(), q.y())

    def mouseMoveEvent(self, ev):
        if self._last is not None:
            q = ev.position().toPoint()
            (self._draw if self.points is not None else self._touch)(*self._last, q.x(), q.y())
            self._last = (q.x(), q.y())

    def mouseReleaseEvent(self, ev):
        if self.points is not None:
            pts, self.points, self._last = self.points, None, None
            keep, prev = {}, None
            for t, v in sorted(pts.items()):          # 앞과 같은 값은 소리가 같으므로 남기지 않는다
                if v != prev:
                    keep[t] = prev = v
            if keep != self.lane_points():
                self.canvas.edit_requested.emit("command", SetControl(self.canvas.clip_id, self.target, keep))
            return self.update()
        vals, self.pending, self._last = self.pending, {}, None
        if vals:
            self.canvas.edit_requested.emit("velocities", vals)
        self.update()

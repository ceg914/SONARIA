"""벨로시티 레인: 피아노 롤 아래에서 음의 세기를 막대로 보이고, 끌어서 고친다(STEP 4 4-05).

피아노 롤의 가로 위치와 배율을 그대로 따른다. 음을 골라 두면 고른 음만 바뀐다. 놓을 때 한 번의 편집으로 기록한다.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...core.strings import tr

NEAR = 6   # 막대에서 이만큼(px) 안을 잡는다
TOP = 4


class VelocityLane(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel, self.canvas = panel, panel.canvas
        self.setFixedHeight(72)
        self.setAccessibleName(tr("panel.velocity_lane"))
        self.setToolTip(tr("velocity.tip"))
        self.pending: dict[str, int] = {}
        self._last: tuple[int, int] | None = None
        panel.horizontalScrollBar().valueChanged.connect(self.update)
        self.canvas.view_changed.connect(self.update)
        self.canvas.selection_changed.connect(self.update)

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
        if ev.button() == Qt.LeftButton:
            q = ev.position().toPoint()
            self.pending, self._last = {}, (q.x(), q.y())
            self._touch(q.x(), q.y(), q.x(), q.y())

    def mouseMoveEvent(self, ev):
        if self._last is not None:
            q = ev.position().toPoint()
            self._touch(*self._last, q.x(), q.y())
            self._last = (q.x(), q.y())

    def mouseReleaseEvent(self, ev):
        vals, self.pending, self._last = self.pending, {}, None
        if vals:
            self.canvas.edit_requested.emit("velocities", vals)
        self.update()

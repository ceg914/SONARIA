"""드럼 스텝 화면과 타브·프렛보드 화면(STEP 4 4-07).

둘 다 피아노 롤이 보고 있는 클립과 선택을 그대로 쓰는 다른 그림이다. 편집은 피아노 롤의 신호로 보내 같은 명령·실행 취소를 탄다.
스텝 크기는 피아노 롤의 스냅이다.
"""
from __future__ import annotations

import time
from bisect import bisect_left, bisect_right

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget

from ...commands.arrange import SetVelocities
from ...commands.drums import ACCENT, GHOST, GM_DRUMS, NORMAL, SetSwing, hit, infer_swing, make_steps, rows_for, step_of, swing_shift
from ...commands.edits import AddNotes
from ...commands.frets import MAX_FRET, TUNINGS, AddFretNote, MoveToFret, SetStrings, SetTuning, fret_on, layout, parse_tuning, tuning_of
from ...core.strings import tr
from ...model.entities import Note, new_id

INLAYS = {3, 5, 7, 9, 15, 17, 19, 21}


def _name(p: int) -> str:
    from .piano_roll import pitch_name
    return pitch_name(p)


def drum_name(p: int) -> str:
    return tr(f"drum.{p}") if p in GM_DRUMS else _name(p)


class TimeView(QAbstractScrollArea):
    """가로가 시간인 줄 화면. 왼쪽 이름 칸은 가로로 넘겨도 제자리에 있다."""
    LABEL_W, ROW_H, HEAD_H, PX = 100, 22, 16, 0.1

    def __init__(self, roll):
        super().__init__()
        self.roll, self.px, self.dirty = roll, self.PX, True
        self.setFocusPolicy(Qt.StrongFocus)
        roll.view_changed.connect(self.invalidate)
        roll.selection_changed.connect(lambda _ids: self.isVisible() and self.viewport().update())

    # ---- 자료
    def rebuild(self) -> None:
        raise NotImplementedError

    def row_count(self) -> int:
        raise NotImplementedError

    def invalidate(self) -> None:
        self.dirty = True
        if self.isVisible():
            self.sync()

    def sync(self) -> None:
        """보이는 동안에만 다시 읽는다."""
        if self.dirty:
            self.dirty = False
            if self.roll.clip() is not None:
                self.rebuild()
            self._ranges()
        self.viewport().update()

    def _ranges(self) -> None:
        c, vp = self.roll.clip(), self.viewport()
        w = int(c.length_tick * self.px) if c is not None else 0
        h = self.row_count() * self.ROW_H if c is not None else 0
        for sb, size, page in ((self.horizontalScrollBar(), w + 40, vp.width() - self.LABEL_W), (self.verticalScrollBar(), h, vp.height() - self.HEAD_H)):
            sb.setPageStep(max(1, page))
            sb.setSingleStep(self.ROW_H)
            sb.setRange(0, max(0, size - page))

    def zoom(self, factor: float) -> None:
        sb = self.horizontalScrollBar()
        tick = sb.value() / self.px
        self.px = min(0.8, max(0.02, self.px * factor))
        self._ranges()
        sb.setValue(int(tick * self.px))
        self.viewport().update()

    # ---- 좌표
    def x(self, tick: int) -> int:
        return self.LABEL_W + int(tick * self.px) - self.horizontalScrollBar().value()

    def tick(self, x: int) -> int:
        return max(0, int((x - self.LABEL_W + self.horizontalScrollBar().value()) / self.px))

    def y(self, row: int) -> int:
        return self.HEAD_H + row * self.ROW_H - self.verticalScrollBar().value()

    def row(self, y: int) -> int:
        return (y - self.HEAD_H + self.verticalScrollBar().value()) // self.ROW_H

    def show_tick(self, tick: int) -> None:
        sb, w = self.horizontalScrollBar(), self.viewport().width() - self.LABEL_W
        x = int(tick * self.px)
        if not sb.value() <= x < sb.value() + w - 30:
            sb.setValue(x - w // 3)

    # ---- 사건
    def showEvent(self, ev):
        super().showEvent(ev)
        self.sync()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._ranges()

    def focusInEvent(self, ev):
        self.viewport().update()
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self.viewport().update()
        super().focusOutEvent(ev)

    def wheelEvent(self, ev):
        if ev.modifiers() & Qt.ControlModifier:
            self.zoom(1.25 if ev.angleDelta().y() > 0 else 0.8)
            ev.accept()
        else:
            super().wheelEvent(ev)

    # ---- 그리기
    def begin(self) -> tuple[QPainter, object, object]:
        p, pal = QPainter(self.viewport()), self.roll.palette_
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.fillRect(self.viewport().rect(), pal.panel)
        c = self.roll.clip()
        if c is None:
            p.setPen(pal.text)
            p.drawText(self.viewport().rect().adjusted(12, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, tr("pianoroll.no_clip"))
        return p, pal, c

    def track_color(self, c) -> QColor:
        t = self.roll.doc.tracks[c.track_id]
        return QColor(t.color) if t.color else self.roll.palette_.track.get(t.category, self.roll.palette_.accent)

    def bar_lines(self, p, pal, c, bottom: int) -> None:
        """마디와 박 선, 마디 번호."""
        meter, w = self.roll.doc.meter_map, self.viewport().width()
        bar = meter.tick_to_bbt(c.start_tick + self.tick(self.LABEL_W))[0]
        while True:
            a = meter.bar_start_tick(bar) - c.start_tick
            if a >= c.length_tick or self.x(a) > w:
                break
            mp = meter.at(a + c.start_tick)
            tpb = meter.ticks_per_beat(mp)
            for k in range(mp.numerator):
                x = self.x(a + k * tpb)
                if x >= self.LABEL_W and a + k * tpb < c.length_tick:
                    p.setPen(QPen(pal.text if k == 0 else pal.border, 1))
                    p.drawLine(x, 0 if k == 0 else self.HEAD_H, x, bottom)
                    if k == 0:
                        p.drawText(QRect(x + 3, 0, 60, self.HEAD_H), Qt.AlignVCenter | Qt.AlignLeft, str(bar))
            bar += 1

    def finish(self, p, pal) -> None:
        if self.hasFocus():
            p.setPen(QPen(pal.focus_ring, 2))
            p.drawRect(self.viewport().rect().adjusted(1, 1, -2, -2))
        p.end()

    def send(self, cmd) -> None:
        self.roll.edit_requested.emit("command", cmd)

    def select(self, ids) -> None:
        self.roll.selected = set(ids)
        self.roll.selection_changed.emit(sorted(ids))
        self.roll.update()

    def velocity_keys(self, ev, ids) -> bool:
        if ids and ev.modifiers() & Qt.ControlModifier and ev.key() in (Qt.Key_Up, Qt.Key_Down):
            self.roll.edit_requested.emit("velocity", (sorted(ids), 5 if ev.key() == Qt.Key_Up else -5))
            return True
        return False


# ---------------------------------------------------------------- 드럼
class DrumGrid(TimeView):
    def __init__(self, roll):
        super().__init__(roll)
        self.setAccessibleName(tr("panel.drums"))
        self.viewport().setToolTip(tr("drums.tip"))
        self.rows, self.steps, self.cells = [], [], {}
        self.swing, self.velocity = 0.0, NORMAL
        self.cursor = (0, 0)                     # (행, 스텝)
        self.on_swing = lambda v: None
        self._seen = None
        self._paint: dict | None = None          # 끌어서 넣기: {"pitch", "steps"}
        self._vel: dict | None = None            # 끌어서 세기: {"ids", "y", "v0", "v"}

    def row_count(self):
        return len(self.rows)

    def rebuild(self):
        c, doc, grid = self.roll.clip(), self.roll.doc, self.roll.snap
        notes = self.roll._notes_by_start(c)[1]
        plain = make_steps(doc, c, grid)
        found = infer_swing(notes, plain, grid)
        odd = any(plain[k].index % 2 for k in {max(0, bisect_left(plain, n.start_tick + 1, key=lambda s: s.tick) - 1) for n in notes}) if plain else False
        if self._seen != (c.id, grid) or (odd and swing_shift(grid, found) != swing_shift(grid, self.swing)):
            self.swing = found                   # 처음 볼 때와, 실행 취소 등으로 음이 놓인 자리가 달라졌을 때
        self._seen = (c.id, grid)
        self.steps = make_steps(doc, c, grid, self.swing)
        self.rows = rows_for(notes)
        at = {p: r for r, p in enumerate(self.rows)}
        self.cells = {}
        for n in notes if self.steps else ():
            self.cells.setdefault((at[n.pitch], step_of(self.steps, n.start_tick)), []).append(n)
        self.cursor = (min(self.cursor[0], len(self.rows) - 1), max(0, min(self.cursor[1], len(self.steps) - 1)))
        self.on_swing(self.swing)

    def cell_at(self, pos: QPoint) -> tuple[int, int] | None:
        r, t = self.row(pos.y()), self.tick(pos.x())
        if self.roll.clip() is None or not self.steps or pos.x() < self.LABEL_W or pos.y() < self.HEAD_H or not 0 <= r < len(self.rows):
            return None
        k = bisect_right(self.steps, t, key=lambda s: s.plain) - 1
        return (r, k) if k >= 0 and t < self.steps[k].plain + self.roll.snap else None

    def paintEvent(self, ev):
        p, pal, c = self.begin()
        if c is None:
            return self.finish(p, pal)
        vw, bottom, g = self.viewport().width(), min(self.viewport().height(), self.y(len(self.rows))), self.roll.snap
        lo = max(0, bisect_right(self.steps, self.tick(self.LABEL_W), key=lambda s: s.plain) - 1)
        hi = bisect_right(self.steps, self.tick(vw), key=lambda s: s.plain)
        cw = max(3, int(g * self.px))
        base, sel = self.track_color(c), self.roll.selected
        for r, pitch in enumerate(self.rows):
            y = self.y(r)
            if y + self.ROW_H < self.HEAD_H or y > bottom:
                continue
            for k in range(lo, hi):
                s = self.steps[k]
                box = QRect(self.x(s.plain) + 1, y + 1, cw - 2, self.ROW_H - 2)
                if s.beat:                       # 박의 첫 스텝은 바탕을 달리한다
                    p.fillRect(box, pal.background)
                p.setPen(QPen(pal.border, 1))
                p.drawRect(box)
                for n in self.cells.get((r, k), ()):
                    v = self._vel["v"][n.id] if self._vel and n.id in self._vel["v"] else n.velocity
                    h = max(3, round(v / 127 * (self.ROW_H - 4)))
                    q = QRect(self.x(n.start_tick) + 2, y + self.ROW_H - 2 - h, max(3, min(cw - 4, cw - 4 - int(g * self.px / 3) if self.swing else cw - 4)), h)
                    p.fillRect(q, pal.selection_bg if n.id in sel else base)
                    p.setPen(QPen(pal.selection_border if n.id in sel else base.darker(150), 2 if v >= ACCENT else 1))   # 강한 타격은 테두리도 굵다
                    p.drawRect(q)
                if self._paint and self._paint["pitch"] == pitch and k in self._paint["steps"]:
                    p.setPen(QPen(pal.accent, 2, Qt.DashLine))
                    p.drawRect(box.adjusted(2, 2, -2, -2))
                if self.hasFocus() and self.cursor == (r, k):
                    p.setPen(QPen(pal.focus_ring, 2))
                    p.drawRect(box)
        self.bar_lines(p, pal, c, bottom)
        p.fillRect(QRect(0, 0, self.LABEL_W, self.viewport().height()), pal.panel)
        p.setPen(pal.text)
        for r, pitch in enumerate(self.rows):
            if self.y(r) >= self.HEAD_H - self.ROW_H // 2:
                p.drawText(QRect(6, self.y(r), self.LABEL_W - 10, self.ROW_H), Qt.AlignVCenter | Qt.AlignLeft,
                           p.fontMetrics().elidedText(drum_name(pitch), Qt.ElideRight, self.LABEL_W - 10))
        if self.roll.playhead is not None and c.start_tick <= self.roll.playhead <= c.start_tick + c.length_tick and self.x(self.roll.playhead - c.start_tick) >= self.LABEL_W:
            p.setPen(QPen(pal.accent, 2))
            p.drawLine(self.x(self.roll.playhead - c.start_tick), 0, self.x(self.roll.playhead - c.start_tick), bottom)
        self.finish(p, pal)

    # ---- 입력
    def add(self, pitch: int, ks) -> None:
        c = self.roll.clip()
        self.send(AddNotes([hit(c, pitch, self.steps[k], self.roll.snap, self.velocity) for k in sorted(ks)]))

    def toggle(self, cell) -> None:
        if (ns := self.cells.get(cell)):
            self.roll.edit_requested.emit("delete", sorted(n.id for n in ns))
        elif self.steps:
            self.add(self.rows[cell[0]], [cell[1]])
            self.roll.preview_requested.emit(self.rows[cell[0]], self.velocity)

    def mousePressEvent(self, ev):
        pos = ev.position().toPoint()
        if ev.button() != Qt.LeftButton or self.roll.clip() is None:
            return
        if pos.x() < self.LABEL_W:
            if 0 <= (r := self.row(pos.y())) < len(self.rows):
                self.roll.preview_requested.emit(self.rows[r], self.velocity)
            return
        cell = self.cell_at(pos)
        if cell is None:
            return
        self.cursor = cell
        if (ns := self.cells.get(cell)):
            self._vel = {"cell": cell, "y": pos.y(), "v0": {n.id: n.velocity for n in ns}, "v": {}}
        else:
            self._paint = {"pitch": self.rows[cell[0]], "row": cell[0], "steps": {cell[1]}, "last": cell[1]}
            self.roll.preview_requested.emit(self.rows[cell[0]], self.velocity)
        self.viewport().update()

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        if self._vel is not None:
            dy = self._vel["y"] - pos.y()
            if abs(dy) > 3 or self._vel["v"]:
                self._vel["v"] = {i: max(1, min(127, v + dy)) for i, v in self._vel["v0"].items()}
        elif self._paint is not None:
            cell = self.cell_at(QPoint(pos.x(), self.y(self._paint["row"]) + 1 if self.y(self._paint["row"]) + 1 >= self.HEAD_H else self.HEAD_H))
            if cell is not None:
                a, b = sorted((self._paint["last"], cell[1]))
                self._paint["steps"] |= {k for k in range(a, b + 1) if (self._paint["row"], k) not in self.cells}
                self._paint["last"] = cell[1]
        self.viewport().update()

    def mouseReleaseEvent(self, ev):
        vel, self._vel = self._vel, None
        paint, self._paint = self._paint, None
        if vel is not None:
            if vel["v"]:
                self.send(SetVelocities(vel["v"]))
            else:
                self.toggle(vel["cell"])
        elif paint is not None:
            self.add(paint["pitch"], paint["steps"])
        self.viewport().update()

    def keyPressEvent(self, ev):
        if self.roll.clip() is None or not self.steps:
            return super().keyPressEvent(ev)
        r, k = self.cursor
        ids = [n.id for n in self.cells.get(self.cursor, ())]
        key = ev.key()
        if self.velocity_keys(ev, ids):
            return
        if key in (Qt.Key_Left, Qt.Key_Right):
            k = max(0, min(len(self.steps) - 1, k + (1 if key == Qt.Key_Right else -1)))
        elif key in (Qt.Key_Up, Qt.Key_Down):
            r = max(0, min(len(self.rows) - 1, r + (1 if key == Qt.Key_Down else -1)))
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            return self.toggle(self.cursor)
        elif key in (Qt.Key_Delete, Qt.Key_Backspace):
            return self.roll.edit_requested.emit("delete", sorted(ids)) if ids else None
        else:
            return super().keyPressEvent(ev)
        self.cursor = (r, k)
        self.show_tick(self.steps[k].tick)
        self.viewport().update()

    def set_swing(self, value: float) -> None:
        c = self.roll.clip()
        if c is None or value == self.swing:
            return
        old, self.swing = self.swing, value
        cmd = SetSwing(c.id, self.roll.snap, old, value)
        if cmd.moves(self.roll.doc):             # 옮길 음이 없으면 편집으로 남기지 않는다
            self.send(cmd)
        self.invalidate()                        # 거절됐으면 음이 놓인 자리에서 스윙을 다시 읽는다


class DrumView(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.grid = DrumGrid(panel.canvas)
        self.strength, self.swing = QComboBox(), QSpinBox()
        for key, v in (("ghost", GHOST), ("normal", NORMAL), ("accent", ACCENT)):
            self.strength.addItem(tr(f"drums.{key}", velocity=v), v)
        self.strength.setCurrentIndex(1)
        self.strength.currentIndexChanged.connect(lambda _i: setattr(self.grid, "velocity", self.strength.currentData()))
        self.swing.setRange(0, 100)
        self.swing.setSuffix(" %")
        self.swing.setKeyboardTracking(False)
        self.swing.setToolTip(tr("drums.swing_tip"))
        self.swing.valueChanged.connect(lambda v: self.grid.set_swing(v / 100))
        self.grid.on_swing = self._show_swing
        _layout(self, [("drums.strength", self.strength), ("quantize.swing", self.swing)], self.grid)

    def _show_swing(self, v: float) -> None:
        self.swing.blockSignals(True)
        self.swing.setValue(round(v * 100))
        self.swing.blockSignals(False)

    def zoom(self, factor: float) -> None:
        self.grid.zoom(factor)


def _layout(host: QWidget, controls, *views, extra=()) -> None:
    v, h = QVBoxLayout(host), QHBoxLayout()
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)
    h.setContentsMargins(6, 2, 6, 2)
    h.setSpacing(8)
    for key, w in controls:
        w.setAccessibleName(tr(key))
        h.addWidget(QLabel(tr(key)))
        h.addWidget(w)
    for w in extra:
        h.addWidget(w)
    h.addStretch(1)
    v.addLayout(h)
    for i, w in enumerate(views):
        v.addWidget(w, 1 if i == 0 else 0)


# ---------------------------------------------------------------- 타브·프렛보드
class TabGrid(TimeView):
    LABEL_W, ROW_H = 52, 18

    def __init__(self, roll):
        super().__init__(roll)
        self.setAccessibleName(tr("panel.tab"))
        self.viewport().setToolTip(tr("frets.tip"))
        self.tuning: tuple[int, ...] = TUNINGS["guitar"]
        self.places: dict[str, tuple[int, int]] = {}
        self.cursor = (0, 1)                     # (클립 기준 tick, 현)
        self.on_change = lambda: None
        self._typed: tuple | None = None
        self._drag: dict | None = None

    def row_count(self):
        return len(self.tuning) + 1              # 마지막 줄은 놓을 현이 없는 음

    def rebuild(self):
        c, doc = self.roll.clip(), self.roll.doc
        self.tuning = tuning_of(doc, c.track_id)
        self.places = layout(doc, c.id)
        self.cursor = (min(self.cursor[0], c.length_tick - 1), min(self.cursor[1], len(self.tuning)))

    def sync(self):
        super().sync()
        self.on_change()

    def unplaced(self) -> int:
        c = self.roll.clip()
        return len(self.roll.doc.notes_by_clip.get(c.id, ())) - len(self.places) if c is not None else 0

    def note_at(self, tick: int, string: int):
        """그 시각에 시작해 그 현에 놓인 음."""
        c = self.roll.clip()
        starts, ordered, _ = self.roll._notes_by_start(c)
        return next((n for n in ordered[bisect_left(starts, tick):bisect_right(starts, tick)] if self.places.get(n.id, (0,))[0] == string), None)

    def sounding(self) -> dict[int, int]:
        """커서 시각에 울리는 음의 현 → 프렛."""
        c, t = self.roll.clip(), self.cursor[0]
        if c is None:
            return {}
        starts, ordered, longest = self.roll._notes_by_start(c)
        ns = ordered[bisect_left(starts, t - longest):bisect_right(starts, t)]
        return {self.places[n.id][0]: self.places[n.id][1] for n in ns if n.start_tick + n.length_tick > t and n.id in self.places}

    def _box(self, n, string: int | None) -> QRect:
        w = 20 if string is not None and self.places[n.id][1] > 9 else 14
        return QRect(self.x(n.start_tick), self.y((string or len(self.tuning) + 1) - 1) + 1, w, self.ROW_H - 2)

    def _hit(self, pos: QPoint):
        c = self.roll.clip()
        if c is None or pos.x() < self.LABEL_W:
            return None
        starts, ordered, _ = self.roll._notes_by_start(c)
        for n in reversed(ordered[bisect_left(starts, self.tick(pos.x() - 22)):bisect_right(starts, self.tick(pos.x() + 1))]):
            if self._box(n, self.places.get(n.id, (None,))[0]).contains(pos):
                return n
        return None

    def paintEvent(self, ev):
        p, pal, c = self.begin()
        if c is None:
            return self.finish(p, pal)
        k, vw = len(self.tuning), self.viewport().width()
        bottom = self.y(k)
        self.bar_lines(p, pal, c, bottom)
        p.setPen(QPen(pal.text, 1))
        for r in range(k):
            y = self.y(r) + self.ROW_H // 2
            p.drawLine(self.LABEL_W, y, min(vw, self.x(c.length_tick)), y)
        x = self.x(self.cursor[0])
        p.setPen(QPen(pal.accent, 1, Qt.DashLine))
        p.drawLine(x, self.HEAD_H, x, bottom)
        p.setPen(QPen(pal.accent, 2))
        p.drawRect(QRect(x - 1, self.y(self.cursor[1] - 1), max(16, int(self.roll.snap * self.px)), self.ROW_H - 1))
        starts, ordered, _ = self.roll._notes_by_start(c)
        for n in ordered[bisect_left(starts, self.tick(self.LABEL_W - 22)):bisect_right(starts, self.tick(vw))]:
            place, sel = self.places.get(n.id), n.id in self.roll.selected
            b = self._box(n, place[0] if place else None)
            p.fillRect(b, pal.selection_bg if sel else pal.panel)
            p.setPen(QPen(pal.selection_border if sel else pal.text, 1))
            p.drawText(b, Qt.AlignCenter, str(place[1]) if place else "×")
            e = self.roll.doc.expressions.get(n.id)
            if sel or (e is not None and e.string is not None):   # 직접 고른 현은 테두리로 표시한다
                p.drawRect(b)
        p.fillRect(QRect(0, 0, self.LABEL_W, self.viewport().height()), pal.panel)
        p.setPen(pal.text)
        for r in range(k):
            p.drawText(QRect(6, self.y(r), self.LABEL_W - 10, self.ROW_H), Qt.AlignVCenter | Qt.AlignLeft, f"{r + 1}  {_name(self.tuning[k - 1 - r])}")
        self.finish(p, pal)

    # ---- 편집
    def place(self, string: int, fret: int) -> None:
        """커서 자리의 그 현에 놓는다. 이미 음이 있으면 그 음의 프렛을 바꾼다."""
        c = self.roll.clip()
        if c is None or not 1 <= string <= len(self.tuning) or not 0 <= fret <= MAX_FRET:
            return
        pitch, t = self.tuning[len(self.tuning) - string] + fret, self.cursor[0]
        if pitch > 127:
            return
        n = self.note_at(t, string)
        self.cursor = (t, string)
        if n is not None:
            self.send(MoveToFret(n.id, string, fret))
        else:
            self.send(AddFretNote(Note(id=new_id(), clip_id=c.id, pitch=pitch, start_tick=t, length_tick=self.roll.snap, velocity=NORMAL), string))
        self.roll.preview_requested.emit(pitch, NORMAL)

    def shift_string(self, ids, d: int) -> None:
        """음높이는 두고 옆 현으로 옮긴다."""
        want = {i: self.places[i][0] + d for i in ids if i in self.places}
        if want and all(fret_on(self.roll.doc.notes[i].pitch, s, self.tuning) is not None for i, s in want.items()):
            self.send(SetStrings(want))

    def _move_cursor(self, tick: int, string: int) -> None:
        c = self.roll.clip()
        self.cursor = (max(0, min(tick, (c.length_tick - 1) // self.roll.snap * self.roll.snap)), max(1, min(string, len(self.tuning))))
        self._typed = None
        self.show_tick(self.cursor[0])
        n = self.note_at(*self.cursor)
        self.select([n.id] if n is not None else [])
        self.viewport().update()
        self.on_change()

    def mousePressEvent(self, ev):
        c, pos = self.roll.clip(), ev.position().toPoint()
        if c is None or ev.button() != Qt.LeftButton or pos.x() < self.LABEL_W:
            return
        n, r = self._hit(pos), self.row(pos.y())
        if n is None:
            if 0 <= r < len(self.tuning) and pos.y() >= self.HEAD_H and self.tick(pos.x()) < c.length_tick:
                self._move_cursor(self.tick(pos.x()) // self.roll.snap * self.roll.snap, r + 1)
            return
        if ev.modifiers() & Qt.ShiftModifier:
            self.select(self.roll.selected ^ {n.id})
        else:
            if n.id in self.places:
                self.cursor, self._typed = (n.start_tick, self.places[n.id][0]), None
            if n.id not in self.roll.selected:
                self.select([n.id])
        self._drag = {"row": r, "ids": sorted(self.roll.selected)}
        self.roll.preview_requested.emit(n.pitch, n.velocity)
        self.viewport().update()
        self.on_change()

    def mouseReleaseEvent(self, ev):
        d, self._drag = self._drag, None
        if d is not None and (dr := self.row(ev.position().toPoint().y()) - d["row"]):
            self.shift_string(d["ids"], dr)

    def keyPressEvent(self, ev):
        c, key = self.roll.clip(), ev.key()
        if c is None:
            return super().keyPressEvent(ev)
        t, s = self.cursor
        cur = self.note_at(t, s)
        ids = self.roll.selected or ({cur.id} if cur is not None else set())
        up = {Qt.Key_Up: -1, Qt.Key_Down: 1}.get(key)
        if self.velocity_keys(ev, ids):
            return
        if up and ev.modifiers() & Qt.AltModifier:
            self.shift_string(sorted(ids), up)
        elif up:
            self._move_cursor(t, s + up)
        elif key in (Qt.Key_Left, Qt.Key_Right):
            g = self.roll.snap
            self._move_cursor((t // g + 1) * g if key == Qt.Key_Right else -(-t // g) * g - g, s)
        elif Qt.Key_0 <= key <= Qt.Key_9 and not ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            v, now = key - Qt.Key_0, time.monotonic()
            if self._typed and self._typed[0] == self.cursor and now - self._typed[2] < 1.0 and self._typed[1] * 10 + v <= MAX_FRET and self._typed[1]:
                v += self._typed[1] * 10          # 1 다음 2를 이어 누르면 12프렛
            self.place(s, v)
            self._typed = (self.cursor, v, now)
        elif key in (Qt.Key_Delete, Qt.Key_Backspace):
            if ids:
                self.roll.edit_requested.emit("delete", sorted(ids))
        else:
            super().keyPressEvent(ev)


class Fretboard(QWidget):
    """지판. 누르면 커서 자리에 놓는다. 커서 시각에 울리는 음을 점으로 보인다."""
    LEFT = 52

    def __init__(self, tab: TabGrid):
        super().__init__()
        self.tab = tab
        self.setAccessibleName(tr("panel.fretboard"))
        self.setToolTip(tr("frets.board_tip"))
        self.setMinimumHeight(40)
        self.resync()

    def resync(self) -> None:
        self.setFixedHeight(len(self.tab.tuning) * 16 + 18)
        self.update()

    def fret_rect(self, string: int, fret: int) -> QRectF:
        w = (self.width() - self.LEFT - 6) / (MAX_FRET + 1)
        return QRectF(self.LEFT + fret * w, 2 + (string - 1) * 16, w, 16)

    def paintEvent(self, ev):
        p, pal, k = QPainter(self), self.tab.roll.palette_, len(self.tab.tuning)
        f = QFont(self.font())
        f.setPixelSize(10)
        p.setFont(f)
        p.fillRect(self.rect(), pal.background)
        on = self.tab.sounding()
        for fr in range(MAX_FRET + 1):
            r = self.fret_rect(1, fr)
            p.setPen(QPen(pal.text if fr == 0 else pal.border, 3 if fr == 0 else 1))
            p.drawLine(int(r.right()), 2, int(r.right()), 2 + k * 16)
            p.setPen(pal.text)
            mark = "••" if fr in (12, 24) else "•" if fr in INLAYS else ""
            p.drawText(QRectF(r.left(), 2 + k * 16, r.width(), 16), Qt.AlignCenter, str(fr) if mark or fr == 0 else "")
        for s in range(1, k + 1):
            r0 = self.fret_rect(s, 0)
            p.setPen(QPen(pal.border.lighter(140), 1))
            p.drawLine(self.LEFT, int(r0.center().y()), self.width() - 6, int(r0.center().y()))
            p.setPen(pal.text)
            p.drawText(QRectF(4, r0.top(), self.LEFT - 6, 16), Qt.AlignVCenter | Qt.AlignLeft, f"{s} {_name(self.tab.tuning[k - s])}")
            if s in on:
                r = self.fret_rect(s, on[s])
                p.fillRect(r.adjusted(2, 1, -2, -1), pal.selection_bg)
                p.setPen(QPen(pal.selection_border, 1))
                p.drawRect(r.adjusted(2, 1, -2, -1))
                p.drawText(r, Qt.AlignCenter, _name(self.tab.tuning[k - s] + on[s]))
        p.end()

    def mousePressEvent(self, ev):
        q = ev.position()
        w = (self.width() - self.LEFT - 6) / (MAX_FRET + 1)
        s, fr = int((q.y() - 2) // 16) + 1, int((q.x() - self.LEFT) // w)
        if q.x() >= self.LEFT and 1 <= s <= len(self.tab.tuning) and 0 <= fr <= MAX_FRET:
            self.tab.place(s, fr)


class FretView(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.tab = TabGrid(panel.canvas)
        self.board = Fretboard(self.tab)
        self.preset, self.text = QComboBox(), QLineEdit()
        for key, t in TUNINGS.items():
            self.preset.addItem(tr(f"tuning.{key}"), t)
        self.preset.addItem(tr("tuning.custom"), None)
        self.preset.activated.connect(lambda _i: self.preset.currentData() and self.set_tuning(self.preset.currentData()))
        self.text.setToolTip(tr("frets.tuning_tip"))
        self.text.setMaximumWidth(210)
        self.text.editingFinished.connect(self._typed_tuning)
        self.auto, self.info = QPushButton(tr("frets.auto")), QLabel()
        self.auto.setToolTip(tr("frets.auto_tip"))
        self.auto.clicked.connect(self.clear_strings)
        self.tab.on_change = self._refresh
        _layout(self, [("frets.tuning", self.preset), ("frets.open_strings", self.text)], self.tab, self.board, extra=(self.auto, self.info))

    def _refresh(self) -> None:
        t = self.tab.tuning
        i = next((i for i in range(self.preset.count() - 1) if tuple(self.preset.itemData(i)) == t), self.preset.count() - 1)
        self.preset.setCurrentIndex(i)
        if not self.text.hasFocus():
            self.text.setText(" ".join(_name(p) for p in t))
        lost = self.tab.unplaced()
        self.info.setText(tr("frets.unplaced", count=lost) if lost else "")
        self.board.resync()

    def set_tuning(self, t) -> None:
        c = self.tab.roll.clip()
        if c is not None and tuple(t) != self.tab.tuning:
            self.tab.send(SetTuning(c.track_id, tuple(t)))

    def _typed_tuning(self) -> None:
        t = parse_tuning(self.text.text())
        if t is None:
            self.info.setText(tr("error.cmd.tuning"))
            self.text.setText(" ".join(_name(p) for p in self.tab.tuning))
        else:
            self.set_tuning(t)

    def clear_strings(self) -> None:
        """고른 음(없으면 클립 전체)의 현을 자동으로 돌린다."""
        r = self.tab.roll
        if (c := r.clip()) is not None:
            ids = r.selected or r.doc.notes_by_clip.get(c.id, ())
            if (own := {i: None for i in ids if (e := r.doc.expressions.get(i)) is not None and e.string is not None}):
                self.tab.send(SetStrings(own))

    def zoom(self, factor: float) -> None:
        self.tab.zoom(factor)

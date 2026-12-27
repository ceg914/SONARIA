"""타임라인 영역: 트랙 머리와 클립을 그린다. 클릭으로 트랙·클립을 고르고, 두 번 눌러 피아노 롤로 연다.

클립 이동·크기 조절·분할 같은 편곡 편집은 STEP 4 범위라 여기서는 선택과 표시만 한다.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QScrollArea, QSizePolicy, QWidget

from ...commands.harmony import chord_name
from ...core.strings import tr
from ...model.document import ProjectDocument
from ..theme_apply import Palette

HEADER_W = 170
ROW_H = 40
RULER_H = 52   # 위에서부터 반복 구간 띠, 템포·박자·마커 줄, 코드 줄, 마디 번호
PX_PER_TICK = 0.02  # 1박(960 tick) = 19.2 px


class TimelineCanvas(QWidget):
    clip_edit_requested = Signal(str, object)   # ("move", (ids, dt, 트랙)), ("resize", (id, 길이)), ("delete", None)
    track_selected = Signal(str)
    clip_selected = Signal(str)
    clip_opened = Signal(str)
    seek_requested = Signal(int)  # 눈금자 클릭(tick)

    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.palette_ = palette
        self.doc: ProjectDocument | None = None
        self.sel_track: str | None = None
        self.sel_clip: str | None = None
        self.sel_clips: set[str] = set()      # Shift+클릭으로 함께 고른 클립
        self._drag: tuple | None = None
        self.playhead: int | None = None
        self.loop = None
        self.loop_on = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName(tr("panel.timeline"))

    def set_document(self, doc: ProjectDocument | None) -> None:
        self.doc = doc
        self.sel_track = self.sel_clip = None
        self.updateGeometry()
        self.update()

    def set_palette(self, p: Palette) -> None:
        self.palette_ = p
        self.update()

    def set_playhead(self, tick: int | None) -> None:
        if tick == self.playhead:
            return
        old = self.playhead
        self.playhead = tick
        for t in (old, tick):  # 바뀐 세로줄 근처만 다시 그린다
            if t is not None:
                self.update(QRect(self._x(t) - 2, 0, 5, self.height()))

    def set_loop(self, loop, on: bool) -> None:
        self.loop, self.loop_on = loop, on
        self.update(QRect(0, 0, self.width(), RULER_H + 1))

    def selection(self) -> list[str]:
        """고른 클립. 시작 위치 순서."""
        ids = {i for i in self.sel_clips | {self.sel_clip} if self.doc and i in self.doc.clips}
        return sorted(ids, key=lambda i: (self.doc.clips[i].start_tick, i))

    def _drag_delta(self, c, dx: int) -> int:
        """끈 거리를 그 자리의 박 단위로 맞춘다."""
        m = self.doc.meter_map
        beat = m.ticks_per_beat(m.at(c.start_tick))
        return int(round(dx / PX_PER_TICK / beat)) * beat

    def length_ticks(self) -> int:
        if not self.doc or not self.doc.clips:
            return 960 * 4 * 16
        end = max(c.start_tick + c.length_tick for c in self.doc.clips.values())
        return max(960 * 4 * 16, end + 960 * 4 * 4)

    def sizeHint(self) -> QSize:
        n = len(self.doc.track_order) if self.doc else 0
        return QSize(HEADER_W + int(self.length_ticks() * PX_PER_TICK), RULER_H + max(4, n) * ROW_H + 8)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _x(self, tick: int) -> int:
        return HEADER_W + int(tick * PX_PER_TICK)

    def paintEvent(self, ev):
        # 재생 헤드는 5픽셀 띠만 다시 그리게 요청한다(set_playhead). 그리기 영역(ev.rect()) 밖의 마디선·트랙·클립은
        # Qt 호출을 하지 않는다. 화면 결과는 같고(어차피 잘려 나감), 재생 중 GUI 스레드 부담이 준다(STEP 2 S2-11h).
        p = QPainter(self)
        pal = self.palette_
        vis = ev.rect()
        vx0, vx1, vy0, vy1 = vis.left(), vis.right(), vis.top(), vis.bottom()
        p.fillRect(self.rect(), pal.panel)
        if self.doc is None:
            return
        meter = self.doc.meter_map
        total = self.length_ticks()
        # 눈금자(마디 번호)
        p.setPen(QPen(pal.border, 1))
        p.drawLine(0, RULER_H, self.width(), RULER_H)
        small = QFont(self.font())
        small.setPixelSize(11)
        p.setFont(small)
        bar, tick = 1, 0
        grid = QPen(pal.border, 1)
        while tick <= total:
            x = self._x(tick)
            if x > vx1:
                break
            if x + 48 >= vx0:  # 마디 번호 글자는 선 오른쪽으로 이어진다
                p.setPen(grid)
                p.drawLine(x, RULER_H, x, self.height())
                p.setPen(pal.text)
                if bar % 2 == 1:
                    p.drawText(x + 3, RULER_H - 6, str(bar))
            bar += 1
            tick = meter.bar_start_tick(bar)
        # 템포·박자·조성이 바뀌는 자리와 마커. 첫 지점은 재생 컨트롤 영역에 있다
        if vy0 <= RULER_H:
            fm = p.fontMetrics()
            for y, marks in ((20, self._ruler_marks()), (34, [(c.tick, chord_name(c)) for c in self.doc.extensions.composition.chords])):
                free = 0
                for t, text in marks:
                    x = self._x(t)
                    if x > vx1:
                        break
                    if x + 200 < vx0 and x >= free:
                        continue
                    p.setPen(QPen(pal.accent, 1))
                    p.drawLine(x, y - 9, x, y + 2)
                    if x >= free:                       # 앞 글자와 겹치면 선만 긋는다
                        p.setPen(pal.text)
                        p.drawText(x + 3, y, text)
                        free = x + 6 + fm.horizontalAdvance(text)
        # 트랙
        for row, tid in enumerate(self.doc.track_order):
            t = self.doc.tracks[tid]
            y = RULER_H + row * ROW_H
            if y > vy1:
                break
            if y + ROW_H < vy0:
                continue
            head = QRect(0, y, HEADER_W - 2, ROW_H - 1)
            sel = tid == self.sel_track
            p.fillRect(head, pal.selection_bg if sel else pal.background)
            color = QColor(t.color) if t.color else pal.track.get(t.category, pal.accent)
            p.fillRect(QRect(0, y, 4, ROW_H - 1), color)
            if sel:
                p.setPen(QPen(pal.selection_border, 1))
                p.drawRect(head.adjusted(0, 0, -1, -1))
            p.setPen(pal.text)
            name = t.name + ("  " + tr("label.protected") if t.protected else "")
            p.drawText(head.adjusted(10, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, name)
            p.setPen(QPen(pal.border, 1))
            p.drawLine(HEADER_W, y + ROW_H - 1, self.width(), y + ROW_H - 1)
            for c in self.doc.clips_in_track(tid):
                cx = self._x(c.start_tick)
                cw = max(4, int(c.length_tick * PX_PER_TICK))
                if cx > vx1 or cx + cw < vx0:
                    continue
                r = QRect(cx, y + 3, cw, ROW_H - 7)
                fill = QColor(color)
                picked = c.id == self.sel_clip or c.id in self.sel_clips
                fill.setAlpha(170 if picked else 110)
                p.fillRect(r, fill)
                p.setPen(QPen(pal.selection_border if picked else color, 2 if picked else 1))
                p.drawRect(r.adjusted(0, 0, -1, -1))
                p.setPen(pal.text)
                label = c.name or tr("label.clip")
                p.drawText(r.adjusted(5, 0, -3, 0), Qt.AlignVCenter | Qt.AlignLeft,
                           f"{label} · {len(self.doc.notes_by_clip.get(c.id, ()))}")
        if self.loop is not None:  # 반복 구간(눈금자 띠)
            band = QColor(pal.accent2)
            band.setAlpha(150 if self.loop_on else 50)
            p.fillRect(QRect(self._x(self.loop.start_tick), 2, max(2, self._x(self.loop.end_tick) - self._x(self.loop.start_tick)),
                             6), band)
        if self.playhead is not None:
            p.setPen(QPen(pal.accent, 2))
            x = self._x(self.playhead)
            p.drawLine(x, 0, x, self.height())
        if self.hasFocus():
            p.setPen(QPen(pal.focus_ring, 2))
            p.drawRect(self.rect().adjusted(1, 1, -2, -2))

    def _ruler_marks(self) -> list[tuple[int, str]]:
        """(tick, 글). 같은 자리의 것은 한 줄로 잇는다."""
        at: dict[int, list[str]] = {}
        tm = self.doc.timing
        for p in tm.tempo[1:]:
            at.setdefault(p.tick, []).append(f"♩={p.bpm:g}" if p.bpm == round(p.bpm, 2) else f"♩={p.bpm:.2f}")
        for p in tm.meter[1:]:
            at.setdefault(p.tick, []).append(f"{p.numerator}/{p.denominator}")
        for p in tm.key[1:]:
            at.setdefault(p.tick, []).append(p.tonic + ("m" if p.mode in ("minor", "aeolian") else ""))
        for m in self.doc.markers.values():
            at.setdefault(m.tick, []).append(m.name)
        return [(t, "  ".join(at[t])) for t in sorted(at)]

    def _hit(self, pos: QPoint) -> tuple[str | None, str | None]:
        if self.doc is None or pos.y() < RULER_H:
            return None, None
        row = (pos.y() - RULER_H) // ROW_H
        if row >= len(self.doc.track_order):
            return None, None
        tid = self.doc.track_order[row]
        if pos.x() < HEADER_W:
            return tid, None
        tick = (pos.x() - HEADER_W) / PX_PER_TICK
        for c in self.doc.clips_in_track(tid):
            if c.start_tick <= tick < c.start_tick + c.length_tick:
                return tid, c.id
        return tid, None

    def mousePressEvent(self, ev):
        pos = ev.position().toPoint()
        if self.doc is not None and pos.y() < RULER_H and pos.x() >= HEADER_W:
            self.seek_requested.emit(max(0, int((pos.x() - HEADER_W) / PX_PER_TICK)))
            return
        tid, cid = self._hit(pos)
        if tid:
            self.sel_track = tid
            self.track_selected.emit(tid)
        if cid:
            if ev.modifiers() & Qt.ShiftModifier:
                self.sel_clips = {*self.selection(), cid}
            elif cid not in self.selection():
                self.sel_clips = {cid}
            self.sel_clip = cid
            self.clip_selected.emit(cid)
            c = self.doc.clips[cid]
            right = self._x(c.start_tick + c.length_tick)
            self._drag = ("resize" if right - pos.x() <= 6 else "move", cid, pos)
        elif pos.x() >= HEADER_W:
            self.sel_clips = set()
        self.setFocus()
        self.update()

    def mouseReleaseEvent(self, ev):
        d, self._drag = self._drag, None
        if d is None or self.doc is None or d[1] not in self.doc.clips:
            return
        kind, cid, at = d
        pos, c = ev.position().toPoint(), self.doc.clips[cid]
        dt = self._drag_delta(c, pos.x() - at.x())
        if kind == "resize":
            if dt:
                self.clip_edit_requested.emit("resize", (cid, c.length_tick + dt))
            return
        row = (pos.y() - RULER_H) // ROW_H
        order = self.doc.track_order
        tid = order[row] if 0 <= row < len(order) and order[row] != c.track_id else None
        if len({self.doc.clips[i].track_id for i in self.selection()}) != 1:
            tid = None                              # 여러 트랙의 클립을 한 트랙에 겹쳐 넣지 않는다
        if dt or tid:
            self.clip_edit_requested.emit("move", (self.selection(), dt, tid))

    def mouseDoubleClickEvent(self, ev):
        _, cid = self._hit(ev.position().toPoint())
        if cid:
            self.clip_opened.emit(cid)

    def keyPressEvent(self, ev):
        if self.doc and self.doc.track_order and ev.key() in (Qt.Key_Up, Qt.Key_Down):
            order = self.doc.track_order
            i = order.index(self.sel_track) if self.sel_track in order else -1
            i = max(0, min(len(order) - 1, i + (1 if ev.key() == Qt.Key_Down else -1)))
            self.sel_track = order[i]
            clips = self.doc.clips_in_track(self.sel_track)
            self.track_selected.emit(self.sel_track)
            if clips:
                self.sel_clip = clips[0].id
                self.clip_selected.emit(self.sel_clip)
            self.update()
        elif ev.key() in (Qt.Key_Left, Qt.Key_Right) and self.selection():
            c = self.doc.clips[self.selection()[0]]
            beat = self.doc.meter_map.ticks_per_beat(self.doc.meter_map.at(c.start_tick))
            self.clip_edit_requested.emit("move", (self.selection(), beat if ev.key() == Qt.Key_Right else -beat, None))
        elif ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.selection():
            self.clip_edit_requested.emit("delete", None)
        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter) and self.sel_clip:
            self.clip_opened.emit(self.sel_clip)
        else:
            super().keyPressEvent(ev)

    def focusInEvent(self, ev):
        self.update()
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self.update()
        super().focusOutEvent(ev)


class TimelinePanel(QScrollArea):
    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.setObjectName("timeline")
        self.canvas = TimelineCanvas(palette)
        self.setWidget(self.canvas)
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.NoFocus)
